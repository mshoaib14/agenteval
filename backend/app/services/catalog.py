from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.evaluation.registry import all_metrics
from app.models import MetricDefinition


async def sync_metric_definitions(session: AsyncSession) -> None:
    """Mirror the code registry into metric_definitions. Safe to run from several processes at once."""
    for spec in all_metrics().values():
        values = {
            "name": spec.name,
            "category": spec.category,
            "methods": [method.value for method in spec.methods],
            "version": spec.version,
            "description": spec.description,
            "requirements": spec.requirements,
            "limitations": spec.limitations,
        }
        await session.execute(
            insert(MetricDefinition)
            .values(key=spec.key, **values)
            .on_conflict_do_update(index_elements=[MetricDefinition.key], set_=values)
        )
    await session.commit()
