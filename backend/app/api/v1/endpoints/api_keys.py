import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter

from app.api.deps import AdminCtx
from app.core.security import new_api_key
from app.models import ApiKey
from app.schemas.common import Message
from app.schemas.identity import ApiKeyCreated, ApiKeyIn, ApiKeyOut

router = APIRouter(prefix="/api-keys", tags=["API keys"])


@router.get("")
async def list_api_keys(ctx: AdminCtx) -> list[ApiKeyOut]:
    rows = await ctx.session.scalars(ctx.repo.select(ApiKey).order_by(ApiKey.created_at.desc()))
    return [ApiKeyOut.model_validate(row) for row in rows]


@router.post("", status_code=201, summary="Create a key. The full key is returned once")
async def create_api_key(body: ApiKeyIn, ctx: AdminCtx) -> ApiKeyCreated:
    key, prefix, key_hash = new_api_key()
    row = ApiKey(
        organization_id=ctx.org_id,
        name=body.name,
        prefix=prefix,
        key_hash=key_hash,
        scopes=sorted(set(body.scopes)),
        created_by_id=ctx.user_id,
        expires_at=datetime.now(UTC) + timedelta(days=body.expires_in_days) if body.expires_in_days else None,
    )
    ctx.session.add(row)
    await ctx.session.flush()
    ctx.audit("api_key.created", "api_key", row, scopes=row.scopes)
    await ctx.session.commit()
    return ApiKeyCreated(**ApiKeyOut.model_validate(row).model_dump(), key=key)


@router.delete("/{key_id}")
async def revoke_api_key(key_id: uuid.UUID, ctx: AdminCtx) -> Message:
    row = await ctx.repo.get(ApiKey, key_id, label="API key")
    row.revoked_at = row.revoked_at or datetime.now(UTC)
    ctx.audit("api_key.revoked", "api_key", row)
    await ctx.session.commit()
    return Message(message="API key revoked.")
