"""Concox / GT06 oilasi adapteri (login 0x01, heartbeat 0x13, lokatsiya 0x12 va 0x22).

HOLAT: haqiqiy qurilmada TEKSHIRILMAGAN (verified=False). Quyidagi tuzilma GT06 ommaviy protokol
tavsifiga asoslangan; aniq model va firmware uchun Concox hujjati olinmagan. Ma'lum cheklovlar:
  - holat paketi (0x13): ACC (terminal info bit1) va batareya darajasi (0–6) o'qiladi; alarm paketlari (0x16/0x26): SOS va
    quvvat uzilishi signal baytidan olinadi (boshqa signallar — zarba, geozona — e'tiborsiz);
  - lokatsiya paketlariga server javob BERMAYDI (ba'zi modellar javob talab qilishi mumkin);
  - 0x7979 (uzun freym) o'tkazib yuboriladi.

Freym: 78 78 | L(1) | protokol(1) | kontent | serial(2) | CRC(2) | 0D 0A
  L = protokol + kontent + serial + CRC uzunligi; CRC = CRC-16/X-25 (L dan serial gacha).
"""
from __future__ import annotations

import struct
from datetime import datetime, timezone

from gps_gateway.crc import crc16_x25
from gps_gateway.protocols.base import (Action, Heartbeat, Invalid, Login, Position, Positions, ProtocolAdapter,
                                        Session)

START, START_LONG, STOP = b"\x78\x78", b"\x79\x79", b"\x0d\x0a"
P_LOGIN, P_LOCATION, P_HEARTBEAT, P_LOCATION_LBS = 0x01, 0x12, 0x13, 0x22
P_ALARM, P_ALARM_LBS = 0x16, 0x26
# Signal bayti (kontentning oxirgidan 2-si) va terminal info bitlari (3-5): GT06 ommaviy tavsifi; MODELGA QARAB TEKSHIRILSIN
ALARM_BYTE = {0x01: "sos", 0x02: "power_cut"}
ALARM_BITS = {1: "sos", 3: "power_cut"}


def build_frame(protocol: int, content: bytes, serial: int) -> bytes:
    """Freym yig'ish (server javoblari va testlar uchun)."""
    body = bytes([1 + len(content) + 2 + 2, protocol]) + content + struct.pack(">H", serial)
    return START + body + struct.pack(">H", crc16_x25(body)) + STOP


def _decode_location(content: bytes) -> Position:
    if len(content) < 18:
        raise ValueError("lokatsiya kontenti qisqa")
    yy, mo, dd, hh, mi, ss = content[:6]
    gps_time = datetime(2000 + yy, mo, dd, hh, mi, ss, tzinfo=timezone.utc)  # ValueError agar noto'g'ri
    sats = content[6] & 0x0F
    lat_raw, lon_raw = struct.unpack(">II", content[7:15])
    speed = content[15]
    status = int.from_bytes(content[16:18], "big")
    heading = status & 0x03FF
    positioned = bool(status & 0x1000)
    north, west = bool(status & 0x0400), bool(status & 0x0800)
    lat = lat_raw / 1_800_000
    lon = lon_raw / 1_800_000
    lat = lat if north else -lat
    lon = -lon if west else lon
    has_fix = positioned and not (lat == 0 and lon == 0)
    return Position(gps_time=gps_time, lat=lat, lon=lon, speed_kmh=float(speed), heading=float(heading),
                    satellites=sats, has_fix=has_fix, sensors={"status_word": status})


def _acc(content: bytes) -> bool | None:
    return bool(content[-5] & 0x02) if len(content) >= 5 else None


def _alarm(content: bytes) -> str | None:
    """content = ... terminal_info, voltage, gsm, alarm, language (oxiridan hisoblanadi)."""
    return ALARM_BYTE.get(content[-2]) or ALARM_BITS.get((content[-5] >> 3) & 0x07)


class ConcoxSession(Session):
    def login_response(self, accepted: bool, token: int = 0) -> bytes:
        # GT06 login javobi faqat qabul qilinganda yuboriladi; rad etishda ulanish yopiladi
        return build_frame(P_LOGIN, b"", token) if accepted else b""

    def positions_response(self, accepted: int, token: int) -> bytes:
        return b""  # lokatsiya paketiga javob yo'q (yuqoridagi cheklovga qarang)

    def data_received(self, data: bytes) -> list[Action]:
        self.buf += data
        if len(self.buf) > self.MAX_BUFFER:
            raw = bytes(self.buf[:64])
            self.buf.clear()
            return [Invalid("malformed", raw, fatal=True)]
        actions: list[Action] = []
        while True:
            a = self._next()
            if a is None:
                break
            if a is not False:
                actions.append(a)
        return actions

    def _next(self) -> Action | None | bool:
        """None = ma'lumot yetarli emas; False = baytlar tashlandi, davom etamiz."""
        # Boshlang'ich belgini topish (axlatni tashlab ketish)
        idx = min((i for i in (self.buf.find(START), self.buf.find(START_LONG)) if i >= 0), default=-1)
        if idx == -1:
            keep = 1 if self.buf and self.buf[-1] in (0x78, 0x79) else 0  # kadr boshlanishining yarmi bo'lishi mumkin
            junk = bytes(self.buf[:len(self.buf) - keep])
            if not junk:
                return None
            del self.buf[:len(junk)]
            return Invalid("malformed", junk[:64])
        if idx > 0:
            junk = bytes(self.buf[:idx])
            del self.buf[:idx]
            return Invalid("malformed", junk[:64])
        if self.buf[:2] == START_LONG:
            return self._skip_long()
        if len(self.buf) < 3:
            return None
        ln = self.buf[2]
        total = 3 + ln + 2
        if ln < 5:
            raw = bytes(self.buf[:3])
            del self.buf[:2]
            return Invalid("malformed", raw)
        if len(self.buf) < total:
            return None
        raw = bytes(self.buf[:total])
        if raw[-2:] != STOP:
            del self.buf[:2]  # noto'g'ri freym: keyingi boshlanishni qidiramiz
            return Invalid("malformed", raw)
        del self.buf[:total]
        body = raw[2:-2]                        # L .. CRC
        crc = int.from_bytes(body[-2:], "big")
        if crc != crc16_x25(body[:-2]):
            return Invalid("checksum_fail", raw)
        protocol = body[1]
        content = body[2:-4]
        serial = int.from_bytes(body[-4:-2], "big")
        if protocol == P_LOGIN:
            if len(content) < 8:
                return Invalid("malformed", raw, fatal=True)
            digits = content[:8].hex()
            imei = digits[1:] if digits.startswith("0") else digits
            if not (imei.isdigit() and len(imei) == 15):
                return Invalid("malformed", raw, fatal=True)
            self.imei = imei
            return Login(imei, token=serial)
        if self.imei is None:
            return Invalid("malformed", raw, fatal=True)  # loginsiz ma'lumot
        if protocol == P_HEARTBEAT:
            term, volt = (content[0], content[1]) if len(content) >= 2 else (None, None)
            alarm = _alarm(content) if len(content) >= 5 else None
            return Heartbeat(raw, reply=build_frame(P_HEARTBEAT, b"", serial), ignition=None if term is None else bool(term & 0x02),
                             alarm=alarm, battery_level=volt)
        if protocol in (P_ALARM, P_ALARM_LBS):
            reply = build_frame(protocol, b"", serial)
            code = _alarm(content) if len(content) >= 5 else None
            try:
                pos = _decode_location(content[:18])
            except (ValueError, struct.error):
                return Heartbeat(raw, reply=reply, alarm=code, ignition=_acc(content))      # koordinatasiz signal
            pos.event_code = code
            pos.ignition = _acc(content)
            return Positions([pos], raw, token=serial, reply=reply)
        if protocol in (P_LOCATION, P_LOCATION_LBS):
            try:
                pos = _decode_location(content)
            except (ValueError, struct.error):
                return Invalid("malformed", raw)
            return Positions([pos], raw, token=serial)
        return Invalid("unsupported", raw)

    def _skip_long(self) -> Action | None | bool:
        if len(self.buf) < 4:
            return None
        total = 4 + int.from_bytes(self.buf[2:4], "big") + 2
        if total > self.MAX_BUFFER:
            raw = bytes(self.buf[:16])
            self.buf.clear()
            return Invalid("malformed", raw, fatal=True)
        if len(self.buf) < total:
            return None
        raw = bytes(self.buf[:total])
        del self.buf[:total]
        return Invalid("unsupported", raw)


class ConcoxAdapter(ProtocolAdapter):
    name = "concox"
    verified = False

    def new_session(self) -> Session:
        return ConcoxSession()
