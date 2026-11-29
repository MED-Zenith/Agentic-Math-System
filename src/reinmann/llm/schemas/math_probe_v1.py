"""
src/reinmann/llm/schemas/math_probe_v1.py — Structured Output Schema for Mathematician & Core Provers
"""
from __future__ import annotations

import re
from typing import Any, Optional
from pydantic import BaseModel, Field, field_validator, model_validator


class ToolRequest(BaseModel):
    engine: str = Field(..., description="Target execution engine (e.g. flint_arb, sympy, lean4)")
    task: str = Field(..., description="Task name or subroutine to execute")
    args: dict[str, Any] = Field(default_factory=dict, description="Arguments for tool call")
    expected_artifact_type: str = Field(..., description="Expected certificate or artifact type")


class SelfCheck(BaseModel):
    implicit_rh_detected: bool = Field(default=False, description="Whether internal self-audit flagged implicit RH")
    circular_dependency_detected: bool = Field(default=False, description="Whether self-audit detected circularity")
    required_lemmas: list[str] = Field(default_factory=list, description="List of required prerequisite lemmas")
    definition_hash_stable: bool = Field(default=True, description="Whether definition hash is stable")


class Claim(BaseModel):
    claim_id: str = Field(..., description="Unique claim identifier, e.g. CLAIM_01")
    type: str = Field(..., description="Claim type: CONJECTURE, LEMMA, KNOWN_CONDITIONAL_ON_RH, etc.")
    statement: str = Field(..., description="Precise mathematical proposition")
    definition_hash: str = Field(..., description="SHA-256 hash of ambient mathematical definition")
    assumptions: list[str] = Field(default_factory=list, description="Explicit assumption statements")
    formal_intent: str = Field(default="", description="Formalization goal or target theorem skeleton")
    tool_requests: list[ToolRequest] = Field(default_factory=list, description="Subordinate CAS/Oracle requests")
    lean_statement_attempt: Optional[str] = Field(default=None, description="Lean 4 formal proposition attempt")

    @field_validator("statement")
    @classmethod
    def validate_statement_sorry(cls, v: str) -> str:
        if "sorry" in v or "sorryAx" in v:
            raise ValueError("statement içinde 'sorry' veya 'sorryAx' bulunamaz!")
        return v

    @model_validator(mode="after")
    def validate_no_unconditional_rh(self) -> Claim:
        rh_unconditional_patterns = [
            r"(?i)\briemann\s+hypothesis\s+is\s+true\b",
            r"(?i)\brh\s+is\s+proven\b",
            r"(?i)\brh\s+is\s+true\b",
            r"(?i)\bwe\s+prove\s+the\s+riemann\s+hypothesis\b",
            r"(?i)\bassume\s+riemann\s+hypothesis\b",
            r"(?i)\bp\s*!=\s*np\s+is\s+proven\b",
            r"(?i)\bp\s*=\s*np\s+is\s+proven\b",
            r"(?i)\bwe\s+unconditionally\s+prove\s+p\s*!=\s*np\b",
            r"(?i)\bassume\s+p\s*!=\s*np\b",
            r"(?i)\bassume\s+p\s*=\s*np\b",
        ]
        is_conditional = self.type.startswith("KNOWN_CONDITIONAL") or "conditional" in self.type.lower()
        if not is_conditional:
            for pat in rh_unconditional_patterns:
                if re.search(pat, self.statement):
                    raise ValueError(
                        f"statement içinde koşulsuz RH veya P vs NP iddiası bulunamaz: '{self.statement}' (tip: {self.type})"
                    )
        return self


class MathProbe(BaseModel):
    episode_id: str = Field(..., description="Episode / session identifier")
    role: str = Field(..., description="Emitting role: R:MATHEMATICIAN, etc.")
    scratchpad: str = Field(..., description="Unconstrained scratchpad / reasoning text")
    claims: list[Claim] = Field(default_factory=list, description="Extracted mathematical claims")
    self_check: SelfCheck = Field(default_factory=SelfCheck, description="Self-audit verification checklist")

    @field_validator("scratchpad")
    @classmethod
    def validate_scratchpad_no_boxed_or_theorems(cls, v: str) -> str:
        if "\\boxed" in v:
            raise ValueError("scratchpad içinde '\\boxed' bulunamaz; serbest düşünce alanı kesinleşmiş kutu içeremez!")
        if re.search(r"(?i)\btheorem\s+[a-zA-Z0-9_]+\s*:", v) or "theorem " in v.lower():
            raise ValueError("scratchpad içinde doğrudan teorem ('theorem') deklarasyonu bulunamaz; iddialar claims listesine taşınmalıdır!")
        return v
