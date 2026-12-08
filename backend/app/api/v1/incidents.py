from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.db.dependencies import get_db
from app.models.incident import Incident
from app.models.project import Project
from app.models.user import User
from app.schemas.incident import IncidentRead


router = APIRouter(
    prefix="/projects",
    tags=["Incidents"],
)


@router.get(
    "/{project_id}/incidents",
    response_model=list[IncidentRead],
    status_code=status.HTTP_200_OK,
)
def list_project_incidents(
    project_id: UUID,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # Verify that the project belongs to the logged-in user.
    project = db.scalar(
        select(Project).where(
            Project.id == project_id,
            Project.owner_id == current_user.id,
        )
    )

    if project is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Project not found",
        )

    statement = (
        select(Incident)
        .where(Incident.project_id == project.id)
        .order_by(Incident.detected_at.desc())
    )

    incidents = db.scalars(statement).all()

    return incidents