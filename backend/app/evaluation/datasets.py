"""Dataset snapshots: what a run actually reads."""

import hashlib
import json
import uuid
from collections.abc import AsyncIterator

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.exceptions import InvalidInputError
from app.models import Dataset, DatasetVersion, SnapshotCase, TestCase
from app.schemas.cases import CasePayload

_BATCH = 200


def payload_of(case: TestCase) -> CasePayload:
    return CasePayload(
        name=case.name,
        input=case.input,
        expected_output=case.expected_output,
        reference_answer=case.reference_answer,
        context=case.context,
        expected_documents=case.expected_documents,
        expected_tool_calls=case.expected_tool_calls,
        criteria=case.criteria,
        metadata=case.case_metadata,
        tags=case.tags,
    )


def content_hash(cases: list[tuple[str, CasePayload]]) -> str:
    digest = hashlib.sha256()
    for key, payload in cases:
        digest.update(key.encode())
        digest.update(json.dumps(payload.model_dump(mode="json"), sort_keys=True).encode())
    return digest.hexdigest()


async def snapshot_dataset(session: AsyncSession, dataset: Dataset) -> DatasetVersion:
    """Freeze the dataset's current cases, reusing the existing version when nothing changed."""
    # Locks the dataset row, so two runs started together agree on the version number.
    await session.execute(select(Dataset.id).where(Dataset.id == dataset.id).with_for_update())
    rows = await session.scalars(
        select(TestCase).where(TestCase.dataset_id == dataset.id).order_by(TestCase.position, TestCase.id)
    )
    cases = [(str(case.id), payload_of(case)) for case in rows]
    if not cases:
        raise InvalidInputError(f'"{dataset.name}" has no test cases. Add at least one before running.')
    digest = content_hash(cases)
    existing = await session.scalar(
        select(DatasetVersion).where(DatasetVersion.dataset_id == dataset.id, DatasetVersion.content_hash == digest)
    )
    if existing:
        return existing
    latest = await session.scalar(
        select(func.max(DatasetVersion.number)).where(DatasetVersion.dataset_id == dataset.id)
    )
    return await create_snapshot(
        session, dataset.organization_id, dataset.name, cases, dataset_id=dataset.id, number=(latest or 0) + 1
    )


async def create_snapshot(
    session: AsyncSession,
    organization_id: uuid.UUID,
    name: str,
    cases: list[tuple[str, CasePayload]],
    *,
    dataset_id: uuid.UUID | None = None,
    number: int = 1,
) -> DatasetVersion:
    version = DatasetVersion(
        organization_id=organization_id,
        dataset_id=dataset_id,
        dataset_name=name,
        number=number,
        content_hash=content_hash(cases),
        case_count=len(cases),
    )
    session.add(version)
    await session.flush()
    session.add_all(
        SnapshotCase(
            dataset_version_id=version.id,
            position=position,
            case_key=key,
            payload=payload.model_dump(mode="json"),
        )
        for position, (key, payload) in enumerate(cases, start=1)
    )
    await session.flush()
    return version


async def iterate_cases(
    factory: async_sessionmaker[AsyncSession], version_id: uuid.UUID, done: set[int]
) -> AsyncIterator[SnapshotCase]:
    """Stream cases in order, a batch at a time, skipping positions that already have results."""
    last = 0
    while True:
        async with factory() as session:
            batch = list(
                await session.scalars(
                    select(SnapshotCase)
                    .where(SnapshotCase.dataset_version_id == version_id, SnapshotCase.position > last)
                    .order_by(SnapshotCase.position)
                    .limit(_BATCH)
                )
            )
        for case in batch:
            if case.position not in done:
                yield case
        if len(batch) < _BATCH:
            return
        last = batch[-1].position
