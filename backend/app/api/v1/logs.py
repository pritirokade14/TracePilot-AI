
import hashlib
from pathlib import Path
from uuid import UUID

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.db.dependencies import get_db
from app.models.log import Log
from app.models.project import Project
from app.models.upload_batch import UploadBatch
from app.models.user import User
from app.schemas.log import LogUploadResponse
from app.services.incident_detector import detect_incidents
from app.services.log_parser import parse_log_content


router = APIRouter(
    prefix="/projects",
    tags=["Logs"],
)

MAX_FILE_SIZE = 5 * 1024 * 1024
ALLOWED_EXTENSIONS = {".log", ".txt", ".json"}


@router.post(
    "/{project_id}/logs/upload",
    response_model=LogUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_logs(
    project_id: UUID,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    # 1. Verify project ownership.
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

    # 2. Validate file extension.
    filename = Path(file.filename or "").name
    extension = Path(filename).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .log, .txt, and .json files are supported",
        )

    # 3. Read at most 5 MB plus one byte.
    content_bytes = await file.read(MAX_FILE_SIZE + 1)

    if len(content_bytes) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="File exceeds the 5 MB upload limit",
        )

    if not content_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty",
        )

    # Calculate a SHA-256 fingerprint of the original file.
    content_hash = hashlib.sha256(content_bytes).hexdigest()

    # Check whether this project already contains this upload.
    existing_upload = db.scalar(
        select(UploadBatch.id).where(
            UploadBatch.project_id == project.id,
            UploadBatch.content_hash == content_hash,
        )
    )

    if existing_upload is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This file has already been uploaded to this project",
        )

    # 4. Decode UTF-8.
    try:
        content = content_bytes.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File must contain valid UTF-8 text",
        )

    # 5. Parse logs.
    try:
        parsed_logs, rejected_lines, total_lines = parse_log_content(
            content,
            extension,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        )

    if not parsed_logs:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={
                "message": "No valid log entries found",
                "rejected_count": len(rejected_lines),
                "rejected_lines": rejected_lines,
            },
        )
    # Prepare the upload batch record.
    # Prepare the upload batch record.
    upload_batch = UploadBatch(
        project_id=project.id,
        filename=filename,
        content_hash=content_hash,
    )

    # Insert the batch first.
    # The database unique constraint handles concurrent duplicate uploads.
    db.add(upload_batch)

    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This file has already been uploaded to this project",
        )
    # 6. Prepare database records.
    log_records = [
        Log(
            project_id=project.id,
            timestamp=entry.timestamp,
            level=entry.level,
            service_name=entry.service_name,
            message=entry.message,
            source=filename,
        )
        for entry in parsed_logs
    ]

    try:
        # 7. Add logs and flush to obtain database IDs.
        db.add_all(log_records)
        db.flush()

        # 8. Detect incidents using new and nearby unassociated logs.
        detected_incidents = detect_incidents(
            db=db,
            project_id=project.id,
            new_logs=log_records,
        )

        # 9. Commit logs, incidents, and associations together.
        db.commit()

        # 10. Refresh records for the API response.
        for record in log_records:
            db.refresh(record)

        for incident in detected_incidents:
            db.refresh(incident)

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Could not save logs and process incident detection",
        )

    # 11. Return upload statistics and detected incidents.
    return LogUploadResponse(
        filename=filename,
        total_lines=total_lines,
        parsed_count=len(log_records),
        rejected_count=len(rejected_lines),
        logs=log_records,
        incidents=detected_incidents,
        rejected_lines=rejected_lines,
    )
