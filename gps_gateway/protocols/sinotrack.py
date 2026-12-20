"""Sinotrack (ST-901/ST-905 va h.k.) matnli "H02" protokoli adapteri (TCP).

HOLAT: haqiqiy qurilmada TEKSHIRILMAGAN (verified=False). Ommaviy ma'lum H02 xabar tuzilmasiga asoslangan; Sinotrack rasmiy
hujjati olinmagan. Ma'lum cheklovlar:
  - faqat matnli `*HQ,...#` xabarlar (V1 joylashuv, V0/HTBT heartbeat); ikkilik (`$`) variant qo'llab-quvvatlanmaydi;
  - holat so'zi (`FFFFFBFF`) xom holda `sensors.status_hex` ga saqlanadi: SOS/kalit bitlari modelga qarab farq qiladi va DEKODLANMAYDI;
  - qurilmaga javob yuborilmaydi (ko'p modellar talab qilmaydi).

Xabar: *HQ,<IMEI>,V1,<hhmmss>,<A|V>,<ddmm.mmmm>,<N|S>,<dddmm.mmmm>,<E|W>,<tugun>,<kurs>,<ddmmyy>,<holat_hex>#
  A = koordinata aniq, V = aniq emas; tezlik tugunlarda (1 tugun = 1.852 km/soat); vaqt UTC.
"""
from __future__ import annotations

from datetime import datetime, timezone

from gps_gateway.protocols.base import Action, Heartbeat, Invalid, Login, Position, Positions, ProtocolAdapter, Session

KNOT_KMH = 1.852
MAX_MSG = 512


def _dm(value: str, hemi: str, deg_digits: int) -> float:
    """ddmm.mmmm / dddmm.mmmm -> o'nlik gradus."""
    if len(value) < deg_digits + 3 or "." not in value:
        raise ValueError("koordinata formati noto'g'ri")
    deg, minutes = int(value[:deg_digits]), float(value[deg_digits:])
    if minutes >= 60:
        raise ValueError("daqiqa >= 60")
    v = deg + minutes / 60
    if hemi in ("S", "W"):
        v = -v
    elif hemi not in ("N", "E"):
        raise ValueError("yarim shar belgisi noto'g'ri")
    return v


def decode_v1(f: list[str]) -> Position:
    """f = maydonlar ro'yxati (`*HQ` dan boshlab, `#`siz)."""
    if len(f) < 12:
        raise ValueError("maydonlar yetarli emas")
    t, valid, lat_s, ns, lon_s, ew, speed, course, date = f[3], f[4], f[5], f[6], f[7], f[8], f[9], f[10], f[11]
    if len(t) != 6 or len(date) != 6 or not (t + date).isdigit():
        raise ValueError("vaqt formati noto'g'ri")
    gps_time = datetime(2000 + int(date[4:6]), int(date[2:4]), int(date[0:2]), int(t[0:2]), int(t[2:4]), int(t[4:6]), tzinfo=timezone.utc)
    has_fix = valid == "A"
    lat = _dm(lat_s, ns, 2) if lat_s else 0.0
    lon = _dm(lon_s, ew, 3) if lon_s else 0.0
    sp = float(speed) * KNOT_KMH if speed else 0.0
    heading = float(course) if course else 0.0
    status = f[12] if len(f) > 12 else None
    return Position(gps_time=gps_time, lat=lat, lon=lon, speed_kmh=round(sp, 1), heading=heading,
                    has_fix=has_fix and not (lat == 0 and lon == 0), sensors={"status_hex": status} if status else {})


class SinotrackSession(Session):
    def login_response(self, accepted: bool, token: int = 0) -> bytes:
        return b""   # qo'l siqish yo'q

    def positions_response(self, accepted: int, token: int) -> bytes:
        return b""

    def data_received(self, data: bytes) -> list[Action]:
        self.buf += data
        if len(self.buf) > self.MAX_BUFFER:
            raw = bytes(self.buf[:64])
            self.buf.clear()
            return [Invalid("malformed", raw, fatal=True)]
        out: list[Action] = []
        while True:
            start = self.buf.find(b"*")
            if start == -1:
                if self.buf and self.buf[0:1] == b"$":      # ikkilik variant
                    raw = bytes(self.buf)
                    self.buf.clear()
                    out.append(Invalid("unsupported", raw[:64]))
                else:
                    self.buf.clear()
                return out
            if start > 0:
                del self.buf[:start]
            end = self.buf.find(b"#")
            if end == -1:
                if len(self.buf) > MAX_MSG:
                    raw = bytes(self.buf[:64])
                    self.buf.clear()
                    out.append(Invalid("malformed", raw, fatal=True))
                return out
            raw = bytes(self.buf[:end + 1])
            del self.buf[:end + 1]
            out.extend(self._message(raw))

    def _message(self, raw: bytes) -> list[Action]:
        """Bir xabar -> 1 yoki 2 ta amal (birinchi xabarda: Login + ma'lumot)."""
        try:
            f = raw[:-1].decode("ascii").split(",")
        except UnicodeDecodeError:
            return [Invalid("malformed", raw)]
        if len(f) < 3 or f[0] != "*HQ":
            return [Invalid("malformed", raw)]
        imei, kind = f[1], f[2]
        if not (imei.isdigit() and 10 <= len(imei) <= 16):
            return [Invalid("malformed", raw, fatal=self.imei is None)]
        pre: list[Action] = []
        if self.imei is None:
            self.imei = imei
            pre.append(Login(imei))
        elif imei != self.imei:
            return [Invalid("malformed", raw, fatal=True)]   # bir ulanishda boshqa IMEI
        if kind == "V1":
            try:
                res: Action = Positions([decode_v1(f)], raw)
            except (ValueError, IndexError):
                res = Invalid("malformed", raw)
        elif kind in ("HTBT", "V0"):
            res = Heartbeat(raw)
        else:
            res = Invalid("unsupported", raw)
        return pre + [res]


class SinotrackAdapter(ProtocolAdapter):
    name = "sinotrack"
    verified = False

    def new_session(self) -> Session:
        return SinotrackSession()
