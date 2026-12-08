from typing import Any, TypedDict


class InvestigationState(TypedDict, total=False):
    # Investigation identifiers
    project_id: str
    incident_id: str

    # Incident information
    incident_title: str
    incident_description: str | None
    severity: str

    # Original log evidence (preserved)
    logs: list[dict[str, Any]]

    # Agent analysis results
    log_analysis: dict[str, Any]
    root_cause_analysis: dict[str, Any]

    # Investigation tracking
    errors: list[str]
    status: str
