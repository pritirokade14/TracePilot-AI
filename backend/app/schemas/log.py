from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.schemas.incident import IncidentRead


class ParsedLog(BaseModel):
    timestamp: datetime
    level: str = Field(min_length=1, max_length=20)
    service_name: str | None = Field(default=None, max_length=150)
    message: str = Field(min_length=1)


class LogRead(BaseModel):
    id: UUID
    project_id: UUID
    incident_id: UUID | None
    timestamp: datetime
    level: str
    service_name: str | None
    message: str
    source: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LogUploadResponse(BaseModel):
    filename: str
    total_lines: int
    parsed_count: int
    rejected_count: int
    logs: list[LogRead]
    incidents: list[IncidentRead]
    rejected_lines: list[dict]