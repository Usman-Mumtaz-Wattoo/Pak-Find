"""Write audit trail entries in the caller's transaction (audit M-7)."""

from __future__ import annotations

import json

from typing import Any, Optional
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditLog
from app.models.user import User


def _json_safe(value: Any) -> Any:
    """UUIDs, datetimes etc. become strings so the JSONB column always accepts the details."""
    return json.loads(json.dumps(value, default=str))


def _role_of(actor: Optional[User]) -> str:
    if actor is None:
        return "system"
    names = {r.name for r in actor.roles}
    for role in ("admin", "seller", "buyer"):
        if role in names:
            return role
    return "user"


def record(
    db: AsyncSession,
    *,
    actor: Optional[User],
    action: str,
    entity_type: str,
    entity_id: Any = None,
    details: Optional[dict[str, Any]] = None,
    role: Optional[str] = None,
    request_id: Optional[str] = None,
) -> AuditLog:
    """Add an audit row; it is committed (or rolled back) with the surrounding change."""
    entry = AuditLog(
        actor_id=actor.id if actor else None,
        actor_role=role or _role_of(actor),
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        details=_json_safe(details or {}),
        request_id=request_id,
    )
    db.add(entry)
    return entry


def record_request(db: AsyncSession, request: Any, actor: Optional[User], action: str, entity_type: str, entity_id: Any = None, **details: Any) -> AuditLog:
    """Shortcut used by endpoints: carries the request id for log correlation."""
    request_id = getattr(getattr(request, "state", None), "request_id", None)
    return record(
        db, actor=actor, action=action, entity_type=entity_type, entity_id=entity_id, details=details, request_id=request_id
    )


async def list_entries(
    db: AsyncSession,
    *,
    entity_type: Optional[str] = None,
    entity_id: Optional[str] = None,
    action: Optional[str] = None,
    actor_id: Optional[UUID] = None,
    limit: int = 50,
    offset: int = 0,
) -> list[AuditLog]:
    stmt = select(AuditLog)
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if actor_id:
        stmt = stmt.where(AuditLog.actor_id == actor_id)
    stmt = stmt.order_by(AuditLog.created_at.desc(), AuditLog.id).limit(limit).offset(offset)
    return list((await db.execute(stmt)).scalars().all())
