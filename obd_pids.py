"""Shared SAE J1979 helpers: ISO-TP reassembly, mode 01 PID decoders and data lengths."""

# Data bytes per mode 01 PID (needed to split multi-PID replies like "41 0C aa bb 0D cc ...").
LEN = {0x01: 4, 0x03: 2, 0x04: 1, 0x05: 1, 0x06: 1, 0x07: 1, 0x08: 1, 0x09: 1, 0x0A: 1, 0x0B: 1,
       0x0C: 2, 0x0D: 1, 0x0E: 1, 0x0F: 1, 0x10: 2, 0x11: 1, 0x13: 1, 0x14: 2, 0x15: 2, 0x1C: 1,
       0x1F: 2, 0x21: 2, 0x2C: 1, 0x2E: 1, 0x2F: 1, 0x30: 1, 0x31: 2, 0x33: 1, 0x34: 4, 0x3C: 2,
       0x3D: 2, 0x41: 4, 0x42: 2, 0x43: 2, 0x44: 2, 0x45: 1, 0x46: 1, 0x47: 1, 0x48: 1, 0x49: 1,
       0x4A: 1, 0x4B: 1, 0x4C: 1, 0x4D: 2, 0x4E: 2, 0x51: 1, 0x52: 1, 0x5C: 1, 0x5E: 2, 0x67: 3,
       0x68: 7, 0x6D: 11, 0x70: 10}


def _hex(s):
    try:
        int(s, 16)
        return True
    except ValueError:
        return False


def parse_isotp(resp):
    """ELM reply text (headers on, spaces on) -> {ecu_header: payload bytes}, ISO-TP reassembled."""
    frames = {}
    for line in resp.splitlines():
        parts = line.strip().split()
        if len(parts) < 2 or not all(len(p) in (2, 3) and _hex(p) for p in parts):
            continue
        frames.setdefault(parts[0], []).append([int(p, 16) for p in parts[1:]])
    out = {}
    for hdr, fl in frames.items():
        data, length = [], None
        for f in fl:
            pci = f[0] >> 4
            if pci == 0:
                data, length = f[1:1 + (f[0] & 0xF)], f[0] & 0xF
            elif pci == 1:
                length = ((f[0] & 0xF) << 8) | f[1]
                data = f[2:]
            elif pci == 2:
                data += f[1:]
        out[hdr] = bytes(data[:length] if length else data)
    return out


def decode(pid, d):
    name, fn = DEC.get(pid, (f"PID {pid:02X}", lambda d: d.hex(" ")))
    try:
        return name, fn(d)
    except Exception as e:  # noqa: BLE001
        return name, f"decode error {e}"


def split_multi(payload):
    """'41 0C aa bb 0D cc ...' -> {pid: data bytes}. Stops at an unknown PID length."""
    out, i = {}, 1
    if not payload or payload[0] != 0x41:
        return out
    while i < len(payload):
        pid = payload[i]
        n = LEN.get(pid)
        if n is None or i + 1 + n > len(payload):
            break
        out[pid] = payload[i + 1:i + 1 + n]
        i += 1 + n
    return out

S = lambda v: v - 256 if v > 127 else v  # noqa: E731
OBD_STD = {1: "OBD-II (CARB)", 2: "OBD (EPA)", 3: "OBD + OBD-II", 4: "OBD-I", 5: "Not OBD compliant",
           6: "EOBD", 7: "EOBD + OBD-II", 8: "EOBD + OBD", 9: "EOBD, OBD, OBD-II", 10: "JOBD",
           11: "JOBD + OBD-II", 12: "JOBD + EOBD", 13: "JOBD, EOBD, OBD-II", 17: "EMD", 18: "EMD+",
           19: "HD OBD-C", 20: "HD OBD", 21: "WWH OBD", 23: "HD EOBD-I", 24: "HD EOBD-I N",
           25: "HD EOBD-II", 26: "HD EOBD-II N", 28: "OBDBr-1", 29: "OBDBr-2", 30: "KOBD",
           31: "IOBD I", 32: "IOBD II (India BS-VI)", 33: "HD EOBD-IV"}
FUEL_SYS = {0: "-", 1: "Open loop (not warm)", 2: "Closed loop", 4: "Open loop (load/decel)",
            8: "Open loop (fault)", 16: "Closed loop (fault)"}
FUEL_TYPE = {1: "Gasoline", 2: "Methanol", 3: "Ethanol", 4: "Diesel", 5: "LPG", 6: "CNG",
             8: "Electric", 9: "Bifuel petrol", 12: "Bifuel CNG", 17: "Hybrid petrol"}


def monitors(d, this_cycle=False):
    a, b, c, dd = d[:4]
    spark = not (b & 0x08)
    out = {} if this_cycle else {"MIL_on": bool(a & 0x80), "dtc_count": a & 0x7F}  # A reserved in PID 41
    out["ignition"] = "spark" if spark else "compression"
    common = ["misfire", "fuel_system", "components"]
    for i, n in enumerate(common):
        if b & (1 << i):
            out[n] = "incomplete" if b & (1 << (i + 4)) else "ready"
    names = (["catalyst", "heated_catalyst", "evap", "secondary_air", "ac_refrigerant",
              "o2_sensor", "o2_heater", "egr_vvt"] if spark else
             ["nmhc_cat", "nox_scr", "-", "boost_pressure", "-", "exhaust_gas_sensor", "pm_filter",
              "egr_vvt"])
    for i, n in enumerate(names):
        if c & (1 << i) and n != "-":
            out[n] = "incomplete" if dd & (1 << i) else "ready"
    return out


def o2(d):
    return {"V": d[0] / 200, "trim_%": None if d[1] == 0xFF else round((d[1] - 128) * 100 / 128, 1)}


AB = lambda d: (d[0] << 8) | d[1]  # noqa: E731
DEC = {
    0x01: ("Monitor status since DTCs cleared", monitors),
    0x03: ("Fuel system status", lambda d: [FUEL_SYS.get(d[0], d[0]), FUEL_SYS.get(d[1], d[1])]),
    0x04: ("Calculated engine load %", lambda d: round(d[0] * 100 / 255, 1)),
    0x05: ("Coolant temp °C", lambda d: d[0] - 40),
    0x06: ("Short-term fuel trim B1 %", lambda d: round((d[0] - 128) * 100 / 128, 1)),
    0x07: ("Long-term fuel trim B1 %", lambda d: round((d[0] - 128) * 100 / 128, 1)),
    0x08: ("Short-term fuel trim B2 %", lambda d: round((d[0] - 128) * 100 / 128, 1)),
    0x09: ("Long-term fuel trim B2 %", lambda d: round((d[0] - 128) * 100 / 128, 1)),
    0x0A: ("Fuel pressure kPa", lambda d: d[0] * 3),
    0x0B: ("Intake manifold abs. pressure kPa", lambda d: d[0]),
    0x0C: ("Engine RPM", lambda d: AB(d) / 4),
    0x0D: ("Vehicle speed km/h", lambda d: d[0]),
    0x0E: ("Timing advance ° BTDC", lambda d: d[0] / 2 - 64),
    0x0F: ("Intake air temp °C", lambda d: d[0] - 40),
    0x10: ("MAF g/s", lambda d: AB(d) / 100),
    0x11: ("Throttle position %", lambda d: round(d[0] * 100 / 255, 1)),
    0x13: ("O2 sensors present", lambda d: f"{d[0]:08b} (B1S1..B1S4,B2S1..B2S4 LSB-first)"),
    **{p: (f"O2 B{1 + (p - 0x14) // 4}S{1 + (p - 0x14) % 4}", o2) for p in range(0x14, 0x1C)},
    0x1C: ("OBD standard", lambda d: OBD_STD.get(d[0], f"code {d[0]}")),
    0x1F: ("Run time since engine start s", AB),
    0x21: ("Distance with MIL on km", AB),
    0x22: ("Fuel rail pressure (rel. vacuum) kPa", lambda d: round(AB(d) * 0.079, 1)),
    0x23: ("Fuel rail gauge pressure kPa", lambda d: AB(d) * 10),
    **{p: (f"O2 S{p - 0x23} wide-range λ / V",
           lambda d: {"lambda": round(AB(d) * 2 / 65536, 3),
                      "V": round(((d[2] << 8) | d[3]) * 8 / 65536, 3)}) for p in range(0x24, 0x2C)},
    0x2C: ("Commanded EGR %", lambda d: round(d[0] * 100 / 255, 1)),
    0x2E: ("Commanded evap purge %", lambda d: round(d[0] * 100 / 255, 1)),
    0x2F: ("Fuel tank level %", lambda d: round(d[0] * 100 / 255, 1)),
    0x30: ("Warm-ups since codes cleared", lambda d: d[0]),
    0x31: ("Distance since codes cleared km", AB),
    0x32: ("Evap system vapor pressure Pa", lambda d: S(d[0]) * 256 / 4 + d[1] / 4),
    0x33: ("Barometric pressure kPa", lambda d: d[0]),
    **{p: (f"O2 S{p - 0x33} wide-range λ / mA",
           lambda d: {"lambda": round(AB(d) * 2 / 65536, 3),
                      "mA": round(((d[2] << 8) | d[3]) / 256 - 128, 2)}) for p in range(0x34, 0x3C)},
    0x3C: ("Catalyst temp B1S1 °C", lambda d: AB(d) / 10 - 40),
    0x3D: ("Catalyst temp B2S1 °C", lambda d: AB(d) / 10 - 40),
    0x3E: ("Catalyst temp B1S2 °C", lambda d: AB(d) / 10 - 40),
    0x3F: ("Catalyst temp B2S2 °C", lambda d: AB(d) / 10 - 40),
    0x41: ("Monitor status this drive cycle", lambda d: monitors(d, this_cycle=True)),
    0x42: ("Control module voltage V", lambda d: AB(d) / 1000),
    0x43: ("Absolute load %", lambda d: round(AB(d) * 100 / 255, 1)),
    0x44: ("Commanded λ", lambda d: round(AB(d) * 2 / 65536, 3)),
    0x45: ("Relative throttle %", lambda d: round(d[0] * 100 / 255, 1)),
    0x46: ("Ambient air temp °C", lambda d: d[0] - 40),
    0x47: ("Abs. throttle B %", lambda d: round(d[0] * 100 / 255, 1)),
    0x48: ("Abs. throttle C %", lambda d: round(d[0] * 100 / 255, 1)),
    0x49: ("Accel pedal D %", lambda d: round(d[0] * 100 / 255, 1)),
    0x4A: ("Accel pedal E %", lambda d: round(d[0] * 100 / 255, 1)),
    0x4B: ("Accel pedal F %", lambda d: round(d[0] * 100 / 255, 1)),
    0x4C: ("Commanded throttle actuator %", lambda d: round(d[0] * 100 / 255, 1)),
    0x4D: ("Time run with MIL on min", AB),
    0x4E: ("Time since codes cleared min", AB),
    0x51: ("Fuel type", lambda d: FUEL_TYPE.get(d[0], f"code {d[0]}")),
    0x52: ("Ethanol %", lambda d: round(d[0] * 100 / 255, 1)),
    0x55: ("Short-term secondary O2 trim B1 %", lambda d: round((d[0] - 128) * 100 / 128, 1)),
    0x56: ("Long-term secondary O2 trim B1 %", lambda d: round((d[0] - 128) * 100 / 128, 1)),
    0x59: ("Fuel rail abs. pressure kPa", lambda d: AB(d) * 10),
    0x5A: ("Relative accel pedal %", lambda d: round(d[0] * 100 / 255, 1)),
    0x5C: ("Engine oil temp °C", lambda d: d[0] - 40),
    0x5D: ("Fuel injection timing °", lambda d: round(AB(d) / 128 - 210, 2)),
    0x5E: ("Engine fuel rate L/h", lambda d: AB(d) / 20),
    0x61: ("Driver demand torque %", lambda d: d[0] - 125),
    0x62: ("Actual engine torque %", lambda d: d[0] - 125),
    0x63: ("Engine reference torque Nm", AB),
    0x67: ("Coolant temp sensors °C", lambda d: [d[1] - 40, d[2] - 40]),
    0x68: ("Intake air temp sensors °C", lambda d: [d[1] - 40, d[2] - 40]),
    0x6D: ("Fuel rail pressure A (cmd / actual) bar",
           lambda d: {"commanded": AB(d[1:3]) / 10 if d[0] & 1 else None,
                      "actual": AB(d[3:5]) / 10 if d[0] & 2 else None}),
    0x70: ("Boost pressure A (cmd / actual) kPa abs",
           lambda d: {"commanded": AB(d[1:3]) * 0.03125 if d[0] & 1 else None,
                      "actual": round(AB(d[3:5]) * 0.03125, 1) if d[0] & 2 else None}),
    0x8E: ("Engine friction torque %", lambda d: d[0] - 125),
    0xA4: ("Transmission actual gear", lambda d: (AB(d[2:]) / 1000) if len(d) > 3 else d.hex()),
    0xA6: ("Odometer km", lambda d: int.from_bytes(d[:4], "big") / 10),
}
