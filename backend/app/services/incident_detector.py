from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.incident import Incident
from app.models.log import Log


DETECTION_WINDOW = timedelta(minutes=5)


def _find_triggers(logs: list[Log]) -> list[dict]:
    """Find critical events and groups of at least three ERROR logs."""

    triggers: list[dict] = []

    ordered_logs = sorted(logs, key=lambda log: log.timestamp)

    # Rule 1: Every CRITICAL log is an immediate trigger.
    for log in ordered_logs:
        if log.level.upper() == "CRITICAL":
            triggers.append({
                "timestamp": log.timestamp,
                "type": "critical",
                "message": log.message,
            })

    # Rule 2: Three or more ERROR logs within five minutes.
    error_logs = [
        log for log in ordered_logs
        if log.level.upper() == "ERROR"
    ]

    last_trigger_time: datetime | None = None

    for index in range(2, len(error_logs)):
        first_log = error_logs[index - 2]
        current_log = error_logs[index]

        within_window = (
            current_log.timestamp - first_log.timestamp
            <= DETECTION_WINDOW
        )

        new_cluster = (
            last_trigger_time is None
            or first_log.timestamp > last_trigger_time
        )

        if within_window and new_cluster:
            triggers.append({
                "timestamp": current_log.timestamp,
                "type": "error_threshold",
                "message": (
                    f"{index + 1} or more ERROR logs detected. "
                    f"Latest: {current_log.message}"
                ),
            })
            last_trigger_time = current_log.timestamp

    return sorted(triggers, key=lambda item: item["timestamp"])


def detect_incidents(
    db: Session,
    project_id,
    new_logs: list[Log],
) -> list[Incident]:
    """
    Detect incidents using unassociated logs for this project.

    The caller must add the new logs and call db.flush() first.
    This function does not commit; the caller owns the transaction.
    """

    if not new_logs:
        return []

    # Group newly uploaded logs by service.
    new_logs_by_service: dict[str, list[Log]] = defaultdict(list)

    for log in new_logs:
        if log.service_name:
            new_logs_by_service[log.service_name].append(log)

    detected_incidents: list[Incident] = []

    for service_name, uploaded_logs in new_logs_by_service.items():

        earliest = min(log.timestamp for log in uploaded_logs)
        latest = max(log.timestamp for log in uploaded_logs)

        # Include nearby, previously uploaded logs that are not
        # already associated with an incident.
        statement = (
            select(Log)
            .where(
                Log.project_id == project_id,
                Log.service_name == service_name,
                Log.incident_id.is_(None),
                Log.timestamp >= earliest - DETECTION_WINDOW,
                Log.timestamp <= latest + DETECTION_WINDOW,
            )
            .order_by(Log.timestamp)
        )

        service_logs = list(db.scalars(statement).all())

        triggers = _find_triggers(service_logs)

        if not triggers:
            continue

        # Combine triggers from the same service when they occur
        # within five minutes of one another.
        trigger_groups: list[list[dict]] = []

        for trigger in triggers:
            if (
                not trigger_groups
                or trigger["timestamp"]
                - trigger_groups[-1][-1]["timestamp"]
                > DETECTION_WINDOW
            ):
                trigger_groups.append([trigger])
            else:
                trigger_groups[-1].append(trigger)

        assigned_log_ids = set()

        for group in trigger_groups:

            critical_triggers = [
                item for item in group
                if item["type"] == "critical"
            ]

            is_critical = bool(critical_triggers)

            # A critical trigger takes priority over an ERROR trigger.
            primary_trigger = (
                critical_triggers[0] if is_critical else group[0]
            )

            trigger_time = primary_trigger["timestamp"]

            if is_critical:
                severity = "critical"
                title = f"[{service_name}] Critical log detected"
                rule_description = "Detection rule: CRITICAL log"
            else:
                severity = "high"
                title = f"[{service_name}] Error threshold exceeded"
                rule_description = (
                    "Detection rule: At least three ERROR logs "
                    "within five minutes"
                )

            # Check for an existing open incident in this time window.
            existing_statement = select(Incident).where(
                Incident.project_id == project_id,
                Incident.title == title,
                Incident.status == "open",
                Incident.detected_at >= trigger_time - DETECTION_WINDOW,
                Incident.detected_at <= trigger_time + DETECTION_WINDOW,
            )

            incident = db.scalar(existing_statement)

            if incident is None:
                incident = Incident(
                    project_id=project_id,
                    title=title,
                    description=(
                        f"{rule_description}\n"
                        f"Service: {service_name}\n"
                        f"Trigger: {primary_trigger['message']}"
                    ),
                    severity=severity,
                    status="open",
                    detected_at=trigger_time,
                )

                db.add(incident)
                db.flush()

            # Attach unassociated logs around the trigger as evidence.
            evidence_start = trigger_time - DETECTION_WINDOW
            evidence_end = trigger_time + DETECTION_WINDOW

            for log in service_logs:
                if (
                    log.incident_id is None
                    and log.id not in assigned_log_ids
                    and evidence_start <= log.timestamp <= evidence_end
                ):
                    log.incident = incident
                    assigned_log_ids.add(log.id)

            detected_incidents.append(incident)

    return detected_incidents