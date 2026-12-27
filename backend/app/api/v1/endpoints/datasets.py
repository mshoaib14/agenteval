import json
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, File, Query, Response, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import Context, Paging, ReadCtx, WriteCtx
from app.core.exceptions import ConflictError, InvalidInputError, NotFoundError
from app.evaluation.datasets import payload_of, snapshot_dataset
from app.integrations import promptfoo
from app.models import Dataset, DatasetVersion, Project, SnapshotCase, TestCase
from app.schemas.cases import CasePayload
from app.schemas.common import Message, Page
from app.schemas.workspace import (
    CaseOut,
    DatasetCategory,
    DatasetIn,
    DatasetOut,
    DatasetUpdate,
    DatasetVersionOut,
    ExampleDataset,
    ExampleImport,
    ImportIssue,
    ImportReport,
)
from app.services.examples import EXAMPLES
from app.services.imports import parse_cases

router = APIRouter(prefix="/datasets", tags=["Datasets"])
MAX_UPLOAD_BYTES = 8 * 1024 * 1024


def _columns(payload: CasePayload) -> dict[str, object]:
    data = payload.model_dump(mode="json")
    data["case_metadata"] = data.pop("metadata")
    return data


def _case_out(case: TestCase) -> CaseOut:
    return CaseOut(
        **payload_of(case).model_dump(mode="json"), id=case.id, position=case.position, updated_at=case.updated_at
    )


async def _counts(ctx: Context, ids: list[uuid.UUID]) -> dict[uuid.UUID, int]:
    rows = await ctx.session.execute(
        select(TestCase.dataset_id, func.count()).where(TestCase.dataset_id.in_(ids)).group_by(TestCase.dataset_id)
    )
    return {dataset_id: count for dataset_id, count in rows.all()}


async def _out(ctx: Context, dataset: Dataset) -> DatasetOut:
    result = DatasetOut.model_validate(dataset)
    result.case_count = (await _counts(ctx, [dataset.id])).get(dataset.id, 0)
    return result


async def _add_cases(ctx: Context, dataset: Dataset, cases: list[CasePayload]) -> list[TestCase]:
    last = await ctx.session.scalar(select(func.max(TestCase.position)).where(TestCase.dataset_id == dataset.id))
    rows = [
        TestCase(organization_id=ctx.org_id, dataset_id=dataset.id, position=(last or 0) + index, **_columns(case))
        for index, case in enumerate(cases, start=1)
    ]
    ctx.session.add_all(rows)
    dataset.updated_at = func.now()
    await ctx.session.flush()
    return rows


async def _create(ctx: Context, body: DatasetIn) -> Dataset:
    await ctx.repo.check(Project, body.project_id)
    dataset = Dataset(organization_id=ctx.org_id, **body.model_dump())
    ctx.session.add(dataset)
    try:
        await ctx.session.flush()
    except IntegrityError as exc:
        raise ConflictError(f'A dataset named "{body.name}" already exists.') from exc
    return dataset


@router.get("")
async def list_datasets(
    ctx: ReadCtx,
    paging: Paging,
    search: Annotated[str | None, Query(max_length=160)] = None,
    project_id: uuid.UUID | None = None,
    category: DatasetCategory | None = None,
) -> Page[DatasetOut]:
    statement = ctx.repo.select(Dataset).order_by(Dataset.updated_at.desc())
    if search:
        statement = statement.where(
            or_(
                Dataset.name.icontains(search, autoescape=True),
                Dataset.description.icontains(search, autoescape=True),
                Dataset.tags.contains([search]),
            )
        )
    if project_id:
        statement = statement.where(Dataset.project_id == project_id)
    if category:
        statement = statement.where(Dataset.category == category)
    rows, total = await ctx.repo.page(statement, paging.limit, paging.offset)
    counts = await _counts(ctx, [row.id for row in rows])
    items = [DatasetOut.model_validate(row) for row in rows]
    for item in items:
        item.case_count = counts.get(item.id, 0)
    return Page(items=items, total=total, limit=paging.limit, offset=paging.offset)


@router.post("", status_code=201)
async def create_dataset(body: DatasetIn, ctx: WriteCtx) -> DatasetOut:
    dataset = await _create(ctx, body)
    ctx.audit("dataset.created", "dataset", dataset)
    await ctx.session.commit()
    return await _out(ctx, dataset)


@router.get("/examples", summary="Example datasets bundled with AgentEval")
async def list_examples(ctx: ReadCtx) -> list[ExampleDataset]:
    return [
        ExampleDataset(
            key=key, name=item.name, description=item.description, category=item.category, case_count=len(item.cases)
        )
        for key, item in EXAMPLES.items()
    ]


@router.post("/examples", status_code=201)
async def add_example(body: ExampleImport, ctx: WriteCtx) -> DatasetOut:
    example = EXAMPLES.get(body.key)
    if example is None:
        raise NotFoundError("No example dataset has that key.")
    dataset = await _create(
        ctx,
        DatasetIn(
            name=example.name,
            description=example.description,
            category=example.category,
            project_id=body.project_id,
            tags=["example"],
        ),
    )
    await _add_cases(ctx, dataset, example.cases)
    ctx.audit("dataset.created", "dataset", dataset, example=body.key)
    await ctx.session.commit()
    return await _out(ctx, dataset)


@router.get("/{dataset_id}")
async def get_dataset(dataset_id: uuid.UUID, ctx: ReadCtx) -> DatasetOut:
    return await _out(ctx, await ctx.repo.get(Dataset, dataset_id))


@router.patch("/{dataset_id}")
async def update_dataset(dataset_id: uuid.UUID, body: DatasetUpdate, ctx: WriteCtx) -> DatasetOut:
    dataset = await ctx.repo.get(Dataset, dataset_id)
    changes = body.model_dump(exclude_unset=True)
    await ctx.repo.check(Project, body.project_id)
    for name, value in changes.items():
        if value is not None or name == "project_id":
            setattr(dataset, name, value)
    try:
        await ctx.session.flush()
    except IntegrityError as exc:
        raise ConflictError(f'A dataset named "{body.name}" already exists.') from exc
    ctx.audit("dataset.updated", "dataset", dataset, fields=sorted(changes))
    await ctx.session.commit()
    await ctx.session.refresh(dataset)
    return await _out(ctx, dataset)


@router.delete("/{dataset_id}", summary="Delete a dataset. Runs keep their snapshots")
async def delete_dataset(dataset_id: uuid.UUID, ctx: WriteCtx) -> Message:
    dataset = await ctx.repo.get(Dataset, dataset_id)
    ctx.audit("dataset.deleted", "dataset", dataset)
    await ctx.session.delete(dataset)
    await ctx.session.commit()
    return Message(message="Dataset deleted.")


@router.post("/{dataset_id}/duplicate", status_code=201)
async def duplicate_dataset(dataset_id: uuid.UUID, ctx: WriteCtx) -> DatasetOut:
    source = await ctx.repo.get(Dataset, dataset_id)
    taken = set(
        await ctx.session.scalars(
            select(Dataset.name).where(
                Dataset.organization_id == ctx.org_id, Dataset.name.startswith(source.name[:140], autoescape=True)
            )
        )
    )
    number = 1
    while (name := f"{source.name[:140]} (copy{'' if number == 1 else f' {number}'})") in taken:
        number += 1
    copy = await _create(
        ctx,
        DatasetIn.model_validate(
            {
                "name": name,
                "description": source.description,
                "project_id": source.project_id,
                "category": source.category,
                "tags": source.tags,
            }
        ),
    )
    cases = await ctx.session.scalars(
        select(TestCase).where(TestCase.dataset_id == source.id).order_by(TestCase.position)
    )
    await _add_cases(ctx, copy, [payload_of(case) for case in cases])
    ctx.audit("dataset.duplicated", "dataset", copy, source=source.name)
    await ctx.session.commit()
    return await _out(ctx, copy)


@router.get("/{dataset_id}/cases")
async def list_cases(
    dataset_id: uuid.UUID,
    ctx: ReadCtx,
    paging: Paging,
    search: Annotated[str | None, Query(max_length=200)] = None,
    tag: Annotated[str | None, Query(max_length=40)] = None,
) -> Page[CaseOut]:
    await ctx.repo.get(Dataset, dataset_id)
    statement = ctx.repo.select(TestCase, TestCase.dataset_id == dataset_id).order_by(TestCase.position)
    if search:
        statement = statement.where(
            or_(
                TestCase.input.icontains(search, autoescape=True),
                TestCase.name.icontains(search, autoescape=True),
                TestCase.expected_output.icontains(search, autoescape=True),
            )
        )
    if tag:
        statement = statement.where(TestCase.tags.contains([tag]))
    rows, total = await ctx.repo.page(statement, paging.limit, paging.offset)
    return Page(items=[_case_out(row) for row in rows], total=total, limit=paging.limit, offset=paging.offset)


@router.get("/{dataset_id}/tags")
async def list_case_tags(dataset_id: uuid.UUID, ctx: ReadCtx) -> list[str]:
    await ctx.repo.get(Dataset, dataset_id)
    rows = await ctx.session.scalars(
        select(func.jsonb_array_elements_text(TestCase.tags).label("tag"))
        .where(TestCase.dataset_id == dataset_id)
        .distinct()
        .order_by("tag")
    )
    return list(rows)


@router.post("/{dataset_id}/cases", status_code=201)
async def create_case(dataset_id: uuid.UUID, body: CasePayload, ctx: WriteCtx) -> CaseOut:
    dataset = await ctx.repo.get(Dataset, dataset_id)
    row = (await _add_cases(ctx, dataset, [body]))[0]
    ctx.audit("test_case.created", "test_case", row, dataset=dataset.name)
    await ctx.session.commit()
    await ctx.session.refresh(row)
    return _case_out(row)


@router.put("/{dataset_id}/cases/{case_id}")
async def update_case(dataset_id: uuid.UUID, case_id: uuid.UUID, body: CasePayload, ctx: WriteCtx) -> CaseOut:
    case = await _case(ctx, dataset_id, case_id)
    for name, value in _columns(body).items():
        setattr(case, name, value)
    ctx.audit("test_case.updated", "test_case", case, dataset_id=str(dataset_id))
    await ctx.session.commit()
    await ctx.session.refresh(case)
    return _case_out(case)


@router.delete("/{dataset_id}/cases/{case_id}")
async def delete_case(dataset_id: uuid.UUID, case_id: uuid.UUID, ctx: WriteCtx) -> Message:
    case = await _case(ctx, dataset_id, case_id)
    ctx.audit("test_case.deleted", "test_case", case, dataset_id=str(dataset_id))
    await ctx.session.delete(case)
    await ctx.session.commit()
    return Message(message="Test case deleted.")


async def _case(ctx: Context, dataset_id: uuid.UUID, case_id: uuid.UUID) -> TestCase:
    case = await ctx.repo.get(TestCase, case_id, label="Test case")
    if case.dataset_id != dataset_id:
        raise NotFoundError("Test case not found.")
    return case


@router.post("/{dataset_id}/import", summary="Validate or import a JSON, JSONL or Promptfoo YAML file")
async def import_cases(
    dataset_id: uuid.UUID,
    ctx: WriteCtx,
    file: Annotated[UploadFile, File()],
    dry_run: Annotated[bool, Query(description="Validate and preview without saving")] = False,
    skip_invalid: Annotated[bool, Query(description="Import the valid cases and leave out the rest")] = False,
) -> ImportReport:
    dataset = await ctx.repo.get(Dataset, dataset_id)
    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise InvalidInputError("The file is larger than 8 MB.")
    name = (file.filename or "").lower()
    warnings: list[str] = []
    issues: list[ImportIssue] = []
    if name.endswith((".yaml", ".yml")):
        cases, warnings = promptfoo.import_config(raw.decode("utf-8", errors="replace"))
    elif name.endswith((".json", ".jsonl", ".ndjson")):
        cases, issues = parse_cases(raw, "json" if name.endswith(".json") else "jsonl")
    else:
        raise InvalidInputError("Upload a .json, .jsonl or Promptfoo .yaml file.")
    report = ImportReport(valid=len(cases), issues=issues, warnings=warnings[:100], preview=cases[:5])
    if dry_run:
        return report
    if issues and not skip_invalid:
        raise InvalidInputError(
            "Some cases are invalid, so nothing was imported.",
            code="import_invalid",
            details=[issue.model_dump() for issue in issues],
        )
    await _add_cases(ctx, dataset, cases)
    ctx.audit("dataset.imported", "dataset", dataset, cases=len(cases))
    await ctx.session.commit()
    report.imported = len(cases)
    return report


@router.get("/{dataset_id}/export", response_class=Response)
async def export_dataset(
    dataset_id: uuid.UUID, ctx: ReadCtx, format: Literal["json", "jsonl", "promptfoo"] = "json"
) -> Response:
    dataset = await ctx.repo.get(Dataset, dataset_id)
    rows = await ctx.session.scalars(
        select(TestCase).where(TestCase.dataset_id == dataset.id).order_by(TestCase.position)
    )
    cases = [payload_of(row) for row in rows]
    records = [case.model_dump(mode="json", exclude_defaults=True) for case in cases]
    if format == "promptfoo":
        body, media, extension = promptfoo.export_config(dataset.name, cases), "application/yaml", "promptfoo.yaml"
    elif format == "jsonl":
        body = "\n".join(json.dumps(record, ensure_ascii=False) for record in records)
        media, extension = "application/x-ndjson", "jsonl"
    else:
        body = json.dumps({"name": dataset.name, "cases": records}, ensure_ascii=False, indent=2)
        media, extension = "application/json", "json"
    return Response(
        body,
        media_type=media,
        headers={"Content-Disposition": f'attachment; filename="dataset-{dataset.id.hex[:8]}.{extension}"'},
    )


@router.get("/{dataset_id}/versions")
async def list_dataset_versions(dataset_id: uuid.UUID, ctx: ReadCtx) -> list[DatasetVersionOut]:
    await ctx.repo.get(Dataset, dataset_id)
    rows = await ctx.session.scalars(
        ctx.repo.select(DatasetVersion, DatasetVersion.dataset_id == dataset_id).order_by(DatasetVersion.number.desc())
    )
    return [DatasetVersionOut.model_validate(row) for row in rows]


@router.post("/{dataset_id}/versions", status_code=201, summary="Take a snapshot now")
async def create_dataset_version(dataset_id: uuid.UUID, ctx: WriteCtx) -> DatasetVersionOut:
    version = await snapshot_dataset(ctx.session, await ctx.repo.get(Dataset, dataset_id))
    await ctx.session.commit()
    return DatasetVersionOut.model_validate(version)


@router.get("/versions/{version_id}/cases", summary="Cases frozen in a snapshot")
async def list_snapshot_cases(version_id: uuid.UUID, ctx: ReadCtx, paging: Paging) -> Page[CasePayload]:
    version = await ctx.repo.get(DatasetVersion, version_id, label="Dataset version")
    rows = await ctx.session.scalars(
        select(SnapshotCase)
        .where(SnapshotCase.dataset_version_id == version.id)
        .order_by(SnapshotCase.position)
        .limit(paging.limit)
        .offset(paging.offset)
    )
    return Page(
        items=[CasePayload.model_validate(row.payload) for row in rows],
        total=version.case_count,
        limit=paging.limit,
        offset=paging.offset,
    )
