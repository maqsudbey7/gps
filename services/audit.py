import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from models import AuditLog


def record(session: AsyncSession, *, action: str, actor_id: uuid.UUID | None, org_id: uuid.UUID | None,
           ip: str | None, entity: str | None = None, entity_id: str | None = None,
           before: dict | None = None, after: dict | None = None) -> None:
    """Auditga yozadi (chaqiruvchi tranzaksiyasi bilan birga commit bo'ladi)."""
    session.add(AuditLog(action=action, actor_id=actor_id, organization_id=org_id, ip=ip,
                         entity=entity, entity_id=entity_id, before=before, after=after))
