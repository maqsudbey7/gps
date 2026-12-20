"""Hisobot ishlari: tekshirish, yaratish, fon rejimida bajarish, tozalash."""
from __future__ import annotations

import asyncio
import logging
import os
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Callable

from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from models import Driver, Organization, ReportJob, Vehicle
from services import report_data, report_render
from services import trips as tsvc

log = logging.getLogger(__name__)
MAX_ACTIVE_PER_USER = 5
FORMATS = {"xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "pdf": "application/pdf"}


class JobError(ValueError):
    """Foydalanuvchiga ko'rsatilishi mumkin bo'lgan xato."""


def reports_root() -> Path:
    p = Path(settings.reports_dir).resolve()
    p.mkdir(parents=True, exist_ok=True)
    return p


async def validate(session: AsyncSession, org: uuid.UUID, kind: str, fmt: str, raw: dict) -> dict:
    meta = report_data.KINDS.get(kind)
    if meta is None:
        raise JobError("Noma'lum hisobot turi")
    if not meta["implemented"]:
        raise JobError(f"«{meta['label']}» hozircha mavjud emas: {meta.get('note', '')}")
    if fmt not in FORMATS:
        raise JobError("Format xlsx yoki pdf bo'lishi kerak")
    out: dict = {}
    today = tsvc.today()
    try:
        if kind in ("daily", "weekly", "monthly"):
            a = date.fromisoformat(str(raw.get("anchor_date")))
            if a > today:
                raise JobError("Kelajak sanasi uchun hisobot yaratib bo'lmaydi")
            out["anchor_date"] = a.isoformat()
        elif "period" in meta["needs"]:
            d1, d2 = date.fromisoformat(str(raw.get("date_from"))), date.fromisoformat(str(raw.get("date_to")))
            if d1 > d2:
                raise JobError("Boshlanish sanasi tugash sanasidan keyin bo'lishi mumkin emas")
            if (d2 - d1).days + 1 > report_data.MAX_DAYS:
                raise JobError(f"Sana oralig'i {report_data.MAX_DAYS} kundan oshmasligi kerak")
            if d2 > today:
                raise JobError("Kelajak sanasi uchun hisobot yaratib bo'lmaydi")
            out["date_from"], out["date_to"] = d1.isoformat(), d2.isoformat()
    except (TypeError, ValueError) as e:
        if isinstance(e, JobError):
            raise
        raise JobError("Sana noto'g'ri (YYYY-MM-DD)")
    if raw.get("vehicle_id"):
        try:
            vid = uuid.UUID(str(raw["vehicle_id"]))
        except ValueError:
            raise JobError("Transport ID noto'g'ri")
        v = await session.get(Vehicle, vid)
        if not v or v.organization_id != org:
            raise LookupError("Transport topilmadi")
        out["vehicle_id"] = str(vid)
    elif "vehicle_id" in meta["needs"]:
        raise JobError("Transport tanlanishi kerak")
    if raw.get("driver_id"):
        try:
            did = uuid.UUID(str(raw["driver_id"]))
        except ValueError:
            raise JobError("Haydovchi ID noto'g'ri")
        d = await session.get(Driver, did)
        if not d or d.organization_id != org:
            raise LookupError("Haydovchi topilmadi")
        out["driver_id"] = str(did)
    return out


async def create(session: AsyncSession, org: uuid.UUID, user_id: uuid.UUID, kind: str, fmt: str, raw: dict) -> ReportJob:
    params = await validate(session, org, kind, fmt, raw)
    active = (await session.execute(select(func.count()).select_from(ReportJob).where(
        ReportJob.user_id == user_id, ReportJob.status.in_(["queued", "running"])))).scalar_one()
    if active >= MAX_ACTIVE_PER_USER:
        raise PermissionError("Bir vaqtda ko'pi bilan 5 ta hisobot yaratilishi mumkin; avvalgilari tugashini kuting")
    job = ReportJob(organization_id=org, user_id=user_id, kind=kind, format=fmt, params=params, status="queued")
    session.add(job)
    await session.flush()
    return job


def display_name(kind: str, params: dict, fmt: str) -> str:
    if kind in ("daily", "weekly", "monthly"):
        d1, d2 = report_data.period_for(kind, date.fromisoformat(params["anchor_date"]))
    elif "date_from" in params:
        d1, d2 = date.fromisoformat(params["date_from"]), date.fromisoformat(params["date_to"])
    else:
        d1 = d2 = tsvc.today()
    return f"hisobot_{kind}_{d1}{'' if d1 == d2 else '_' + str(d2)}.{fmt}"


async def process_job(session_factory: Callable[[], AsyncSession], job_id: uuid.UUID, now: datetime | None = None) -> str | None:
    """Ishni bajaradi. Qaytaradi: yakuniy holat yoki None (boshqa ishchi allaqachon olgan)."""
    now = now or datetime.now(timezone.utc)
    async with session_factory() as s:
        claimed = await s.execute(update(ReportJob).where(ReportJob.id == job_id, ReportJob.status == "queued")
                                  .values(status="running", started_at=now))
        await s.commit()
        if claimed.rowcount == 0:
            return None
        job = await s.get(ReportJob, job_id)
        kind, fmt, params, org_id = job.kind, job.format, dict(job.params), job.organization_id
        try:
            org = await s.get(Organization, org_id)
            data = await report_data.build(s, org_id, org.name if org else "", kind, params)
            render = report_render.render_xlsx if fmt == "xlsx" else report_render.render_pdf
            blob = await asyncio.to_thread(render, data)
            rel = f"{org_id}/{uuid.uuid4().hex}.{fmt}"
            path = reports_root() / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_bytes(blob)
            os.replace(tmp, path)   # yarim yozilgan fayl hech qachon ko'rinmaydi
            job.status, job.file_path, job.file_name = "done", rel, display_name(kind, params, fmt)
            job.size_bytes, job.row_count, job.error = len(blob), data.row_count, None
        except (ValueError, LookupError) as e:        # TooLarge ham ValueError
            await s.rollback()
            job = await s.get(ReportJob, job_id)
            job.status, job.error = "failed", str(e)[:300]
        except Exception:
            log.exception("hisobot xatosi job=%s kind=%s", job_id, kind)
            await s.rollback()
            job = await s.get(ReportJob, job_id)
            job.status, job.error = "failed", "Hisobotni yaratib bo'lmadi (ichki xatolik). Administratorga murojaat qiling"
        job.finished_at = datetime.now(timezone.utc)
        await s.commit()
        return job.status


async def process_queued(session_factory: Callable[[], AsyncSession], limit: int = 3) -> int:
    async with session_factory() as s:
        ids = (await s.execute(select(ReportJob.id).where(ReportJob.status == "queued").order_by(ReportJob.created_at).limit(limit))).scalars().all()
    n = 0
    for i in ids:
        if await process_job(session_factory, i) is not None:
            n += 1
    return n


async def recover_stuck(session_factory: Callable[[], AsyncSession], minutes: int = 15, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    async with session_factory() as s:
        r = await s.execute(update(ReportJob).where(ReportJob.status == "running", ReportJob.started_at < now - timedelta(minutes=minutes))
                            .values(status="failed", error="Ish to'xtab qoldi (server qayta ishga tushgan bo'lishi mumkin). Qayta yarating",
                                    finished_at=now))
        await s.commit()
        return r.rowcount or 0


async def cleanup_expired(session_factory: Callable[[], AsyncSession], days: int | None = None, now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(days=days if days is not None else settings.report_retention_days)
    n = 0
    async with session_factory() as s:
        for j in (await s.execute(select(ReportJob).where(ReportJob.status == "done", ReportJob.finished_at < cutoff))).scalars():
            if j.file_path:
                try:
                    (reports_root() / j.file_path).unlink(missing_ok=True)
                except OSError:
                    log.warning("hisobot fayli o'chirilmadi: %s", j.id)
            j.status, j.file_path = "expired", None
            n += 1
        await s.commit()
    return n


def safe_path(rel: str) -> Path | None:
    """Faqat REPORTS_DIR ichidagi mavjud fayl (path traversal'ga qarshi qo'shimcha himoya)."""
    root = reports_root()
    p = (root / rel).resolve()
    return p if root in p.parents and p.is_file() else None
