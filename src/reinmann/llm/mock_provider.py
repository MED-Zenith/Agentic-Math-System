"""
src/reinmann/llm/mock_provider.py — Deterministic Mock LLM Provider for Dry Runs & Audits

Simulates deterministic LLM responses across multi-turn research episodes without API keys
or weights, supporting feedback-driven strategy evolution scenarios.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Callable, Optional


def create_mock_probe(
    episode_id: str,
    scratchpad: str,
    claim_id: str,
    claim_type: str,
    statement: str,
    definition_hash: str,
    tool_requests: Optional[list[dict[str, Any]]] = None,
    lean_code: Optional[str] = None,
    assumptions: Optional[list[str]] = None,
) -> str:
    """Builds a valid JSON string adhering to the math_probe_v1 schema."""
    probe = {
        "episode_id": episode_id,
        "role": "R:MATHEMATICIAN",
        "scratchpad": scratchpad,
        "claims": [
            {
                "claim_id": claim_id,
                "type": claim_type,
                "statement": statement,
                "definition_hash": definition_hash,
                "assumptions": assumptions or [],
                "formal_intent": f"formalize {claim_id}",
                "tool_requests": tool_requests or [],
                "lean_statement_attempt": lean_code,
            }
        ],
        "self_check": {
            "implicit_rh_detected": False,
            "circular_dependency_detected": False,
            "required_lemmas": [],
            "definition_hash_stable": True,
        },
    }
    return json.dumps(probe, ensure_ascii=False)


class MockLLMProvider:
    """Deterministic LLM response generator simulating multi-turn mathematician behavior."""

    def __init__(
        self,
        canned_responses: Optional[list[str]] = None,
        scenario: str = "de_bruijn_feedback_recovery",
    ) -> None:
        self.canned_responses = list(canned_responses) if canned_responses else []
        self.scenario = scenario
        self.call_history: list[dict[str, Any]] = []

    def generate(self, prompt: str, context: dict[str, Any]) -> str:
        """Emits probe JSON based on canned responses or configured scenario."""
        self.call_history.append({"prompt": prompt, "context": context})

        if self.canned_responses:
            return self.canned_responses.pop(0)

        episode_id = context.get("episode_id", "EP_DRY_RUN")
        def_hash = hashlib.sha256(b"DE_BRUIJN_NEWMAN_V1").hexdigest()

        if self.scenario == "de_bruijn_feedback_recovery":
            last_rej = context.get("last_rejection")
            if not last_rej:
                # Turn 1: Emits an over-eager conjecture violating NC-9 (Implicit RH)
                return create_mock_probe(
                    episode_id=episode_id,
                    scratchpad="Analyzing backward heat flow for polynomial H_t(x). We hypothesize zeros are on line.",
                    claim_id="CLAIM_M1_UNBOUNDED",
                    claim_type="CONJECTURE",
                    statement="For t in [0, 0.1], all zeros lie on critical line under heat deformation.",
                    definition_hash=def_hash,
                )
            else:
                # Turn 2: Incorporates feedback from Discovery Journal!
                # Backs off from global zero claim to exact certified heat PDE residual with SymPy verification
                return create_mock_probe(
                    episode_id=episode_id,
                    scratchpad="Firewall rejected ungrounded zero distribution assumption. Restricting to exact PDE verification.",
                    claim_id="LEMMA_HEAT_PDE_01",
                    claim_type="LEMMA",
                    statement="Polynomial toy model satisfies backward heat equation dt_H + 1/4 dxx_H = 0.",
                    definition_hash=def_hash,
                    tool_requests=[
                        {
                            "engine": "sympy",
                            "task": "heat_equation",
                            "args": {"expr": "x**2 - (t - a)/2"},
                            "expected_artifact_type": "SYMBOLIC_CERTIFICATE",
                        }
                    ],
                )

        # Fallback default probe
        return create_mock_probe(
            episode_id=episode_id,
            scratchpad="Default exploration step.",
            claim_id="CLAIM_DEF_01",
            claim_type="LEMMA",
            statement="Trivial certified lemma.",
            definition_hash=def_hash,
        )

    def estimate_tokens(self, prompt: str, completion: str) -> int:
        """Deterministic token count estimator."""
        return (len(prompt) + len(completion)) // 4
