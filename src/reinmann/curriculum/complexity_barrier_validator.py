"""
src/reinmann/curriculum/complexity_barrier_validator.py — Automated P vs NP Barrier & Convention Validator

Detects structural complexity-theory convention violations and classic proof-barrier fallacies:
  1. Baker-Gill-Solovay (1975) Relativization barrier violations
  2. Razborov-Rudich (1997) Natural Proofs barrier violations
  3. Aaronson-Wigderson (2009) Algebrization barrier violations
  4. Tardos (1988) Monotone-to-General circuit overreach
  5. Fundamental tractability / containment errors (e.g., 2-SAT NP-complete, PARITY in AC^0)
  6. Algebraic VP vs VNP confusion (perm = det for n >= 2)
"""
from __future__ import annotations

import re
from typing import Any

COMPLEXITY_CONVENTION_IDS: frozenset[str] = frozenset({
    "COOK_LEVIN_NP_COMPLETENESS",
    "BAKER_GILL_SOLOVAY_RELATIVIZATION",
    "RAZBOROV_RUDICH_NATURAL_PROOFS",
    "AARONSON_WIGDERSON_ALGEBRIZATION",
    "RAZBOROV_MONOTONE_CIRCUIT_LOWER_BOUND",
    "SMOLENSKY_AC0_POLYNOMIAL_METHOD",
    "KARCHMER_WIGDERSON_COMMUNICATION",
    "VALIANT_VP_VS_VNP_PERMANENT_DETERMINANT",
    "BEN_SASSON_WIGDERSON_RESOLUTION_WIDTH",
    "WILLIAMS_ALGORITHMS_TO_LOWER_BOUNDS",
    "BOOLEAN_FOURIER_SENSITIVITY_DEGREE",
})


def validate_complexity_barrier_convention(text: str, convention_id: str) -> dict[str, Any]:
    """Validates whether a complexity derivation respects canonical P vs NP barriers and definitions.

    Returns: {"valid": bool, "detected_issue": str | None, "reason": str}
    """
    if not text:
        return {"valid": True, "detected_issue": None, "reason": "No text provided"}

    if convention_id not in COMPLEXITY_CONVENTION_IDS and not convention_id.startswith("PVSNP_"):
        return {"valid": True, "detected_issue": None, "reason": "Non-complexity convention"}

    low = text.lower()

    # 1. Tractability & class-containment errors
    if re.search(r"\b2-?sat\s+is\s+np-?complete\b", low) or re.search(r"\bxor-?sat\s+is\s+np-?complete\b", low):
        return {
            "valid": False,
            "detected_issue": "TRACTABILITY_CONFUSION",
            "reason": "CONVENTION_ERROR: 2-SAT (NL-complete) and XOR-SAT (Gaussian elimination over F_2) are in P, not NP-complete (unless P=NP).",
        }

    if re.search(r"\bparity\s+(?:is\s+in|belongs\s+to|\\in)\s+ac\^?0\b", low) and "not" not in low.split("parity")[1][:40]:
        return {
            "valid": False,
            "detected_issue": "AC0_CONTAINMENT_ERROR",
            "reason": "CONVENTION_ERROR: PARITY is provably NOT in AC^0 (Furst-Saxe-Sipser, Hastad 1986, Smolensky 1987).",
        }

    # 2. Monotone -> General overreach (Tardos 1988)
    if re.search(r"\bmonotone\s+(?:circuit\s+)?lower\s+bound.*(?:directly\s+proves|implies)\s+(?:p\s*!=\s*np|general\s+circuit|np\s*not\s+in\s*p/poly)", low):
        if "tardos" not in low and "fails" not in low and "cannot" not in low:
            return {
                "valid": False,
                "detected_issue": "MONOTONE_OVERREACH",
                "reason": "BARRIER_ERROR: Monotone circuit lower bounds do NOT directly imply general {AND,OR,NOT} lower bounds (Tardos 1988 exponential gap).",
            }

    # 3. Relativization barrier (Baker-Gill-Solovay 1975)
    if re.search(r"\b(?:pure\s+diagonalization|black-box\s+oracle)\s+(?:alone\s+)?proves\s+p\s*!=\s*np\b", low):
        if "non-relativizing" not in low and "nonrelativizing" not in low and "cannot" not in low:
            return {
                "valid": False,
                "detected_issue": "RELATIVIZATION_VIOLATION",
                "reason": "BARRIER_ERROR: Relativizing arguments fail Baker-Gill-Solovay (1975) because oracles A, B exist with P^A=NP^A and P^B!=NP^B.",
            }

    # 4. Natural Proofs barrier (Razborov-Rudich 1997)
    if re.search(r"\bconstructive\s+and\s+large\s+(?:boolean\s+)?property\s+proves\s+(?:np\s*(?:not\s+in|\\not\\subset)\s*p/poly|p\s*!=\s*np)\b", low):
        if "non-natural" not in low and "ac^0" not in low and "ac0" not in low and "monotone" not in low and "cannot" not in low:
            return {
                "valid": False,
                "detected_issue": "NATURAL_PROOFS_VIOLATION",
                "reason": "BARRIER_ERROR: Constructive and large properties cannot separate NP from P/poly if PRFs exist (Razborov-Rudich 1997).",
            }

    # 5. Algebrization barrier (Aaronson-Wigderson 2009)
    if re.search(r"\b(?:pure\s+low-degree\s+extension|multilinear\s+extension\s+alone)\s+(?:proves|separates)\s+p\s*(?:!=|from)\s*np\b", low):
        if "exploits non-algebrizing" not in low and "cannot" not in low:
            return {
                "valid": False,
                "detected_issue": "ALGEBRIZATION_VIOLATION",
                "reason": "BARRIER_ERROR: Pure low-degree extension arithmetization algebrizes and cannot resolve P vs NP (Aaronson-Wigderson 2009).",
            }

    # 6. Permanent vs Determinant algebraic confusion
    if re.search(r"\bperm(?:anent)?\s*\(\s*[a-zA-Z]\s*\)\s*=\s*det(?:erminant)?\s*\(\s*[a-zA-Z]\s*\)\s+for\s+all\s+n\s*>=\s*2\b", low):
        return {
            "valid": False,
            "detected_issue": "PERMANENT_DETERMINANT_CONFUSION",
            "reason": "CONVENTION_ERROR: perm(A) != det(A) in general for n >= 2; Mignon-Ressayre (2004) establishes dc(perm_n) >= n^2 / 2.",
        }

    return {"valid": True, "detected_issue": "CONSISTENT", "reason": "Complexity barrier conventions respected"}
