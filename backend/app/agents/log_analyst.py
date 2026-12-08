from collections import Counter

from app.agents.state import InvestigationState


def log_analyst(state: InvestigationState) -> dict:
    """Analyze incident logs and extract structured evidence."""

    logs = state.get("logs", [])

    severity_counts = Counter()
    service_counts = Counter()
    critical_errors = []

    for log in logs:
        level = str(log.get("level", "UNKNOWN")).upper()
        service = log.get("service_name") or "unknown"
        message = str(log.get("message", ""))

        severity_counts[level] += 1
        service_counts[service] += 1

        if level in {"CRITICAL", "ERROR"}:
            critical_errors.append(
                {
                    "service": service,
                    "level": level,
                    "message": message,
                    "timestamp": log.get("timestamp"),
                }
            )

    analysis = {
        "total_logs": len(logs),
        "severity_counts": dict(severity_counts),
        "affected_services": dict(service_counts),
        "critical_errors": critical_errors,
    }

    return {
        "log_analysis": analysis,
        "status": "logs_analyzed",
    }
