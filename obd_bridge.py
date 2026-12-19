"""BLE <-> TCP bridge for an ELM327-style OBD-II BLE adapter.

Holds one BLE connection open and serves commands on 127.0.0.1:35000.
Protocol: client sends one command per line; bridge replies one JSON line
per command: {"cmd": ..., "resp": ..., "ms": ...}.

Read-only: only allowlisted requests are forwarded to the car (live data, stored
codes, vehicle info, and the adapter settings the dashboard uses).

Usage: python obd_bridge.py [ADDRESS_OR_NAME]
"""
import asyncio
import json
import re
import sys
import time

from bleak import BleakClient, BleakScanner

TARGET = sys.argv[1] if len(sys.argv) > 1 else "OBDBLE"
HOST, PORT = "127.0.0.1", 35000

# Allowlist. Mode 01: live data, 1-6 PIDs per request. Mode 03: stored codes. Mode 09: vehicle
# info. AT: identify, restart adapter (ATZ), echo/linefeed/spaces/headers, protocol, timing,
# header, voltage.
ALLOWED = re.compile(
    r"^(01(?:[0-9A-F]{2}){1,6}|03|09[0-9A-F]{2}"
    r"|AT(?:Z|I|@1|E[01]|L[01]|S[01]|H[01]|SP[0-9A-C]|DPN?|RV|AT[0-2]|ST[0-9A-F]{2}|SH[0-9A-F]{3}))$",
    re.I)


class Elm:
    def __init__(self, client, write_char, notify_char, write_with_response):
        self.client = client
        self.write_char = write_char
        self.notify_char = notify_char
        self.wwr = write_with_response
        self.buf = bytearray()
        self.prompt = asyncio.Event()
        self.lock = asyncio.Lock()

    def on_notify(self, _sender, data: bytearray):
        self.buf.extend(data)
        if b">" in data:
            self.prompt.set()

    async def send(self, cmd: str, timeout: float = 6.0) -> str:
        async with self.lock:
            self.buf.clear()
            self.prompt.clear()
            payload = (cmd.strip() + "\r").encode()
            for i in range(0, len(payload), 20):  # stay within default BLE MTU
                await self.client.write_gatt_char(self.write_char, payload[i:i + 20],
                                                  response=self.wwr)
            try:
                await asyncio.wait_for(self.prompt.wait(), timeout)
            except asyncio.TimeoutError:
                return self.buf.decode(errors="replace") + " [TIMEOUT]"
            text = self.buf.decode(errors="replace")
            return text.replace(">", "").replace("\r", "\n").strip()


async def find_device():
    print(f"Looking for {TARGET!r}...", flush=True)
    if re.fullmatch(r"[0-9A-Fa-f-]{36}|([0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}", TARGET):
        dev = await BleakScanner.find_device_by_address(TARGET, timeout=15)
    else:
        dev = await BleakScanner.find_device_by_name(TARGET, timeout=15)
    if not dev:
        sys.exit(f"Device {TARGET!r} not found. Is the ignition on and the adapter powered?")
    return dev


def pick_chars(client):
    lines, notify, write, wwr = [], None, None, True
    for svc in client.services:
        lines.append(f"[service] {svc.uuid}  {svc.description}")
        for ch in svc.characteristics:
            props = ",".join(ch.properties)
            lines.append(f"    [char] {ch.uuid}  ({props})  handle={ch.handle}  {ch.description}")
            for d in ch.descriptors:
                lines.append(f"        [desc] {d.uuid}  handle={d.handle}")
    # Prefer the FFF0 / FFE0 / 18F0 style serial service, else any service.
    ordered = sorted(client.services,
                     key=lambda s: 0 if s.uuid[4:8] in ("fff0", "ffe0", "18f0") else 1)
    for svc in ordered:
        n = next((c for c in svc.characteristics
                  if "notify" in c.properties or "indicate" in c.properties), None)
        w = next((c for c in svc.characteristics
                  if "write" in c.properties or "write-without-response" in c.properties), None)
        if n and w:
            notify, write = n, w
            wwr = "write" in w.properties
            break
    return lines, notify, write, wwr


async def main():
    dev = await find_device()
    print(f"Connecting to {dev.name} [{dev.address}]...", flush=True)
    async with BleakClient(dev, timeout=20) as client:
        lines, notify, write, wwr = pick_chars(client)
        print("\n".join(lines), flush=True)
        if not (notify and write):
            sys.exit("No notify+write characteristic pair found.")
        print(f"Using notify={notify.uuid} write={write.uuid} (write-with-response={wwr})",
              flush=True)

        elm = Elm(client, write, notify, wwr)
        await client.start_notify(notify, elm.on_notify)

        async def handle(reader, writer):
            try:
                while line := await reader.readline():
                    cmd = line.decode().strip()
                    if not cmd:
                        continue
                    compact = cmd.replace(" ", "")
                    t0 = time.monotonic()
                    if not ALLOWED.match(compact):
                        resp = "[REFUSED: not on the read-only allowlist]"
                    else:
                        timeout = 15.0 if compact.upper() in ("ATZ", "0100") else 6.0
                        resp = await elm.send(cmd, timeout)
                    ms = int((time.monotonic() - t0) * 1000)
                    print(f">> {cmd}\n{resp}\n", flush=True)
                    writer.write((json.dumps({"cmd": cmd, "resp": resp, "ms": ms}) + "\n").encode())
                    await writer.drain()
            finally:
                writer.close()

        server = await asyncio.start_server(handle, HOST, PORT)
        print(f"Bridge ready on {HOST}:{PORT}  (Ctrl-C to stop)", flush=True)
        async with server:
            while client.is_connected:
                await asyncio.sleep(1)
        print("BLE disconnected.", flush=True)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
