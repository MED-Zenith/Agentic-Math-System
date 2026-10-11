"""
tests/test_formal_verification_gate.py — Unit Tests for Formal Verification Gate (Lean 4)
"""
from __future__ import annotations

import unittest

from reinmann.bus.event_bus import EventBus
from reinmann.gate.formal_verification_gate import (
    ALLOWED_LEAN_AXIOMS,
    FormalVerificationGate,
    verify_lean_formalization,
)


class TestFormalVerificationGate(unittest.TestCase):
    def setUp(self) -> None:
        self.bus = EventBus()
        self.gate = FormalVerificationGate(self.bus)

    def test_sorry_rejected(self) -> None:
        """sorry veya sorryAx içeren Lean kodu kapı tarafından reddedilmelidir."""
        code_sorry = """
        theorem test_thm : 1 + 1 = 2 := by
          sorry
        """
        passed, msg = verify_lean_formalization(code_sorry)
        self.assertFalse(passed)
        self.assertIn("sorry", msg)

        code_sorry_ax = """
        theorem test_thm : 1 + 1 = 2 := sorryAx
        """
        passed, msg = verify_lean_formalization(code_sorry_ax)
        self.assertFalse(passed)
        self.assertIn("sorry", msg)

    def test_disallowed_axiom_rejected(self) -> None:
        """İzinsiz özel aksiyom bildiren kod reddedilmelidir."""
        code_axiom = """
        axiom spectral_gap_axiom : False
        theorem test_thm : True := by trivial
        """
        passed, msg = verify_lean_formalization(code_axiom)
        self.assertFalse(passed)
        self.assertIn("İzinsiz özel aksiyomlar", msg)

        # used_axioms parametresi ile de test et
        passed_param, msg_param = verify_lean_formalization(
            "theorem t : True := by trivial",
            used_axioms=["unapproved_axiom_foo"],
        )
        self.assertFalse(passed_param)
        self.assertIn("İzinsiz özel aksiyomlar", msg_param)

    def test_clean_lean_code_passed(self) -> None:
        """Standart aksiyomlu ve sorry içermeyen temiz Lean kodu STATİK denetimden geçmelidir.

        GLM audit F2.2: statik denetim artık 'kernel-check passed' DEMEZ (çekirdek
        çalışmaz); verify_in_lean4 ise lean ikilisi yokken fail-closed INCONCLUSIVE
        döner. (Ayrıca divisorSigma ifadesi matematiksel olarak düzeltildi:
        Nat.divisorSigma 1 n = tau(n); tau(6)=4, 12 DEĞİL.)
        """
        clean_code = """
        import Mathlib

        theorem tau_6 : Nat.divisorSigma 1 6 = 4 := by
          decide
        """
        passed, msg = verify_lean_formalization(clean_code, used_axioms=["propext"])
        self.assertTrue(passed)
        self.assertIn("Statik denetim geçti", msg)
        self.assertIn("ÇALIŞTIRILMADI", msg)  # dürüstlük notu zorunlu

        # Gate verify_in_lean4: lean ikilisi yoksa FAIR-CLOSED INCONCLUSIVE.
        res = self.gate.verify_in_lean4(clean_code, used_axioms=["propext"])
        self.assertFalse(res["passed"])
        self.assertIn("INCONCLUSIVE", res["output"])

    def test_kernelless_gate_is_fail_closed(self) -> None:
        """GLM audit F2.2: boş kod vacuous şablon üretemez; kapı fail-closed."""
        res_empty = self.gate.verify_in_lean4("")
        self.assertFalse(res_empty["passed"])
        self.assertIn("boş formal kod", res_empty["output"])

        # Var olmayan lean ikilisiyle de fail-closed
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as td:
            gate2 = FormalVerificationGate(
                event_bus=self.gate.event_bus,
                lean_bin_path=str(Path(td) / "lean_yok"),
            )
            res = gate2.verify_in_lean4("theorem t : True := by trivial")
            self.assertFalse(res["passed"])
            self.assertIn("INCONCLUSIVE", res["output"])


if __name__ == "__main__":
    unittest.main()
