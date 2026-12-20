from datetime import datetime, timedelta, timezone

CLOCK_SKEW_TOLERANCE = timedelta(minutes=5)


def classify(last_seen: datetime | None, now: datetime | None = None,
             online_max_min: int = 5, stale_max_min: int = 30) -> str:
    """Qurilma holati: online | stale | offline. Eskirgan ma'lumot hech qachon 'online' emas."""
    if last_seen is None:
        return "offline"
    now = now or datetime.now(timezone.utc)
    if last_seen.tzinfo is None:
        last_seen = last_seen.replace(tzinfo=timezone.utc)
    age = now - last_seen
    # Qurilma soati biroz oldinda bo'lishi tabiiy (ingest ham 5 daqiqagacha qabul qiladi); undan ko'pi = noto'g'ri soat
    if age < -CLOCK_SKEW_TOLERANCE:
        return "stale"
    if age <= timedelta(minutes=online_max_min):
        return "online"
    if age <= timedelta(minutes=stale_max_min):
        return "stale"
    return "offline"


def live_status(last_seen: datetime | None, last_gps_time: datetime | None, now: datetime | None = None,
                online_max_min: int = 5, stale_max_min: int = 30) -> str:
    """Xarita holati. 'online' faqat aloqa yangi VA GPS koordinata ham yangi bo'lsa.
    Aloqa bor-u, koordinata eskirgan bo'lsa (signal yo'q) 'stale'."""
    conn = classify(last_seen, now, online_max_min, stale_max_min)
    if conn == "online" and classify(last_gps_time, now, online_max_min, stale_max_min) != "online":
        return "stale"
    return conn
