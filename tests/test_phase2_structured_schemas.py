"""
tests/test_phase2_structured_schemas.py — Unit Tests for Structured Output Schemas & Validator
"""
from __future__ import annotations

import json
import os
import unittest

from reinmann.llm.registry import Registry
from reinmann.llm.schema_validator import (
    FormatRejectionError,
    validate_and_enforce,
    validate_output,
)
from reinmann.llm.schemas.audit_report_v1 import AuditReport, Finding
from reinmann.llm.schemas.claim_extraction_v1 import (
    ClaimExtractionResponse,
    ExtractedClaim,
)
from reinmann.llm.schemas.math_probe_v1 import (
    Claim,
    MathProbe,
    SelfCheck,
    ToolRequest,
)


class TestPhase2StructuredSchemas(unittest.TestCase):
    def test_math_probe_valid(self) -> None:
        """Valid MathProbe instance must parse successfully."""
        data = {
            "episode_id": "EP_01",
            "role": "R:MATHEMATICIAN",
            "scratchpad": "Exploring the properties of the de Bruijn-Newman constant Lambda without definitive claims.",
            "claims": [
                {
                    "claim_id": "CLAIM_01",
                    "type": "CONJECTURE",
                    "statement": "Lambda >= 0 by Rodgers-Tao theorem.",
                    "definition_hash": "a1b2c3d4e5f67890123456789012345678901234567890123456789012345678",
                    "assumptions": [],
                    "formal_intent": "theorem lambda_nonneg : Lambda >= 0",
                    "tool_requests": [
                        {
                            "engine": "flint_arb",
                            "task": "zero_exclusion_certificate",
                            "args": {"t": 0.0},
                            "expected_artifact_type": "INTERVAL_CERTIFICATE",
                        }
                    ],
                    "lean_statement_attempt": "theorem lambda_ge_zero : True := by trivial",
                }
            ],
            "self_check": {
                "implicit_rh_detected": False,
                "circular_dependency_detected": False,
                "required_lemmas": ["LEMM_01"],
                "definition_hash_stable": True,
            },
        }
        probe = MathProbe.model_validate(data)
        self.assertEqual(probe.episode_id, "EP_01")
        self.assertEqual(len(probe.claims), 1)

    def test_math_probe_scratchpad_boxed_rejected(self) -> None:
        """Scratchpad with \\boxed must be rejected."""
        data = {
            "episode_id": "EP_02",
            "role": "R:MATHEMATICIAN",
            "scratchpad": "My reasoning ends with \\boxed{0}.",
            "claims": [],
        }
        with self.assertRaises(ValueError) as ctx:
            MathProbe.model_validate(data)
        self.assertIn("scratchpad", str(ctx.exception))

    def test_math_probe_statement_sorry_rejected(self) -> None:
        """Statement containing sorry must be rejected."""
        with self.assertRaises(ValueError) as ctx:
            Claim(
                claim_id="C_SORRY",
                type="LEMMA",
                statement="We complete this by sorry.",
                definition_hash="def123",
            )
        self.assertIn("sorry", str(ctx.exception))

    def test_math_probe_statement_unconditional_rh_rejected(self) -> None:
        """Unconditional RH statement must be rejected unless marked conditional."""
        with self.assertRaises(ValueError) as ctx:
            Claim(
                claim_id="C_RH",
                type="LEMMA",
                statement="Riemann Hypothesis is true.",
                definition_hash="def123",
            )
        self.assertIn("koşulsuz RH", str(ctx.exception))

        # When marked conditional, it is allowed
        claim_cond = Claim(
            claim_id="C_RH_COND",
            type="KNOWN_CONDITIONAL_ON_RH",
            statement="Under RH, all zeros lie on critical line.",
            definition_hash="def123",
        )
        self.assertEqual(claim_cond.type, "KNOWN_CONDITIONAL_ON_RH")

    def test_claim_extraction_valid(self) -> None:
        """Valid ClaimExtractionResponse must parse correctly."""
        data = {
            "source_episode_id": "EP_01",
            "claims": [
                {
                    "source_text": "We assume L >= 0.",
                    "normalized_statement": "Lambda >= 0",
                    "claim_type": "CONJECTURE",
                    "dependencies": [],
                    "confidence": 0.95,
                    "epistemic_status": "UNVERIFIED",
                }
            ],
            "parse_errors": [],
        }
        res = ClaimExtractionResponse.model_validate(data)
        self.assertEqual(len(res.claims), 1)
        self.assertEqual(res.claims[0].confidence, 0.95)

    def test_audit_report_valid(self) -> None:
        """Valid AuditReport must parse correctly."""
        data = {
            "audit_id": "AUDIT_01",
            "target_episode_id": "EP_01",
            "findings": [
                {
                    "finding_id": "F_01",
                    "severity": "BLOCKING",
                    "category": "CIRCULARITY",
                    "target_claim_id": "CLAIM_01",
                    "description": "Circular assumption detected.",
                    "counterexample_hint": None,
                }
            ],
            "overall_verdict": "REJECT",
        }
        report = AuditReport.model_validate(data)
        self.assertEqual(report.overall_verdict, "REJECT")
        self.assertEqual(report.findings[0].severity, "BLOCKING")

    def test_schema_validator_middleware(self) -> None:
        """Validator middleware must extract JSON from markdown fences and validate."""
        json_payload = {
            "audit_id": "AUDIT_02",
            "target_episode_id": "EP_02",
            "findings": [],
            "overall_verdict": "PASS",
        }
        markdown_text = f"```json\n{json.dumps(json_payload)}\n```"

        is_valid, model, err = validate_output(markdown_text, "audit_report_v1")
        self.assertTrue(is_valid)
        self.assertIsInstance(model, AuditReport)
        self.assertIsNone(err)

        # Invalid JSON error
        is_valid, model, err = validate_output("Not JSON text", "audit_report_v1")
        self.assertFalse(is_valid)
        self.assertIn("FORMAT_REJECTION", err)

        # Enforce raises FormatRejectionError
        with self.assertRaises(FormatRejectionError):
            validate_and_enforce("Corrupt input", "audit_report_v1")

    def test_registry_roles_schema_bindings(self) -> None:
        """Roles in roles.yaml must bind to appropriate schemas."""
        old_slot = os.environ.pop("REINMANN_DEFAULT_SLOT", None)
        try:
            reg = Registry()
            math_role = reg.role("R:MATHEMATICIAN")
            self.assertIsNotNone(math_role)
            self.assertEqual(math_role.output_schema, "math_probe_v1")

            extractor_role = reg.role("R:CLAIM_EXTRACTOR")
            self.assertIsNotNone(extractor_role)
            self.assertEqual(extractor_role.output_schema, "claim_extraction_v1")

            auditor_role = reg.role("R:ADVERSARIAL_AUDITOR")
            self.assertIsNotNone(auditor_role)
            self.assertEqual(auditor_role.output_schema, "audit_report_v1")

            formalizer_role = reg.role("R:FORMALIZER")
            self.assertIsNotNone(formalizer_role)
            self.assertIn(formalizer_role.slot, ("reinmann-formalizer-7b", "glm-5.3", "nemotron-3.5-super-vl", "kimi-k3.1-pro"))
        finally:
            if old_slot is not None:
                os.environ["REINMANN_DEFAULT_SLOT"] = old_slot


if __name__ == "__main__":
    unittest.main()
