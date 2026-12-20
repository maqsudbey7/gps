"""Ma'lumotni saqlash: gps_points oylik partitsiyalari va eski loglarni tozalash.

- Partitsiya amallari FAQAT PostgreSQL'da (SQLite'da o'tkazib yuboriladi). Hali haqiqiy PostgreSQL'da ishga tushirilmagan (NOT TESTED).
- gps_points'ni o'chirish (partitsiyani tashlash) standart holatda O'CHIRILGAN (`gps_retention_days = 0`): ma'lumotni yo'qotish ixtiyoriy yoqiladi.
- Partitsiyalar OLDINDAN yaratiladi: DEFAULT partitsiyada o'sha oraliqqa tegishli qator bo'lsa, PostgreSQL partitsiya yaratishga ruxsat bermaydi.
"""
from __future__ import annotations

import logging
import re
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from models import RawPacket

log = logging.getLogger(__name__)
PARTITION_RE = re.compile(r"^gps_points_(\d{4})_(\d{2})$")


def month_start(d: date, add: int = 0) -> date:
    m = d.year * 12 + d.month - 1 + add
    return date(m // 12, m % 12 + 1, 1)


def partition_name(d: date) -> str:
    return f"gps_points_{d:%Y_%m}"


def partition_statements(today: date, months_ahead: int) -> list[str]:
    """Joriy oy va keyingi `months_ahead` oy uchun (mavjud bo'lsa o'tkazib yuboruvchi) DDL."""
    out = []
    for k in range(0, months_ahead + 1):
        a, b = month_start(today, k), month_start(today, k + 1)
        out.append(f"CREATE TABLE IF NOT EXISTS {partition_name(a)} PARTITION OF gps_points FOR VALUES FROM ('{a}') TO ('{b}')")
    return out


def partitions_to_drop(names: list[str], today: date, keep_days: int) -> list[str]:
    """To'liq `keep_days` kundan eski oylik partitsiyalar (oyning oxirgi kuni chegaradan oldin bo'lsa). Noma'lum nomlar va DEFAULT tegilmaydi."""
    if keep_days <= 0:
        return []
    cutoff = today - timedelta(days=keep_days)
    drop = []
    for n in names:
        m = PARTITION_RE.match(n)
        if not m:
            continue
        start = date(int(m.group(1)), int(m.group(2)), 1)
        end = month_start(start, 1)            # partitsiya [start, end)
        if end <= cutoff:
            drop.append(n)
    return sorted(drop)


def _is_pg(session: AsyncSession) -> bool:
    return session.bind is not None and session.bind.dialect.name == "postgresql"


async def ensure_partitions(session: AsyncSession, today: date | None = None, months_ahead: int | None = None) -> int:
    if not _is_pg(session):
        return 0
    stmts = partition_statements(today or date.today(), settings.partition_months_ahead if months_ahead is None else months_ahead)
    for s in stmts:
        await session.execute(text(s))
    await session.commit()
    return len(stmts)


async def drop_old_partitions(session: AsyncSession, today: date | None = None, keep_days: int | None = None) -> list[str]:
    keep = settings.gps_retention_days if keep_days is None else keep_days
    if not _is_pg(session) or keep <= 0:
        return []
    rows = (await session.execute(text(
        "SELECT c.relname FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid JOIN pg_class p ON p.oid = i.inhparent "
        "WHERE p.relname = 'gps_points'"))).scalars().all()
    drop = partitions_to_drop(list(rows), today or date.today(), keep)
    for n in drop:
        log.warning("gps_points partitsiyasi o'chirilmoqda (saqlash muddati %d kun): %s", keep, n)
        await session.execute(text(f"DROP TABLE IF EXISTS {n}"))     # n PARTITION_RE bilan tekshirilgan, foydalanuvchi kiritmagan
    await session.commit()
    return drop


async def purge_raw_packets(session: AsyncSession, now: datetime | None = None, days: int | None = None) -> int:
    d = settings.raw_packet_retention_days if days is None else days
    if d <= 0:
        return 0
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=d)
    # SQLite naive vaqt qaytaradi; ikkala holatda ham taqqoslash uchun naive UTC ishlatmaymiz: parametr aware bo'lib, ustun TS (timezone=True)
    res = await session.execute(delete(RawPacket).where(RawPacket.received_at < cutoff))
    await session.commit()
    return res.rowcount or 0


async def run_maintenance(session_factory, now: datetime | None = None) -> dict:
    """Bir marta bajariladigan texnik xizmat: partitsiyalar, eski partitsiyalar, xom paket logi."""
    stats = {"partitions_created": 0, "partitions_dropped": 0, "raw_packets_deleted": 0}
    async with session_factory() as s:
        stats["partitions_created"] = await ensure_partitions(s, now.date() if now else None)
    async with session_factory() as s:
        stats["partitions_dropped"] = len(await drop_old_partitions(s, now.date() if now else None))
    async with session_factory() as s:
        stats["raw_packets_deleted"] = await purge_raw_packets(s, now)
    return stats
