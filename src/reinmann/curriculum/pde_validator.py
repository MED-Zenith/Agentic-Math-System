"""
src/reinmann/curriculum/pde_validator.py — Automated PDE Convention & Sign Consistency Validator

Implements Sonnet 5.5 Round 8 Audit Directive (B2):
- Parses derivation text for heat equation operators.
- Validates mathematical sign consistency:
  * Unit PDE: partial_t H = -partial_zz H (or partial_t H + partial_zz H = 0)
  * Quarter PDE: partial_t H + 1/4 partial_xx H = 0 (or partial_t H = -1/4 partial_xx H)
- Detects sign inversion errors (e.g. backward heat equation with positive diffusion operator partial_t H = partial_zz H).
"""
from __future__ import annotations
import re
from typing import Any

def validate_pde_convention(text: str, convention_id: str) -> dict[str, Any]:
    """
    Validates whether the PDE formulation in derivation text matches convention_id.
    Returns: {"valid": bool, "detected_pde": str | None, "reason": str}
    """
    if not text:
        return {"valid": True, "detected_pde": None, "reason": "No text provided"}

    # If the convention is not a PDE convention, pass trivially
    if convention_id not in ("RODGERS_TAO_UNIT_PDE", "POLYMATH15_UNIT_PDE", "DE_BRUIJN_NEWMAN_QUARTER_PDE"):
        return {"valid": True, "detected_pde": None, "reason": "Non-PDE convention"}

    # Check for backward heat equation sign error: partial_t H = partial_zz H (without negative sign)
    has_positive_sign_bug = bool(re.search(r"partial_t\s*H(?:_t)?\s*=\s*(?:\+)?\s*(?:partial_zz|partial_xx|H'')", text, re.IGNORECASE))
    if has_positive_sign_bug and not re.search(r"partial_t\s*H(?:_t)?\s*=\s*-\s*(?:partial_zz|partial_xx|1/4|0\.25)", text, re.IGNORECASE):
        return {
            "valid": False,
            "detected_pde": "partial_t H = +partial_zz H",
            "reason": "SIGN_ERROR: Backward heat flow stated with positive diffusion operator (+∂_zz instead of -∂_zz)"
        }

    # Check Quarter vs Unit mismatch
    has_quarter_factor = bool(re.search(r"(?:1/4|0\.25|¼)\s*(?:partial_|H''|\\partial)", text, re.IGNORECASE) or
                             re.search(r"partial_t.*1/4", text, re.IGNORECASE))

    if convention_id in ("RODGERS_TAO_UNIT_PDE", "POLYMATH15_UNIT_PDE"):
        # Unit PDE should NOT declare Quarter PDE as its own governing PDE unless doing a conversion
        if has_quarter_factor and "quarter" not in text.lower() and "conversion" not in text.lower() and "rescaling" not in text.lower():
            return {
                "valid": False,
                "detected_pde": "Quarter PDE operator found under Unit PDE convention",
                "reason": "CONVENTION_MISMATCH: Unit PDE requires unit coefficient (partial_t H = -partial_zz H), found 1/4 factor"
            }

    if convention_id == "DE_BRUIJN_NEWMAN_QUARTER_PDE":
        # Quarter PDE should mention 1/4 factor
        if not has_quarter_factor and "unit" not in text.lower():
            return {
                "valid": False,
                "detected_pde": "Missing 1/4 factor",
                "reason": "CONVENTION_MISMATCH: Quarter PDE convention requires explicit 1/4 factor in governing PDE"
            }

    return {"valid": True, "detected_pde": "CONSISTENT", "reason": "Convention matches derivation"}
