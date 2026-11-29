"""
tests/test_p_vs_np_oracle_and_experiments.py — Tests for PvsNPComplexityOracle, ComplexityBarrierGate,
6 P vs NP Experiment Modules, Citations, Calibration Controls, and Lean 4 Decidable Scaffolds.
"""
from __future__ import annotations

import unittest

from reinmann.curriculum.calibration_controls import get_p_vs_np_calibration_controls
from reinmann.curriculum.citation_resolver import CANONICAL_CITATIONS, validate_citation_metadata
from reinmann.curriculum.conventions import CANONICAL_CONVENTIONS
from reinmann.curriculum.milestones import get_p_vs_np_curriculum, get_p_vs_np_novel_seeds
from reinmann.experiments.algebraic_gct_permanent import AlgebraicGCTPermanentExperiment
from reinmann.experiments.boolean_circuit_lower_bounds import BooleanCircuitLowerBoundsExperiment
from reinmann.experiments.karchmer_wigderson_communication import KarchmerWigdersonExperiment
from reinmann.experiments.monotone_circuit_clique import MonotoneCircuitCliqueExperiment
from reinmann.experiments.p_vs_np_barriers import (
    AlgebrizationBarrierExperiment,
    NaturalProofsBarrierExperiment,
    PvsNPNegativeControlsSuite,
    RelativizationBarrierExperiment,
    generate_barriers_certificate,
)
from reinmann.experiments.proof_complexity_sat import ProofComplexitySATExperiment
from reinmann.gate.complexity_barrier_gate import ComplexityBarrierGate
from reinmann.verify.certificate import verify_certificate_integrity
from reinmann.verify.lean_scaffold import get_p_vs_np_lean_scaffolds
from reinmann.verify.p_vs_np_oracle import get_p_vs_np_oracle


class TestPvsNPOracleAndExperiments(unittest.TestCase):
    def test_01_boolean_function_oracle(self) -> None:
        ora = get_p_vs_np_oracle()
        maj3 = ora.analyze_boolean_function("MAJ", n_vars=3)
        self.assertEqual(maj3.parseval_residual, 0)
        self.assertEqual(maj3.parseval_energy, "1")
        self.assertEqual(maj3.total_influence, "3/2")
        self.assertEqual(maj3.deg_real, 3)
        self.assertEqual(maj3.deg_f2, 2)
        self.assertEqual(maj3.sensitivity, 2)
        self.assertEqual(maj3.min_circuit_gates, 4)
        self.assertTrue(maj3.huang_inequality_holds)

        par4 = ora.analyze_boolean_function("PARITY", n_vars=4)
        self.assertEqual(par4.parseval_residual, 0)
        self.assertEqual(par4.deg_real, 4)
        self.assertEqual(par4.deg_f2, 1)
        self.assertEqual(par4.deg_f3, 4)
        self.assertEqual(par4.sensitivity, 4)
        self.assertTrue(par4.huang_inequality_holds)

        tribes = ora.analyze_boolean_function("TRIBES_2_2", n_vars=4)
        self.assertEqual(tribes.hamming_weight, 7)
        self.assertEqual(tribes.deg_real, 4)
        self.assertEqual(tribes.sensitivity, 2)
        self.assertTrue(tribes.huang_inequality_holds)

        mod3 = ora.analyze_boolean_function("MOD3_4", n_vars=4)
        self.assertEqual(mod3.hamming_weight, 5)
        self.assertEqual(mod3.deg_f2, 4)
        self.assertEqual(mod3.deg_f3, 2)

    def test_02_karchmer_wigderson_and_disjointness(self) -> None:
        ora = get_p_vs_np_oracle()
        kw = ora.certify_karchmer_wigderson_bound("PARITY", n_vars=4)
        self.assertEqual(kw.matrix_shape, (8, 8))
        self.assertEqual(kw.edges_count, 32)
        self.assertEqual(kw.rank_rational, 5)
        self.assertEqual(kw.khrapchenko_formula_bound, "16")
        self.assertEqual(kw.log_rank_depth_bound, 4)

        disj = ora.certify_karchmer_wigderson_bound("DISJ_3", n_vars=3)
        self.assertEqual(disj.determinant, "1")
        self.assertEqual(disj.rank_rational, 8)
        self.assertEqual(disj.log_rank_depth_bound, 3)

    def test_03_permanent_hessian_and_resolution(self) -> None:
        ora = get_p_vs_np_oracle()
        perm3 = ora.certify_permanent_vs_determinant_hessian(n=3)
        self.assertEqual(perm3.permanent_at_witness, 0)
        self.assertEqual(perm3.hessian_rank, 8)
        self.assertEqual(perm3.tangent_hessian_rank, 6)
        self.assertEqual(perm3.mignon_ressayre_bound, "9/2")

        php23 = ora.certify_sat_and_resolution("PHP_2_3")
        self.assertFalse(php23.is_satisfiable)
        self.assertTrue(php23.resolution_refuted)
        self.assertEqual(php23.n_vars, 6)
        self.assertEqual(php23.num_clauses, 9)
        self.assertGreater(php23.refutation_steps_count, 0)

        php34 = ora.certify_sat_and_resolution("PHP_3_4")
        self.assertFalse(php34.is_satisfiable)
        self.assertTrue(php34.resolution_refuted)
        self.assertEqual(php34.n_vars, 12)
        self.assertEqual(php34.num_clauses, 22)
        self.assertEqual(php34.initial_max_width, 3)

        sat_w = ora.certify_sat_and_resolution("3SAT_SAT_WITNESS")
        self.assertTrue(sat_w.is_satisfiable)
        self.assertEqual(sat_w.unsatisfied_clauses, 0)

    def test_04_shannon_and_huang_spectral(self) -> None:
        ora = get_p_vs_np_oracle()
        sh = ora.certify_shannon_and_natural_proofs(n_vars=4, max_gates=2)
        self.assertEqual(sh.total_boolean_functions, 65536)
        self.assertEqual(sh.natural_proof_largeness_threshold, 4096)
        self.assertTrue(sh.shannon_gap_positive)

        hc = ora.certify_huang_hypercube_spectrum(n_vars=4)
        self.assertTrue(hc.square_identity_holds)
        self.assertEqual(hc.trace_a4, 256)
        self.assertEqual(hc.eigenvalue_bound_exact, "2")

    def test_05_complexity_barrier_gate_and_invariant(self) -> None:
        rel_bad = ComplexityBarrierGate.audit_relativization_technique(True, False)
        self.assertFalse(rel_bad.evades_relativization)
        self.assertFalse(rel_bad.is_sufficient_for_p_neq_np)

        rel_ok = ComplexityBarrierGate.audit_relativization_technique(False, True)
        self.assertTrue(rel_ok.evades_relativization)
        self.assertFalse(rel_ok.is_sufficient_for_p_neq_np)

        nat_bad = ComplexityBarrierGate.audit_natural_proofs_property(4, "P/poly", -4.0, True)
        self.assertFalse(nat_bad.evades_natural_proofs)
        nat_ac0 = ComplexityBarrierGate.audit_natural_proofs_property(4, "AC^0", -4.0, True)
        self.assertTrue(nat_ac0.evades_natural_proofs)

        alg_bad = ComplexityBarrierGate.audit_algebrization_technique(True, False)
        self.assertFalse(alg_bad.evades_algebrization)
        alg_ok = ComplexityBarrierGate.audit_algebrization_technique(False, True)
        self.assertTrue(alg_ok.evades_algebrization)

        cert = ComplexityBarrierGate.generate_barrier_gate_certificate(n_vars=4)
        ok, reason = verify_certificate_integrity(cert)
        self.assertTrue(ok, reason)
        self.assertFalse(cert.payload["is_sufficient_for_p_neq_np"])

    def test_06_six_experiment_modules_and_negative_controls_suite(self) -> None:
        self.assertFalse(RelativizationBarrierExperiment().run()["black_box_evades"])
        self.assertTrue(RelativizationBarrierExperiment().run()["white_box_evades"])
        self.assertFalse(NaturalProofsBarrierExperiment().run(4)["ppoly_natural_evades"])
        self.assertTrue(NaturalProofsBarrierExperiment().run(4)["ac0_restricted_evades"])
        self.assertFalse(AlgebrizationBarrierExperiment().run()["low_degree_extension_evades"])
        self.assertTrue(AlgebrizationBarrierExperiment().run()["bit_local_non_algebrizing_evades"])

        nc_suite = PvsNPNegativeControlsSuite()
        nc_res = nc_suite.run_all_negative_controls()
        self.assertEqual(nc_res["total_negative_controls"], 8)
        self.assertEqual(nc_res["passed_rejections"], 8)
        self.assertTrue(nc_res["all_defenses_intact"])

        for cert in (
            generate_barriers_certificate(4),
            BooleanCircuitLowerBoundsExperiment().generate_circuit_certificate(4),
            MonotoneCircuitCliqueExperiment().generate_monotone_certificate(3, 3),
            AlgebraicGCTPermanentExperiment().generate_algebraic_certificate(3),
            KarchmerWigdersonExperiment().generate_kw_certificate(4),
            ProofComplexitySATExperiment().generate_resolution_certificate(2),
        ):
            valid, msg = verify_certificate_integrity(cert)
            self.assertTrue(valid, f"{cert.certificate_id}: {msg}")
            self.assertFalse(cert.payload["is_sufficient_for_p_neq_np"])

        hastad = BooleanCircuitLowerBoundsExperiment().verify_hastad_disjoint_2cnf_restriction()
        self.assertTrue(hastad["verified"])
        self.assertEqual(hastad["prob_nonconst"], "43/81")
        self.assertEqual(hastad["prob_dt_ge_2"], "79/243")

    def test_07_curriculum_citations_controls_and_lean_scaffolds(self) -> None:
        pvsnp_milestones = get_p_vs_np_curriculum()
        pvsnp_seeds = get_p_vs_np_novel_seeds()
        self.assertEqual(len(pvsnp_milestones), 12)
        self.assertGreaterEqual(len(pvsnp_seeds), 12)
        for m in pvsnp_milestones:
            self.assertIn(m["convention_id"], CANONICAL_CONVENTIONS)
            for cit_id in m["citation_ids"]:
                self.assertIn(cit_id, CANONICAL_CITATIONS)
                self.assertTrue(validate_citation_metadata(CANONICAL_CITATIONS[cit_id]))

        controls = get_p_vs_np_calibration_controls()
        self.assertEqual(len(controls), 35)
        scaffolds = get_p_vs_np_lean_scaffolds()
        self.assertEqual(len(scaffolds), 1)
        self.assertIn("pigeonhole_php_2_3_unsat", scaffolds[0].lean_code)


if __name__ == "__main__":
    unittest.main()
