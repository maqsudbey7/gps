"""Queclink (GV seriyasi) @Track matnli protokoli adapteri (TCP).

HOLAT: haqiqiy qurilmada TEKSHIRILMAGAN (verified=False). Queclink "@Track Air Interface Protocol" xabar oilasiga asoslangan, lekin
maydonlar joylashuvi MODEL va PROTOKOL VERSIYASIGA qarab farq qiladi, shuning uchun GPS bloki maydonlar naqshi bo'yicha TOPILADI:
    <aniqlik>,<tezlik>,<azimut>,<balandlik>,<uzunlik(lon)>,<kenglik(lat)>,<UTC yyyymmddhhmmss>
(birinchi to'g'ri keladigan blok olinadi; qiymatlar diapazonda va vaqt haqiqiy bo'lishi shart). Naqsh topilmasa xabar "malformed".

Qo'llab-quvvatlanadigan xabarlar: +RESP/+BUFF: GTFRI (davriy joylashuv), GTSOS (SOS tugmasi), GTIGN/GTIGF (kalit yoqildi/o'chdi),
GTPNA/GTPFA (quvvat ulandi/uzildi), GTSPD, GTGEO, GTSTT, GTERI va boshqa GPS blokli xabarlar (oddiy joylashuv sifatida);
+ACK:GTHBD (heartbeat). Server javobi: `+SACK:<xabar oxiridagi hisoblagich>$` (qurilma shuni kutadi).
GPS aniqligi (HDOP) = 0 bo'lsa koordinata yo'q (oxirgi ma'lum) deb hisoblanadi.
Xabar `$` bilan tugaydi; IMEI har xabarning 3-maydoni.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from gps_gateway.protocols.base import Action, Heartbeat, Invalid, Login, Position, Positions, ProtocolAdapter, Session

MAX_MSG = 2048
TIME_RE = re.compile(r"^\d{14}$")
NUM_RE = re.compile(r"^-?\d+(\.\d+)?$")
ALARM_BY_TYPE = {"GTSOS": "sos", "GTPFA": "power_cut"}


def find_gps_block(tokens: list[str]) -> tuple[float, float, float, float, float, datetime] | None:
    """(aniqlik, tezlik, azimut, balandlik, lon, lat, vaqt) bloki; topilmasa None."""
    for i in range(len(tokens) - 6):
        acc, speed, az, alt, lon, lat, tm = tokens[i:i + 7]
        if not (acc.isdigit() and NUM_RE.match(speed) and NUM_RE.match(az) and NUM_RE.match(alt) and NUM_RE.match(lon) and NUM_RE.match(lat)
                and TIME_RE.match(tm)):
            continue
        try:
            lo, la = float(lon), float(lat)
            t = datetime(int(tm[0:4]), int(tm[4:6]), int(tm[6:8]), int(tm[8:10]), int(tm[10:12]), int(tm[12:14]), tzinfo=timezone.utc)
        except ValueError:
            continue
        if -180 <= lo <= 180 and -90 <= la <= 90 and 0 <= float(az) <= 360 and float(speed) >= 0:
            return float(acc), float(speed), float(az), float(alt), lo, la, t
    return None


class QueclinkSession(Session):
    def login_response(self, accepted: bool, token: int = 0) -> bytes:
        return b""   # alohida qo'l siqish yo'q (IMEI har xabarda)

    def positions_response(self, accepted: int, token: int) -> bytes:
        return b""   # javob (SACK) har xabar uchun Positions.reply orqali

    def data_received(self, data: bytes) -> list[Action]:
        self.buf += data
        if len(self.buf) > self.MAX_BUFFER:
            raw = bytes(self.buf[:64])
            self.buf.clear()
            return [Invalid("malformed", raw, fatal=True)]
        out: list[Action] = []
        while (end := self.buf.find(b"$")) != -1:
            raw = bytes(self.buf[:end + 1])
            del self.buf[:end + 1]
            out.extend(self._message(raw.strip(b"\r\n \x00")))
        if len(self.buf) > MAX_MSG:   # `$` yo'q, juda uzun
            raw = bytes(self.buf[:64])
            self.buf.clear()
            out.append(Invalid("malformed", raw, fatal=True))
        return out

    def _message(self, raw: bytes) -> list[Action]:
        try:
            text = raw.decode("ascii")
        except UnicodeDecodeError:
            return [Invalid("malformed", raw)]
        if not text.endswith("$") or ":" not in text:
            return [Invalid("malformed", raw)]
        head, _, rest = text[:-1].partition(":")
        if head not in ("+RESP", "+BUFF", "+ACK"):
            return [Invalid("malformed", raw)]
        tokens = rest.split(",")
        if len(tokens) < 3:
            return [Invalid("malformed", raw)]
        mtype, imei = tokens[0], tokens[2]
        if not (imei.isdigit() and len(imei) == 15):
            return [Invalid("malformed", raw, fatal=self.imei is None)]
        pre: list[Action] = []
        if self.imei is None:
            self.imei = imei
            pre.append(Login(imei))
        elif imei != self.imei:
            return [Invalid("malformed", raw, fatal=True)]
        count = tokens[-1].strip()
        sack = f"+SACK:{count}$".encode() if re.fullmatch(r"[0-9A-Fa-f]{4}", count) else b""
        if head == "+ACK":
            return pre + ([Heartbeat(raw, reply=sack)] if mtype == "GTHBD" else [])   # boshqa +ACK (buyruq javoblari) e'tiborsiz
        blk = find_gps_block(tokens)
        if blk is None:
            return pre + [Invalid("malformed", raw, reply=sack)]
        acc, speed, az, alt, lon, lat, t = blk
        ign = True if mtype == "GTIGN" else False if mtype == "GTIGF" else None
        pos = Position(gps_time=t, lat=lat, lon=lon, speed_kmh=speed, heading=az, altitude=alt, ignition=ign,
                       has_fix=acc > 0 and not (lat == 0 and lon == 0), event_code=ALARM_BY_TYPE.get(mtype),
                       sensors={"message": mtype, "hdop": acc})
        return pre + [Positions([pos], raw, reply=sack)]


class QueclinkAdapter(ProtocolAdapter):
    name = "queclink"
    verified = False

    def new_session(self) -> Session:
        return QueclinkSession()
