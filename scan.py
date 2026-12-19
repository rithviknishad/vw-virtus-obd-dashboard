"""Scan for nearby BLE devices and flag likely OBD-II adapters."""
import asyncio
from bleak import BleakScanner

OBD_HINTS = ("obd", "elm", "vlink", "v-link", "vgate", "icar", "veepeak", "obdlink",
             "konnwei", "kw9", "carista", "lelink", "ios-vlink", "android-vlink", "ble")
# Service UUIDs commonly used by ELM327 BLE clones / OBDLink
OBD_SERVICES = ("fff0", "ffe0", "18f0", "e7810a71", "0000fff0", "0000ffe0", "000018f0")


async def main(timeout: float = 10.0):
    print(f"Scanning for {timeout:.0f}s...")
    found = await BleakScanner.discover(timeout=timeout, return_adv=True)
    rows = []
    for addr, (dev, adv) in found.items():
        name = adv.local_name or dev.name or ""
        uuids = [u.lower() for u in (adv.service_uuids or [])]
        likely = any(h in name.lower() for h in OBD_HINTS) or any(
            u.startswith(s) or s in u for u in uuids for s in OBD_SERVICES)
        rows.append((likely, adv.rssi, addr, name, uuids))
    rows.sort(key=lambda r: (not r[0], -r[1]))
    for likely, rssi, addr, name, uuids in rows:
        flag = "<-- likely OBD" if likely else ""
        print(f"{rssi:>4} dBm  {addr}  {name or '(no name)':<28} {','.join(uuids)[:60]} {flag}")


if __name__ == "__main__":
    asyncio.run(main())
