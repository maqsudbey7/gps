"""Teltonika Codec 8 qurilmasini TAQLID QILADI (faqat dev/sinov). Bu haqiqiy qurilma emas!

  python scripts/simulate_device.py --imei 356938035643809 --lat 41.3111 --lon 69.2797 --radius 0.01 --kmh 45 --count 600 --interval 2

Markaz atrofida aylana bo'ylab, ko'rsatilgan tezlikda harakatlanadi (har nuqtada masofa = tezlik * interval, ya'ni tezlik haqiqatga mos).
Har `--stop-every` nuqtadan keyin `--stop-len` nuqta to'xtab turadi.

Yoqilg'i (ixtiyoriy): `--fuel-start 120 --fuel-l100 35` bo'lsa IO 9 (analog kirish, mV) yuboriladi: xom = 500 + litr/200*4000 (+shovqin).
`--refuel-at N --refuel-l 50` / `--drain-at N --drain-l 25`: N-qadamdan boshlab to'xtab turgan paytda 10 qadamda quyish/kamayish.
SOS (ixtiyoriy): `--sos-io 4 --sos-at N`: N-qadamda 10 qadam davomida IO 4 = 1 (qurilmada `config.sos_io = 4` sozlangan bo'lishi kerak).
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

M_PER_DEG = 111_195.0


def record(ts: datetime, lat: float, lon: float, speed: int, heading: int, ignition: int, fuel_raw: int | None = None,
           sos: tuple[int, int] | None = None) -> bytes:
    out = struct.pack(">QB", int(ts.timestamp() * 1000), 1)                                   # vaqt, priority
    out += struct.pack(">iihHBH", round(lon * 1e7), round(lat * 1e7), 350, heading, 10, speed)  # GPS
    n1 = [(239, ignition)] + ([sos] if sos else [])
    out += bytes([0, len(n1) + (1 if fuel_raw is not None else 0), len(n1)])                 # event IO id, jami IO, N1 soni
    for io_id, v in n1:
        out += bytes([io_id, v])                                                              # 1 baytli IO (239 = ignition)
    if fuel_raw is not None:
        out += bytes([1]) + struct.pack(">BH", 9, fuel_raw) + bytes([0, 0])                  # N2: IO 9 (2 bayt), N4 = 0, N8 = 0
    else:
        out += bytes([0, 0, 0])
    return out


def packet(rec: bytes) -> bytes:
    data = bytes([0x08, 1]) + rec + bytes([1])
    return b"\x00\x00\x00\x00" + struct.pack(">I", len(data)) + data + struct.pack(">I", crc16_arc(data))


class Track:
    """Aylana bo'ylab harakat: har qadamda `kmh * interval` metr yuradi, to'xtash paytida joyida turadi."""

    def __init__(self, lat: float, lon: float, radius_deg: float, kmh: float, interval: float, stop_every: int, stop_len: int):
        self.c, self.r, self.kmh, self.interval = (lat, lon), radius_deg, kmh, interval
        self.stop_every, self.stop_len = stop_every, stop_len
        self.ang, self.i = 0.0, 0
        self.pos = self._pos()
        self.heading = 0

    def _pos(self) -> tuple[float, float]:
        return (self.c[0] + self.r * math.sin(self.ang), self.c[1] + self.r * math.cos(self.ang) / math.cos(math.radians(self.c[0])))

    def step(self) -> tuple[float, float, int, bool]:
        stopped = self.stop_every > 0 and (self.i % self.stop_every) >= self.stop_every - self.stop_len
        if not stopped:
            self.ang += (self.kmh / 3.6 * self.interval) / (self.r * M_PER_DEG)
            new = self._pos()
            dy, dx = (new[0] - self.pos[0]) * M_PER_DEG, (new[1] - self.pos[1]) * M_PER_DEG * math.cos(math.radians(new[0]))
            self.heading = int((math.degrees(math.atan2(dx, dy)) + 360) % 360)
            self.pos = new
        self.i += 1
        return self.pos[0], self.pos[1], self.heading, stopped


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--imei", default="356938035643809")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=5027)
    ap.add_argument("--lat", type=float, default=41.3111)
    ap.add_argument("--lon", type=float, default=69.2797)
    ap.add_argument("--radius", type=float, default=0.01, help="gradus")
    ap.add_argument("--kmh", type=float, default=45)
    ap.add_argument("--count", type=int, default=60)
    ap.add_argument("--interval", type=float, default=2.0)
    ap.add_argument("--stop-every", type=int, default=40)
    ap.add_argument("--stop-len", type=int, default=6)
    ap.add_argument("--fuel-start", type=float, default=None, help="boshlang'ich daraja (l); berilsa yoqilg'i datchigi yuboriladi")
    ap.add_argument("--fuel-l100", type=float, default=35.0)
    ap.add_argument("--refuel-at", type=int, default=-1)
    ap.add_argument("--refuel-l", type=float, default=50.0)
    ap.add_argument("--drain-at", type=int, default=-1)
    ap.add_argument("--drain-l", type=float, default=25.0)
    ap.add_argument("--sos-io", type=int, default=None)
    ap.add_argument("--sos-at", type=int, default=-1)
    a = ap.parse_args()
    import random
    rnd = random.Random(a.imei)
    level = a.fuel_start
    s = socket.create_connection((a.host, a.port), timeout=10)
    s.sendall(struct.pack(">H", len(a.imei)) + a.imei.encode())
    assert s.recv(1) == b"\x01", "server IMEI'ni rad etdi"
    tr = Track(a.lat, a.lon, a.radius, a.kmh, a.interval, a.stop_every, a.stop_len)
    for i in range(a.count):
        lat, lon, heading, stopped = tr.step()
        raw = None
        if level is not None:
            if not stopped:
                level -= a.fuel_l100 / 100 * (a.kmh / 3.6 * a.interval / 1000)
            elif a.refuel_at <= i < a.refuel_at + 10 and a.refuel_at >= 0:
                level += a.refuel_l / 10
            elif a.drain_at <= i < a.drain_at + 10 and a.drain_at >= 0:
                level -= a.drain_l / 10
            level = max(0.0, min(level, 200.0))
            raw = round(500 + level / 200 * 4000 + rnd.uniform(-15, 15))
        sos = (a.sos_io, 1 if a.sos_at <= i < a.sos_at + 10 and a.sos_at >= 0 else 0) if a.sos_io else None
        s.sendall(packet(record(datetime.now(timezone.utc), lat, lon, 0 if stopped else round(a.kmh), heading, 1, raw, sos)))
        ack = int.from_bytes(s.recv(4), "big")
        print(f"{i:4d} lat={lat:.5f} lon={lon:.5f} {'STOP' if stopped else f'{a.kmh:.0f} km/h'}"
              f"{'' if level is None else f' fuel={level:.1f}L'} ack={ack}", flush=True)
        time.sleep(a.interval)


if __name__ == "__main__":
    main()
