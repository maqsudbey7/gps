"""Test paket yig'uvchilari (dekoderdan mustaqil: bayt tuzilmasi hujjat bo'yicha qo'lda yig'iladi)."""
import struct
from datetime import datetime, timezone

from gps_gateway.crc import crc16_arc
from gps_gateway.protocols.concox import build_frame

# Teltonika hujjatidagi Codec 8 namunasi (1 yozuv, koordinatasiz). CRC qiymati mos kelishi tekshiriladi.
TELTONIKA_DOC_CODEC8 = bytes.fromhex(
    "000000000000003608010000016B40D8EA30010000000000000000000000000000000105021503010101425E0F01F10000601A014E0000000000000000010000C7CF")
CONCOX_DOC_LOGIN = bytes.fromhex("78780D01012345678901234500018CDD0D0A")


def ms(dt: datetime) -> int:
    return int(dt.timestamp() * 1000)


def t_record(dt: datetime, lat: float, lon: float, *, alt=100, angle=90, sats=8, speed=50, priority=1, event=0,
             io1=None, io2=None, io4=None, io8=None, nx=None, extended=False) -> bytes:
    idb = 2 if extended else 1
    cnt = lambda n: n.to_bytes(idb, "big")
    out = struct.pack(">QB", ms(dt), priority)
    out += struct.pack(">iihHBH", round(lon * 1e7), round(lat * 1e7), alt, angle, sats, speed)
    groups = [(1, io1 or {}), (2, io2 or {}), (4, io4 or {}), (8, io8 or {})]
    total = sum(len(g) for _, g in groups) + (len(nx or {}) if extended else 0)
    out += cnt(event) + cnt(total)
    for size, g in groups:
        out += cnt(len(g))
        for k, v in g.items():
            out += cnt(k) + v.to_bytes(size, "big")
    if extended:
        out += cnt(len(nx or {}))
        for k, v in (nx or {}).items():
            out += cnt(k) + struct.pack(">H", len(v)) + v
    return out


def t_packet(records: list[bytes], codec=0x08, n2=None, crc=None) -> bytes:
    data = bytes([codec, len(records)]) + b"".join(records) + bytes([len(records) if n2 is None else n2])
    c = crc16_arc(data) if crc is None else crc
    return b"\x00\x00\x00\x00" + struct.pack(">I", len(data)) + data + struct.pack(">I", c)


def t_login(imei: str) -> bytes:
    return struct.pack(">H", len(imei)) + imei.encode()


def c_login(imei: str, serial=1) -> bytes:
    return build_frame(0x01, bytes.fromhex(imei.rjust(16, "0")), serial)


def c_location(dt: datetime, lat: float, lon: float, *, speed=40, heading=120, sats=9, positioned=True, serial=2, proto=0x12) -> bytes:
    status = heading & 0x03FF
    if positioned:
        status |= 0x1000
    if lat >= 0:
        status |= 0x0400
    if lon < 0:
        status |= 0x0800
    content = bytes([dt.year - 2000, dt.month, dt.day, dt.hour, dt.minute, dt.second, 0xC0 | sats])
    content += struct.pack(">IIBH", round(abs(lat) * 1_800_000), round(abs(lon) * 1_800_000), speed, status)
    content += bytes(8)  # LBS: MCC(2) MNC(1) LAC(2) CellID(3)
    return build_frame(proto, content, serial)


def utc(*a) -> datetime:
    return datetime(*a, tzinfo=timezone.utc)
