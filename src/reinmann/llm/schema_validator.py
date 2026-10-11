"""
src/reinmann/llm/schema_validator.py — Schema Validation Middleware for Structured LLM Outputs
"""
from __future__ import annotations

import json
import re
from typing import Any, Optional, Type
from pydantic import BaseModel, ValidationError

from reinmann.llm.schemas.math_probe_v1 import MathProbe
from reinmann.llm.schemas.claim_extraction_v1 import ClaimExtractionResponse
from reinmann.llm.schemas.audit_report_v1 import AuditReport

SCHEMA_REGISTRY: dict[str, Type[BaseModel]] = {
    "math_probe_v1": MathProbe,
    "claim_extraction_v1": ClaimExtractionResponse,
    "audit_report_v1": AuditReport,
}


class FormatRejectionError(ValueError):
    """Raised when LLM output violates the required structured JSON schema."""
    pass


def _extract_json_str(raw: str) -> str:
    """Extracts JSON string from markdown code blocks or raw string."""
    clean = raw.strip()
    # Check for ```json ... ``` or ``` ... ```
    match = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", clean)
    if match:
        return match.group(1).strip()
    return clean


def validate_output(
    raw_output: str,
    schema_name: str,
) -> tuple[bool, Optional[BaseModel], Optional[str]]:
    """Validates raw output against the named schema.

    Returns:
        (is_valid, parsed_model, error_message)
    """
    model_cls = SCHEMA_REGISTRY.get(schema_name)
    if not model_cls:
        return False, None, f"FORMAT_REJECTION: Bilinmeyen şema adı: '{schema_name}'"

    clean_json_str = _extract_json_str(raw_output)

    try:
        data = json.loads(clean_json_str)
    except json.JSONDecodeError as exc:
        return False, None, f"FORMAT_REJECTION: JSON parse hatası: {exc}"

    if not isinstance(data, dict):
        return False, None, f"FORMAT_REJECTION: Kök eleman bir JSON nesnesi (dict) olmalıdır, alınan: {type(data).__name__}"

    try:
        parsed_instance = model_cls.model_validate(data)
        return True, parsed_instance, None
    except ValidationError as val_err:
        error_lines = []
        for err in val_err.errors():
            loc = ".".join(str(p) for p in err.get("loc", []))
            msg = err.get("msg", "")
            error_lines.append(f"[{loc}]: {msg}")
        joined = "; ".join(error_lines)
        return False, None, f"FORMAT_REJECTION: Şema doğrulama hatası ({schema_name}): {joined}"


def validate_and_enforce(
    raw_output: str,
    schema_name: str,
) -> BaseModel:
    """Validates output against schema, raising FormatRejectionError on failure."""
    is_valid, model, error_msg = validate_output(raw_output, schema_name)
    if not is_valid or model is None:
        raise FormatRejectionError(error_msg or "FORMAT_REJECTION: Bilinmeyen doğrulama hatası.")
    return model
