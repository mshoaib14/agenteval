"""The only way request handlers read tenant-owned rows: every query filters on the organization."""

import uuid
from typing import Any

from sqlalchemy import ColumnElement, Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.interfaces import ORMOption

from app.core.exceptions import NotFoundError
from app.db.base import TenantModel


class TenantRepository:
    def __init__(self, session: AsyncSession, organization_id: uuid.UUID) -> None:
        self.session = session
        self.organization_id = organization_id

    def select[M: TenantModel](self, model: type[M], *where: ColumnElement[bool]) -> Select[M]:
        return select(model).where(model.organization_id == self.organization_id, *where)

    async def get[M: TenantModel](self, model: type[M], id_: uuid.UUID, *options: ORMOption, label: str = "") -> M:
        """Fetch one row. Another tenant's id gives the same 404 as an id that does not exist."""
        row = await self.session.scalar(self.select(model, model.id == id_).options(*options))
        if row is None:
            raise NotFoundError(f"{label or model.__name__} not found.")
        return row

    async def check[M: TenantModel](self, model: type[M], id_: uuid.UUID | None, *, label: str = "") -> M | None:
        """Validate an optional reference sent by a client."""
        return await self.get(model, id_, label=label) if id_ is not None else None

    async def page(self, statement: Select[Any], limit: int, offset: int) -> tuple[list[Any], int]:
        total = await self.session.scalar(select(func.count()).select_from(statement.order_by(None).subquery()))
        rows = await self.session.scalars(statement.limit(limit).offset(offset))
        return list(rows), total or 0
