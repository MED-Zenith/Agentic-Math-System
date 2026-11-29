"""
tests/test_phase9_tool_executor.py — Test Suite for ToolExecutor (SymPy, Flint/Arb, Lean4)
"""
from __future__ import annotations

import unittest

from reinmann.llm.schemas.math_probe_v1 import ToolRequest
from reinmann.tools.tool_executor import ToolExecutor
from reinmann.verify.certificate import verify_certificate_integrity


class TestToolExecutor(unittest.TestCase):
    def setUp(self) -> None:
        self.executor = ToolExecutor()

    def test_01_sympy_heat_equation_pde(self) -> None:
        req = ToolRequest(
            engine="sympy",
            task="heat_equation",
            args={"expr": "x**2 - (t - a)/2"},
            expected_artifact_type="SYMBOLIC_CERTIFICATE",
        )
        res = self.executor.execute(req, statement_context="H_t satisfies heat equation")
        self.assertTrue(res.success, f"SymPy heat equation failed: {res.error_message}")
        self.assertEqual(res.engine, "sympy")
        self.assertIsNotNone(res.certificate)
        self.assertEqual(res.certificate.verification_scope, "SYMBOLIC_IDENTITY")
        self.assertTrue(len(res.artifact_hash) == 64)

        # Verify cryptographic integrity of certificate
        valid, reason = verify_certificate_integrity(res.certificate)
        self.assertTrue(valid, f"Certificate integrity invalid: {reason}")

    def test_02_sympy_identity_and_diff(self) -> None:
        # Valid algebraic identity
        req_id = ToolRequest(
            engine="sympy",
            task="identity",
            args={"expr1": "(x - 1)*(x + 1)", "expr2": "x**2 - 1"},
            expected_artifact_type="ALGEBRAIC_IDENTITY",
        )
        res_id = self.executor.execute(req_id)
        self.assertTrue(res_id.success)
        self.assertTrue(res_id.output.get("is_identity"))

        # Invalid algebraic identity fails gracefully
        req_fail = ToolRequest(
            engine="sympy",
            task="identity",
            args={"expr1": "x + 2", "expr2": "x + 5"},
            expected_artifact_type="ALGEBRAIC_IDENTITY",
        )
        res_fail = self.executor.execute(req_fail)
        self.assertFalse(res_fail.success)
        self.assertIn("Expressions not equivalent", res_fail.error_message or "")

        # Derivative residual check
        req_diff = ToolRequest(
            engine="sympy",
            task="derivative_residual",
            args={"expr": "x**3 + 2*x", "var": "x", "expected": "3*x**2 + 2"},
            expected_artifact_type="DIFF_CERTIFICATE",
        )
        res_diff = self.executor.execute(req_diff)
        self.assertTrue(res_diff.success)
        self.assertTrue(res_diff.output.get("matches"))

    def test_03_flint_arb_zero_isolation(self) -> None:
        req = ToolRequest(
            engine="flint_arb",
            task="zero_isolation",
            args={"index": 1},
            expected_artifact_type="INTERVAL_CERTIFICATE",
        )
        res = self.executor.execute(req, statement_context="First non-trivial zero of zeta")
        self.assertTrue(res.success, f"Flint zero isolation failed: {res.error_message}")
        self.assertEqual(res.engine, "flint_arb")
        self.assertIsNotNone(res.certificate)
        self.assertEqual(res.certificate.verification_scope, "INTERVAL_CERTIFIED")
        self.assertIn("14.134", res.output["t_enclosure"])

        valid, reason = verify_certificate_integrity(res.certificate)
        self.assertTrue(valid, f"Certificate integrity invalid: {reason}")

    def test_04_flint_arb_zero_exclusion(self) -> None:
        req = ToolRequest(
            engine="flint_arb",
            task="zero_exclusion",
            args={"a": 10.0, "b": 12.0, "pieces": 32},
            expected_artifact_type="ZERO_EXCLUSION_CERTIFICATE",
        )
        res = self.executor.execute(req, statement_context="No zeros in [10, 12]")
        self.assertTrue(res.success, f"Zero exclusion failed: {res.error_message}")
        self.assertTrue(res.output.get("certified_no_zero"))

    def test_05_flint_arb_robin_criterion(self) -> None:
        # For n = 5041 > 5040, Robin's inequality holds
        req_5041 = ToolRequest(
            engine="flint_arb",
            task="robin_criterion",
            args={"n": 5041},
            expected_artifact_type="ARITHMETIC_CERTIFICATE",
        )
        res_5041 = self.executor.execute(req_5041, statement_context="Robin criterion for n=5041")
        self.assertTrue(res_5041.success)
        self.assertTrue(res_5041.output.get("inequality_holds"))

        # For n = 5040 (known threshold boundary), inequality fails
        req_5040 = ToolRequest(
            engine="flint_arb",
            task="robin_criterion",
            args={"n": 5040},
            expected_artifact_type="ARITHMETIC_CERTIFICATE",
        )
        res_5040 = self.executor.execute(req_5040, statement_context="Robin criterion for n=5040")
        self.assertFalse(res_5040.success)
        self.assertIn("Robin criterion failed", res_5040.error_message or "")

    def test_06_lean4_formal_gate(self) -> None:
        # Valid Lean 4 code
        valid_req = ToolRequest(
            engine="lean4",
            task="verify_code",
            args={"code": "theorem toy_valid : 1 + 1 = 2 := by rfl"},
            expected_artifact_type="LEAN_PROOF_OBJECT",
        )
        res_valid = self.executor.execute(valid_req)
        self.assertTrue(res_valid.success)
        self.assertIsNotNone(res_valid.certificate)
        self.assertEqual(res_valid.certificate.verification_scope, "LEAN_KERNEL")

        # Invalid Lean 4 code containing 'sorry'
        invalid_req = ToolRequest(
            engine="lean4",
            task="verify_code",
            args={"code": "theorem toy_sorry : False := by sorry"},
            expected_artifact_type="LEAN_PROOF_OBJECT",
        )
        res_invalid = self.executor.execute(invalid_req)
        self.assertFalse(res_invalid.success)
        self.assertIsNone(res_invalid.certificate)
        self.assertIn("sorry", res_invalid.error_message or "")

        # False Lean 4 theorem without 'sorry' MUST be rejected by the real Lean 4 kernel (no fake certificate)
        false_thm_req = ToolRequest(
            engine="lean4",
            task="verify_code",
            args={"code": "theorem fake_thm : 1 + 1 = 3 := by rfl"},
            expected_artifact_type="LEAN_PROOF_OBJECT",
        )
        res_false_thm = self.executor.execute(false_thm_req)
        self.assertFalse(res_false_thm.success)
        self.assertIsNone(res_false_thm.certificate)

    def test_07_unsupported_engine_handled_gracefully(self) -> None:
        req = ToolRequest(
            engine="unknown_engine_xyz",
            task="do_something",
            args={},
            expected_artifact_type="UNKNOWN",
        )
        res = self.executor.execute(req)
        self.assertFalse(res.success)
        self.assertIn("Unsupported tool engine", res.error_message or "")
