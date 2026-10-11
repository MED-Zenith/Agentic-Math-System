"""
tests/test_phase2_de_bruijn_newman_analytic.py — Tests for Real de Bruijn-Newman Analytic Kernel
"""
from __future__ import annotations

import unittest

from reinmann.experiments.de_bruijn_newman_analytic import (
    RealDeBruijnNewmanAnalyticBridge,
    compute_H_t_arb,
    compute_rigorous_tail_bound,
    compute_rigorous_tail_bound_log,
    evaluate_phi_kernel_arb,
    evaluate_phi_kernel_float,
)
from reinmann.verify.certificate import verify_certificate_integrity


class TestDeBruijnNewmanAnalytic(unittest.TestCase):
    def test_01_phi_kernel_positivity_and_decay(self) -> None:
        # For u = 0, Phi(0) > 0
        phi_0 = evaluate_phi_kernel_float(0.0)
        self.assertGreater(phi_0, 0.0)

        # For u = 0.4, positive and decaying
        phi_04 = evaluate_phi_kernel_float(0.4)
        self.assertGreater(phi_04, 0.0)
        self.assertLess(phi_04, phi_0)

        # In Arb, arbitrary precision supports large u without underflow
        phi_arb_1 = evaluate_phi_kernel_arb(1.0)
        self.assertTrue(phi_arb_1 > 0)

    def test_02_super_exponential_tail_bound(self) -> None:
        tail_15 = compute_rigorous_tail_bound(1.5, t_max=1.0)
        self.assertLess(tail_15, 1e-100)

        # GLM audit F2.3: asiri kucuk degerlerde monotoniği LOG uzayinda olc —
        # float underflow sabitlemesi (1e-300) sirali karsilastirmayi bozuyordu.
        log_15 = compute_rigorous_tail_bound_log(1.5, t_max=1.0)
        log_18 = compute_rigorous_tail_bound_log(1.8, t_max=1.0)
        log_25 = compute_rigorous_tail_bound_log(2.5, t_max=1.0)
        self.assertLess(log_18, log_15)
        self.assertLess(log_25, log_18)
        self.assertLess(log_25, -570.0)  # exp(-570) < 1e-247

        # At u_cut = 2.5, virtually zero (super-exponential decay)
        tail_25 = compute_rigorous_tail_bound(2.5, t_max=1.0)
        self.assertLess(tail_25, 1e-250)

    def test_03_H_0_0_certified_positive(self) -> None:
        eval_res = compute_H_t_arb(t_val=0.0, z_val=0.0, u_cut=2.5, steps=100)
        self.assertTrue(eval_res.is_positive)
        self.assertGreater(eval_res.midpoint, 0.05)
        self.assertLess(eval_res.midpoint, 0.08)
        # GLM audit F3.2: top artik Simpson KESME hatasini da iceriyor
        # (Richardson |S_2N - S_N|/15 ~ 4e-20). Eski 1e-50 iddiasi, kesme
        # hatasini hesaba katmayan eksik topu olcuyordu.
        self.assertLess(eval_res.radius, 1e-15)
        self.assertGreater(eval_res.discretization_error_bound, 0.0)
        self.assertLess(eval_res.discretization_error_bound, 1e-15)

    def test_04_analytic_pde_theorem_symbolic_residual_zero(self) -> None:
        bridge = RealDeBruijnNewmanAnalyticBridge()
        pde_res = bridge.verify_analytic_heat_pde_theorem()
        self.assertTrue(pde_res["is_zero"])
        self.assertEqual(pde_res["symbolic_residual"], "0")
        for check in pde_res["numerical_checks"]:
            self.assertLess(check["residual_error"], 1e-12)

    def test_05_analytic_certificate_validity(self) -> None:
        bridge = RealDeBruijnNewmanAnalyticBridge()
        cert = bridge.generate_analytic_heat_certificate()
        valid, reason = verify_certificate_integrity(cert)
        self.assertTrue(valid, f"Certificate integrity failed: {reason}")
        self.assertEqual(cert.verification_scope, "SYMBOLIC_IDENTITY")
        self.assertEqual(cert.payload.get("residual"), 0)
        self.assertTrue(cert.payload.get("H_0_0_is_positive"))


if __name__ == "__main__":
    unittest.main()
