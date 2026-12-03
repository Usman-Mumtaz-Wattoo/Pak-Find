"""Admin account-management and audit schemas."""

from datetime import datetime
from typing import Any, Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class UserStatusUpdate(BaseModel):
    status: Literal["active", "suspended"]
    reason: str = Field(..., min_length=10, max_length=1000)


class UserStatusResponse(BaseModel):
    id: UUID
    account_status: str


class AuditLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    actor_id: Optional[UUID] = None
    actor_role: str
    action: str
    entity_type: str
    entity_id: Optional[str] = None
    details: Dict[str, Any]
    request_id: Optional[str] = None
    created_at: datetime


class ReasonRequest(BaseModel):
    """Any admin action that needs a written justification."""

    reason: str = Field(..., min_length=10, max_length=1000)


class AdminUserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    full_name: str
    phone_number: Optional[str] = None
    account_status: str
    is_email_verified: bool
    roles: List[str] = []
    created_at: Optional[datetime] = None
