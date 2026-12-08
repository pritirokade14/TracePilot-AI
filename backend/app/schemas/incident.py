from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class IncidentRead(BaseModel):
    id: UUID
    project_id: UUID
    title: str
    description: str | None
    severity: str
    status: str
    detected_at: datetime
    resolved_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)