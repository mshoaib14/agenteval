import secrets
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime

from fastapi import APIRouter
from sqlalchemy.exc import IntegrityError

from app.api.deps import AdminCtx, Context, Paging, ReadCtx, WriteCtx
from app.core.exceptions import AppError, ConflictError, ForbiddenError, InvalidInputError
from app.integrations import deepeval, ragas
from app.integrations.github import GitHubClient
from app.integrations.langfuse import LangfuseClient
from app.integrations.mcp import McpClient
from app.models import Integration, Project, ProjectVersion, ProviderConfig, Webhook, WebhookDelivery
from app.models.enums import ConnectionStatus, IntegrationKind, ProviderKind
from app.providers.base import ProviderError
from app.providers.factory import build_chat_provider
from app.providers.pricing import PRICES, PRICES_AS_OF
from app.schemas.common import Message, Page
from app.schemas.connections import (
    DeliveryOut,
    IntegrationIn,
    IntegrationOut,
    IntegrationUpdate,
    McpCall,
    McpImport,
    ProviderIn,
    ProviderOut,
    ProviderUpdate,
    ValidationOut,
    WebhookCreated,
    WebhookIn,
    WebhookOut,
    check_config,
)
from app.schemas.versions import ToolDefinition, VersionConfig
from app.schemas.workspace import VersionOut
from app.services.notifications import queue_event
from app.services.secrets import delete_secret, read_secret, secret_hint, store_secret
from app.utils.outbound import check_url, resolve_checked

router = APIRouter(tags=["Integrations"])


# Providers


async def _provider_out(ctx: Context, row: ProviderConfig) -> ProviderOut:
    result = ProviderOut.model_validate(row)
    result.secret_hint = await secret_hint(ctx.session, row.secret_id)
    return result


async def _check(
    ctx: Context, row: ProviderConfig | Integration, action: Callable[[], Awaitable[str]]
) -> ValidationOut:
    """Run a connection test and store its outcome. A failed test is a normal answer, not an API error."""
    try:
        row.status, row.status_message = ConnectionStatus.CONNECTED, await action()
    except (ProviderError, AppError, RuntimeError, ImportError) as exc:
        row.status, row.status_message = ConnectionStatus.ERROR, str(exc)[:1000]
    row.last_checked_at = datetime.now(UTC)
    await ctx.session.commit()
    return ValidationOut(status=row.status, message=row.status_message or "")


async def _flush(ctx: Context, what: str) -> None:
    try:
        await ctx.session.flush()
    except IntegrityError as exc:
        raise ConflictError(f"Another {what} already has that name.") from exc


@router.get("/providers")
async def list_providers(ctx: ReadCtx) -> list[ProviderOut]:
    rows = await ctx.session.scalars(ctx.repo.select(ProviderConfig).order_by(ProviderConfig.name))
    return [await _provider_out(ctx, row) for row in rows]


@router.get("/providers/pricing", summary="Built-in token prices used for cost estimates")
async def pricing(ctx: ReadCtx) -> dict[str, object]:
    return {
        "as_of": PRICES_AS_OF,
        "currency": "USD per million tokens",
        "models": {model: {"input": price[0], "output": price[1]} for model, price in PRICES.items()},
    }


@router.post("/providers", status_code=201)
async def create_provider(body: ProviderIn, ctx: AdminCtx) -> ProviderOut:
    if body.kind == "http" and not body.base_url:
        raise InvalidInputError("An HTTP provider needs an endpoint URL.")
    if body.kind != "http" and body.secret is None:
        raise InvalidInputError("This provider needs an API key.")
    if body.base_url:
        check_url(body.base_url)
    row = ProviderConfig(
        organization_id=ctx.org_id,
        name=body.name,
        kind=body.kind,
        base_url=body.base_url,
        default_model=body.default_model,
        config=body.config.model_dump(),
    )
    if body.secret:
        row.secret_id = await store_secret(ctx.session, ctx.org_id, body.secret.get_secret_value())
    ctx.session.add(row)
    await _flush(ctx, "provider")
    ctx.audit("provider.created", "provider", row, kind=row.kind)
    await ctx.session.commit()
    return await _provider_out(ctx, row)


@router.patch("/providers/{provider_id}")
async def update_provider(provider_id: uuid.UUID, body: ProviderUpdate, ctx: AdminCtx) -> ProviderOut:
    row = await ctx.repo.get(ProviderConfig, provider_id, label="Provider")
    changes = body.model_dump(exclude_unset=True, exclude={"secret"})
    if body.base_url and body.base_url != row.base_url:
        check_url(body.base_url)
        # Otherwise a stored key could be sent to a new address by someone who never knew the key.
        if row.secret_id and body.secret is None:
            raise InvalidInputError("Enter the credential again when changing the URL.", code="credential_required")
    for name, value in changes.items():
        if value is not None or name in ("base_url", "default_model"):
            setattr(row, name, value or None if name in ("base_url", "default_model") else value)
    if row.kind == ProviderKind.HTTP and not row.base_url:
        raise InvalidInputError("An HTTP provider needs an endpoint URL.")
    if body.secret:
        row.secret_id = await store_secret(ctx.session, ctx.org_id, body.secret.get_secret_value(), row.secret_id)
    row.status, row.status_message = ConnectionStatus.UNVERIFIED, None
    await _flush(ctx, "provider")
    ctx.audit("provider.updated", "provider", row, fields=sorted(changes), secret_changed=body.secret is not None)
    await ctx.session.commit()
    await ctx.session.refresh(row)
    return await _provider_out(ctx, row)


@router.post("/providers/{provider_id}/validate", summary="Test the connection with the cheapest authenticated call")
async def validate_provider(provider_id: uuid.UUID, ctx: AdminCtx) -> ValidationOut:
    row = await ctx.repo.get(ProviderConfig, provider_id, label="Provider")

    async def action() -> str:
        if row.kind == ProviderKind.HTTP:
            # Posting to the application could have side effects, so only the address is checked.
            url = check_url(row.base_url or "")
            await resolve_checked(url.host, url.port or (443 if url.scheme == "https" else 80))
            return "The address is allowed and resolves. The first evaluation run will call it."
        provider = build_chat_provider(row.kind, await read_secret(ctx.session, row.secret_id), row.base_url)
        try:
            return await provider.validate()
        finally:
            await provider.aclose()

    return await _check(ctx, row, action)


@router.delete("/providers/{provider_id}")
async def delete_provider(provider_id: uuid.UUID, ctx: AdminCtx) -> Message:
    row = await ctx.repo.get(ProviderConfig, provider_id, label="Provider")
    ctx.audit("provider.deleted", "provider", row)
    await ctx.session.delete(row)
    await ctx.session.flush()
    await delete_secret(ctx.session, row.secret_id)
    await ctx.session.commit()
    return Message(message="Provider and its credential deleted.")


# Integrations


async def _integration_out(ctx: Context, row: Integration) -> IntegrationOut:
    result = IntegrationOut.model_validate(row)
    result.secret_hint = await secret_hint(ctx.session, row.secret_id)
    return result


def _destination(kind: str, config: dict[str, object]) -> str | None:
    value = config.get({"langfuse": "host", "mcp": "url"}.get(kind, ""))
    return str(value) if value else None


@router.get("/integrations")
async def list_integrations(ctx: ReadCtx) -> list[IntegrationOut]:
    rows = await ctx.session.scalars(ctx.repo.select(Integration).order_by(Integration.kind, Integration.name))
    return [await _integration_out(ctx, row) for row in rows]


@router.post("/integrations", status_code=201)
async def create_integration(body: IntegrationIn, ctx: AdminCtx) -> IntegrationOut:
    if url := _destination(body.kind, body.config):
        check_url(url)
    row = Integration(
        organization_id=ctx.org_id, name=body.name, kind=body.kind, config=body.config, enabled=body.enabled
    )
    if body.secret:
        row.secret_id = await store_secret(ctx.session, ctx.org_id, body.secret.get_secret_value())
    ctx.session.add(row)
    await _flush(ctx, "integration")
    ctx.audit("integration.created", "integration", row, kind=row.kind)
    await ctx.session.commit()
    return await _integration_out(ctx, row)


@router.patch("/integrations/{integration_id}")
async def update_integration(integration_id: uuid.UUID, body: IntegrationUpdate, ctx: AdminCtx) -> IntegrationOut:
    row = await ctx.repo.get(Integration, integration_id)
    if body.config is not None:
        config = check_config(row.kind, body.config)
        before, after = _destination(row.kind, row.config), _destination(row.kind, config)
        if after and after != before:
            check_url(after)
            if row.secret_id and body.secret is None:
                raise InvalidInputError("Enter the credential again when changing the URL.", code="credential_required")
        row.config = config
        row.status, row.status_message = ConnectionStatus.UNVERIFIED, None
    if body.name:
        row.name = body.name
    if body.enabled is not None:
        row.enabled = body.enabled
    if body.secret:
        row.secret_id = await store_secret(ctx.session, ctx.org_id, body.secret.get_secret_value(), row.secret_id)
    await _flush(ctx, "integration")
    ctx.audit("integration.updated", "integration", row, secret_changed=body.secret is not None)
    await ctx.session.commit()
    await ctx.session.refresh(row)
    return await _integration_out(ctx, row)


@router.post("/integrations/{integration_id}/validate", summary="Test the connection. For MCP, also sync its tools")
async def validate_integration(integration_id: uuid.UUID, ctx: AdminCtx) -> ValidationOut:
    row = await ctx.repo.get(Integration, integration_id)
    secret = await read_secret(ctx.session, row.secret_id)

    async def action() -> str:
        match row.kind:
            case IntegrationKind.LANGFUSE:
                return await LangfuseClient(row.config["public_key"], secret or "", row.config["host"]).validate()
            case IntegrationKind.GITHUB:
                return await GitHubClient(secret or "").validate(row.config.get("repository"))
            case IntegrationKind.MCP:
                row.discovered = await McpClient(row.config["url"], secret).discover()
                return f"Connected. {len(row.discovered['tools'])} tools discovered."
            case IntegrationKind.DEEPEVAL:
                if not deepeval.installed():
                    raise RuntimeError("DeepEval is not installed here. Build the backend with the deepeval extra.")
                return await deepeval.self_test()
            case IntegrationKind.RAGAS:
                if not ragas.installed():
                    raise RuntimeError("Ragas is not installed here. Build the backend with the ragas extra.")
                return await ragas.self_test()
            case _:
                return "Promptfoo import and export work on files, so there is nothing to connect."

    return await _check(ctx, row, action)


@router.delete("/integrations/{integration_id}")
async def delete_integration(integration_id: uuid.UUID, ctx: AdminCtx) -> Message:
    row = await ctx.repo.get(Integration, integration_id)
    ctx.audit("integration.deleted", "integration", row)
    await ctx.session.delete(row)
    await ctx.session.flush()
    await delete_secret(ctx.session, row.secret_id)
    await ctx.session.commit()
    return Message(message="Integration and its credential deleted.")


# MCP


async def _mcp(ctx: Context, integration_id: uuid.UUID) -> Integration:
    row = await ctx.repo.get(Integration, integration_id)
    if row.kind != IntegrationKind.MCP:
        raise InvalidInputError("That integration is not an MCP server.")
    return row


@router.post("/integrations/{integration_id}/mcp/import", status_code=201, summary="Import tools as simulated tools")
async def import_mcp_tools(integration_id: uuid.UUID, body: McpImport, ctx: WriteCtx) -> VersionOut:
    row = await _mcp(ctx, integration_id)
    project = await ctx.repo.get(Project, body.project_id)
    known = {tool["name"]: tool for tool in row.discovered.get("tools", [])}
    if missing := sorted(set(body.tools) - set(known)):
        raise InvalidInputError(f"Not found on the last sync: {', '.join(missing)}.")
    base = await ctx.repo.check(ProjectVersion, body.base_version_id, label="Version")
    if base and base.project_id != project.id:
        raise InvalidInputError("That version belongs to another project.")
    config = VersionConfig.model_validate(base.config if base else {})
    imported = [
        ToolDefinition(
            name=tool["name"],
            description=tool["description"],
            parameters=tool["parameters"],
            read_only=tool["read_only"],
            requires_approval=not tool["read_only"],
        )
        for tool in (known[name] for name in body.tools)
    ]
    names = {tool.name for tool in imported}
    config.tools = [tool for tool in config.tools if tool.name not in names] + imported
    version = ProjectVersion(
        organization_id=ctx.org_id,
        project_id=project.id,
        label=body.version_label,
        notes=f"Tools imported from {row.name}.",
        config=config.model_dump(mode="json"),
    )
    ctx.session.add(version)
    await _flush(ctx, "version of this project")
    ctx.audit("mcp.tools_imported", "project_version", version, server=row.name, tools=sorted(names))
    await ctx.session.commit()
    return VersionOut.model_validate(version)


@router.post("/integrations/{integration_id}/mcp/call", summary="Call one allowlisted, read-only tool")
async def call_mcp_tool(integration_id: uuid.UUID, body: McpCall, ctx: AdminCtx) -> dict[str, object]:
    row = await _mcp(ctx, integration_id)
    if not row.config.get("is_test_environment"):
        raise ForbiddenError("Mark this server as a test environment before calling its tools.")
    ctx.audit("mcp.tool_called", "integration", row, tool=body.tool)
    await ctx.session.commit()
    client = McpClient(row.config["url"], await read_secret(ctx.session, row.secret_id))
    try:
        return await client.call_tool(
            body.tool, body.arguments, known=row.discovered.get("tools", []), allowed=row.config["allowed_tools"]
        )
    except ProviderError as exc:
        raise InvalidInputError(str(exc), code="mcp_error") from exc


# Webhooks


@router.get("/webhooks")
async def list_webhooks(ctx: ReadCtx) -> list[WebhookOut]:
    rows = await ctx.session.scalars(ctx.repo.select(Webhook).order_by(Webhook.created_at))
    return [WebhookOut.model_validate(row) for row in rows]


@router.post("/webhooks", status_code=201)
async def create_webhook(body: WebhookIn, ctx: AdminCtx) -> WebhookCreated:
    check_url(body.url)
    secret = "whsec_" + secrets.token_urlsafe(32)
    row = Webhook(
        organization_id=ctx.org_id,
        secret_id=await store_secret(ctx.session, ctx.org_id, secret),
        **body.model_dump(),
    )
    ctx.session.add(row)
    await ctx.session.flush()
    ctx.audit("webhook.created", "webhook", row, events=row.events)
    await ctx.session.commit()
    return WebhookCreated(**WebhookOut.model_validate(row).model_dump(), signing_secret=secret)


@router.put("/webhooks/{webhook_id}")
async def update_webhook(webhook_id: uuid.UUID, body: WebhookIn, ctx: AdminCtx) -> WebhookOut:
    row = await ctx.repo.get(Webhook, webhook_id)
    check_url(body.url)
    for name, value in body.model_dump().items():
        setattr(row, name, value)
    ctx.audit("webhook.updated", "webhook", row)
    await ctx.session.commit()
    await ctx.session.refresh(row)
    return WebhookOut.model_validate(row)


@router.post("/webhooks/{webhook_id}/test", status_code=202, summary="Queue a sample event")
async def test_webhook(webhook_id: uuid.UUID, ctx: AdminCtx) -> Message:
    row = await ctx.repo.get(Webhook, webhook_id)
    if not row.enabled:
        raise ConflictError("Enable the webhook before testing it.")
    event = row.events[0]
    await queue_event(ctx.session, ctx.org_id, event, {"test": True}, only=row.id)
    return Message(message=f"Sample {event} event queued. Check the deliveries list.")


@router.get("/webhooks/{webhook_id}/deliveries")
async def list_deliveries(webhook_id: uuid.UUID, ctx: ReadCtx, paging: Paging) -> Page[DeliveryOut]:
    await ctx.repo.get(Webhook, webhook_id)
    rows, total = await ctx.repo.page(
        ctx.repo.select(WebhookDelivery, WebhookDelivery.webhook_id == webhook_id).order_by(
            WebhookDelivery.created_at.desc()
        ),
        paging.limit,
        paging.offset,
    )
    return Page(
        items=[DeliveryOut.model_validate(r) for r in rows], total=total, limit=paging.limit, offset=paging.offset
    )


@router.delete("/webhooks/{webhook_id}")
async def delete_webhook(webhook_id: uuid.UUID, ctx: AdminCtx) -> Message:
    row = await ctx.repo.get(Webhook, webhook_id)
    ctx.audit("webhook.deleted", "webhook", row)
    await ctx.session.delete(row)
    await ctx.session.flush()
    await delete_secret(ctx.session, row.secret_id)
    await ctx.session.commit()
    return Message(message="Webhook deleted.")
