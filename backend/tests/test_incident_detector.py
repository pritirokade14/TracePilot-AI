
from datetime import datetime
from pathlib import Path
import sys

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

# Make backend imports available during testing.
BACKEND_DIR = Path(__file__).resolve().parents[1] / "app"
sys.path.insert(0, str(BACKEND_DIR.parent))

from app.db.base import Base
from app.models.user import User
from app.models.project import Project
from app.models.log import Log
from app.services.incident_detector import detect_incidents


@pytest.fixture
def db_session():
    """Create an isolated in-memory SQLite database for each test."""

    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    Base.metadata.create_all(bind=engine)

    TestingSessionLocal = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
    )

    with TestingSessionLocal() as session:
        yield session

    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture
def project(db_session: Session):
    """Create a test user and project."""

    user = User(
        email="test@example.com",
        full_name="Test User",
        hashed_password="test-password-hash",
    )

    db_session.add(user)
    db_session.flush()

    project = Project(
        owner_id=user.id,
        name="Incident Detector Test Project",
        description="Project used for automated tests",
    )

    db_session.add(project)
    db_session.flush()

    return project


def create_log(
    project_id,
    timestamp: datetime,
    level: str,
    service_name: str,
    message: str,
) -> Log:
    """Create a log object for testing."""

    return Log(
        project_id=project_id,
        timestamp=timestamp,
        level=level,
        service_name=service_name,
        message=message,
        source="test.log",
    )


def test_critical_log_creates_critical_incident(
    db_session: Session,
    project,
):
    """A single CRITICAL log must create a critical incident."""

    critical_log = create_log(
        project.id,
        datetime(2026, 11, 20, 10, 0, 0),
        "CRITICAL",
        "payment-service",
        "Database connection lost",
    )

    db_session.add(critical_log)
    db_session.flush()

    incidents = detect_incidents(
        db=db_session,
        project_id=project.id,
        new_logs=[critical_log],
    )

    db_session.flush()

    assert len(incidents) == 1

    incident = incidents[0]

    assert incident.severity == "critical"
    assert incident.status == "open"
    assert incident.title == "[payment-service] Critical log detected"
    assert critical_log.incident_id == incident.id


def test_three_errors_within_five_minutes_create_high_incident(
    db_session: Session,
    project,
):
    """Three ERROR logs within five minutes must create a high incident."""

    logs = [
        create_log(
            project.id,
            datetime(2026, 11, 20, 10, 0, 0),
            "ERROR",
            "checkout-service",
            "Payment processing failed",
        ),
        create_log(
            project.id,
            datetime(2026, 11, 20, 10, 1, 0),
            "ERROR",
            "checkout-service",
            "Payment retry failed",
        ),
        create_log(
            project.id,
            datetime(2026, 11, 20, 10, 2, 0),
            "ERROR",
            "checkout-service",
            "Payment transaction aborted",
        ),
        create_log(
            project.id,
            datetime(2026, 11, 20, 10, 3, 0),
            "INFO",
            "checkout-service",
            "Health check completed",
        ),
    ]

    db_session.add_all(logs)
    db_session.flush()

    incidents = detect_incidents(
        db=db_session,
        project_id=project.id,
        new_logs=logs,
    )

    db_session.flush()

    assert len(incidents) == 1

    incident = incidents[0]

    assert incident.severity == "high"
    assert incident.status == "open"
    assert incident.title == "[checkout-service] Error threshold exceeded"

    # All four logs should be associated as incident evidence.
    for log in logs:
        assert log.incident_id == incident.id


def test_two_errors_do_not_create_incident(
    db_session: Session,
    project,
):
    """Two ERROR logs must not satisfy the three-error threshold."""

    logs = [
        create_log(
            project.id,
            datetime(2026, 11, 20, 11, 0, 0),
            "ERROR",
            "auth-service",
            "Authentication failed",
        ),
        create_log(
            project.id,
            datetime(2026, 11, 20, 11, 1, 0),
            "ERROR",
            "auth-service",
            "Token validation failed",
        ),
    ]

    db_session.add_all(logs)
    db_session.flush()

    incidents = detect_incidents(
        db=db_session,
        project_id=project.id,
        new_logs=logs,
    )

    assert incidents == []

    for log in logs:
        assert log.incident_id is None


def test_errors_from_different_services_are_not_grouped(
    db_session: Session,
    project,
):
    """ERROR logs from different services must not share a threshold."""

    logs = [
        create_log(
            project.id,
            datetime(2026, 11, 20, 12, 0, 0),
            "ERROR",
            "payment-service",
            "Payment failed",
        ),
        create_log(
            project.id,
            datetime(2026, 11, 20, 12, 1, 0),
            "ERROR",
            "auth-service",
            "Authentication failed",
        ),
        create_log(
            project.id,
            datetime(2026, 11, 20, 12, 2, 0),
            "ERROR",
            "notification-service",
            "Notification delivery failed",
        ),
    ]

    db_session.add_all(logs)
    db_session.flush()

    incidents = detect_incidents(
        db=db_session,
        project_id=project.id,
        new_logs=logs,
    )

    assert incidents == []

    for log in logs:
        assert log.incident_id is None
