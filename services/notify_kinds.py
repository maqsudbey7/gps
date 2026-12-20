"""Bildirishnoma turlari, parametrlari va ularning HAQIQIY holati (implemented=False bo'lganlari yozilmagan)."""
from __future__ import annotations

CHANNELS = ["web", "email", "telegram", "sms"]
DEFAULT_ROLES = ["org_admin", "manager", "dispatcher"]

# param: (min, max, default)
KINDS: dict[str, dict] = {
    "speed_limit": {"label": "Tezlik chegarasidan oshish", "implemented": True,
                    "params": {"speed_limit_kmh": (20, 250, 90), "min_duration_s": (0, 600, 10)}},
    "geofence_enter": {"label": "Geozonaga kirish", "implemented": True, "params": {}, "geofence_filter": True},
    "geofence_exit": {"label": "Geozonadan chiqish", "implemented": True, "params": {}, "geofence_filter": True},
    "ignition_on": {"label": "Kalit yoqildi", "implemented": True, "params": {}},
    "ignition_off": {"label": "Kalit o'chirildi", "implemented": True, "params": {}},
    "offline": {"label": "GPS aloqasi uzildi", "implemented": True, "params": {"offline_minutes": (5, 1440, 30)}},
    "long_stop": {"label": "Uzoq to'xtash", "implemented": True, "params": {"long_stop_minutes": (5, 1440, 30)},
                  "note": "Faqat tezlik < 3 km/soat bo'lgan, aloqada turgan transport uchun"},
    "power_disconnected": {"label": "Tashqi quvvat uzildi", "implemented": True, "params": {"min_voltage_v": (1, 30, 9)},
                           "note": "Tashqi kuchlanish datchigi (Teltonika io66) bor qurilmalar uchun; model bo'yicha tekshirilmagan"},
    "harsh_braking": {"label": "Keskin tormozlash", "implemented": True, "params": {"threshold_kmh_per_s": (4, 30, 10)},
                      "note": "GPS tezligidan hisoblanadi; faqat ketma-ket nuqtalar orasi ≤ 3 s bo'lganda ishonchli"},
    "harsh_acceleration": {"label": "Keskin tezlanish", "implemented": True, "params": {"threshold_kmh_per_s": (4, 30, 10)},
                           "note": "GPS tezligidan hisoblanadi; faqat ketma-ket nuqtalar orasi ≤ 3 s bo'lganda ishonchli"},
    "fuel_refuel": {"label": "Yoqilg'i quyildi", "implemented": True, "params": {"min_liters": (2, 500, 10)},
                    "note": "Faqat kalibrovka jadvali kiritilgan transport uchun; turgan joyda baholanadi"},
    "fuel_overuse": {"label": "Yoqilg'i me'yordan ortiq sarflandi", "implemented": True, "params": {"min_km": (2, 500, 10)},
                     "note": "Datchik sozlamasida me'yoriy sarf (l/100 km) kiritilgan bo'lishi kerak; oqish yoki o'g'irlikdan ham signal berishi mumkin"},
    "fuel_drain": {"label": "Yoqilg'i keskin kamaydi (turgan paytda)", "implemented": True, "params": {"min_liters": (2, 500, 10)},
                   "note": "Faqat kalibrovka jadvali kiritilgan transport uchun; ehtimoliy oqish yoki o'g'irlik, aniq xulosa emas"},
    "outside_shift": {"label": "Smenadan tashqari harakat", "implemented": True, "params": {},
                      "note": "Transportga biriktirilgan haydovchining ish smenasi (Haydovchilar) belgilangan bo'lsa; harakat boshlanganda bir marta"},
    "sos": {"label": "SOS", "implemented": True, "params": {},
            "note": "Queclink (GTSOS) va Concox (signal paketi) qurilmalaridan; Teltonika'da qurilma konfiguratsiyasida SOS tugmasi IO raqami (config.sos_io) ko'rsatilishi kerak"},
    "device_malfunction": {"label": "Qurilma nosozligi (GPS signali yo'q)", "implemented": True, "params": {"no_fix_minutes": (5, 1440, 15)},
                           "note": "Qurilma aloqada, lekin koordinata ko'rsatilgan vaqtdan beri kelmayapti (GPS antenna/ochiq osmon)"},
}


def validate_params(kind: str, params: dict) -> dict:
    """Noma'lum kalit yoki chegaradan tashqari qiymat ValueError. To'ldirilgan (default bilan) dict qaytaradi."""
    meta = KINDS[kind]
    spec = dict(meta["params"])
    if meta.get("geofence_filter"):
        extra = {"geofence_ids"}
    else:
        extra = set()
    unknown = set(params) - set(spec) - extra
    if unknown:
        raise ValueError(f"Noma'lum parametr: {', '.join(sorted(unknown))}")
    out: dict = {}
    for k, (lo, hi, default) in spec.items():
        v = params.get(k, default)
        if isinstance(v, bool) or not isinstance(v, (int, float)) or not (lo <= v <= hi):
            raise ValueError(f"{k}: {lo} dan {hi} gacha son bo'lishi kerak")
        out[k] = v
    if "geofence_ids" in params:
        ids = params["geofence_ids"]
        if not isinstance(ids, list) or not all(isinstance(i, str) for i in ids) or len(ids) > 200:
            raise ValueError("geofence_ids: matnlar ro'yxati bo'lishi kerak")
        out["geofence_ids"] = ids
    return out
