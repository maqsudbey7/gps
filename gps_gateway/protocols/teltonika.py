"""Teltonika TCP adapteri: Codec 8 (0x08) va Codec 8 Extended (0x8E).

HOLAT: haqiqiy qurilmada TEKSHIRILMAGAN (verified=False). Freym tuzilishi va CRC Teltonika'ning ochiq
hujjatiga (Teltonika Data Sending Protocols) asoslangan. Codec 16 va UDP qo'llab-quvvatlanmaydi.

TCP oqimi:
  1) qurilma:  [2 bayt uzunlik=15][15 bayt ASCII IMEI]      -> server: 0x01 (qabul) yoki 0x00 (rad)
  2) qurilma:  [00 00 00 00][4 bayt data uzunligi][data][4 bayt CRC]   -> server: 4 bayt (qabul qilingan yozuvlar soni)
     data = codec(1) N1(1) yozuvlar... N2(1);  CRC = CRC-16/ARC(data), yuqori 2 bayt nol.
"""
from __future__ import annotations

import struct
from datetime import datetime, timezone

from gps_gateway.crc import crc16_arc
from gps_gateway.protocols.base import Action, Invalid, Login, Position, Positions, ProtocolAdapter, Session

CODEC_8, CODEC_8E = 0x08, 0x8E
MAX_DATA_LEN = 16 * 1024

# IO ID -> ma'no. Teltonika FMB seriyasi hujjatidagi umumiy ID'lar; MODELGA QARAB TEKSHIRILISHI KERAK.
IO_IGNITION = 239
IO_MOVEMENT = 240
IO_EXTERNAL_VOLTAGE_MV = 66
IO_BATTERY_VOLTAGE_MV = 67


class _Reader:
    def __init__(self, data: bytes) -> None:
        self.d, self.o = data, 0

    def take(self, n: int) -> bytes:
        if self.o + n > len(self.d):
            raise ValueError("paket kutilganidan qisqa")
        b = self.d[self.o:self.o + n]
        self.o += n
        return b

    def uint(self, n: int) -> int:
        return int.from_bytes(self.take(n), "big")

    def sint(self, n: int) -> int:
        return int.from_bytes(self.take(n), "big", signed=True)


def _parse_record(r: _Reader, extended: bool) -> Position:
    ts_ms = r.uint(8)
    priority = r.uint(1)
    lon, lat = r.sint(4) / 1e7, r.sint(4) / 1e7
    altitude, angle, sats, speed = r.sint(2), r.uint(2), r.uint(1), r.uint(2)

    id_len = 2 if extended else 1
    event_id = r.uint(id_len)
    r.uint(id_len)  # jami IO soni (guruhlar bo'yicha qayta sanaladi)
    io: dict[int, int | str] = {}
    for size in (1, 2, 4, 8):
        for _ in range(r.uint(id_len)):
            io_id = r.uint(id_len)
            io[io_id] = r.uint(size)
    if extended:
        for _ in range(r.uint(2)):
            io_id, ln = r.uint(2), r.uint(2)
            io[io_id] = r.take(ln).hex()

    try:
        gps_time = datetime.fromtimestamp(ts_ms / 1000, tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        raise ValueError("vaqt belgisi noto'g'ri")

    sensors: dict = {"priority": priority}
    sensors.update({f"io_{k}": v for k, v in io.items()})
    ignition = bool(io[IO_IGNITION]) if isinstance(io.get(IO_IGNITION), int) else None
    battery = io[IO_BATTERY_VOLTAGE_MV] / 1000 if isinstance(io.get(IO_BATTERY_VOLTAGE_MV), int) else None
    if isinstance(io.get(IO_EXTERNAL_VOLTAGE_MV), int):
        sensors["external_voltage_v"] = io[IO_EXTERNAL_VOLTAGE_MV] / 1000
    if isinstance(io.get(IO_MOVEMENT), int):
        sensors["movement"] = bool(io[IO_MOVEMENT])

    has_fix = sats > 0 and not (lat == 0 and lon == 0)
    return Position(gps_time=gps_time, lat=lat, lon=lon, speed_kmh=float(speed), heading=float(angle),
                    altitude=float(altitude), satellites=sats, ignition=ignition, battery=battery,
                    sensors=sensors, event_code=f"io_{event_id}" if event_id else None, has_fix=has_fix)


def decode_data_field(data: bytes) -> list[Position]:
    """data = codec .. N2. Xato bo'lsa ValueError."""
    if len(data) < 3:
        raise ValueError("data maydoni juda qisqa")
    codec = data[0]
    if codec not in (CODEC_8, CODEC_8E):
        raise ValueError(f"unsupported_codec:{codec:#04x}")
    n1, n2 = data[1], data[-1]
    if n1 != n2:
        raise ValueError(f"yozuvlar soni mos emas ({n1} != {n2})")
    r = _Reader(data[:-1])
    r.o = 2
    out = [_parse_record(r, codec == CODEC_8E) for _ in range(n1)]
    if r.o != len(data) - 1:
        raise ValueError("yozuvlardan keyin ortiqcha baytlar bor")
    return out


class TeltonikaSession(Session):
    def __init__(self) -> None:
        super().__init__()
        self.authenticated = False

    def login_response(self, accepted: bool, token: int = 0) -> bytes:
        self.authenticated = accepted
        return b"\x01" if accepted else b"\x00"

    def positions_response(self, accepted: int, token: int) -> bytes:
        return struct.pack(">I", accepted)

    def data_received(self, data: bytes) -> list[Action]:
        self.buf += data
        if len(self.buf) > self.MAX_BUFFER:
            raw = bytes(self.buf[:64])
            self.buf.clear()
            return [Invalid("malformed", raw, fatal=True)]
        actions: list[Action] = []
        while self.buf:
            a = self._login() if self.imei is None else self._frame()
            if a is None:
                break
            actions.append(a)
            if isinstance(a, Invalid) and a.fatal:
                self.buf.clear()
                break
        return actions

    def _login(self) -> Action | None:
        if len(self.buf) < 2:
            return None
        ln = int.from_bytes(self.buf[:2], "big")
        if ln != 15:
            raw = bytes(self.buf[:32])
            return Invalid("malformed", raw, reply=b"\x00", fatal=True)
        if len(self.buf) < 2 + ln:
            return None
        raw = bytes(self.buf[:2 + ln])
        del self.buf[:2 + ln]
        imei = raw[2:].decode("ascii", "replace")
        if not (imei.isascii() and imei.isdigit()):
            return Invalid("malformed", raw, reply=b"\x00", fatal=True)
        self.imei = imei
        return Login(imei)

    def _frame(self) -> Action | None:
        if len(self.buf) < 8:
            return None
        if self.buf[:4] != b"\x00\x00\x00\x00":
            return Invalid("malformed", bytes(self.buf[:32]), fatal=True)
        ln = int.from_bytes(self.buf[4:8], "big")
        if ln < 3 or ln > MAX_DATA_LEN:
            return Invalid("malformed", bytes(self.buf[:32]), fatal=True)
        total = 8 + ln + 4
        if len(self.buf) < total:
            return None
        raw = bytes(self.buf[:total])
        del self.buf[:total]
        data, crc = raw[8:8 + ln], int.from_bytes(raw[8 + ln:], "big")
        nack = struct.pack(">I", 0)
        if crc != crc16_arc(data):
            return Invalid("checksum_fail", raw, reply=nack)
        try:
            positions = decode_data_field(data)
        except ValueError as e:
            reason = "unsupported" if str(e).startswith("unsupported_codec") else "malformed"
            return Invalid(reason, raw, reply=nack)
        return Positions(positions, raw, token=len(positions))


class TeltonikaAdapter(ProtocolAdapter):
    name = "teltonika"
    verified = False

    def new_session(self) -> Session:
        return TeltonikaSession()
