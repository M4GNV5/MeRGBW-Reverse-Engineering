#!/usr/bin/env python3
"""
Control MeRGBW BLE lights (reverse engineered from com.mergbw.android).
Primary target: "Sunset light" (device type 5, model LT-06 / LT-06A).

Requires: pip install -r requirements.txt   (only for scan/BLE commands; `frame` works without it)

Examples:
  ./mergbw.py scan
  ./mergbw.py -a AA:BB:CC:DD:EE:FF on
  ./mergbw.py -a AA:BB:CC:DD:EE:FF color 255 80 0
  ./mergbw.py -a AA:BB:CC:DD:EE:FF brightness 60
  ./mergbw.py -a AA:BB:CC:DD:EE:FF scene 134
  ./mergbw.py -a AA:BB:CC:DD:EE:FF status
  ./mergbw.py -a AA:BB:CC:DD:EE:FF raw 5501ff0601a3
  ./mergbw.py frame color 255 0 0        # just print hex (for gatttool)
"""
import argparse
import asyncio
import datetime
import sys

SERVICE_UUID = "0000fff0-0000-1000-8000-00805f9b34fb"
WRITE_UUID = "0000fff3-0000-1000-8000-00805f9b34fb"   # write / write-without-response
NOTIFY_UUID = "0000fff4-0000-1000-8000-00805f9b34fb"  # notifications (replies)
ADV_SERVICE_UUID16 = "00003519-0000-1000-8000-00805f9b34fb"  # advertised 16-bit UUID 0x3519

CMD_STATUS = 0x00
CMD_POWER = 0x01
CMD_VERSION = 0x02
CMD_COLOR = 0x03
CMD_BRIGHTNESS = 0x05
CMD_SCENE = 0x06
CMD_TIMER = 0x0A
CMD_TIME_SYNC = 0x0C
CMD_BIND = 0x0E
CMD_SCENE_SPEED = 0x0F

DEVICE_TYPES = {1: "LED strip (幻彩灯带)", 2: "RGB light bar (RGB灯条)", 3: "Star projector (星空灯)",
                4: "type 4", 5: "Sunset light (夕阳灯)", 6: "Color bulb (幻彩灯泡)", 7: "RGBCW lamp", 8: "RGBCW lamp"}

SUNSET_SCENES = {138: "Fantasy color", 134: "Sunset", 140: "Forest", 141: "Ghost", 139: "Sunrise",
                 142: "Midsummer Sun", 143: "Aurora", 146: "Savannah Sunset", 150: "Alarm",
                 137: "Neon lights", 144: "Dating", 149: "Disco"}


def frame(cmd: int, payload: bytes = b"") -> bytes:
    """55 CMD FF LEN payload CHK ; LEN = total length ; CHK = ~(sum of all previous bytes) & 0xFF"""
    length = 5 + len(payload)
    body = bytes([0x55, cmd & 0xFF, 0xFF, length]) + bytes(payload)
    chk = (~sum(body)) & 0xFF
    return body + bytes([chk])


def build(args) -> list:
    c = args.cmd
    if c == "on":
        return [frame(CMD_POWER, b"\x01")]
    if c == "off":
        return [frame(CMD_POWER, b"\x00")]
    if c == "status":
        return [frame(CMD_STATUS)]
    if c == "version":
        return [frame(CMD_VERSION)]
    if c == "color":
        return [frame(CMD_COLOR, bytes([args.r & 255, args.g & 255, args.b & 255]))]
    if c == "brightness":
        pct = max(5, min(100, args.percent))  # app slider 0..95 + 5 => 5..100
        return [frame(CMD_BRIGHTNESS, bytes([pct]))]
    if c == "scene":
        return [frame(CMD_SCENE, bytes([args.id & 255]))]
    if c == "timesync":
        return [time_sync_frame()]
    if c == "raw":
        return [bytes.fromhex(args.hex)]
    raise SystemExit(f"unknown command {c}")


def time_sync_frame(now=None) -> bytes:
    now = now or datetime.datetime.now()
    wd = now.isoweekday()  # 1=Mon .. 7=Sun (matches app)
    return frame(CMD_TIME_SYNC, bytes([now.year >> 8, now.year & 255, now.month, now.day,
                                       now.hour, now.minute, now.second, wd]))


def parse_reply(data: bytes) -> str:
    if len(data) < 5 or data[0] != 0x55:
        return f"? {data.hex()}"
    cmd = data[1]
    p = data
    if cmd == CMD_STATUS and len(p) >= 6:
        s = f"STATUS on={p[4] == 1} brightness={p[5]}%"
        if len(p) >= 14:
            def days(b):
                return "".join(d for i, d in enumerate("MTWTFSS") if b >> i & 1) or "-"
            s += (f" on-timer[{'en' if p[6] else 'dis'} {p[7]:02d}:{p[8]:02d} {days(p[9])}]"
                  f" off-timer[{'en' if p[10] else 'dis'} {p[11]:02d}:{p[12]:02d} {days(p[13])}]")
        return s + f"  ({data.hex()})"
    if cmd == CMD_VERSION and len(p) >= 7:
        return f"VERSION {bytes(p[4:7]).decode(errors='replace')}  ({data.hex()})"
    return f"reply cmd=0x{cmd:02x} payload={bytes(p[4:-1]).hex()}  ({data.hex()})"


async def do_scan(timeout: float):
    from bleak import BleakScanner
    found = await BleakScanner.discover(timeout=timeout, return_adv=True)
    for dev, adv in found.values():
        uuids = [u.lower() for u in adv.service_uuids]
        if ADV_SERVICE_UUID16 not in uuids:
            continue
        info = ""
        for company, md in adv.manufacturer_data.items():
            # app indexes the raw AD payload incl. 2-byte company id; bleak strips it -> offset -2
            raw = company.to_bytes(2, "little") + md
            if len(raw) >= 11:
                t = raw[10]
                info += f" type={t} ({DEVICE_TYPES.get(t, '?')})"
            if len(raw) >= 21:
                info += f" model={raw[11:21].rstrip(bytes(1)).decode(errors='replace').strip()}"
            if len(raw) >= 27:
                info += f" factoryID={int.from_bytes(raw[23:27], 'big')}"
        print(f"{dev.address}  rssi={adv.rssi}  name={dev.name!r}{info}")


async def do_ble(args, frames):
    from bleak import BleakClient
    async with BleakClient(args.address, timeout=20.0) as client:
        def on_notify(_, data: bytearray):
            print("<-", parse_reply(bytes(data)))
        await client.start_notify(NOTIFY_UUID, on_notify)
        if args.sync_time:
            await write(client, time_sync_frame())
        for f in frames:
            await write(client, f)
            await asyncio.sleep(0.2)  # app paces writes ~100 ms before/after
        await asyncio.sleep(args.wait)


async def write(client, data: bytes):
    print("->", data.hex())
    await client.write_gatt_char(WRITE_UUID, data, response=False)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-a", "--address", help="BLE MAC address of the lamp")
    ap.add_argument("--wait", type=float, default=1.0, help="seconds to wait for notifications")
    ap.add_argument("--sync-time", action="store_true", help="send clock sync (0x0C) first, like the app")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sc = sub.add_parser("scan"); sc.add_argument("--timeout", type=float, default=8.0)
    for n in ("on", "off", "status", "version", "timesync"):
        sub.add_parser(n)
    p = sub.add_parser("color"); p.add_argument("r", type=int); p.add_argument("g", type=int); p.add_argument("b", type=int)
    p = sub.add_parser("brightness"); p.add_argument("percent", type=int, help="5..100")
    p = sub.add_parser("scene", help="dynamic mode id: " + ", ".join(f"{k}={v}" for k, v in SUNSET_SCENES.items()))
    p.add_argument("id", type=int)
    p = sub.add_parser("raw"); p.add_argument("hex")
    p = sub.add_parser("frame", help="print frame hex only (no BLE)")
    p.add_argument("rest", nargs=argparse.REMAINDER)

    args = ap.parse_args()
    if args.cmd == "scan":
        asyncio.run(do_scan(args.timeout))
        return
    if args.cmd == "frame":
        inner = ap.parse_args(args.rest)
        for f in build(inner):
            print(f.hex())
        return
    if not args.address:
        sys.exit("need -a/--address (use `scan` to find it)")
    asyncio.run(do_ble(args, build(args)))


if __name__ == "__main__":
    main()
