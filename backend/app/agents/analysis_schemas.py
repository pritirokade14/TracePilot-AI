from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class EvidenceItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    log_index: int = Field(ge=0)
    service: str
    level: str
    message: str
    timestamp: str | None = None


class RootCauseHypothesis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    explanation: str = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)

    status: Literal["supported", "tentative", "weak"]

    supporting_log_indices: list[int] = Field(default_factory=list)
    contradicting_log_indices: list[int] = Field(default_factory=list)


class RootCauseAnalysis(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str
    evidence: list[EvidenceItem] = Field(default_factory=list)
    hypotheses: list[RootCauseHypothesis] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
