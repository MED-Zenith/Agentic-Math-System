"""
src/reinmann/llm/schemas/claim_extraction_v1.py — Schema for Formatter / Claim Extractor Role
"""
from __future__ import annotations

from pydantic import BaseModel, Field


class ExtractedClaim(BaseModel):
    source_text: str = Field(..., description="Raw fragment or statement from reasoning text")
    normalized_statement: str = Field(..., description="Normalized, canonical mathematical proposition")
    claim_type: str = Field(..., description="Type of claim: DEFINITION, LEMMA, CONJECTURE, COUNTEREXAMPLE, etc.")
    dependencies: list[str] = Field(default_factory=list, description="IDs or statements of cited dependencies")
    confidence: float = Field(..., ge=0.0, le=1.0, description="Extraction confidence score [0.0, 1.0]")
    epistemic_status: str = Field(default="UNVERIFIED", description="Epistemic status: UNVERIFIED, CONJECTURAL, etc.")


class ClaimExtractionResponse(BaseModel):
    source_episode_id: str = Field(..., description="Originating episode or run ID")
    claims: list[ExtractedClaim] = Field(default_factory=list, description="List of extracted structured claims")
    parse_errors: list[str] = Field(default_factory=list, description="List of non-blocking parsing errors encountered")
