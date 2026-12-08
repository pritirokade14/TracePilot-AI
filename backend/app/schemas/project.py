
from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=150)
    description: str | None = None
    github_repo_url: str | None = Field(default=None, max_length=500)


class ProjectRead(BaseModel):
    id: UUID
    owner_id: UUID
    name: str
    description: str | None
    github_repo_url: str | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
