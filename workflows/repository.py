from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from shared.contracts import WorkflowResponse, WorkflowStatus
from shared.errors import WorkflowNotFoundError
from workflows.models import Base, WorkflowRow


# ============== INPUT VALIDATION FUNCTIONS ==============

def validate_limit(limit: int, max_limit: int = 100) -> int:
    """Validate query limit parameter"""
    if not isinstance(limit, int):
        try:
            limit = int(limit)
        except (ValueError, TypeError):
            raise ValueError(f"Limit must be an integer")
    if limit < 1 or limit > max_limit:
        raise ValueError(f"Limit must be between 1 and {max_limit}")
    return limit


def validate_correlation_id(correlation_id: str) -> str:
    """Validate correlation ID format"""
    if not correlation_id or not isinstance(correlation_id, str):
        raise ValueError("Correlation ID must be a non-empty string")
    if len(correlation_id) > 100:
        raise ValueError("Correlation ID must be 100 characters or less")
    # Allow alphanumeric, hyphens, and underscores
    if not re.match(r'^[a-zA-Z0-9\-_]+$', correlation_id):
        raise ValueError("Correlation ID contains invalid characters")
    return correlation_id


@dataclass
class WorkflowEntity:
    workflow_id: str
    correlation_id: str
    status: WorkflowStatus
    payload: dict
    approval_token: str | None
    reason: str | None
    created_at: datetime
    updated_at: datetime

    def to_response(self) -> WorkflowResponse:
        return WorkflowResponse(
            workflow_id=self.workflow_id,
            correlation_id=self.correlation_id,
            status=self.status,
            payload=self.payload,
            approval_token=self.approval_token,
            reason=self.reason,
            created_at=self.created_at,
            updated_at=self.updated_at,
        )


class InMemoryWorkflowRepository:
    def __init__(self) -> None:
        self._items: dict[str, WorkflowEntity] = {}

    async def init(self) -> None:
        return

    async def create(self, correlation_id: str, payload: dict) -> WorkflowEntity:
        """Create a new workflow with validation"""
        correlation_id = validate_correlation_id(correlation_id)
        
        now = datetime.now(timezone.utc)
        entity = WorkflowEntity(
            workflow_id=str(uuid.uuid4()),
            correlation_id=correlation_id,
            status=WorkflowStatus.CREATED,
            payload=payload,
            approval_token=None,
            reason=None,
            created_at=now,
            updated_at=now,
        )
        self._items[entity.workflow_id] = entity
        return entity

    async def get(self, workflow_id: str) -> WorkflowEntity:
        entity = self._items.get(workflow_id)
        if not entity:
            raise WorkflowNotFoundError(f"workflow not found: {workflow_id}")
        return entity

    async def list(
        self,
        status: WorkflowStatus | None = None,
        limit: int = 50,
    ) -> list[WorkflowEntity]:
        """List workflows with validated limit"""
        limit = validate_limit(limit, max_limit=100)
        
        items = list(self._items.values())
        if status:
            items = [item for item in items if item.status == status]
        items.sort(key=lambda x: x.updated_at, reverse=True)
        return items[:limit]

    async def update(
        self,
        workflow_id: str,
        *,
        status: WorkflowStatus,
        payload: dict | None = None,
        approval_token: str | None = None,
        reason: str | None = None,
    ) -> WorkflowEntity:
        current = await self.get(workflow_id)
        now = datetime.now(timezone.utc)
        merged_payload = current.payload if payload is None else payload
        updated = WorkflowEntity(
            workflow_id=current.workflow_id,
            correlation_id=current.correlation_id,
            status=status,
            payload=merged_payload,
            approval_token=approval_token,
            reason=reason,
            created_at=current.created_at,
            updated_at=now,
        )
        self._items[workflow_id] = updated
        return updated


class SQLWorkflowRepository:
    def __init__(self, database_url: str) -> None:
        self._engine = create_async_engine(database_url, future=True)
        self._session_factory = async_sessionmaker(self._engine, expire_on_commit=False)

    async def init(self) -> None:
        async with self._engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def create(self, correlation_id: str, payload: dict) -> WorkflowEntity:
        workflow_id = str(uuid.uuid4())
        now = datetime.now(timezone.utc)
        row = WorkflowRow(
            workflow_id=workflow_id,
            correlation_id=correlation_id,
            status=WorkflowStatus.CREATED.value,
            payload=payload,
            approval_token=None,
            reason=None,
            created_at=now,
            updated_at=now,
        )
        async with self._session_factory() as session:
            session.add(row)
            await session.commit()
            await session.refresh(row)  # Ensure data is persisted
            return self._to_entity(row)  # Use the row directly instead of calling get()

    async def get(self, workflow_id: str) -> WorkflowEntity:
        async with self._session_factory() as session:
            row = await session.get(WorkflowRow, workflow_id)
            if row is None:
                raise WorkflowNotFoundError(f"workflow not found: {workflow_id}")
            return self._to_entity(row)

    async def list(
        self,
        status: WorkflowStatus | None = None,
        limit: int = 50,
    ) -> list[WorkflowEntity]:
        """List workflows from database with validated limit"""
        limit = validate_limit(limit, max_limit=100)
        
        async with self._session_factory() as session:
            query = select(WorkflowRow)
            if status:
                query = query.where(WorkflowRow.status == status.value)
            query = query.order_by(WorkflowRow.updated_at.desc()).limit(limit)
            result = await session.execute(query)
            rows = result.scalars().all()
            return [self._to_entity(row) for row in rows]

    async def update(
        self,
        workflow_id: str,
        *,
        status: WorkflowStatus,
        payload: dict | None = None,
        approval_token: str | None = None,
        reason: str | None = None,
    ) -> WorkflowEntity:
        async with self._session_factory() as session:
            row = await session.get(WorkflowRow, workflow_id)
            if row is None:
                raise WorkflowNotFoundError(f"workflow not found: {workflow_id}")
            row.status = status.value
            if payload is not None:
                row.payload = payload
            row.approval_token = approval_token
            row.reason = reason
            row.updated_at = datetime.now(timezone.utc)
            await session.commit()
            await session.refresh(row)
            return self._to_entity(row)

    @staticmethod
    def _to_entity(row: WorkflowRow) -> WorkflowEntity:
        return WorkflowEntity(
            workflow_id=row.workflow_id,
            correlation_id=row.correlation_id,
            status=WorkflowStatus(row.status),
            payload=row.payload,
            approval_token=row.approval_token,
            reason=row.reason,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )
