import uuid
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AuditEvent
from app.utils.redaction import redact


def record(
    session: AsyncSession,
    *,
    organization_id: uuid.UUID,
    actor_user_id: uuid.UUID | None,
    actor_label: str,
    action: str,
    target_type: str,
    target_id: object = None,
    target_label: str | None = None,
    details: dict[str, Any] | None = None,
    ip_address: str | None = None,
) -> None:
    """Add an audit event to the caller's transaction, so it commits or rolls back with the change."""
    session.add(
        AuditEvent(
            organization_id=organization_id,
            actor_user_id=actor_user_id,
            actor_label=actor_label,
            action=action,
            target_type=target_type,
            target_id=str(target_id) if target_id else None,
            target_label=target_label[:255] if target_label else None,
            details=redact(details or {}),
            ip_address=ip_address,
        )
    )
