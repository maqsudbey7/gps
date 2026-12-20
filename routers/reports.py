import re
import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_session
from dependencies import client_ip, require_permission
from models import ReportJob, User
from schemas.common import UtcDt
from schemas.fleet import Page
from services import audit, fleet, report_data, report_jobs

router = APIRouter(prefix="/reports", tags=["reports"])


class ReportIn(BaseModel):
    kind: str
    format: str = "xlsx"
    anchor_date: date | None = None
    date_from: date | None = None
    date_to: date | None = None
    vehicle_id: uuid.UUID | None = None
    driver_id: uuid.UUID | None = None


class JobOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    kind: str
    format: str
    params: dict
    status: str
    error: str | None
    file_name: str | None
    size_bytes: int | None
    row_count: int | None
    created_at: UtcDt
    started_at: UtcDt | None
    finished_at: UtcDt | None


@router.get("/kinds")
async def kinds(user: User = Depends(require_permission("reports.read"))):
    return {"kinds": [{"kind": k, **v} for k, v in report_data.KINDS.items()], "formats": list(report_jobs.FORMATS), "max_days": report_data.MAX_DAYS}


@router.post("", response_model=JobOut, status_code=202)
async def create_report(body: ReportIn, request: Request, user: User = Depends(require_permission("reports.write")),
                        session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    raw = {k: (v.isoformat() if isinstance(v, date) else str(v) if v is not None else None) for k, v in body.model_dump(exclude={"kind", "format"}).items()}
    try:
        job = await report_jobs.create(session, org, user.id, body.kind, body.format, raw)
    except report_jobs.JobError as e:
        raise HTTPException(422, str(e))
    except LookupError as e:
        raise HTTPException(404, str(e))
    except PermissionError as e:
        raise HTTPException(429, str(e))
    audit.record(session, action="report.create", actor_id=user.id, org_id=org, ip=client_ip(request), entity="report",
                 entity_id=str(job.id), after={"kind": body.kind, "format": body.format, "params": job.params})
    await session.commit()
    return job


@router.get("", response_model=Page)
async def list_reports(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                       user: User = Depends(require_permission("reports.read")), session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    q = select(ReportJob).where(ReportJob.organization_id == org).order_by(ReportJob.created_at.desc())
    rows, total = await fleet.paginate(session, q, page, page_size)
    return Page(items=[JobOut.model_validate(r) for r in rows], total=total, page=page, page_size=page_size)


async def _job(session: AsyncSession, org: uuid.UUID, jid: uuid.UUID) -> ReportJob:
    j = await session.get(ReportJob, jid)
    if not j or j.organization_id != org:
        raise HTTPException(404, "Hisobot topilmadi")
    return j


@router.get("/{job_id}", response_model=JobOut)
async def get_report(job_id: uuid.UUID, user: User = Depends(require_permission("reports.read")), session: AsyncSession = Depends(get_session)):
    return await _job(session, fleet.org_of(user), job_id)


@router.get("/{job_id}/download")
async def download(job_id: uuid.UUID, request: Request, user: User = Depends(require_permission("reports.read")),
                   session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    j = await _job(session, org, job_id)
    if j.status != "done":
        raise HTTPException(409, "Hisobot hali tayyor emas" if j.status in ("queued", "running") else "Hisobot mavjud emas")
    path = report_jobs.safe_path(j.file_path or "")
    if path is None:
        raise HTTPException(410, "Hisobot fayli muddati tugagan yoki o'chirilgan. Qayta yarating")
    audit.record(session, action="report.download", actor_id=user.id, org_id=org, ip=client_ip(request), entity="report", entity_id=str(j.id),
                 after={"kind": j.kind, "format": j.format})
    await session.commit()
    name = re.sub(r"[^A-Za-z0-9._-]", "_", j.file_name or f"hisobot.{j.format}")
    return FileResponse(path, media_type=report_jobs.FORMATS[j.format], filename=name,
                        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


@router.delete("/{job_id}", status_code=204)
async def delete_report(job_id: uuid.UUID, request: Request, user: User = Depends(require_permission("reports.write")),
                        session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    j = await _job(session, org, job_id)
    if j.status in ("queued", "running"):
        raise HTTPException(409, "Bajarilayotgan hisobotni o'chirib bo'lmaydi")
    if j.file_path:
        p = report_jobs.safe_path(j.file_path)
        if p:
            p.unlink(missing_ok=True)
    audit.record(session, action="report.delete", actor_id=user.id, org_id=org, ip=client_ip(request), entity="report", entity_id=str(j.id),
                 before={"kind": j.kind})
    await session.delete(j)
    await session.commit()
