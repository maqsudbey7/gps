"""Teltonika Codec 8 qurilmasini TAQLID QILADI (faqat dev/sinov). Bu haqiqiy qurilma emas!

  python scripts/simulate_device.py --imei 356938035643809 --port 5027 --count 60 --interval 2

Toshkent markazi atrofida aylana bo'ylab harakatlanadi; har 30 nuqtadan 3 tasida to'xtab turadi.
"""
import argparse
import math
import socket
import struct
import sys
import time
from datetime import datetime, timezone

sys.path.insert(0, ".")
from gps_gateway.crc import crc16_arc  # noqa: E402


def record(ts: datetime, lat: float, lon: float, speed: int, heading: int, ignition: int) -> bytes:
    out = struct.pack(">QB", int(ts.timestamp() * 1000), 1)                                   # vaqt, priority
    out += struct.pack(">iihHBH", round(lon * 1e7), round(lat * 1e7), 350, heading, 10, speed)  # GPS
    out += bytes([0, 1,            # event IO id, jami IO soni
                  1, 239, ignition,  # N1: 1 ta IO (239 = ignition)
                  0, 0, 0])        # N2, N4, N8 = 0
    return out


def packet(rec: bytes) -> bytes:
    data = bytes([0x08, 1]) + rec + bytes([1])
    return b"\x00\x00\x00\x00" + struct.pack(">I", len(data)) + data + struct.pack(">I", crc16_arc(data))


def point(i: int) -> tuple[float, float, int, bool]:
    ang = i * 0.08
    heading = int((math.degrees(ang) + 90) % 360)
    return 41.3111 + 0.01 * math.sin(ang), 69.2797 + 0.01 * math.cos(ang), heading, 5 <= i % 30 < 8


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--imei", default="356938035643809")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=5027)
    ap.add_argument("--count", type=int, default=60)
    ap.add_argument("--interval", type=float, default=2.0)
    a = ap.parse_args()
    s = socket.create_connection((a.host, a.port), timeout=10)
    s.sendall(struct.pack(">H", len(a.imei)) + a.imei.encode())
    assert s.recv(1) == b"\x01", "server IMEI'ni rad etdi"
    for i in range(a.count):
        lat, lon, heading, stopped = point(i)
        s.sendall(packet(record(datetime.now(timezone.utc), lat, lon, 0 if stopped else 45, heading, 1)))
        ack = int.from_bytes(s.recv(4), "big")
        print(f"{i:3d} lat={lat:.5f} lon={lon:.5f} {'STOP' if stopped else '45 km/h'} ack={ack}", flush=True)
        time.sleep(a.interval)


if __name__ == "__main__":
    main()
