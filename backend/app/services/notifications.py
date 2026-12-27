"""What happens after a run finishes: baseline comparison, webhooks, GitHub status and Langfuse export."""

import json
import uuid
from datetime import UTC, datetime
from typing import Any

import httpx2
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.core.security import sign_payload
from app.integrations.github import GitHubClient
from app.integrations.langfuse import DEFAULT_HOST, LangfuseClient
from app.models import EvaluationRun, Integration, Webhook, WebhookDelivery
from app.models.enums import ConnectionStatus, Decision, IntegrationKind, RunStatus
from app.providers.base import ProviderError
from app.services.comparisons import compare_with_project_baseline
from app.services.queue import enqueue_delivery
from app.services.secrets import read_secret
from app.utils.outbound import guarded_client

log = get_logger(__name__)
WEBHOOK_EVENTS = ("run.completed", "run.failed", "run.cancelled", "regression.detected")
MAX_DELIVERY_ATTEMPTS = 5


def run_payload(run: EvaluationRun) -> dict[str, Any]:
    return {
        "id": str(run.id),
        "name": run.name,
        "kind": run.kind,
        "status": run.status,
        "project_id": str(run.project_id),
        "environment": run.environment,
        "model": run.model,
        "score": run.score,
        "pass_rate": run.pass_rate,
        "cases": {
            "total": run.total_cases,
            "passed": run.passed_cases,
            "failed": run.failed_cases,
            "error": run.error_cases,
            "skipped": run.skipped_cases,
        },
        "gate_decision": run.gate_decision,
        "source": run.source,
        "url": f"{get_settings().public_url}/evaluations/{run.id}",
    }


async def queue_event(
    session: AsyncSession,
    organization_id: uuid.UUID,
    event: str,
    data: dict[str, Any],
    *,
    only: uuid.UUID | None = None,
) -> None:
    hooks = await session.scalars(
        select(Webhook).where(Webhook.organization_id == organization_id, Webhook.enabled.is_(True))
    )
    deliveries = [
        WebhookDelivery(
            organization_id=organization_id,
            webhook_id=hook.id,
            event=event,
            payload={"event": event, "created_at": datetime.now(UTC).isoformat(), "data": data},
        )
        for hook in hooks
        if event in hook.events and only in (None, hook.id)
    ]
    session.add_all(deliveries)
    await session.commit()
    for delivery in deliveries:
        await enqueue_delivery(delivery)


async def after_run(factory: async_sessionmaker[AsyncSession], run_id: uuid.UUID) -> None:
    """Each step is independent: one failing integration must not stop the others."""
    async with factory() as session:
        run = await session.get_one(EvaluationRun, run_id)
        regressed = False
        if run.status == RunStatus.COMPLETED:
            try:
                comparison = await compare_with_project_baseline(session, run)
                await session.commit()
                regressed = comparison is not None and comparison.decision == Decision.FAILED
                if comparison and regressed:
                    await queue_event(
                        session,
                        run.organization_id,
                        "regression.detected",
                        {
                            "comparison_id": str(comparison.id),
                            "decision": comparison.decision,
                            "explanation": comparison.explanation,
                            "url": f"{get_settings().public_url}/regressions/{comparison.id}",
                            "run": run_payload(run),
                        },
                    )
            except AppError as exc:
                await session.rollback()
                log.warning("auto_comparison_skipped", run_id=str(run_id), reason=exc.message)
        await session.refresh(run)
        await queue_event(session, run.organization_id, f"run.{run.status}", run_payload(run))
        await _notify_integrations(session, run, regressed)


async def _notify_integrations(session: AsyncSession, run: EvaluationRun, regressed: bool) -> None:
    integrations = list(
        await session.scalars(
            select(Integration).where(
                Integration.organization_id == run.organization_id,
                Integration.enabled.is_(True),
                Integration.kind.in_([IntegrationKind.GITHUB, IntegrationKind.LANGFUSE]),
            )
        )
    )
    for integration in integrations:
        try:
            secret = await read_secret(session, integration.secret_id)
            if not secret:
                continue
            if integration.kind == IntegrationKind.GITHUB:
                repository = run.source.get("repository")
                # The source comes from whoever started the run, so it cannot leave the configured repository.
                if not repository or integration.config.get("repository") not in (None, repository):
                    continue
                if not run.source.get("commit_sha"):
                    continue
                await GitHubClient(secret).report(run, regressed=regressed)
            elif run.status == RunStatus.COMPLETED:
                client = LangfuseClient(
                    integration.config["public_key"], secret, integration.config.get("host") or DEFAULT_HOST
                )
                count = await client.export_run(session, run)
                log.info("langfuse_exported", run_id=str(run.id), cases=count)
            integration.status, integration.status_message = ConnectionStatus.CONNECTED, None
        except (ProviderError, AppError) as exc:
            log.warning("integration_failed", kind=integration.kind, run_id=str(run.id), error=str(exc))
            integration.status, integration.status_message = ConnectionStatus.ERROR, str(exc)[:1000]
        integration.last_checked_at = datetime.now(UTC)
        await session.commit()


async def deliver(factory: async_sessionmaker[AsyncSession], delivery_id: uuid.UUID) -> bool:
    """Try one delivery. Returns True when no further attempt is needed.

    Receivers see the same X-AgentEval-Delivery id on every attempt, so they can ignore repeats.
    """
    async with factory() as session:
        delivery = await session.get(WebhookDelivery, delivery_id)
        if delivery is None or delivery.status == "delivered":
            return True
        webhook = await session.get_one(Webhook, delivery.webhook_id)
        secret = await read_secret(session, webhook.secret_id) or ""
        body = json.dumps(delivery.payload, separators=(",", ":")).encode()
        timestamp = str(int(datetime.now(UTC).timestamp()))
        delivery.attempts += 1
        delivery.error = None
        try:
            async with guarded_client(timeout=10) as client:
                response = await client.post(
                    webhook.url,
                    content=body,
                    headers={
                        "Content-Type": "application/json",
                        "User-Agent": "AgentEval-Webhook/1.0",
                        "X-AgentEval-Event": delivery.event,
                        "X-AgentEval-Delivery": str(delivery.id),
                        "X-AgentEval-Timestamp": timestamp,
                        "X-AgentEval-Signature": f"sha256={sign_payload(secret, timestamp, body)}",
                    },
                )
            delivery.response_status = response.status_code
            if response.is_success:
                delivery.status = "delivered"
                delivery.delivered_at = datetime.now(UTC)
            else:
                delivery.error = f"The endpoint answered {response.status_code}."
        except AppError as exc:
            # Blocked destinations stay blocked, so there is nothing to retry.
            delivery.error, delivery.status = exc.message, "failed"
        except httpx2.HTTPError as exc:
            delivery.error = f"{type(exc).__name__}: {exc}"[:500]
        if delivery.status == "pending" and delivery.attempts >= MAX_DELIVERY_ATTEMPTS:
            delivery.status = "failed"
        await session.commit()
        return delivery.status != "pending"
