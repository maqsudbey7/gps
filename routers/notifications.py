"""Bildirishnomalar: inbox, qoidalar, hodisalar tarixi, yetkazish holati."""
import uuid
from datetime import date, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_session
from dependencies import client_ip, require_permission
from models import Event, Notification, NotificationDelivery, NotificationRule, User, Vehicle
from schemas.events import NotificationOut, RuleIn, RuleOut, RulePatch, TelegramIn
from schemas.fleet import Page
from services import audit, fleet
from services import trips as tsvc
from services.delivery import build_transports
from services.notify_kinds import CHANNELS, KINDS, validate_params

router = APIRouter(tags=["notifications"])


# ---------------- inbox (har kim faqat o'zinikini ko'radi) ----------------
@router.get("/notifications", response_model=Page)
async def inbox(unread: bool = False, kind: str | None = None, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
                user: User = Depends(require_permission("notifications.read")), session: AsyncSession = Depends(get_session)):
    q = select(Notification).where(Notification.user_id == user.id)
    if unread:
        q = q.where(Notification.read_at.is_(None))
    if kind:
        q = q.where(Notification.kind == kind)
    rows, total = await fleet.paginate(session, q.order_by(Notification.created_at.desc()), page, page_size)
    return Page(items=[NotificationOut.model_validate(r) for r in rows], total=total, page=page, page_size=page_size)


@router.get("/notifications/unread-count")
async def unread_count(user: User = Depends(require_permission("notifications.read")), session: AsyncSession = Depends(get_session)):
    n = (await session.execute(select(func.count()).select_from(Notification).where(
        Notification.user_id == user.id, Notification.read_at.is_(None)))).scalar_one()
    return {"unread": n}


@router.post("/notifications/read-all", status_code=204)
async def read_all(user: User = Depends(require_permission("notifications.read")), session: AsyncSession = Depends(get_session)):
    await session.execute(update(Notification).where(Notification.user_id == user.id, Notification.read_at.is_(None))
                          .values(read_at=datetime.now(timezone.utc)))
    await session.commit()


@router.put("/notifications/settings", status_code=204)
async def my_channel_settings(body: TelegramIn, user: User = Depends(require_permission("notifications.read")),
                              session: AsyncSession = Depends(get_session)):
    """Foydalanuvchi o'z kanal ma'lumotlarini kiritadi: Telegram chat ID (bot bilan /start qilgandan keyin) va SMS uchun telefon."""
    if "telegram_chat_id" in body.model_fields_set:
        user.telegram_chat_id = body.telegram_chat_id
    if "phone" in body.model_fields_set:
        user.phone = body.phone
    await session.commit()


@router.get("/notifications/channels")
async def channels(user: User = Depends(require_permission("notifications.read"))):
    t = build_transports()
    return {"channels": [
        {"channel": "web", "available": True, "note": None},
        {"channel": "email", "available": "email" in t, "note": None if "email" in t else "SMTP sozlanmagan"},
        {"channel": "telegram", "available": "telegram" in t, "note": None if "telegram" in t else "Telegram bot tokeni sozlanmagan"},
        {"channel": "sms", "available": "sms" in t, "note": None if "sms" in t else "SMS provayder (Eskiz) sozlanmagan"},
    ], "my_telegram_chat_id_set": bool(user.telegram_chat_id), "my_phone_set": bool(user.phone)}


@router.post("/notifications/{notification_id}/read", status_code=204)
async def mark_read(notification_id: uuid.UUID, user: User = Depends(require_permission("notifications.read")),
                    session: AsyncSession = Depends(get_session)):
    n = await session.get(Notification, notification_id)
    if not n or n.user_id != user.id:
        raise HTTPException(404, "Bildirishnoma topilmadi")
    if n.read_at is None:
        n.read_at = datetime.now(timezone.utc)
        await session.commit()


@router.get("/notifications/{notification_id}/deliveries")
async def my_deliveries(notification_id: uuid.UUID, user: User = Depends(require_permission("notifications.read")),
                        session: AsyncSession = Depends(get_session)):
    n = await session.get(Notification, notification_id)
    if not n or n.user_id != user.id:
        raise HTTPException(404, "Bildirishnoma topilmadi")
    rows = (await session.execute(select(NotificationDelivery).where(NotificationDelivery.notification_id == n.id))).scalars().all()
    return [{"channel": r.channel, "status": r.status, "detail": r.detail, "attempts": r.attempts} for r in rows]


# ---------------- yetkazish jurnali (boshqaruvchilar) ----------------
@router.get("/notification-deliveries")
async def delivery_log(status: str | None = Query(None, pattern="^(pending|sent|failed|skipped)$"), channel: str | None = None,
                       page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
                       user: User = Depends(require_permission("notifications.manage")), session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    q = select(NotificationDelivery, Notification, User).join(Notification, Notification.id == NotificationDelivery.notification_id)\
        .join(User, User.id == Notification.user_id).where(NotificationDelivery.organization_id == org)
    if status:
        q = q.where(NotificationDelivery.status == status)
    if channel:
        q = q.where(NotificationDelivery.channel == channel)
    total = (await session.execute(select(func.count()).select_from(q.order_by(None).subquery()))).scalar_one()
    rows = (await session.execute(q.order_by(Notification.created_at.desc()).limit(page_size).offset((page - 1) * page_size))).all()
    return {"total": total, "page": page, "page_size": page_size, "items": [
        {"id": str(d.id), "channel": d.channel, "status": d.status, "detail": d.detail, "attempts": d.attempts,
         "title": n.title, "kind": n.kind, "recipient": u.email, "created_at": tsvc.utc(n.created_at).isoformat()} for d, n, u in rows]}


# ---------------- qoidalar ----------------
@router.get("/notification-rules/kinds")
async def kinds(user: User = Depends(require_permission("notifications.read"))):
    return {"kinds": [{"kind": k, "label": m["label"], "implemented": m["implemented"], "note": m.get("note"),
                       "params": {p: {"min": lo, "max": hi, "default": d} for p, (lo, hi, d) in m["params"].items()},
                       "geofence_filter": bool(m.get("geofence_filter"))} for k, m in KINDS.items()],
            "channels": CHANNELS}


async def _rule(session: AsyncSession, org: uuid.UUID, rid: uuid.UUID) -> NotificationRule:
    r = await session.get(NotificationRule, rid)
    if not r or r.organization_id != org:
        raise HTTPException(404, "Qoida topilmadi")
    return r


def _rule_out(r: NotificationRule) -> RuleOut:
    return RuleOut.model_validate(r)


async def _vehicle_ids(session: AsyncSession, org: uuid.UUID, ids: list[uuid.UUID]) -> list[str]:
    ids = list(dict.fromkeys(ids))
    if ids:
        found = set((await session.execute(select(Vehicle.id).where(Vehicle.id.in_(ids), Vehicle.organization_id == org))).scalars())
        if found != set(ids):
            raise HTTPException(404, "Transport topilmadi")
    return [str(i) for i in ids]


@router.get("/notification-rules", response_model=list[RuleOut])
async def list_rules(user: User = Depends(require_permission("notifications.read")), session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    rows = (await session.execute(select(NotificationRule).where(NotificationRule.organization_id == org)
                                  .order_by(NotificationRule.kind, NotificationRule.name))).scalars().all()
    return [_rule_out(r) for r in rows]


@router.post("/notification-rules", response_model=RuleOut, status_code=201)
async def create_rule(body: RuleIn, request: Request, user: User = Depends(require_permission("notifications.manage")),
                      session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    if body.kind not in KINDS:
        raise HTTPException(422, "Noma'lum bildirishnoma turi")
    if not KINDS[body.kind]["implemented"]:
        raise HTTPException(422, f"«{KINDS[body.kind]['label']}» hali qo'llab-quvvatlanmaydi: {KINDS[body.kind].get('note', '')}")
    try:
        params = validate_params(body.kind, body.params)
    except ValueError as e:
        raise HTTPException(422, str(e))
    vids = await _vehicle_ids(session, org, body.vehicle_ids)
    r = NotificationRule(organization_id=org, name=body.name, kind=body.kind, enabled=body.enabled, params=params,
                         channels=body.channels, roles=body.roles, vehicle_ids=vids, cooldown_s=body.cooldown_s)
    session.add(r)
    await session.flush()
    audit.record(session, action="notification_rule.create", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="notification_rule", entity_id=str(r.id), after={"kind": r.kind, "params": params, "channels": r.channels})
    await session.commit()
    return _rule_out(r)


@router.patch("/notification-rules/{rule_id}", response_model=RuleOut)
async def update_rule(rule_id: uuid.UUID, body: RulePatch, request: Request,
                      user: User = Depends(require_permission("notifications.manage")), session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    r = await _rule(session, org, rule_id)
    before = {"enabled": r.enabled, "params": r.params, "channels": r.channels, "cooldown_s": r.cooldown_s}
    data = body.model_dump(exclude_unset=True)
    if "params" in data:
        try:
            r.params = validate_params(r.kind, data.pop("params") or {})
        except ValueError as e:
            raise HTTPException(422, str(e))
    if "vehicle_ids" in data:
        r.vehicle_ids = await _vehicle_ids(session, org, body.vehicle_ids or [])
        data.pop("vehicle_ids")
    for k, v in data.items():
        setattr(r, k, v)
    audit.record(session, action="notification_rule.update", actor_id=user.id, org_id=org, ip=client_ip(request), entity="notification_rule",
                 entity_id=str(r.id), before=before, after={"enabled": r.enabled, "params": r.params, "channels": r.channels, "cooldown_s": r.cooldown_s})
    await session.commit()
    return _rule_out(r)


@router.delete("/notification-rules/{rule_id}", status_code=204)
async def delete_rule(rule_id: uuid.UUID, request: Request, user: User = Depends(require_permission("notifications.manage")),
                      session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    r = await _rule(session, org, rule_id)
    await session.execute(update(Notification).where(Notification.rule_id == r.id).values(rule_id=None))  # tarix saqlanadi
    await session.delete(r)
    audit.record(session, action="notification_rule.delete", actor_id=user.id, org_id=org, ip=client_ip(request),
                 entity="notification_rule", entity_id=str(rule_id), before={"kind": r.kind, "name": r.name})
    await session.commit()


# ---------------- hodisalar tarixi ----------------
@router.get("/events")
async def events(kind: str | None = None, vehicle_id: uuid.UUID | None = None, date_from: date | None = None, date_to: date | None = None,
                 page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
                 user: User = Depends(require_permission("notifications.read")), session: AsyncSession = Depends(get_session)):
    org = fleet.org_of(user)
    q = select(Event).where(Event.organization_id == org)
    if kind:
        q = q.where(Event.kind == kind)
    if vehicle_id:
        q = q.where(Event.vehicle_id == vehicle_id)
    if date_from:
        q = q.where(Event.at >= tsvc.day_bounds(date_from)[0])
    if date_to:
        q = q.where(Event.at < tsvc.day_bounds(date_to)[1])
    rows, total = await fleet.paginate(session, q.order_by(Event.at.desc()), page, page_size)
    plates = {v.id: v.plate_number for v in (await session.execute(select(Vehicle).where(Vehicle.id.in_({r.vehicle_id for r in rows})))).scalars()} if rows else {}
    return {"total": total, "page": page, "page_size": page_size, "items": [
        {"id": str(r.id), "kind": r.kind, "label": KINDS.get(r.kind, {}).get("label", r.kind), "vehicle_id": str(r.vehicle_id),
         "vehicle_plate": plates.get(r.vehicle_id), "at": tsvc.utc(r.at).isoformat(), "lat": r.lat, "lon": r.lon, "data": r.data} for r in rows]}
