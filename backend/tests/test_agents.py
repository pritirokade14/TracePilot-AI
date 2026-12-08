import json
from types import SimpleNamespace

import app.agents.root_cause_analyst as root_cause_module
from app.agents.graph import investigation_graph
from app.agents.log_analyst import log_analyst
from app.agents.root_cause_analyst import root_cause_analyst

SAMPLE_LOGS = [
    {
        "timestamp": "2026-12-08T10:00:00",
        "level": "CRITICAL",
        "service_name": "payment-service",
        "message": "Database connection lost",
    },
    {
        "timestamp": "2026-12-08T10:01:00",
        "level": "ERROR",
        "service_name": "checkout-service",
        "message": "Payment processing failed",
    },
    {
        "timestamp": "2026-12-08T10:02:00",
        "level": "INFO",
        "service_name": "auth-service",
        "message": "Authentication successful",
    },
]


SAMPLE_ANALYSIS = {
    "summary": "Payment processing failed because of a database connection issue.",
    "evidence": [
        {
            "log_index": 0,
            "service": "FAKE SERVICE",
            "level": "INFO",
            "message": "FAKE AI-GENERATED MESSAGE",
            "timestamp": "FAKE TIMESTAMP",
        },
        {
            "log_index": 99,
            "service": "unknown",
            "level": "ERROR",
            "message": "Invalid log reference",
            "timestamp": None,
        },
    ],
    "hypotheses": [
        {
            "explanation": "Database connection failure affected payment processing.",
            "confidence": 0.8,
            "status": "supported",
            "supporting_log_indices": [0, 99],
            "contradicting_log_indices": [1, 99],
        },
        {
            "explanation": "An unsupported hypothesis.",
            "confidence": 0.9,
            "status": "supported",
            "supporting_log_indices": [99],
            "contradicting_log_indices": [],
        },
    ],
    "missing_evidence": ["Database health check logs"],
}


def install_fake_groq(monkeypatch, payload):
    """Replace Groq with a fake client that returns controlled JSON."""

    class FakeCompletions:
        def create(self, **kwargs):
            return SimpleNamespace(
                choices=[
                    SimpleNamespace(
                        message=SimpleNamespace(content=json.dumps(payload))
                    )
                ]
            )

    class FakeGroq:
        def __init__(self, api_key):
            assert api_key == "test-groq-key"
            self.chat = SimpleNamespace(completions=FakeCompletions())

    monkeypatch.setattr(
        root_cause_module.settings,
        "GROQ_API_KEY",
        "test-groq-key",
    )
    monkeypatch.setattr(
        root_cause_module,
        "Groq",
        FakeGroq,
    )


def test_log_analyst_counts_logs_and_services():
    result = log_analyst({"logs": SAMPLE_LOGS})

    analysis = result["log_analysis"]

    assert result["status"] == "logs_analyzed"
    assert analysis["total_logs"] == 3
    assert analysis["severity_counts"] == {
        "CRITICAL": 1,
        "ERROR": 1,
        "INFO": 1,
    }
    assert analysis["affected_services"] == {
        "payment-service": 1,
        "checkout-service": 1,
        "auth-service": 1,
    }
    assert len(analysis["critical_errors"]) == 2


def test_root_cause_analyst_uses_original_log_evidence(monkeypatch):
    install_fake_groq(monkeypatch, SAMPLE_ANALYSIS)

    result = root_cause_analyst(
        {
            "logs": SAMPLE_LOGS,
            "incident_title": "Payment failure",
            "severity": "critical",
        }
    )

    analysis = result["root_cause_analysis"]

    assert result["status"] == "root_cause_analysis_completed"

    # Invalid evidence indexes must be discarded.
    assert len(analysis["evidence"]) == 1

    evidence = analysis["evidence"][0]

    # Evidence must come from the original log, not AI-generated text.
    assert evidence["log_index"] == 0
    assert evidence["service"] == "payment-service"
    assert evidence["level"] == "CRITICAL"
    assert evidence["message"] == "Database connection lost"
    assert evidence["timestamp"] == SAMPLE_LOGS[0]["timestamp"]

    assert evidence["message"] != "FAKE AI-GENERATED MESSAGE"

    # Invalid references must be removed from hypotheses.
    supported = analysis["hypotheses"][0]

    assert supported["supporting_log_indices"] == [0]
    assert supported["contradicting_log_indices"] == [1]
    assert supported["status"] == "supported"

    # A hypothesis without valid supporting logs must be downgraded.
    weak = analysis["hypotheses"][1]

    assert weak["supporting_log_indices"] == []
    assert weak["status"] == "weak"
    assert weak["confidence"] <= 0.3


def test_root_cause_analyst_handles_empty_logs(monkeypatch):
    def unexpected_groq_call(*args, **kwargs):
        raise AssertionError("Groq should not be called for empty logs.")

    monkeypatch.setattr(
        root_cause_module,
        "Groq",
        unexpected_groq_call,
    )

    result = root_cause_analyst({"logs": []})

    assert result["status"] == "root_cause_analysis_completed"
    assert result["root_cause_analysis"]["evidence"] == []
    assert result["root_cause_analysis"]["hypotheses"] == []


def test_root_cause_analyst_handles_missing_api_key(monkeypatch):
    monkeypatch.setattr(
        root_cause_module.settings,
        "GROQ_API_KEY",
        "",
    )

    result = root_cause_analyst({"logs": SAMPLE_LOGS})

    assert result["status"] == "root_cause_analysis_failed"
    assert "Groq API key is not configured." in result["errors"]


def test_investigation_graph_runs_both_agents(monkeypatch):
    install_fake_groq(monkeypatch, SAMPLE_ANALYSIS)

    result = investigation_graph.invoke(
        {
            "logs": SAMPLE_LOGS,
            "incident_title": "Payment failure",
            "severity": "critical",
        }
    )

    assert result["status"] == "root_cause_analysis_completed"

    # First agent output must be present.
    assert result["log_analysis"]["total_logs"] == 3

    # Second agent output must be present.
    assert result["root_cause_analysis"]["summary"] == (SAMPLE_ANALYSIS["summary"])

    assert result.get("errors", []) == []
