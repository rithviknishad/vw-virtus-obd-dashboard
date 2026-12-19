"""Live OBD dashboard: polls obd_bridge.py (127.0.0.1:35000) and serves dashboard.html.

Read-only: multi-PID mode 01 requests (up to 6 PIDs per request) for live data, mode 03 for
stored codes and mode 09 for vehicle info. Open http://127.0.0.1:8765 once running.
"""
import collections
import json
import os
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from obd_pids import decode, parse_isotp, split_multi

HERE = os.path.dirname(os.path.abspath(__file__))
BRIDGE = ("127.0.0.1", int(os.environ.get("BRIDGE_PORT", 35000)))
HTTP = ("127.0.0.1", int(os.environ.get("PORT", 8765)))
ECU = "7E0"
HISTORY_S = 15 * 60

GROUPS = {
    "fast": [0x0C, 0x0D, 0x11, 0x04, 0x0B, 0x49],     # rpm, speed, throttle, load, MAP, pedal
    "engine": [0x05, 0x06, 0x07, 0x0E, 0x0F, 0x42],   # coolant, STFT, LTFT, timing, IAT, volts
    "air": [0x34, 0x44, 0x43, 0x45, 0x4C, 0x46],      # lambda, cmd lambda, abs load, rel throttle, cmd throttle, ambient
    "fuel": [0x6D, 0x70, 0x3C, 0x2F, 0x2E, 0x1F],     # rail, boost, cat temp, fuel level, purge, run time
    "slow": [0x01, 0x31, 0x21, 0x30, 0x67, 0x68],     # monitors/MIL, distances, warm-ups, temp sensors
}
CYCLE = ["fast", "engine", "fast", "air", "fast", "fuel"]
SLOW_EVERY_S, DTC_EVERY_S = 15, 30
IDLE_AFTER_S, IDLE_PROBE_S = 20, 5   # no reply for 20 s -> one probe every 5 s

# Series kept as history for the charts: key -> (pid, extractor)
SERIES = {
    "rpm": (0x0C, lambda v: v), "speed": (0x0D, lambda v: v), "coolant": (0x05, lambda v: v),
    "stft": (0x06, lambda v: v), "ltft": (0x07, lambda v: v), "load": (0x04, lambda v: v),
    "throttle": (0x11, lambda v: v), "map": (0x0B, lambda v: v),
    "lambda": (0x34, lambda v: v["lambda"]), "volts": (0x42, lambda v: v),
}

lock = threading.Lock()
state = {
    "latest": {},          # "0C" -> {"name", "value", "raw", "t"}
    "history": {k: collections.deque() for k in SERIES},
    "link": {"bridge": "connecting", "error": None, "last_ok": None,
             "outcomes": collections.deque(maxlen=60)},
    "dtc": {"stored": None, "t": None},
    "info": {},
}


def ask(br, cmd, tries=8):
    """Send a request, retrying while the adapter drops replies. Returns the ECU payload or b''."""
    for _ in range(tries):
        payload = parse_isotp(br.cmd(cmd)["resp"]).get("7E8", b"")
        if payload:
            return payload
        time.sleep(0.3)
    return b""


def read_vehicle_info(br):
    """Mode 09 (VIN, ECU name, calibration ID, CVN), OBD standard and protocol, read once."""
    info = {"protocol": br.cmd("ATDP")["resp"].strip() or None}
    text = lambda p: p[3:].replace(b"\x00", b"").decode(errors="replace").strip() or None  # noqa: E731
    vin, name, cal, cvn = ask(br, "0902"), ask(br, "090A"), ask(br, "0904"), ask(br, "0906")
    if vin[:2] == b"\x49\x02":
        info["vin"] = text(vin)
    if name[:2] == b"\x49\x0a":
        info["ecu_name"] = text(name)
    if cal[:2] == b"\x49\x04":
        info["calibration"] = cal[3:19].replace(b"\x00", b"").decode(errors="replace").strip() or None
    if cvn[:2] == b"\x49\x06" and len(cvn) >= 7:
        info["cvn"] = cvn[3:7].hex().upper()
    std = ask(br, "011C")
    if std[:2] == b"\x41\x1c" and len(std) >= 3:
        info["standard"] = decode(0x1C, std[2:3])[1]
    with lock:
        state["info"] = info


class Bridge:
    def __init__(self):
        self.sock = socket.create_connection(BRIDGE, timeout=20)
        self.io = self.sock.makefile("rw")

    def cmd(self, c):
        self.io.write(c + "\n")
        self.io.flush()
        line = self.io.readline()
        if not line:
            raise ConnectionError("bridge closed the connection")
        return json.loads(line)


def record(ok, ms):
    with lock:
        state["link"]["outcomes"].append((ok, ms))
        if ok:
            state["link"]["last_ok"] = time.time()


multi = {"fails": 0, "single_until": 0.0}


def request(br, pids):
    """One mode 01 request for 1-6 PIDs -> {pid: data bytes} ({} if no reply)."""
    r = br.cmd("01" + "".join(f"{p:02X}" for p in pids))
    parts = split_multi(parse_isotp(r["resp"]).get("7E8", b""))
    record(bool(parts), r["ms"])
    store(parts)
    return parts


def poll_group(br, name):
    """Poll a PID group: one multi-PID request normally, one PID per request in fallback.

    With the engine off this ECU answers single-PID requests but not multi-PID ones, so after
    4 multi failures in a row, if a single-PID probe answers, poll singly for 60 s, then retry multi.
    """
    pids = GROUPS[name]
    if time.time() < multi["single_until"]:
        return any([bool(request(br, [p])) for p in pids])
    if request(br, pids):
        multi["fails"] = 0
        return True
    multi["fails"] += 1
    if multi["fails"] >= 4 and request(br, [0x0C]):
        multi.update(fails=0, single_until=time.time() + 60)
        with lock:
            state["link"]["mode"] = "single-PID"
    return False


def store(parts):
    now = time.time()
    with lock:
        if time.time() >= multi["single_until"]:
            state["link"]["mode"] = "multi-PID"
        for pid, data in parts.items():
            name_, val = decode(pid, data)
            state["latest"][f"{pid:02X}"] = {"name": name_, "value": val, "raw": data.hex(" "), "t": now}
            for key, (spid, fn) in SERIES.items():
                if spid == pid:
                    try:
                        h = state["history"][key]
                        h.append((now, fn(val)))
                        while h and h[0][0] < now - HISTORY_S:
                            h.popleft()
                    except (TypeError, KeyError):
                        pass


def poll_dtc(br):
    r = br.cmd("03")
    payload = parse_isotp(r["resp"]).get("7E8", b"")
    ok = bool(payload) and payload[0] == 0x43
    record(ok, r["ms"])
    if not ok:
        return
    body, codes = payload[2:], []
    for i in range(0, len(body) - 1, 2):
        a, b = body[i], body[i + 1]
        if a or b:
            codes.append("PCBU"[a >> 6] + f"{(a >> 4) & 3}{a & 0xF:X}{b:02X}")
    with lock:
        state["dtc"] = {"stored": [{"code": c} for c in codes],
                        "t": time.time()}


def poller():
    while True:
        try:
            br = Bridge()
            for c in ("ATE0", "ATL0", "ATS1", "ATH1", "ATAT1", f"ATSH{ECU}"):
                br.cmd(c)
            with lock:
                state["link"].update(bridge="up", error=None)
            last_slow = last_dtc = last_info = 0.0
            i = 0
            started = time.time()
            while True:
                now = time.time()
                last_ok = state["link"]["last_ok"]
                if now - (last_ok or started) > IDLE_AFTER_S:
                    # Car off / not answering: probe slowly so we don't keep the CAN bus awake.
                    with lock:
                        state["link"]["idle"] = True
                    time.sleep(IDLE_PROBE_S)
                    # Single-PID probe (answered even with the engine off), retried once because
                    # this adapter tends to drop the first request after a pause.
                    if not request(br, [0x0C]):
                        request(br, [0x0C])
                    continue
                with lock:
                    state["link"]["idle"] = False
                if not state["info"].get("vin") and now - last_info > 60:
                    read_vehicle_info(br)
                    last_info = now
                elif now - last_dtc > DTC_EVERY_S:
                    poll_dtc(br)
                    last_dtc = now if state["dtc"]["t"] else now - DTC_EVERY_S + 3
                elif now - last_slow > SLOW_EVERY_S:
                    poll_group(br, "slow")
                    last_slow = now
                else:
                    poll_group(br, CYCLE[i % len(CYCLE)])
                    i += 1
        except (OSError, ConnectionError, ValueError) as e:
            with lock:
                state["link"].update(bridge="down", error=str(e))
            time.sleep(2)


def snapshot(since):
    now = time.time()
    with lock:
        outs = list(state["link"]["outcomes"])
        link = {k: v for k, v in state["link"].items() if k != "outcomes"}
        link["success_rate"] = round(sum(o for o, _ in outs) / len(outs), 2) if outs else None
        link["window"] = len(outs)
        return {
            "now": now,
            "latest": state["latest"],
            "history": {k: [[round(t, 2), v] for t, v in h if t > since] for k, h in state["history"].items()},
            "link": link,
            "dtc": state["dtc"],
            "info": state["info"],
        }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path in ("/", "/index.html"):
            with open(os.path.join(HERE, "dashboard.html"), "rb") as f:
                self._send(200, f.read(), "text/html; charset=utf-8")
        elif u.path.startswith("/fonts/") and u.path.endswith(".woff2"):
            fp = os.path.join(HERE, "fonts", os.path.basename(u.path))  # basename: no traversal
            if os.path.isfile(fp):
                with open(fp, "rb") as f:
                    self.send_response(200)
                    self.send_header("Content-Type", "font/woff2")
                    self.send_header("Cache-Control", "max-age=86400")
                    self.end_headers()
                    self.wfile.write(f.read())
            else:
                self._send(404, b"not found", "text/plain")
        elif u.path == "/api/state":
            since = float(parse_qs(u.query).get("since", ["0"])[0])
            self._send(200, json.dumps(snapshot(since)).encode(), "application/json")
        else:
            self._send(404, b"not found", "text/plain")


if __name__ == "__main__":
    threading.Thread(target=poller, daemon=True).start()
    print(f"Dashboard on http://{HTTP[0]}:{HTTP[1]}", flush=True)
    ThreadingHTTPServer(HTTP, Handler).serve_forever()
