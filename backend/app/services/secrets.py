"""Encrypted credential storage. Plaintext leaves this module only to make an outbound call."""

import uuid

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decrypt_secret, encrypt_secret
from app.models import Secret


async def store_secret(
    session: AsyncSession, organization_id: uuid.UUID, value: str, replace_id: uuid.UUID | None = None
) -> uuid.UUID:
    hint = f"…{value[-4:]}" if len(value) >= 12 else "…"
    if replace_id and (existing := await session.get(Secret, replace_id)):
        existing.ciphertext, existing.hint = encrypt_secret(value), hint
        return existing.id
    secret = Secret(organization_id=organization_id, ciphertext=encrypt_secret(value), hint=hint)
    session.add(secret)
    await session.flush()
    return secret.id


async def read_secret(session: AsyncSession, secret_id: uuid.UUID | None) -> str | None:
    if secret_id is None:
        return None
    secret = await session.get(Secret, secret_id)
    return decrypt_secret(secret.ciphertext) if secret else None


async def secret_hint(session: AsyncSession, secret_id: uuid.UUID | None) -> str | None:
    if secret_id is None:
        return None
    secret = await session.get(Secret, secret_id)
    return secret.hint if secret else None


async def delete_secret(session: AsyncSession, secret_id: uuid.UUID | None) -> None:
    if secret_id is not None:
        await session.execute(delete(Secret).where(Secret.id == secret_id))
