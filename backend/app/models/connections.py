import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import TenantModel
from app.models.enums import ConnectionStatus


class Secret(TenantModel):
    """Fernet-encrypted credential. Never serialized; only the hint is shown."""

    __tablename__ = "encrypted_secrets"

    ciphertext: Mapped[str] = mapped_column(Text)
    hint: Mapped[str] = mapped_column(String(12))


class _Connection(TenantModel):
    __abstract__ = True

    name: Mapped[str] = mapped_column(String(120))
    config: Mapped[dict[str, Any]] = mapped_column(default=dict)
    secret_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("encrypted_secrets.id", ondelete="SET NULL"))
    status: Mapped[str] = mapped_column(String(20), default=ConnectionStatus.UNVERIFIED)
    status_message: Mapped[str | None] = mapped_column(Text)
    last_checked_at: Mapped[datetime | None]


class ProviderConfig(_Connection):
    """A system AgentEval can send test cases to, or use as a judge."""

    __tablename__ = "provider_configs"
    __table_args__ = (UniqueConstraint("organization_id", "name"),)

    kind: Mapped[str] = mapped_column(String(20))
    base_url: Mapped[str | None] = mapped_column(String(2048))
    default_model: Mapped[str | None] = mapped_column(String(120))


class Integration(_Connection):
    __tablename__ = "integrations"
    __table_args__ = (UniqueConstraint("organization_id", "kind", "name"),)

    kind: Mapped[str] = mapped_column(String(20))
    enabled: Mapped[bool] = mapped_column(default=True)
    # Data read from the remote system on the last sync, e.g. an MCP server's tool list.
    discovered: Mapped[dict[str, Any]] = mapped_column(default=dict)


class Webhook(TenantModel):
    __tablename__ = "webhooks"

    name: Mapped[str] = mapped_column(String(120))
    url: Mapped[str] = mapped_column(String(2048))
    events: Mapped[list[str]]
    secret_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("encrypted_secrets.id"))
    enabled: Mapped[bool] = mapped_column(default=True)


class WebhookDelivery(TenantModel):
    __tablename__ = "webhook_deliveries"

    webhook_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("webhooks.id", ondelete="CASCADE"), index=True)
    event: Mapped[str] = mapped_column(String(60))
    payload: Mapped[dict[str, Any]]
    status: Mapped[str] = mapped_column(String(20), default="pending")
    attempts: Mapped[int] = mapped_column(default=0)
    response_status: Mapped[int | None]
    error: Mapped[str | None] = mapped_column(Text)
    delivered_at: Mapped[datetime | None]
