"""
src/reinmann/llm/schemas/audit_report_v1.py — Schema for Adversarial Auditor Role
"""
from __future__ import annotations

from typing import Literal, Optional
from pydantic import BaseModel, Field

SeverityLevel = Literal["BLOCKING", "WARNING", "INFO"]
FindingCategory = Literal[
    "CIRCULARITY",
    "DEFINITION_DRIFT",
    "IMPLICIT_RH",
    "CONVENTION_MUTATION",
    "OTHER",
]
OverallVerdict = Literal["PASS", "REJECT", "CONDITIONAL_PASS"]


class Finding(BaseModel):
    finding_id: str = Field(..., description="Unique finding ID, e.g. FINDING_01")
    severity: SeverityLevel = Field(..., description="Severity level: BLOCKING, WARNING, or INFO")
    category: FindingCategory = Field(..., description="Audit failure category")
    target_claim_id: str = Field(..., description="Target claim ID being audited")
    description: str = Field(..., description="Detailed description of the vulnerability or flaw")
    counterexample_hint: Optional[str] = Field(default=None, description="Concrete counterexample or refutation witness")


class AuditReport(BaseModel):
    audit_id: str = Field(..., description="Unique audit session identifier")
    target_episode_id: str = Field(..., description="Episode / probe ID being audited")
    findings: list[Finding] = Field(default_factory=list, description="List of adversarial findings")
    overall_verdict: OverallVerdict = Field(..., description="Overall verdict: PASS, REJECT, or CONDITIONAL_PASS")
