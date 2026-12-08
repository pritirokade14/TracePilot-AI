
from pathlib import Path
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

from app.db.base import Base
from app.db.dependencies import get_db
from app.main import app
from app.models import Incident, Log, Project, UploadBatch, User
from app.api.dependencies import get_current_user


@pytest.fixture
def api_context():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
    )

    Base.metadata.create_all(bind=engine)

    db = TestingSessionLocal()

    owner = User(
        email="owner@example.com",
        full_name="Project Owner",
        hashed_password="test-hash",
    )

    another_user = User(
        email="another@example.com",
        full_name="Another User",
        hashed_password="test-hash",
    )

    db.add_all([owner, another_user])
    db.flush()

    project = Project(
        owner_id=owner.id,
        name="API Test Project",
        description="Project for API tests",
    )

    db.add(project)
    db.commit()

    auth_state = {"user": owner}

    def override_get_db():
        yield db

    def override_get_current_user():
        return auth_state["user"]

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_current_user] = override_get_current_user

    client = TestClient(app)

    yield {
        "client": client,
        "db": db,
        "owner": owner,
        "another_user": another_user,
        "project": project,
        "auth_state": auth_state,
    }

    client.close()
    app.dependency_overrides.clear()
    db.close()
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def test_duplicate_upload_returns_conflict(api_context):
    client = api_context["client"]
    project = api_context["project"]

    content = (
        b"2026-11-20T14:00:00Z INFO api-test-service Application started\n"
        b"2026-11-20T14:01:00Z INFO api-test-service Health check passed\n"
    )

    url = f"/api/v1/projects/{project.id}/logs/upload"

    first_response = client.post(
        url,
        files={"file": ("sample.log", content, "text/plain")},
    )

    assert first_response.status_code == 201
    assert first_response.json()["parsed_count"] == 2

    second_response = client.post(
        url,
        files={"file": ("sample.log", content, "text/plain")},
    )

    assert second_response.status_code == 409
    assert second_response.json()["detail"] == (
        "This file has already been uploaded to this project"
    )

    db = api_context["db"]

    assert db.query(UploadBatch).count() == 1
    assert db.query(Log).count() == 2


def test_another_user_cannot_upload_to_project(api_context):
    client = api_context["client"]
    project = api_context["project"]

    api_context["auth_state"]["user"] = api_context["another_user"]

    response = client.post(
        f"/api/v1/projects/{project.id}/logs/upload",
        files={
            "file": (
                "unauthorized.log",
                b"2026-11-20T14:00:00Z INFO test-service Test message\n",
                "text/plain",
            )
        },
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Project not found"

    assert api_context["db"].query(UploadBatch).count() == 0
    assert api_context["db"].query(Log).count() == 0


def test_another_user_cannot_list_project_incidents(api_context):
    client = api_context["client"]
    project = api_context["project"]

    api_context["auth_state"]["user"] = api_context["another_user"]

    response = client.get(
        f"/api/v1/projects/{project.id}/incidents"
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Project not found"


def test_unsupported_file_extension_returns_bad_request(api_context):
    client = api_context["client"]
    project = api_context["project"]

    response = client.post(
        f"/api/v1/projects/{project.id}/logs/upload",
        files={
            "file": (
                "sample.csv",
                b"some log content",
                "text/csv",
            )
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "Only .log, .txt, and .json files are supported"
    )


def test_file_larger_than_5mb_returns_413(api_context):
    client = api_context["client"]
    project = api_context["project"]

    oversized_content = b"A" * (5 * 1024 * 1024 + 1)

    response = client.post(
        f"/api/v1/projects/{project.id}/logs/upload",
        files={
            "file": (
                "oversized.log",
                oversized_content,
                "text/plain",
            )
        },
    )

    assert response.status_code == 413
    assert response.json()["detail"] == (
        "File exceeds the 5 MB upload limit"
    )


def test_invalid_utf8_file_returns_bad_request(api_context):
    client = api_context["client"]
    project = api_context["project"]

    response = client.post(
        f"/api/v1/projects/{project.id}/logs/upload",
        files={
            "file": (
                "invalid_encoding.log",
                b"\xff\xfe\xfa",
                "text/plain",
            )
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == (
        "File must contain valid UTF-8 text"
    )


def test_empty_file_returns_bad_request(api_context):
    client = api_context["client"]
    project = api_context["project"]

    response = client.post(
        f"/api/v1/projects/{project.id}/logs/upload",
        files={
            "file": (
                "empty.log",
                b"",
                "text/plain",
            )
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Uploaded file is empty"


def test_file_without_valid_logs_returns_bad_request(api_context):
    client = api_context["client"]
    project = api_context["project"]

    response = client.post(
        f"/api/v1/projects/{project.id}/logs/upload",
        files={
            "file": (
                "invalid_logs.log",
                b"This is not a valid log entry\n",
                "text/plain",
            )
        },
    )

    assert response.status_code == 400
    assert response.json()["detail"]["message"] == (
        "No valid log entries found"
    )
    assert response.json()["detail"]["rejected_count"] == 1

    assert api_context["db"].query(UploadBatch).count() == 0
    assert api_context["db"].query(Log).count() == 0
