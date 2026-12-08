import json

from groq import APIError, Groq
from pydantic import ValidationError

from app.agents.analysis_schemas import (
    EvidenceItem,
    RootCauseAnalysis,
    RootCauseHypothesis,
)
from app.agents.state import InvestigationState
from app.core.config import settings


def root_cause_analyst(state: InvestigationState) -> dict:
    """Generate evidence-grounded root-cause hypotheses using Groq."""

    logs = state.get("logs", [])
    log_analysis = state.get("log_analysis", {})

    if not logs:
        return {
            "root_cause_analysis": {
                "summary": "No logs were available for investigation.",
                "evidence": [],
                "hypotheses": [],
                "missing_evidence": ["Application logs"],
            },
            "status": "root_cause_analysis_completed",
        }

    if not settings.GROQ_API_KEY:
        return {
            "errors": state.get("errors", []) + ["Groq API key is not configured."],
            "status": "root_cause_analysis_failed",
        }

    prompt_data = {
        "incident_title": state.get("incident_title", ""),
        "incident_description": state.get("incident_description"),
        "severity": state.get("severity", "unknown"),
        "log_analysis": log_analysis,
        "logs": [
            {
                "index": index,
                "timestamp": str(log.get("timestamp", "")),
                "level": str(log.get("level", "UNKNOWN")),
                "service_name": log.get("service_name") or "unknown",
                "message": str(log.get("message", "")),
            }
            for index, log in enumerate(logs)
        ],
    }

    prompt = f"""
You are the Root Cause Analyst for TracePilot AI.

Investigate the incident using ONLY the supplied log evidence.

Rules:
1. Never invent log messages, services, timestamps, or events.
2. Every evidence item must reference a valid log index.
3. Distinguish observed facts from possible explanations.
4. A hypothesis is not a confirmed root cause.
5. Confidence must be between 0.0 and 1.0.
6. If evidence is insufficient, say so and list missing evidence.
7. Do not recommend deploying any fix.

Return a JSON object with exactly these fields:
{{
  "summary": "Short investigation summary",
  "evidence": [
    {{
      "log_index": 0,
      "service": "service name",
      "level": "ERROR",
      "message": "Original log message",
      "timestamp": "Original timestamp"
    }}
  ],
  "hypotheses": [
    {{
      "explanation": "Possible root cause",
      "confidence": 0.5,
      "status": "tentative",
      "supporting_log_indices": [0],
      "contradicting_log_indices": []
    }}
  ],
  "missing_evidence": ["Evidence needed to verify the hypothesis"]
}}

Allowed hypothesis statuses: supported, tentative, weak.

Investigation data:
{json.dumps(prompt_data, ensure_ascii=False)}
"""

    try:
        client = Groq(api_key=settings.GROQ_API_KEY)

        response = client.chat.completions.create(
            model=settings.GROQ_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a careful SRE investigator. Return valid JSON only."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            response_format={"type": "json_object"},
            temperature=0.2,
            max_tokens=1500,
        )

        content = response.choices[0].message.content

        if not content:
            raise ValueError("Groq returned an empty response.")

        analysis = RootCauseAnalysis.model_validate_json(content)

        # Never trust AI-generated evidence text.
        # Rebuild evidence directly from the original logs.
        valid_indices = set(range(len(logs)))
        evidence_items = []

        for item in analysis.evidence:
            index = item.log_index

            if index not in valid_indices:
                continue

            original = logs[index]

            evidence_items.append(
                EvidenceItem(
                    log_index=index,
                    service=original.get("service_name") or "unknown",
                    level=str(original.get("level", "UNKNOWN")),
                    message=str(original.get("message", "")),
                    timestamp=str(original.get("timestamp", "")),
                )
            )

        # Remove references to nonexistent logs.
        safe_hypotheses = []

        for hypothesis in analysis.hypotheses:
            supporting = [
                index
                for index in hypothesis.supporting_log_indices
                if index in valid_indices
            ]
            contradicting = [
                index
                for index in hypothesis.contradicting_log_indices
                if index in valid_indices
            ]

            status = hypothesis.status
            confidence = hypothesis.confidence

            if not supporting:
                status = "weak"
                confidence = min(confidence, 0.3)

            safe_hypotheses.append(
                RootCauseHypothesis(
                    explanation=hypothesis.explanation,
                    confidence=confidence,
                    status=status,
                    supporting_log_indices=supporting,
                    contradicting_log_indices=contradicting,
                )
            )

        safe_analysis = RootCauseAnalysis(
            summary=analysis.summary,
            evidence=evidence_items,
            hypotheses=safe_hypotheses,
            missing_evidence=analysis.missing_evidence,
        )

        return {
            "root_cause_analysis": safe_analysis.model_dump(mode="json"),
            "status": "root_cause_analysis_completed",
        }

    except (ValidationError, ValueError) as exc:
        error = f"Invalid root cause analysis response: {type(exc).__name__}"
    except APIError as exc:
        error = f"Groq API request failed: {type(exc).__name__}"

    return {
        "errors": state.get("errors", []) + [error],
        "status": "root_cause_analysis_failed",
    }
