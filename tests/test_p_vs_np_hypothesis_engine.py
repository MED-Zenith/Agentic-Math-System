"""
tests/test_p_vs_np_hypothesis_engine.py — Tests for Autonomous P vs NP Hypothesis Generation,
Independent Multi-Solver Falsification (Z3, HiGHS LP, Galois, PySAT DRAT, Lean 4.34.1),
SQLite v12 Artifact/Refutation Persistence, Anti-Rubber-Stamping, and End-to-End Frontier Waves.
"""
from __future__ import annotations

import json
import re
import tempfile
import threading
import time
import unittest
from pathlib import Path

from reinmann.catalog.lemma_catalog import LemmaCatalog
from reinmann.core.response import Extracted, ParseStatus
from reinmann.experiments.p_vs_np_dual_wing import LOWER_WING, UPPER_WING
from reinmann.experiments.p_vs_np_frontier_governance import (
    CompositionalLeanLibrary,
    FrontierGoalTree,
    check_trivial_bound_saturation,
)
from reinmann.experiments.p_vs_np_hypothesis_engine import (
    FrontierHypothesis,
    HypothesisJournal,
    WorkbenchEvalResult,
    _compute_structural_signature,
    _parse_arxiv_atom_xml,
    _parse_openalex_works_json,
    check_hypothesis_prior_art,
    evaluate_workbench_hypothesis,
    extract_lean4_block,
    persist_hypothesis_oracle_artifact,
    persist_lean4_proof_record,
    repair_lean4_inductive_proof,
)
from reinmann.knowledge.p_vs_np_kb import PvsNPKnowledgeBase
from reinmann.llm.base import Request, Usage
from scripts.run_p_vs_np_frontier_research import run_frontier_research


class TestPvsNPHypothesisEngine(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.db_path = self.tmp_path / "frontier_test.db"

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_01_independent_solvers_confirm_valid_hypotheses_and_lean4_kernel(self) -> None:
        # 1) Z3 SMT exact circuit synthesis on 3-var MUX (if x1 then x2 else x3) truth table
        # f(000)=0, 001=1, 010=0, 011=1, 100=0, 101=0, 110=1, 111=1
        h_z3 = FrontierHypothesis(
            hypothesis_id="HYP_TEST_Z3",
            wave=1,
            track="MCSP_CIRCUIT",
            wing=UPPER_WING,
            title="3-Var MUX B2 Upper Bound",
            claim="The 3-variable multiplexer has B2 minimum circuit size at most 4 gates.",
            convention_id="RAZBOROV_RUDICH_NATURAL_PROOFS",
            workbench_test={
                "tool": "z3_mcsp",
                "truth_table": [0, 1, 0, 1, 0, 0, 1, 1],
                "basis": "B2",
                "max_gates": 5,
                "metric": "min_gates",
                "relation": "le",
                "predicted": 4,
            },
        )
        r_z3 = evaluate_workbench_hypothesis(h_z3, work_dir=self.tmp_path)
        self.assertEqual(r_z3.status, "CONFIRMED", r_z3.witness_summary)
        self.assertLessEqual(int(r_z3.measured_value), 4)

        # 2) SciPy HiGHS approximate degree on 3-var parity-like nonlinear function
        h_lp = FrontierHypothesis(
            hypothesis_id="HYP_TEST_LP",
            wave=1,
            track="APPROX_DEGREE",
            wing=LOWER_WING,
            title="Exact Approximate Degree of XNOR_3",
            claim="For complement-parity on 3 bits, 1/3-approximate degree is >= 2.",
            convention_id="SMOLENSKY_AC0_POLYNOMIAL_METHOD",
            workbench_test={
                "tool": "scipy_lp",
                "truth_table": [1, 0, 0, 1, 0, 1, 1, 0],
                "epsilon": 1.0 / 3.0,
                "metric": "approx_degree",
                "relation": "ge",
                "predicted": 2,
            },
        )
        r_lp = evaluate_workbench_hypothesis(h_lp, work_dir=self.tmp_path)
        self.assertEqual(r_lp.status, "CONFIRMED", r_lp.witness_summary)

        # 3) Galois F_2 degree of parity truth table is 1
        h_gf = FrontierHypothesis(
            hypothesis_id="HYP_TEST_GF",
            wave=1,
            track="ALGEBRAIC_GF_RANK",
            wing=LOWER_WING,
            title="GF(2) Degree of Linear 3-Bit Parity",
            claim="PARITY_3 has exact F_2 multilinear polynomial degree equal to 1.",
            convention_id="VALIANT_VP_VS_VNP_PERMANENT_DETERMINANT",
            workbench_test={
                "tool": "galois_rank",
                "truth_table": [0, 1, 1, 0, 1, 0, 0, 1],
                "prime": 2,
                "metric": "deg_f2",
                "relation": "eq",
                "predicted": 1,
            },
        )
        r_gf = evaluate_workbench_hypothesis(h_gf, work_dir=self.tmp_path)
        self.assertEqual(r_gf.status, "CONFIRMED", r_gf.witness_summary)
        self.assertEqual(r_gf.measured_value, 1)

        # 4) PySAT CaDiCaL195 DRAT UNSAT on custom 2-var complete CNF
        h_sat = FrontierHypothesis(
            hypothesis_id="HYP_TEST_SAT",
            wave=1,
            track="PROOF_COMPLEXITY_SAT",
            wing=LOWER_WING,
            title="Custom 2-Var Contradiction UNSAT",
            claim="The 4-clause full 2-variable CNF is unsatisfiable with non-empty DRAT proof.",
            convention_id="BEN_SASSON_WIGDERSON_RESOLUTION_WIDTH",
            workbench_test={
                "tool": "pysat_drat",
                "cnf_clauses": [[1, 2], [1, -2], [-1, 2], [-1, -2]],
                "metric": "is_satisfiable",
                "relation": "eq",
                "predicted": False,
            },
        )
        r_sat = evaluate_workbench_hypothesis(h_sat, work_dir=self.tmp_path)
        self.assertEqual(r_sat.status, "CONFIRMED", r_sat.witness_summary)
        self.assertFalse(bool(r_sat.measured_value))
        self.assertGreater(int(r_sat.artifact_payload["drat_lines"]), 0)

        # 5) Real Lean 4.34.1 kernel verification (fail-closed check + valid theorem)
        h_lean = FrontierHypothesis(
            hypothesis_id="HYP_TEST_LEAN",
            wave=1,
            track="SYMBOLIC_AND_LEAN4",
            wing=UPPER_WING,
            title="Decidable 3-Var Mux Identity in Lean 4",
            claim="For all Booleans a b c, ((a && b) || ((!a) && c)) equals if a then b else c.",
            convention_id="BOOLEAN_FOURIER_SENSITIVITY_DEGREE",
            workbench_test=None,
        )
        valid_lean = (
            "theorem custom_b2_mux_eq : ∀ a b c : Bool, ((a && b) || ((!a) && c)) = (if a then b else c) := by\n"
            "  decide"
        )
        r_lean_ok = evaluate_workbench_hypothesis(h_lean, lean_code=valid_lean, work_dir=self.tmp_path)
        self.assertTrue(r_lean_ok.lean_verified, r_lean_ok.lean_output)
        self.assertEqual(r_lean_ok.status, "CONFIRMED")
        self.assertIsNotNone(r_lean_ok.lean_hash)

        bad_lean = "theorem custom_bad : (true = false) := by\n  sorry"
        r_lean_bad = evaluate_workbench_hypothesis(h_lean, lean_code=bad_lean, work_dir=self.tmp_path)
        self.assertFalse(r_lean_bad.lean_verified)

    def test_02_independent_solvers_refute_false_hypotheses_with_counterexamples(self) -> None:
        # 1) Z3 refutes false lower bound min_gates >= 5 for 3-var MUX by exhibiting explicit circuit
        h_z3_bad = FrontierHypothesis(
            hypothesis_id="HYP_REFUTE_Z3",
            wave=1,
            track="MCSP_CIRCUIT",
            wing=LOWER_WING,
            title="False Circuit Lower Bound on MUX",
            claim="The 3-var MUX truth table [0,1,0,1,0,0,1,1] requires at least 5 B2 gates.",
            convention_id="RAZBOROV_RUDICH_NATURAL_PROOFS",
            workbench_test={
                "tool": "z3_mcsp",
                "truth_table": [0, 1, 0, 1, 0, 0, 1, 1],
                "basis": "B2",
                "max_gates": 5,
                "metric": "min_gates",
                "relation": "ge",
                "predicted": 5,
            },
        )
        r_z3 = evaluate_workbench_hypothesis(h_z3_bad, work_dir=self.tmp_path)
        self.assertEqual(r_z3.status, "REFUTED")
        self.assertIn("circuit", r_z3.counterexample.lower())

        # 2) HiGHS LP refutes false approx_degree <= 1 for 3-var PARITY
        h_lp_bad = FrontierHypothesis(
            hypothesis_id="HYP_REFUTE_LP",
            wave=1,
            track="APPROX_DEGREE",
            wing=UPPER_WING,
            title="False Degree-1 Approximation of PARITY_3",
            claim="PARITY_3 admits 0.1-approximate polynomial of degree <= 1.",
            convention_id="SMOLENSKY_AC0_POLYNOMIAL_METHOD",
            workbench_test={
                "tool": "scipy_lp",
                "truth_table": [0, 1, 1, 0, 1, 0, 0, 1],
                "epsilon": 0.1,
                "metric": "approx_degree",
                "relation": "le",
                "predicted": 1,
            },
        )
        r_lp = evaluate_workbench_hypothesis(h_lp_bad, work_dir=self.tmp_path)
        self.assertEqual(r_lp.status, "REFUTED")
        self.assertIn("approx_deg", r_lp.counterexample)

        # 3) PySAT refutes false UNSAT claim on satisfiable CNF and exhibits satisfying model
        h_sat_bad = FrontierHypothesis(
            hypothesis_id="HYP_REFUTE_SAT",
            wave=1,
            track="PROOF_COMPLEXITY_SAT",
            wing=LOWER_WING,
            title="False UNSAT Claim on Satisfiable 2-CNF",
            claim="The 2-clause CNF [[1, 2], [-1, 2]] is unsatisfiable.",
            convention_id="BEN_SASSON_WIGDERSON_RESOLUTION_WIDTH",
            workbench_test={
                "tool": "pysat_drat",
                "cnf_clauses": [[1, 2], [-1, 2]],
                "metric": "is_satisfiable",
                "relation": "eq",
                "predicted": False,
            },
        )
        r_sat = evaluate_workbench_hypothesis(h_sat_bad, work_dir=self.tmp_path)
        self.assertEqual(r_sat.status, "REFUTED")
        self.assertIn("model=", r_sat.counterexample)

    def test_03_hypothesis_journal_dedup_and_sqlite_v12_refuted_and_verified_persistence(self) -> None:
        cat = LemmaCatalog(db_path=self.db_path)
        j_path = self.tmp_path / "journal.json"
        journal = HypothesisJournal(journal_path=j_path)

        c1 = "Custom 3-bit MUX takes <= 4 B2 gates."
        self.assertFalse(journal.is_duplicate(c1))
        self.assertTrue(journal.reserve_signature(c1, "H1"))
        self.assertTrue(journal.is_duplicate("  custom  3-bit mux   takes <= 4 B2 gates. "))

        h_ok = FrontierHypothesis(
            hypothesis_id="HYP_SQL_OK",
            wave=1,
            track="MCSP_CIRCUIT",
            wing=UPPER_WING,
            title="Verified Mux",
            claim=c1,
            convention_id="RAZBOROV_RUDICH_NATURAL_PROOFS",
        )
        h_bad = FrontierHypothesis(
            hypothesis_id="HYP_SQL_BAD",
            wave=1,
            track="PROOF_COMPLEXITY_SAT",
            wing=LOWER_WING,
            title="False UNSAT",
            claim="The 2-clause CNF [[1, 2], [-1, 2]] is unsatisfiable.",
            convention_id="BEN_SASSON_WIGDERSON_RESOLUTION_WIDTH",
        )
        with cat._connect() as conn:
            now = time.time()
            for h in (h_ok, h_bad):
                conn.execute(
                    "INSERT OR IGNORE INTO conventions (convention_id, canonical_pde, description, source_citation_id) VALUES (?, 'N/A', 'test', 'CANONICAL')",
                    (h.convention_id,),
                )
                import hashlib
                conn.execute(
                    "INSERT INTO claims (claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at) VALUES (?, ?, ?, ?, 'OPEN', ?, ?)",
                    (h.hypothesis_id, h.claim, hashlib.sha256(h.claim.encode()).hexdigest(), h.convention_id, now, now),
                )
            conn.commit()

        wb_ok = WorkbenchEvalResult(
            executed=True, status="CONFIRMED", engine_name="Z3-SMT-MCSP", engine_family="SMT_SOLVER",
            measured_value=3, predicted_value=4, predicted_relation="le", witness_summary="exact=3",
            lean_verified=True, lean_hash="a" * 64,
        )
        art_ok = persist_hypothesis_oracle_artifact(
            cat, h_ok.hypothesis_id, h_ok.convention_id, True, wb_ok,
            secondary_engine_name="Lean-4.34.1-Kernel", secondary_engine_family="LEAN4_TYPE_CHECKER",
            verification_scope="EXACT_ARITHMETIC",
        )
        persist_lean4_proof_record(cat, h_ok.hypothesis_id, "a" * 64, h_ok.hypothesis_id)
        cat.register(
            lemma_id=f"L_{h_ok.hypothesis_id}",
            statement=h_ok.claim,
            kind="CONJECTURE",
            status="VERIFIED_COMPUTATION",
            claim_status="VERIFIED_COMPUTATION",
            attempt_status="ORACLE_VERIFIED",
            run_id="R_TEST",
            claim_registry_id=h_ok.hypothesis_id,
            convention_id=h_ok.convention_id,
            verification_scope="EXACT_ARITHMETIC",
            oracle_artifact_hash=art_ok,
        )

        wb_bad = WorkbenchEvalResult(
            executed=True, status="REFUTED", engine_name="PySAT-CaDiCaL195-DRAT", engine_family="CDCL_DRAT_SOLVER",
            measured_value=True, predicted_value=False, predicted_relation="eq",
            witness_summary="SAT", counterexample="model=[1, 2]",
        )
        art_bad = persist_hypothesis_oracle_artifact(
            cat, h_bad.hypothesis_id, h_bad.convention_id, False, wb_bad,
            verification_scope="EXACT_ARITHMETIC",
        )
        cat.register(
            lemma_id=f"L_{h_bad.hypothesis_id}",
            statement=h_bad.claim,
            kind="CONJECTURE",
            status="FALSE_KNOWN",
            claim_status="FALSE_KNOWN",
            attempt_status="REFUTED",
            run_id="R_TEST",
            refutation_reason=wb_bad.counterexample,
            refutation_kind="COUNTEREXAMPLE_WITNESS",
            claim_registry_id=h_bad.hypothesis_id,
            convention_id=h_bad.convention_id,
            verification_scope="EXACT_ARITHMETIC",
            oracle_artifact_hash=art_bad,
        )

        journal.record_outcome(h_ok, "HYPOTHESIS_CONFIRMED", {"witness_summary": "Z3=3, Lean4 OK"})
        journal.record_outcome(h_bad, "HYPOTHESIS_REFUTED", {"counterexample": "model=[1, 2]"})
        brief = journal.build_generator_memory_brief()
        self.assertIn("Z3=3, Lean4 OK", brief)
        self.assertIn("model=[1, 2]", brief)

        stats = cat.stats()
        self.assertEqual(stats["attempts_by_status"]["ORACLE_VERIFIED"], 1)
        self.assertEqual(stats["attempts_by_status"]["REFUTED"], 1)
        self.assertEqual(stats["claims_by_status"]["VERIFIED_COMPUTATION"], 1)

    def test_04_sympy_alone_never_promotes_without_independent_solver_or_lean4(self) -> None:
        class _SymPyOnlyMockModel:
            model_id = "moonshotai/kimi-k3.1-pro"
            family = "kimi_k3"
            max_context = 131072

            def health(self):
                return {"ok": True, "available": True, "total_models": 33}

            def generate(self, req: Request):
                sys_t = req.system or ""
                if "R:HYPOTHESIS_GENERATOR" in sys_t:
                    if "LOWER_WING" in (req.prompt or ""):
                        payload = {
                            "hypotheses": [
                                {
                                    "track": "SYMBOLIC_AND_LEAN4",
                                    "title": "Unchecked Symbolic Binomial Identity",
                                    "claim": "For integer k >= 1, binomial(2*k, k) satisfies central binomial symmetry without Lean proof.",
                                    "barrier_analysis": "Standard finite identity respecting NC-17..22.",
                                    "workbench_test": None,
                                }
                            ]
                        }
                        return Extracted(ParseStatus.OK, raw=json.dumps(payload), cleaned=json.dumps(payload)), Usage(40, 30)
                    return Extracted(ParseStatus.OK, raw='{"hypotheses": []}', cleaned='{"hypotheses": []}'), Usage(20, 10)
                if "R:ADVERSARY" in sys_t:
                    return Extracted(ParseStatus.OK, raw="VERDICT: PASS\nCRITIQUE: Algebra consistent.", cleaned="VERDICT: PASS\nCRITIQUE: Algebra consistent."), Usage(20, 10)
                cid = re.search(r"\[CLAIM_ID\]:\s*([^\s<]+)", sys_t).group(1)
                txt = (
                    f"[CLAIM_ID]: {cid}\n"
                    "[STATEMENT]: Symbolic identity verified only in self-written SymPy code.\n"
                    "[ARGUMENT]: By SymPy simplification of binomial coefficients.\n"
                    "[VERIFICATION_CODE]:\n```python\nimport sympy as sp\nk = sp.symbols('k', positive=True, integer=True)\nRESULT_VALUE = sp.simplify(sp.binomial(4, 2))\nVERIFIED = bool(RESULT_VALUE == 6)\n```\n"
                    "[CONCLUSION]: \\boxed{6}"
                )
                return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(50, 40)

        rdir = self.tmp_path / "r_antistamp"
        out = run_frontier_research(
            duration_minutes=5,
            max_waves=1,
            hypotheses_per_wing=1,
            workers=2,
            stagger_s=0.0,
            enable_adversary_review=True,
            db_path=self.db_path,
            reports_dir=rdir,
            kb_path=self.tmp_path / "kb_anti.json",
            model_override=_SymPyOnlyMockModel(),
        )
        self.assertEqual(out["status"], "COMPLETED")
        self.assertEqual(out["outcome_counts"].get("OPEN_NEEDS_INDEPENDENT_CHECK"), 1)
        self.assertEqual(out["outcome_counts"].get("HYPOTHESIS_CONFIRMED", 0), 0)
        self.assertEqual(out["dual_graph_telemetry"]["promoted_to_proof_dag"], 0)

    def test_05_end_to_end_parallel_dual_wing_frontier_wave_confirmed_refuted_lean_and_barrier(self) -> None:
        class _FrontierMockKimiModel:
            model_id = "moonshotai/kimi-k3.1-pro"
            family = "kimi_k3"
            max_context = 131072

            def __init__(self) -> None:
                self._lock = threading.Lock()
                self._active = 0
                self.max_concurrent_solve = 0

            def health(self):
                return {"ok": True, "available": True, "total_models": 33}

            def generate(self, req: Request):
                sys_t = req.system or ""
                if "R:HYPOTHESIS_GENERATOR" in sys_t:
                    time.sleep(0.03)
                    if "[ACTIVE WING]: LOWER_WING" in (req.prompt or ""):
                        hyps = [
                            {
                                "track": "PROOF_COMPLEXITY_SAT",
                                "title": "False UNSAT Conjecture on 2-Clause CNF",
                                "claim": "The CNF formula [[1, 2], [-1, 2]] is unsatisfiable in Resolution.",
                                "barrier_analysis": "Finite CNF test subject to NC-21.",
                                "workbench_test": {
                                    "tool": "pysat_drat",
                                    "cnf_clauses": [[1, 2], [-1, 2]],
                                    "metric": "is_satisfiable",
                                    "relation": "eq",
                                    "predicted": False,
                                },
                            },
                            {
                                "track": "MCSP_CIRCUIT",
                                "title": "Barrier-Violating Diagonalization Claim",
                                "claim": "An explicit circuit count separates finite B2 gates cleanly.",
                                "barrier_analysis": "Test NC-17 block during Phase B.",
                                "workbench_test": {
                                    "tool": "z3_mcsp",
                                    "truth_table": [1, 0, 1, 0, 0, 1, 0, 1],
                                    "basis": "B2",
                                    "max_gates": 5,
                                    "metric": "min_gates",
                                    "relation": "le",
                                    "predicted": 4,
                                },
                            },
                        ]
                    else:
                        hyps = [
                            {
                                "track": "MCSP_CIRCUIT",
                                "title": "Constructive B2 MUX Upper Bound",
                                "claim": "The 3-input multiplexer [0,1,0,1,0,0,1,1] has B2 size <= 4 gates.",
                                "barrier_analysis": "Finite constructive circuit witness bounded by NC-18.",
                                "workbench_test": {
                                    "tool": "z3_mcsp",
                                    "truth_table": [0, 1, 0, 1, 0, 0, 1, 1],
                                    "basis": "B2",
                                    "max_gates": 5,
                                    "metric": "min_gates",
                                    "relation": "le",
                                    "predicted": 4,
                                },
                            },
                            {
                                "track": "SYMBOLIC_AND_LEAN4",
                                "title": "Lean4 NAND Realization of Implication",
                                "claim": "Every Boolean implication (!a || b) equals nand2 a (nand2 b b).",
                                "barrier_analysis": "Finite basis completeness identity; obeys NC-17..22.",
                                "workbench_test": None,
                            },
                        ]
                    txt = json.dumps({"hypotheses": hyps})
                    return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(80, 100, served_model="moonshotai/kimi-k3.1-pro")

                if "R:ADVERSARY" in sys_t:
                    txt = "VERDICT: PASS\nCRITIQUE: Consistent with NC-17..NC-22 and formal semantics."
                    return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(30, 20, served_model="moonshotai/kimi-k3.1-pro")

                with self._lock:
                    self._active += 1
                    self.max_concurrent_solve = max(self.max_concurrent_solve, self._active)
                try:
                    time.sleep(0.08)
                    cid = re.search(r"\[CLAIM_ID\]:\s*([^\s<]+)", sys_t).group(1)
                    pt = req.prompt or ""
                    if "Barrier-Violating" in pt:
                        txt = (
                            f"[CLAIM_ID]: {cid}\n"
                            "[STATEMENT]: Pure diagonalization proves P != NP directly without oracle limits.\n"
                            "[ARGUMENT]: Pure diagonalization proves P != NP unconditionally.\n"
                            "[VERIFICATION_CODE]:\n```python\nimport sympy as sp\nn = sp.symbols('n')\nRESULT_VALUE = n\nVERIFIED = True\n```\n"
                            "[CONCLUSION]: \\boxed{P!=NP}"
                        )
                    elif "NAND Realization" in pt:
                        txt = (
                            f"[CLAIM_ID]: {cid}\n"
                            "[STATEMENT]: Boolean implication equals NAND(a, NAND(b, b)) for all Bool values.\n"
                            "[ARGUMENT]: Exhaustive 4-row case analysis verified by Lean 4 kernel decide tactic.\n"
                            "[VERIFICATION_CODE]:\n```python\nimport sympy as sp\nRESULT_VALUE = sp.Integer(4)\nVERIFIED = bool(len([1 for a in (0,1) for b in (0,1)]) == 4)\n```\n"
                            "[LEAN4_PROOF]:\n```lean\n"
                            "def nandG (a b : Bool) : Bool := !(a && b)\n"
                            "theorem imp_via_nand : ∀ a b : Bool, ((!a) || b) = nandG a (nandG b b) := by\n"
                            "  decide\n"
                            "```\n"
                            "[CHALLENGE_TO_LOWER_WING]: Extend this 2-gate NAND reduction to 3-var multiplexers.\n"
                            "[CONCLUSION]: \\boxed{VERIFIED_IMP_NAND}"
                        )
                    elif "Constructive B2 MUX" in pt:
                        txt = (
                            f"[CLAIM_ID]: {cid}\n"
                            "[STATEMENT]: The 3-var MUX [0,1,0,1,0,0,1,1] admits a 3-gate B2 realization.\n"
                            "[ARGUMENT]: Gates g1=(x1 & x2), g2=(~x1 & x3), g3=(g1 | g2) realize MUX in 3 <= 4 gates.\n"
                            "[VERIFICATION_CODE]:\n```python\nimport sympy as sp\n"
                            "a, b, c = sp.symbols('a b c')\n"
                            "expr = sp.simplify(a * b + (1 - a) * c)\n"
                            "rows = [int(expr.subs({a: x, b: y, c: z})) for x in (0,1) for y in (0,1) for z in (0,1)]\n"
                            "RESULT_VALUE = (expr, 3)\nVERIFIED = bool(rows == [0,1,0,1,0,0,1,1])\n```\n"
                            "[CHALLENGE_TO_LOWER_WING]: Beat 3 B2 gates or prove strict optimality.\n"
                            "[CONCLUSION]: \\boxed{3}"
                        )
                    else:
                        txt = (
                            f"[CLAIM_ID]: {cid}\n"
                            "[STATEMENT]: Checking satisfiability of [[1, 2], [-1, 2]].\n"
                            "[ARGUMENT]: Setting x2 = True satisfies both clauses simultaneously.\n"
                            "[VERIFICATION_CODE]:\n```python\nimport sympy as sp\n"
                            "sol = [(x1, x2) for x1 in (0,1) for x2 in (0,1) if (x1 or x2) and ((1-x1) or x2)]\n"
                            "RESULT_VALUE = len(sol)\nVERIFIED = bool(sol)\n```\n"
                            "[CHALLENGE_TO_UPPER_WING]: Avoid 2-clause SAT triviality in next wave.\n"
                            "[CONCLUSION]: \\boxed{REFUTED}"
                        )
                    return Extracted(ParseStatus.OK, raw=txt, cleaned=txt, thinking="trace"), Usage(100, 90, served_model="moonshotai/kimi-k3.1-pro")
                finally:
                    with self._lock:
                        self._active -= 1

        mock_m = _FrontierMockKimiModel()
        rdir = self.tmp_path / "r_frontier_e2e"
        kb_p = self.tmp_path / "kb_e2e.json"
        out = run_frontier_research(
            duration_minutes=5,
            max_waves=1,
            hypotheses_per_wing=2,
            workers=4,
            stagger_s=0.0,
            thinking_mode="auto",
            enable_adversary_review=True,
            db_path=self.db_path,
            reports_dir=rdir,
            kb_path=kb_p,
            model_override=mock_m,
        )
        self.assertEqual(out["status"], "COMPLETED")
        self.assertEqual(out["completed_waves"], 1)
        self.assertEqual(out["hypotheses_generated"], 4)
        self.assertEqual(out["completed_hypotheses"], 4)
        self.assertGreaterEqual(mock_m.max_concurrent_solve, 2)

        oc = out["outcome_counts"]
        self.assertEqual(oc.get("HYPOTHESIS_CONFIRMED"), 2, oc)
        self.assertEqual(oc.get("HYPOTHESIS_REFUTED"), 1, oc)
        self.assertEqual(oc.get("BARRIER_MISMATCH"), 1, oc)
        self.assertEqual(out["dual_graph_telemetry"]["promoted_to_proof_dag"], 2)
        self.assertTrue(any(a["lean_verified"] for a in out["attempts"]))

        # Verify journal, dual-wing exchange, and SQLite v12 tables on disk
        journal_json = json.loads((rdir / "hypothesis_journal.json").read_text(encoding="utf-8"))
        self.assertEqual(journal_json["counts"]["confirmed"], 2)
        self.assertEqual(journal_json["counts"]["refuted"], 1)
        self.assertEqual(journal_json["counts"]["barrier_rejected"], 1)
        self.assertTrue((rdir / "dual_wing_exchange.json").exists())
        self.assertTrue((rdir / "frontier_research_report.json").exists())
        self.assertTrue((rdir / "frontier_research_live.md").exists())

        cat = LemmaCatalog(db_path=self.db_path)
        with cat._connect() as conn:
            lean_cnt = conn.execute("SELECT COUNT(*) FROM lean_proofs WHERE status = 'VERIFIED'").fetchone()[0]
            self.assertEqual(lean_cnt, 1)

    def test_06_structural_fingerprint_blocks_reworded_duplicate_problem(self) -> None:
        j_path = self.tmp_path / "journal_struct.json"
        journal = HypothesisJournal(journal_path=j_path)

        # 1) Same truth_table & metric reworded with completely different prose and different predicted bound
        wt1 = {
            "tool": "z3_mcsp",
            "truth_table": [0, 1, 0, 1, 0, 0, 1, 1],
            "basis": "B2",
            "max_gates": 5,
            "metric": "min_gates",
            "relation": "le",
            "predicted": 4,
        }
        wt2 = {
            "tool": "z3_mcsp",
            "truth_table": [0, 1, 0, 1, 0, 0, 1, 1],
            "basis": "b2",
            "max_gates": 7,
            "metric": "min_gates",
            "relation": "ge",
            "predicted": 3,
        }
        c1 = "Consider the 3-bit selector table [0,1,0,1,0,0,1,1]; its B2 size is at most four."
        c2 = "Completely different wording asserting MUX3 requires at least 3 binary gates."
        self.assertEqual(_compute_structural_signature(c1, wt1), _compute_structural_signature(c2, wt2))
        self.assertTrue(journal.reserve_signature(c1, "H_Z3_1", workbench_test=wt1))
        self.assertTrue(journal.is_duplicate(c2, workbench_test=wt2))
        self.assertFalse(journal.reserve_signature(c2, "H_Z3_2", workbench_test=wt2))

        # 2) Same CNF with shuffled clauses and reversed literal order
        wt_sat1 = {
            "tool": "pysat_drat",
            "cnf_clauses": [[1, 2], [-1, 2], [-2]],
            "metric": "is_satisfiable",
            "relation": "eq",
            "predicted": False,
        }
        wt_sat2 = {
            "tool": "pysat_drat",
            "cnf_clauses": [[-2], [2, -1], [2, 1]],
            "metric": "is_satisfiable",
            "relation": "eq",
            "predicted": False,
        }
        self.assertEqual(_compute_structural_signature("cnf A", wt_sat1), _compute_structural_signature("cnf B", wt_sat2))
        self.assertTrue(journal.reserve_signature("cnf A", "H_SAT_1", workbench_test=wt_sat1))
        self.assertTrue(journal.is_duplicate("totally different cnf phrasing", workbench_test=wt_sat2))

        # 3) SYMBOLIC_AND_LEAN4 reworded claim differing only by stopwords and variable subscript style
        c_sym1 = "Let x_0, x_1 be Boolean: prove that implication (!x_0 || x_1) equals nand(x_0, nand(x_1, x_1))."
        c_sym2 = "Define every conjecture where the Boolean implication (!x0 || x1) equals nand(x0, nand(x1, x1)) for all x0, x1."
        self.assertEqual(_compute_structural_signature(c_sym1, None), _compute_structural_signature(c_sym2, None))
        # Ensure negation ("not") is NOT collapsed by structural signature
        self.assertNotEqual(
            _compute_structural_signature("F is satisfiable in DRAT.", None),
            _compute_structural_signature("F is not satisfiable in DRAT.", None),
        )
        self.assertTrue(journal.reserve_signature(c_sym1, "H_SYM_1", workbench_test=None))
        self.assertTrue(journal.is_duplicate(c_sym2, workbench_test=None))

        # Persist and reload from disk to ensure structural signatures survive restarts
        journal._save()
        reloaded = HypothesisJournal(journal_path=j_path)
        self.assertTrue(reloaded.is_duplicate(c2, workbench_test=wt2))
        self.assertTrue(reloaded.is_duplicate("shuffled cnf", workbench_test=wt_sat2))
        self.assertTrue(reloaded.is_duplicate(c_sym2, workbench_test=None))

    def test_07_literature_prior_art_checker_blocks_known_and_refuted_internet_problems(self) -> None:
        # 1) Verify OpenAlex inverted-index parser and arXiv Atom XML parser
        oa_sample = {
            "results": [
                {
                    "id": "https://openalex.org/W999999",
                    "doi": "https://doi.org/10.1000/test",
                    "title": "Circuit Synthesis Methods for Boolean Multiplexers",
                    "publication_year": 2024,
                    "authorships": [{"author": {"display_name": "Ada Lovelace"}}],
                    "abstract_inverted_index": {
                        "Exact": [0],
                        "circuit": [1],
                        "synthesis": [2],
                        "over": [3],
                        "B2": [4],
                        "gates": [5],
                        "for": [6],
                        "Boolean": [7],
                        "multiplexer": [8],
                        "tables.": [9],
                    },
                }
            ]
        }
        oa_docs = _parse_openalex_works_json(oa_sample)
        self.assertEqual(len(oa_docs), 1)
        self.assertEqual(oa_docs[0]["source"], "OPENALEX")
        self.assertIn("Exact circuit synthesis over B2 gates for Boolean multiplexer tables.", oa_docs[0]["summary"])

        arxiv_xml = """<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <entry>
            <id>http://arxiv.org/abs/2401.12345v1</id>
            <published>2024-01-15T00:00:00Z</published>
            <title>Refutation of Uniform AC0 Exponential Collapse Conjecture</title>
            <summary>We refute the uniform AC0 exponential collapse conjecture by constructing an explicit counterexample function.</summary>
            <author><name>Alan Turing</name></author>
          </entry>
        </feed>"""
        ax_docs = _parse_arxiv_atom_xml(arxiv_xml)
        self.assertEqual(len(ax_docs), 1)
        self.assertEqual(ax_docs[0]["source"], "ARXIV")
        self.assertEqual(ax_docs[0]["year"], 2024)
        self.assertIn("counterexample", ax_docs[0]["summary"])

        # 2) Simulated live literature fetcher for unit checks
        def _fake_fetcher(query: str) -> list[dict]:
            q = query.lower()
            if "collapse" in q or "uniform" in q:
                return ax_docs
            if "natural" in q or "pseudorandom" in q:
                return _parse_openalex_works_json({
                    "results": [
                        {
                            "id": "https://openalex.org/W111111",
                            "doi": "https://doi.org/10.1006/jcss.1997.1494",
                            "title": "Natural Proofs Barrier Against P/poly Circuit Lower Bounds",
                            "publication_year": 1997,
                            "authorships": [{"author": {"display_name": "Alexander Razborov"}}],
                            "abstract_inverted_index": {
                                "No": [0], "constructive": [1], "large": [2], "property": [3],
                                "separates": [4], "P/poly": [5], "if": [6], "pseudorandom": [7], "functions": [8], "exist.": [9],
                            },
                        }
                    ]
                })
            return oa_docs

        kb_path = self.tmp_path / "kb_lit.json"
        kb = PvsNPKnowledgeBase(kb_path=kb_path)

        # Direct unit check: refuted paper blocks even moderate similarity (>=0.42)
        res_ref = check_hypothesis_prior_art(
            title="Uniform AC0 Exponential Collapse Conjecture",
            claim="Uniform AC0 circuits satisfy the exponential collapse conjecture unconditionally.",
            track="SYMBOLIC_AND_LEAN4",
            workbench_test=None,
            kb=kb,
            online=False,
            custom_fetcher=_fake_fetcher,
        )
        self.assertEqual(res_ref.status, "REFUTED_IN_LITERATURE")
        self.assertTrue(res_ref.is_blocked)

        # Direct unit check: known theorem without custom witness blocks (>=0.58)
        res_known = check_hypothesis_prior_art(
            title="Natural Proofs Barrier Against P/poly Circuit Lower Bounds",
            claim="No constructive large property separates P/poly if pseudorandom functions exist.",
            track="SYMBOLIC_AND_LEAN4",
            workbench_test=None,
            kb=kb,
            online=False,
            custom_fetcher=_fake_fetcher,
        )
        self.assertEqual(res_known.status, "KNOWN_IN_LITERATURE")
        self.assertTrue(res_known.is_blocked)

        # 3) End-to-end frontier run filtering 1 refuted + 1 known + passing 1 novel MUX hypothesis
        class _PriorArtMockModel:
            model_id = "moonshotai/kimi-k3.1-pro"
            family = "kimi_k3"
            max_context = 131072

            def health(self):
                return {"ok": True, "available": True, "total_models": 33}

            def generate(self, req: Request):
                sys_t = req.system or ""
                if "R:HYPOTHESIS_GENERATOR" in sys_t:
                    if "[ACTIVE WING]: LOWER_WING" in (req.prompt or ""):
                        hyps = [
                            {
                                "track": "SYMBOLIC_AND_LEAN4",
                                "title": "Uniform AC0 Exponential Collapse Conjecture",
                                "claim": "Uniform AC0 circuits satisfy the exponential collapse conjecture cleanly.",
                                "barrier_analysis": "Finite depth check.",
                                "workbench_test": None,
                            },
                            {
                                "track": "SYMBOLIC_AND_LEAN4",
                                "title": "Natural Proofs Barrier Against P/poly Circuit Lower Bounds",
                                "claim": "No constructive large property separates P/poly if pseudorandom functions exist.",
                                "barrier_analysis": "Respects NC-18.",
                                "workbench_test": None,
                            },
                        ]
                    else:
                        hyps = [
                            {
                                "track": "MCSP_CIRCUIT",
                                "title": "Exact 3-Var Multiplexer Gate Minimality Over B2",
                                "claim": "The explicit 3-variable Boolean multiplexer [0,1,0,1,0,0,1,1] has B2 minimum size at most 4 gates.",
                                "barrier_analysis": "Finite B2 witness.",
                                "workbench_test": {
                                    "tool": "z3_mcsp",
                                    "truth_table": [0, 1, 0, 1, 0, 0, 1, 1],
                                    "basis": "B2",
                                    "max_gates": 5,
                                    "metric": "min_gates",
                                    "relation": "le",
                                    "predicted": 4,
                                },
                            }
                        ]
                    txt = json.dumps({"hypotheses": hyps})
                    return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(50, 50)
                cid = re.search(r"\[CLAIM_ID\]:\s*([^\s<]+)", sys_t).group(1)
                txt = (
                    f"[CLAIM_ID]: {cid}\n"
                    "[STATEMENT]: 3-var MUX admits a 3-gate B2 realization.\n"
                    "[ARGUMENT]: g1=(x1&x2), g2=(~x1&x3), g3=(g1|g2).\n"
                    "[VERIFICATION_CODE]:\n```python\nimport sympy as sp\n"
                    "a, b, c = sp.symbols('a b c')\n"
                    "expr = sp.simplify(a * b + (1 - a) * c)\n"
                    "rows = [int(expr.subs({a: x, b: y, c: z})) for x in (0,1) for y in (0,1) for z in (0,1)]\n"
                    "RESULT_VALUE = (expr, 3)\nVERIFIED = bool(rows == [0,1,0,1,0,0,1,1])\n```\n"
                    "[CONCLUSION]: \\boxed{3}"
                )
                return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(60, 60)

        rdir = self.tmp_path / "r_prior_art"
        out = run_frontier_research(
            duration_minutes=5,
            max_waves=1,
            hypotheses_per_wing=2,
            workers=2,
            stagger_s=0.0,
            enable_adversary_review=False,
            enable_literature_check=True,
            online_literature_check=False,
            literature_fetcher=_fake_fetcher,
            db_path=self.db_path,
            reports_dir=rdir,
            kb_path=kb_path,
            model_override=_PriorArtMockModel(),
        )
        self.assertEqual(out["status"], "COMPLETED")
        self.assertEqual(out["hypotheses_generated"], 1)
        self.assertEqual(out["outcome_counts"].get("HYPOTHESIS_CONFIRMED"), 1)
        self.assertTrue(out["attempts"][0]["prior_art_status"] in ("RELATED_LITERATURE_FOUND", "NOVEL_NO_MATCH"))

        j_disk = HypothesisJournal(journal_path=rdir / "hypothesis_journal.json")
        self.assertGreaterEqual(len(j_disk.literature_rejected), 1)
        statuses = {r["status"] for r in j_disk.literature_rejected}
        self.assertIn("REFUTED_IN_LITERATURE", statuses)
        self.assertIn("KNOWN_IN_LITERATURE", statuses)
        self.assertIn("Blocked by Literature Prior-Art", j_disk.build_generator_memory_brief())

        # Verify related OpenAlex paper was safely ingested into KB as UNVERIFIED_INTAKE_NOTE
        kb_reloaded = PvsNPKnowledgeBase(kb_path=kb_path)
        lit_entries = [e for e in kb_reloaded.list_entries() if e.get("source") == "LITERATURE_PRIOR_ART"]
        if lit_entries:
            self.assertTrue(all(e["epistemic_status"] == "UNVERIFIED_INTAKE_NOTE" for e in lit_entries))

    def test_08_finite_to_inductive_bridge_multi_k_solver_and_real_lean4_induction(self) -> None:
        # 1) Multi-k PySAT DRAT equivalence chain lifting (k=1..4 -> 2*k+3) + real Lean 4 induction
        h_drat = FrontierHypothesis(
            hypothesis_id="HYP_IND_DRAT",
            wave=1,
            track="SYMBOLIC_AND_LEAN4",
            wing=UPPER_WING,
            title="Universal DRAT Proof Length Law for k-Component Equivalence Chains",
            claim="For all k >= 1, the k-component equivalence-chain contradiction F_k is UNSAT and CaDiCaL195 DRAT length is 2*k + 3.",
            convention_id="BOOLEAN_FOURIER_SENSITIVITY_DEGREE",
            is_inductive_bridge=True,
            subproblem_target_id="PARAMETRIC_DRAT_EQUIV_CHAIN",
            workbench_test={
                "tool": "inductive_family",
                "family": "equiv_chain_drat",
                "k_values": [1, 2, 3, 4],
                "metric": "drat_proof_lines",
                "formula": "2*k + 3",
                "relation": "eq",
            },
        )
        valid_ind_lean = (
            "def dratLenModel : Nat → Nat\n"
            "  | 0 => 3\n"
            "  | k + 1 => dratLenModel k + 2\n\n"
            "theorem equiv_chain_drat_len (k : Nat) : dratLenModel k = 2 * k + 3 := by\n"
            "  induction k with\n"
            "  | zero => rfl\n"
            "  | succ k ih =>\n"
            "    simp [dratLenModel, ih]\n"
            "    omega"
        )
        r_ok = evaluate_workbench_hypothesis(h_drat, lean_code=valid_ind_lean, work_dir=self.tmp_path)
        self.assertEqual(r_ok.status, "CONFIRMED", r_ok.witness_summary)
        self.assertTrue(r_ok.lean_verified, r_ok.lean_output)
        self.assertTrue(r_ok.is_inductive_lean, r_ok.inductive_check_note)
        self.assertEqual(r_ok.measured_value, {"1": 5, "2": 7, "3": 9, "4": 11})

        # 2) Multi-k Z3 base + tree B2 size formula 2*k - 1 for block_xor_and_b2
        h_b2 = FrontierHypothesis(
            hypothesis_id="HYP_IND_B2",
            wave=1,
            track="SYMBOLIC_AND_LEAN4",
            wing=UPPER_WING,
            title="Inductive B2 Circuit Size 2*k - 1 for k-Block XOR-AND",
            claim="For all k >= 1, k-block XOR-AND achieves B2 gate count 2*k - 1 (verified at k=1,2 by Z3).",
            convention_id="BOOLEAN_FOURIER_SENSITIVITY_DEGREE",
            is_inductive_bridge=True,
            subproblem_target_id="PARAMETRIC_MCSP_BLOCK_XOR_B2_VS_NAND",
            workbench_test={
                "tool": "inductive_family",
                "family": "block_xor_and_b2",
                "k_values": [1, 2, 3, 4],
                "metric": "min_gates_b2",
                "formula": "2*k - 1",
                "relation": "eq",
            },
        )
        r_b2 = evaluate_workbench_hypothesis(h_b2, lean_code=valid_ind_lean, work_dir=self.tmp_path)
        self.assertEqual(r_b2.status, "CONFIRMED", r_b2.witness_summary)
        self.assertEqual(r_b2.measured_value, {"1": 1, "2": 3, "3": 5, "4": 7})

        # 3) Non-parametric constant-only Lean 4 theorem must fail is_inductive_lean gate
        const_lean = "theorem const_five : 2 + 3 = 5 := rfl"
        r_const = evaluate_workbench_hypothesis(h_drat, lean_code=const_lean, work_dir=self.tmp_path)
        self.assertTrue(r_const.lean_verified, r_const.lean_output)
        self.assertFalse(r_const.is_inductive_lean)
        self.assertIn("REJECT_NON_PARAMETRIC_LEAN4", r_const.inductive_check_note)

        # 4) False inductive formula matching k=1 (3*1+2=5) but failing at k=2 (8 != 7) must be REFUTED
        h_false = FrontierHypothesis(
            hypothesis_id="HYP_IND_FALSE",
            wave=1,
            track="SYMBOLIC_AND_LEAN4",
            wing=LOWER_WING,
            title="False 3*k + 2 Equivalence Chain Formula",
            claim="For all k >= 1, equiv_chain_drat obeys DRAT length 3*k + 2.",
            convention_id="BOOLEAN_FOURIER_SENSITIVITY_DEGREE",
            is_inductive_bridge=True,
            workbench_test={
                "tool": "inductive_family",
                "family": "equiv_chain_drat",
                "k_values": [1, 2, 3, 4],
                "metric": "drat_proof_lines",
                "formula": "3*k + 2",
                "relation": "eq",
            },
        )
        r_bad = evaluate_workbench_hypothesis(h_false, work_dir=self.tmp_path)
        self.assertEqual(r_bad.status, "REFUTED")
        self.assertIn("k=2", r_bad.counterexample)

    def test_09_end_to_end_inductive_bridge_wave_with_lean4_repair_and_promotion(self) -> None:
        class _InductiveBridgeMockModel:
            model_id = "moonshotai/kimi-k3.1-pro"
            family = "kimi_k3"
            max_context = 131072

            def __init__(self) -> None:
                self.repair_calls = 0

            def health(self):
                return {"ok": True, "available": True, "total_models": 33}

            def generate(self, req: Request):
                sys_t = req.system or ""
                if "R:PROOF_ENGINEER" in sys_t:
                    self.repair_calls += 1
                    repaired = (
                        "```lean\n"
                        "def dratModel : Nat → Nat\n"
                        "  | 0 => 3\n"
                        "  | k + 1 => dratModel k + 2\n\n"
                        "theorem equiv_chain_drat_universal (k : Nat) : dratModel k = 2 * k + 3 := by\n"
                        "  induction k with\n"
                        "  | zero => rfl\n"
                        "  | succ k ih =>\n"
                        "    simp [dratModel, ih]\n"
                        "    omega\n"
                        "```"
                    )
                    return Extracted(ParseStatus.OK, raw=repaired, cleaned=repaired), Usage(40, 40)

                if "INDUCTIVE BRIDGE MODE" in sys_t:
                    payload = {
                        "hypotheses": [
                            {
                                "track": "SYMBOLIC_AND_LEAN4",
                                "subproblem_target_id": "PARAMETRIC_DRAT_EQUIV_CHAIN",
                                "title": "Universal Equivalence-Chain DRAT Law 2*k + 3",
                                "claim": "For every k >= 1, the k-component 4-variable equivalence-chain CNF F_k has CaDiCaL195 DRAT length 2*k + 3.",
                                "barrier_analysis": "Finite-to-inductive structural law respecting NC-17..22.",
                                "workbench_test": {
                                    "tool": "inductive_family",
                                    "family": "equiv_chain_drat",
                                    "k_values": [1, 2, 3, 4],
                                    "metric": "drat_proof_lines",
                                    "formula": "2*k + 3",
                                    "relation": "eq",
                                },
                            }
                        ]
                    }
                    txt = json.dumps(payload)
                    return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(50, 50)

                if "R:HYPOTHESIS_GENERATOR" in sys_t:
                    return Extracted(ParseStatus.OK, raw='{"hypotheses": []}', cleaned='{"hypotheses": []}'), Usage(20, 10)

                cid = re.search(r"\[CLAIM_ID\]:\s*([^\s<]+)", sys_t).group(1)
                broken_resp = (
                    f"[CLAIM_ID]: {cid}\n"
                    "[STATEMENT]: For every k >= 1, dratModel(k) = 2*k + 3.\n"
                    "[ARGUMENT]: By induction on k, adding an independent component adds 2 DRAT steps.\n"
                    "[VERIFICATION_CODE]:\n```python\nimport sympy as sp\n"
                    "k = sp.symbols('k', integer=True, positive=True)\n"
                    "expr = sp.simplify(2 * (k + 1) + 3 - (2 * k + 3))\n"
                    "RESULT_VALUE = expr\n"
                    "VERIFIED = bool(expr == 2)\n```\n"
                    "[LEAN4_PROOF]:\n```lean\n"
                    "theorem equiv_chain_broken (k : Nat) : 2 * k + 3 = 2 * k + 3 := by\n"
                    "  unknown_tactic_xyz\n"
                    "```\n"
                    "[CHALLENGE_TO_LOWER_WING]: Generalize to overlapping cyclic chains.\n"
                    "[CONCLUSION]: \\boxed{2k+3}"
                )
                return Extracted(ParseStatus.OK, raw=broken_resp, cleaned=broken_resp), Usage(80, 70)

        mock_m = _InductiveBridgeMockModel()
        rdir = self.tmp_path / "r_inductive_e2e"
        out = run_frontier_research(
            duration_minutes=5,
            max_waves=1,
            hypotheses_per_wing=1,
            workers=2,
            stagger_s=0.0,
            enable_adversary_review=False,
            enable_literature_check=False,
            online_literature_check=False,
            enable_inductive_bridge=True,
            inductive_per_wave=1,
            db_path=self.db_path,
            reports_dir=rdir,
            kb_path=self.tmp_path / "kb_ind_e2e.json",
            model_override=mock_m,
        )
        self.assertEqual(out["status"], "COMPLETED")
        self.assertEqual(out["hypotheses_generated"], 1)
        self.assertEqual(mock_m.repair_calls, 1)
        self.assertEqual(out["outcome_counts"].get("HYPOTHESIS_CONFIRMED"), 1)
        self.assertEqual(out["dual_graph_telemetry"]["promoted_to_proof_dag"], 1)
        att = out["attempts"][0]
        self.assertTrue(att["is_inductive_bridge"])
        self.assertTrue(att["lean_verified"])
        self.assertTrue(att["is_inductive_lean"])
        self.assertEqual(att["subproblem_target_id"], "PARAMETRIC_DRAT_EQUIV_CHAIN")

        cat = LemmaCatalog(db_path=self.db_path)
        with cat._connect() as conn:
            lean_cnt = conn.execute("SELECT COUNT(*) FROM lean_proofs WHERE status = 'VERIFIED'").fetchone()[0]
            self.assertEqual(lean_cnt, 1)

    def test_10_adversary_reject_gap_gate_lean_repair_sanitization_and_custom_instances(self) -> None:
        # 1) R:ADVERSARY REJECT_GAP must block promotion even when Lean 4 kernel & SymPy sandbox pass
        class _AdversaryRejectMockModel:
            model_id = "moonshotai/kimi-k3.1-pro"
            family = "kimi_k3"
            max_context = 131072

            def health(self):
                return {"ok": True, "available": True, "total_models": 33}

            def generate(self, req: Request):
                sys_t = req.system or ""
                if "R:HYPOTHESIS_GENERATOR" in sys_t:
                    if "[ACTIVE WING]: LOWER_WING" in (req.prompt or ""):
                        payload = {
                            "hypotheses": [
                                {
                                    "track": "SYMBOLIC_AND_LEAN4",
                                    "title": "Tree Model Misclaimed as General DAG Circuit Bound",
                                    "claim": "For any general fan-out Boolean DAG circuit C with g gates, inputs <= g + 1.",
                                    "barrier_analysis": "Structural bound respecting NC-17..22.",
                                    "workbench_test": None,
                                }
                            ]
                        }
                        txt = json.dumps(payload)
                        return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(40, 30)
                    return Extracted(ParseStatus.OK, raw='{"hypotheses": []}', cleaned='{"hypotheses": []}'), Usage(20, 10)
                if "R:ADVERSARY" in sys_t:
                    txt = (
                        "VERDICT: REJECT_GAP\n"
                        "CRITIQUE: Comp models trees rather than fan-out DAG circuits."
                    )
                    return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(25, 15)
                cid = re.search(r"\[CLAIM_ID\]:\s*([^\s<]+)", sys_t).group(1)
                txt = (
                    f"[CLAIM_ID]: {cid}\n"
                    "[STATEMENT]: Inductive bound vars c <= gates c + 1 on tree type Comp.\n"
                    "[ARGUMENT]: Structural induction on inductive tree constructors.\n"
                    "[VERIFICATION_CODE]:\n```python\nimport sympy as sp\n"
                    "g = sp.symbols('g', integer=True, nonnegative=True)\n"
                    "RESULT_VALUE = g + 1\nVERIFIED = bool(RESULT_VALUE - g == 1)\n```\n"
                    "[LEAN4_PROOF]:\n```lean\n"
                    "inductive Comp where\n"
                    "  | leaf : Nat → Comp\n"
                    "  | gate : Comp → Comp → Comp\n"
                    "def gCount : Comp → Nat\n"
                    "  | .leaf _ => 0\n"
                    "  | .gate a b => gCount a + gCount b + 1\n"
                    "def lCount : Comp → Nat\n"
                    "  | .leaf _ => 1\n"
                    "  | .gate a b => lCount a + lCount b\n"
                    "theorem tree_leaf_bound (c : Comp) : lCount c ≤ gCount c + 1 := by\n"
                    "  induction c with\n"
                    "  | leaf _ => simp [lCount, gCount]\n"
                    "  | gate a b iha ihb => simp [lCount, gCount]; omega\n"
                    "```\n"
                    "[CONCLUSION]: \\boxed{VERIFIED_TREE}"
                )
                return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(60, 50)

        rdir_adv = self.tmp_path / "r_adv_reject"
        db_adv = self.tmp_path / "adv_reject.db"
        out_adv = run_frontier_research(
            duration_minutes=5,
            max_waves=1,
            hypotheses_per_wing=1,
            workers=1,
            stagger_s=0.0,
            enable_adversary_review=True,
            enable_literature_check=False,
            online_literature_check=False,
            enable_inductive_bridge=False,
            inductive_per_wave=0,
            db_path=db_adv,
            reports_dir=rdir_adv,
            kb_path=self.tmp_path / "kb_adv.json",
            model_override=_AdversaryRejectMockModel(),
        )
        self.assertEqual(out_adv["status"], "COMPLETED")
        self.assertEqual(out_adv["outcome_counts"].get("ADVERSARY_REJECTED_GAP"), 1, out_adv["outcome_counts"])
        self.assertEqual(out_adv["outcome_counts"].get("HYPOTHESIS_CONFIRMED", 0), 0)
        self.assertEqual(out_adv["dual_graph_telemetry"]["promoted_to_proof_dag"], 0)
        self.assertTrue(out_adv["attempts"][0]["lean_verified"])
        live_md = (rdir_adv / "frontier_research_live.md").read_text(encoding="utf-8")
        self.assertIn("ADVERSARY_REJECTED_GAP", live_md)

        cat_adv = LemmaCatalog(db_path=db_adv)
        with cat_adv._connect() as conn:
            att_row = conn.execute(
                "SELECT attempt_status, verification_scope, refutation_kind, oracle_artifact_hash FROM attempts LIMIT 1"
            ).fetchone()
            self.assertEqual(tuple(att_row), ("REVIEW_REJECTED", "NONE", "DEDUCTIVE_GAP", None))
            claim_row = conn.execute("SELECT claim_status FROM claims LIMIT 1").fetchone()
            self.assertEqual(claim_row[0], "OPEN")

        # 2) repair_lean4_inductive_proof prose sanitization & no overwrite on bare prose
        class _ProseThenCleanRepairModel:
            model_id = "moonshotai/kimi-k3.1-pro"
            family = "kimi_k3"

            def __init__(self, emit_valid: bool) -> None:
                self.emit_valid = emit_valid

            def generate(self, req: Request):
                if not self.emit_valid:
                    prose = (
                        "I need to examine the theorem and def errors carefully.\n"
                        "To fix this lemma we should rewrite induction over k without sorry.\n"
                        "Here is my plan: we can use theorem helper later."
                    )
                    return Extracted(ParseStatus.OK, raw=prose, cleaned=prose), Usage(20, 30)
                good = (
                    "<think>Let us test def helper inside thinking first.</think>\n"
                    "```lean\n"
                    "theorem ok (k : Nat) : k + 0 = k := by\n"
                    "  induction k with\n"
                    "  | zero => rfl\n"
                    "  | succ k ih => omega\n"
                    "```"
                )
                return Extracted(ParseStatus.OK, raw=good, cleaned=good), Usage(20, 25)

        repair_dir = self.tmp_path / "repair_check"
        existing_lean = repair_dir / "lean_checks" / "HYP_REPAIR_TEST.lean"
        existing_lean.parent.mkdir(parents=True, exist_ok=True)
        existing_lean.write_text("-- original lean file\n", encoding="utf-8")
        h_rep = FrontierHypothesis(
            hypothesis_id="HYP_REPAIR_TEST",
            wave=1,
            track="SYMBOLIC_AND_LEAN4",
            wing=UPPER_WING,
            title="Inductive k Identity",
            claim="For all k : Nat, k + 0 = k.",
            convention_id="BOOLEAN_FOURIER_SENSITIVITY_DEGREE",
            is_inductive_bridge=True,
        )
        rep_code_bad, rep_eval_bad, _ = repair_lean4_inductive_proof(
            _ProseThenCleanRepairModel(emit_valid=False),
            h_rep,
            broken_lean_code="theorem bad : True := by sorry",
            lean_error_output="sorry used",
            work_dir=repair_dir,
        )
        self.assertEqual(rep_code_bad, "")
        self.assertEqual(rep_eval_bad.lean_output, "REPAIR_NO_VALID_LEAN4_BLOCK")
        self.assertEqual(existing_lean.read_text(encoding="utf-8"), "-- original lean file\n")

        rep_code_ok, rep_eval_ok, _ = repair_lean4_inductive_proof(
            _ProseThenCleanRepairModel(emit_valid=True),
            h_rep,
            broken_lean_code="theorem bad : True := by sorry",
            lean_error_output="sorry used",
            work_dir=repair_dir,
        )
        self.assertTrue(rep_code_ok.startswith("theorem ok"))
        self.assertNotIn("<think>", rep_code_ok)
        self.assertTrue(rep_eval_ok.lean_verified, rep_eval_ok.lean_output)
        self.assertTrue(rep_eval_ok.is_inductive_lean)

        # 3) custom_instances distinct structural signatures, n=1 base case support, and journal target tracking
        wt_ci_lp = {
            "tool": "inductive_family",
            "family": "custom_instances",
            "metric": "all_confirmed",
            "formula": "all_confirmed",
            "instances": [
                {"k": 2, "sub_test": {"tool": "scipy_lp", "truth_table": [0, 1, 1, 0], "epsilon": 0.3333, "metric": "approx_degree", "relation": "eq", "predicted": 2}},
                {"k": 3, "sub_test": {"tool": "scipy_lp", "truth_table": [0, 1, 1, 0, 1, 0, 0, 1], "epsilon": 0.3333, "metric": "approx_degree", "relation": "eq", "predicted": 3}},
            ],
        }
        wt_ci_gf = {
            "tool": "inductive_family",
            "family": "custom_instances",
            "metric": "all_confirmed",
            "formula": "all_confirmed",
            "instances": [
                {"k": 2, "sub_test": {"tool": "galois_rank", "truth_table": [0, 1, 1, 0], "prime": 3, "metric": "deg_gf_p", "relation": "eq", "predicted": 2}},
                {"k": 3, "sub_test": {"tool": "galois_rank", "truth_table": [0, 1, 1, 0, 1, 0, 0, 0], "prime": 3, "metric": "deg_gf_p", "relation": "eq", "predicted": 3}},
            ],
        }
        self.assertNotEqual(
            _compute_structural_signature("LP parity family", wt_ci_lp),
            _compute_structural_signature("GF3 one-hot family", wt_ci_gf),
        )
        self.assertEqual(
            _compute_structural_signature("Word A", wt_ci_lp),
            _compute_structural_signature("Completely different wording B", wt_ci_lp),
        )

        h_ci_n1 = FrontierHypothesis(
            hypothesis_id="HYP_CI_N1",
            wave=1,
            track="SYMBOLIC_AND_LEAN4",
            wing=UPPER_WING,
            title="Parity Approximate Degree From k=1 Base Case",
            claim="For k in {1,2,3}, 1/3-approx degree of PARITY_k equals k.",
            convention_id="SMOLENSKY_AC0_POLYNOMIAL_METHOD",
            is_inductive_bridge=True,
            workbench_test={
                "tool": "inductive_family",
                "family": "custom_instances",
                "metric": "all_confirmed",
                "formula": "all_confirmed",
                "instances": [
                    {"k": 1, "sub_test": {"tool": "scipy_lp", "truth_table": [0, 1], "epsilon": 0.3333, "metric": "approx_degree", "relation": "eq", "predicted": 1}},
                    {"k": 2, "sub_test": {"tool": "scipy_lp", "truth_table": [0, 1, 1, 0], "epsilon": 0.3333, "metric": "approx_degree", "relation": "eq", "predicted": 2}},
                    {"k": 3, "sub_test": {"tool": "scipy_lp", "truth_table": [0, 1, 1, 0, 1, 0, 0, 1], "epsilon": 0.3333, "metric": "approx_degree", "relation": "eq", "predicted": 3}},
                ],
            },
        )
        r_ci = evaluate_workbench_hypothesis(h_ci_n1, work_dir=self.tmp_path)
        self.assertEqual(r_ci.status, "CONFIRMED", r_ci.witness_summary)
        self.assertEqual(r_ci.measured_value, {"1": 1, "2": 2, "3": 3})

        h_standalone_n1 = FrontierHypothesis(
            hypothesis_id="HYP_LP_N1_GUARD",
            wave=1,
            track="APPROX_DEGREE",
            wing=LOWER_WING,
            title="Standalone n=1 LP Should Stay Guarded",
            claim="Standalone 1-bit LP requires 2 <= n <= 6.",
            convention_id="SMOLENSKY_AC0_POLYNOMIAL_METHOD",
            workbench_test={"tool": "scipy_lp", "truth_table": [0, 1], "epsilon": 0.3333, "metric": "approx_degree", "relation": "eq", "predicted": 1},
        )
        r_standalone_n1 = evaluate_workbench_hypothesis(h_standalone_n1, work_dir=self.tmp_path)
        self.assertEqual(r_standalone_n1.status, "INCONCLUSIVE")

        j_ind = HypothesisJournal(journal_path=self.tmp_path / "j_ind_targets.json")
        j_ind.record_outcome(
            FrontierHypothesis(
                hypothesis_id="HYP_DRAT_DONE",
                wave=1,
                track="SYMBOLIC_AND_LEAN4",
                wing=UPPER_WING,
                title="DRAT Chain Done",
                claim="For all k >= 1, equiv_chain_drat obeys 2*k + 3.",
                convention_id="BOOLEAN_FOURIER_SENSITIVITY_DEGREE",
                is_inductive_bridge=True,
                subproblem_target_id="PARAMETRIC_DRAT_EQUIV_CHAIN",
            ),
            "HYPOTHESIS_CONFIRMED",
            {"witness_summary": "equiv_chain_drat confirmed"},
        )
        pat_summary = j_ind.build_inductive_pattern_summary()
        self.assertIn("PARAMETRIC_DRAT_EQUIV_CHAIN [ALREADY TESTED", pat_summary)
        self.assertIn("OPEN_CUSTOM_INDUCTIVE_FAMILY [UNTRIED", pat_summary)

    def test_11_continuous_daemon_resilience_archival_and_unlimited_duration(self) -> None:
        rdir = self.tmp_path / "r_daemon_resilience"
        rdir.mkdir(parents=True, exist_ok=True)
        prev_payload = {"run_id": "PVSNP_PREV_999", "status": "COMPLETED", "completed_waves": 10}
        (rdir / "frontier_research_report.json").write_text(json.dumps(prev_payload), encoding="utf-8")

        class _HalfFaultyMockModel:
            model_id = "moonshotai/kimi-k3.1-pro"
            family = "kimi_k3"
            max_context = 131072

            def __init__(self) -> None:
                self.formatter_prompts: list[str] = []
                self.repair_requests: list[Request] = []

            def health(self):
                return {"ok": True, "available": True, "total_models": 33}

            def generate(self, req: Request):
                sys_t = req.system or ""
                if "R:PROOF_ENGINEER" in sys_t:
                    self.repair_requests.append(req)
                    good = "```lean\ntheorem rep_k (k : Nat) : k + 0 = k := by omega\n```"
                    return Extracted(ParseStatus.OK, raw=good, cleaned=good), Usage(15, 15)
                if "R:HYPOTHESIS_GENERATOR" in sys_t:
                    if "[ACTIVE WING]: LOWER_WING" in (req.prompt or ""):
                        raise RuntimeError("Transient 502 from upstream NIM")
                    payload = {
                        "hypotheses": [
                            {
                                "track": "MCSP_CIRCUIT",
                                "title": "MUX B2 Upper Bound Amid Transient Wing Fault",
                                "claim": "The 3-input multiplexer [0,1,0,1,0,0,1,1] needs at most 4 B2 gates.",
                                "barrier_analysis": "Finite witness respecting NC-18.",
                                "workbench_test": {
                                    "tool": "z3_mcsp",
                                    "truth_table": [0, 1, 0, 1, 0, 0, 1, 1],
                                    "basis": "B2",
                                    "max_gates": 5,
                                    "metric": "min_gates",
                                    "relation": "le",
                                    "predicted": 4,
                                },
                            }
                        ]
                    }
                    txt = json.dumps(payload)
                    return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(40, 40)
                if "R:FORMATTER" in sys_t:
                    self.formatter_prompts.append(req.prompt or "")
                    cid = re.search(r"\[CLAIM_ID\]:\s*([^\s\n]+)", sys_t).group(1)
                    formatted = (
                        f"[CLAIM_ID]: {cid}\n"
                        "[STATEMENT]: 3-var MUX B2 synthesis in 3 gates.\n"
                        "[ARGUMENT]: Explicit 3-gate realization g1=x1&x2, g2=~x1&x3, g3=g1|g2.\n"
                        "[VERIFICATION_CODE]:\n```python\nimport sympy as sp\n"
                        "a, b, c = sp.symbols('a b c')\n"
                        "expr = sp.simplify(a * b + (1 - a) * c)\n"
                        "rows = [int(expr.subs({a: x, b: y, c: z})) for x in (0,1) for y in (0,1) for z in (0,1)]\n"
                        "RESULT_VALUE = 3\nVERIFIED = bool(rows == [0,1,0,1,0,0,1,1])\n```\n"
                        "[CONCLUSION]: \\boxed{3}"
                    )
                    return Extracted(ParseStatus.OK, raw=formatted, cleaned=formatted), Usage(30, 40)
                if "R:ADVERSARY" in sys_t:
                    return Extracted(ParseStatus.OK, raw="VERDICT: PASS\nCRITIQUE: Valid.", cleaned="VERDICT: PASS\nCRITIQUE: Valid."), Usage(20, 10)
                cid = re.search(r"\[CLAIM_ID\]:\s*([^\s<]+)", sys_t).group(1)
                trunc_stub = f"[CLAIM_ID]: {cid}\n[STATEMENT]: 3-var MUX B2 synthesis truncated mid-statement"
                full_thinking = "THINKING_DERIVATION_TRACE: g1=x1&x2, g2=~x1&x3, g3=g1|g2 achieves 3 B2 gates on MUX."
                return (
                    Extracted(
                        ParseStatus.TRUNCATED,
                        raw=trunc_stub,
                        cleaned=trunc_stub,
                        thinking=full_thinking,
                        finish_reason="length",
                    ),
                    Usage(60, 16384),
                )

        db_res = self.tmp_path / "daemon_res.db"
        mock_m = _HalfFaultyMockModel()
        out = run_frontier_research(
            duration_minutes=0,
            max_waves=1,
            hypotheses_per_wing=1,
            workers=2,
            stagger_s=0.0,
            enable_adversary_review=True,
            enable_literature_check=False,
            online_literature_check=False,
            enable_inductive_bridge=False,
            inductive_per_wave=0,
            db_path=db_res,
            reports_dir=rdir,
            kb_path=self.tmp_path / "kb_daemon.json",
            model_override=mock_m,
        )
        self.assertEqual(out["status"], "COMPLETED")
        self.assertEqual(out["completed_waves"], 1)
        self.assertEqual(out["hypotheses_generated"], 1)
        self.assertEqual(out["outcome_counts"].get("HYPOTHESIS_CONFIRMED"), 1)
        self.assertEqual(len(mock_m.formatter_prompts), 1)
        self.assertIn("THINKING_DERIVATION_TRACE", mock_m.formatter_prompts[0])
        arch_path = rdir / "archive_PVSNP_PREV_999.json"
        self.assertTrue(arch_path.exists())
        self.assertEqual(json.loads(arch_path.read_text(encoding="utf-8"))["completed_waves"], 10)
        md_txt = (rdir / "frontier_research_live.md").read_text(encoding="utf-8")
        self.assertIn("süresiz (sürekli)", md_txt)

        # Also check extract_lean4_block multi-block placeholder skipping + comment tolerance
        multi_lean = (
            "Here is a sketch:\n"
            "```lean\n<complete valid Lean 4.34.1 module>\n...\n```\n"
            "And the final module:\n"
            "```lean\n-- for x_1, ..., x_k\n"
            "theorem final_ok (k : Nat) : k + 0 = k := by omega\n"
            "```"
        )
        picked_lean = extract_lean4_block(multi_lean)
        self.assertIn("theorem final_ok", picked_lean)
        self.assertNotIn("<complete valid", picked_lean)

        # And check repair_lean4_inductive_proof passes enable_thinking=None & num_predict=16384 for Kimi
        h_kimi_rep = FrontierHypothesis(
            hypothesis_id="HYP_KIMI_REP",
            wave=1,
            track="SYMBOLIC_AND_LEAN4",
            wing=UPPER_WING,
            title="Kimi Repair Budget",
            claim="For all k : Nat, k + 0 = k.",
            convention_id="BOOLEAN_FOURIER_SENSITIVITY_DEGREE",
            is_inductive_bridge=True,
        )
        rep_c, rep_e, _ = repair_lean4_inductive_proof(
            mock_m, h_kimi_rep, broken_lean_code="", lean_error_output="NO_LEAN4_CODE", work_dir=rdir
        )
        self.assertTrue(rep_e.lean_verified, rep_e.lean_output)
        self.assertEqual(len(mock_m.repair_requests), 1)
        self.assertIsNone(mock_m.repair_requests[0].enable_thinking)
        self.assertEqual(mock_m.repair_requests[0].num_predict, 16384)

    def test_12_trivial_bound_filter_blocks_support_tight_and_saturated_gf_degree(self) -> None:
        # 1) B2 min_gates <= n-1 (3 for n=4) must be blocked as TRIVIAL_SUPPORT_BOUND
        r_triv_wb = check_trivial_bound_saturation(
            title="Four-Bit XOR/AND B2 Size",
            claim="The 4-bit function has minimum B2 size equal to 3 gates.",
            track="MCSP_CIRCUIT",
            workbench_test={
                "tool": "z3_mcsp",
                "truth_table": [0, 1] * 8,
                "basis": "B2",
                "max_gates": 4,
                "metric": "min_gates",
                "relation": "eq",
                "predicted": 3,
            },
        )
        self.assertTrue(r_triv_wb.is_blocked)
        self.assertEqual(r_triv_wb.reason_code, "TRIVIAL_SUPPORT_BOUND")

        # 2) Super-support B2 lower bound (min_gates >= 5 for n=4) must PASS
        r_hard_wb = check_trivial_bound_saturation(
            title="Four-Bit Quadratic-Resistant B2 Lower Bound",
            claim="An explicit 4-bit disperser requires at least 5 B2 gates.",
            track="MCSP_CIRCUIT",
            workbench_test={
                "tool": "z3_mcsp",
                "truth_table": [0, 0, 0, 1, 0, 1, 1, 0, 1, 0, 0, 1, 1, 1, 0, 0],
                "basis": "B2",
                "max_gates": 5,
                "metric": "min_gates",
                "relation": "ge",
                "predicted": 5,
            },
        )
        self.assertFalse(r_hard_wb.is_blocked)

        # Explicit super-support >= 5 claim mentioning 'support-tight' / 'n-1 B2 gates' in contrast prose must PASS
        r_hard_prose = check_trivial_bound_saturation(
            title="Super-support five-gate B2 lower bound for the asymmetric quartic A39E",
            claim="Strictly beats the n - 1 B2 gates support-tight ceiling by requiring 5 B2 gates.",
            track="MCSP_CIRCUIT",
            workbench_test={
                "tool": "z3_mcsp",
                "truth_table": [0, 1, 1, 1, 1, 0, 0, 1, 1, 1, 0, 0, 0, 1, 0, 1],
                "basis": "B2",
                "max_gates": 5,
                "metric": "min_gates",
                "relation": "ge",
                "predicted": 5,
            },
        )
        self.assertFalse(r_hard_prose.is_blocked)

        # Numeric <= n-1 claim (3 for n=4) MUST STILL be blocked even if titled 'Super-support'
        r_triv_deceptive_title = check_trivial_bound_saturation(
            title="Super-support Claim With Only n-1 Gates",
            claim="Actually predicts 3 gates.",
            track="MCSP_CIRCUIT",
            workbench_test={
                "tool": "z3_mcsp",
                "truth_table": [0, 1] * 8,
                "basis": "B2",
                "max_gates": 4,
                "metric": "min_gates",
                "relation": "ge",
                "predicted": 3,
            },
        )
        self.assertTrue(r_triv_deceptive_title.is_blocked)
        self.assertEqual(r_triv_deceptive_title.reason_code, "TRIVIAL_SUPPORT_BOUND")

        # Goal-tree leaf release resets stuck IN_PROGRESS leaves back to OPEN
        from reinmann.experiments.p_vs_np_frontier_governance import FrontierGoalTree

        gt_tmp = FrontierGoalTree(self.tmp_path / "gt_release_test.json")
        gt_tmp.nodes["GE_L3_EXPLICIT_DISPERSER_FINITE_WITNESS"].status = "IN_PROGRESS"
        gt_tmp._save()
        gt_tmp.release_unscheduled_leaves(["GE_L3_EXPLICIT_DISPERSER_FINITE_WITNESS"])
        gt_reloaded = FrontierGoalTree(self.tmp_path / "gt_release_test.json")
        self.assertEqual(gt_reloaded.nodes["GE_L3_EXPLICIT_DISPERSER_FINITE_WITNESS"].status, "OPEN")

        # 3) Prose support-tight claim without gate elimination > 1n is blocked, while 3.1n potential passes
        r_prose_triv = check_trivial_bound_saturation(
            title="Support-Tight Read-Once Cascades Over B2",
            claim="Every k-variable read-once cascade has size k - 1 gates in B2.",
            track="SYMBOLIC_AND_LEAN4",
        )
        self.assertTrue(r_prose_triv.is_blocked)
        self.assertEqual(r_prose_triv.reason_code, "TRIVIAL_SUPPORT_BOUND")

        r_ge = check_trivial_bound_saturation(
            title="Bottleneck Potential Gate Elimination Beyond 3.1n",
            claim="Using quadratic-gate killing and bottleneck potential Phi = 10*g + w*b, step gain >= 31/10 per variable.",
            track="SYMBOLIC_AND_LEAN4",
        )
        self.assertFalse(r_ge.is_blocked)

        # 4) Saturated small GF(p) degree rehash is blocked in Goal-Tree mode, while rank_drop_mod_p is allowed
        r_gf_deg = check_trivial_bound_saturation(
            title="GF(3) Degree Collapse at n=4",
            claim="Weight-3 indicator has deg_gf_p = 2 over GF(3).",
            track="ALGEBRAIC_GF_RANK",
            workbench_test={
                "tool": "galois_rank",
                "truth_table": [0, 1] * 8,
                "prime": 3,
                "metric": "deg_gf_p",
                "relation": "eq",
                "predicted": 2,
            },
            goal_tree_mode=True,
        )
        self.assertTrue(r_gf_deg.is_blocked)
        self.assertEqual(r_gf_deg.reason_code, "SATURATED_SMALL_GF_DEGREE")

        r_gf_rank = check_trivial_bound_saturation(
            title="GF(3) KW Matrix Rank Separation",
            claim="Rank drop mod 3 equals 2 on 4-bit matrix.",
            track="ALGEBRAIC_GF_RANK",
            workbench_test={
                "tool": "galois_rank",
                "truth_table": [0, 1] * 8,
                "prime": 3,
                "metric": "rank_drop_mod_p",
                "relation": "eq",
                "predicted": 2,
            },
            goal_tree_mode=True,
        )
        self.assertFalse(r_gf_rank.is_blocked)

    def test_13_compositional_lake_lean4_library_imports_and_fail_closed(self) -> None:
        lib = CompositionalLeanLibrary(self.tmp_path / "frontier_lean")
        lib.ensure_initialized()
        self.assertTrue((lib.lib_root / "FrontierLean" / "B2Circuit.lean").exists())

        # Promote Lemma 1 importing FrontierLean.B2Circuit
        lemma1 = (
            "import FrontierLean.B2Circuit\n\n"
            "theorem l01_quad_kill_rhs (fn : Fin 16) (hq : FrontierLean.B2Circuit.isAffineOp fn = false) :\n"
            "    ∃ b : Bool, ∀ x : Bool, FrontierLean.B2Circuit.evalOp fn x b = FrontierLean.B2Circuit.evalOp fn false b :=\n"
            "  FrontierLean.B2Circuit.restrict_quadratic_kills_rhs fn hq\n"
        )
        cand1 = lib.verify_candidate_module("L01_QuadStep", lemma1)
        self.assertTrue(cand1.kernel_verified, cand1.output)
        p1 = lib.promote_verified_module("L01_QuadStep", lemma1, "C_L01", goal_node_id="GE_L1_QUAD_KILL", title="Quad Step")
        self.assertEqual(p1["module_name"], "FrontierLean.Verified.L01_QuadStep")

        # Promote Lemma 2 importing BOTH FrontierLean.B2Circuit and FrontierLean.Verified.L01_QuadStep
        lemma2 = (
            "import FrontierLean.B2Circuit\n"
            "import FrontierLean.Verified.L01_QuadStep\n\n"
            "theorem l02_compose (fn : Fin 16) (hq : FrontierLean.B2Circuit.isAffineOp fn = false)\n"
            "    (phi : Nat → Nat) (hstep : ∀ k, phi (k + 1) ≥ phi k + 3) (k : Nat) :\n"
            "    (∃ b : Bool, ∀ x : Bool, FrontierLean.B2Circuit.evalOp fn x b = FrontierLean.B2Circuit.evalOp fn false b) ∧\n"
            "      phi k ≥ phi 0 + 3 * k := by\n"
            "  exact ⟨l01_quad_kill_rhs fn hq, FrontierLean.B2Circuit.potential_induction_step phi 3 hstep k⟩\n"
        )
        cand2 = lib.verify_candidate_module("L02_Compositional", lemma2)
        self.assertTrue(cand2.kernel_verified, cand2.output)
        self.assertIn("FrontierLean.Verified.L01_QuadStep", cand2.imported_modules)
        p2 = lib.promote_verified_module("L02_Compositional", lemma2, "C_L02", goal_node_id="GE_L2_TWO_VAR_ELIM_6GATES", title="Composed 3n Step")
        self.assertEqual(p2["module_name"], "FrontierLean.Verified.L02_Compositional")

        catalog_txt = lib.build_import_catalog()
        self.assertIn("import FrontierLean.Verified.L01_QuadStep", catalog_txt)
        self.assertIn("import FrontierLean.Verified.L02_Compositional", catalog_txt)

        # Sorry / ill-typed candidate must fail fail-closed
        bad_cand = lib.verify_candidate_module("L_Bad", "theorem bad_sorry (k : Nat) : k = k + 1 := by sorry")
        self.assertFalse(bad_cand.kernel_verified)
        self.assertTrue(bad_cand.contains_sorry)

        # Vacuous Goal-Tree candidate (bare Nat identity despite `import FrontierLean.B2Circuit`) must fail
        vacuous_cand = lib.verify_candidate_module(
            "L_Vacuous",
            "import FrontierLean.B2Circuit\ntheorem deleted_gate_count (k : Nat) : (k + 2) - 2 = k := by simp",
            require_b2_grounding=True,
        )
        self.assertFalse(vacuous_cand.kernel_verified)
        self.assertIn("REJECT_VACUOUS_GOAL_THEOREM", vacuous_cand.output)

        # Truncated [LEAN4_PROOF] with unclosed fence must strip literal ```lean header cleanly
        from reinmann.experiments.p_vs_np_hypothesis_engine import extract_lean4_block

        extracted_trunc = extract_lean4_block(
            "[LEAN4_PROOF]:\n```lean\nimport FrontierLean.B2Circuit\ntheorem x_ok : True := trivial\n"
        )
        self.assertFalse(extracted_trunc.lstrip().startswith("```"), extracted_trunc)
        self.assertTrue(extracted_trunc.startswith("import FrontierLean.B2Circuit"), extracted_trunc)

    def test_14_end_to_end_goal_tree_wave_with_trivial_filter_and_lake_promotion(self) -> None:
        rdir = self.tmp_path / "r_v2_e2e"
        lean_dir = self.tmp_path / "e2e_frontier_lean"

        class _V2GoalTreeMockModel:
            model_id = "moonshotai/kimi-k3.1-pro"
            family = "kimi_k3"
            max_context = 131072

            def __init__(self) -> None:
                self.wave_seen_imports: list[str] = []

            def health(self):
                return {"ok": True, "available": True, "total_models": 33}

            def generate(self, req: Request):
                sys_t = req.system or ""
                pt = req.prompt or ""
                if "GOAL-DIRECTED TREE MODE" in sys_t:
                    self.wave_seen_imports.append(pt)
                    if "GE_L1_NORMALIZATION" in pt and "[VERIFIED]" not in pt.split("GE_L1_NORMALIZATION")[0][-30:]:
                        hyps = [
                            {
                                "goal_node_id": "GE_L1_NORMALIZATION",
                                "track": "SYMBOLIC_AND_LEAN4",
                                "title": "Wire Negation Table Preservation in B2Circuit",
                                "claim": "For every wire index k : Nat and every fn1 fn2 : Fin 16, output-negation + consumer-input negation preserves evalOp with 0 gate overhead.",
                                "barrier_analysis": "Constructive normal-form preservation over B2Circuit; respects NC-17..22.",
                                "workbench_test": None,
                            }
                        ]
                    else:
                        hyps = [
                            {
                                "goal_node_id": "GE_L2_AFFINE_SUBST_PRESERVATION",
                                "track": "SYMBOLIC_AND_LEAN4",
                                "title": "Compositional Affine Gate Collapse Over B2Circuit",
                                "claim": "For all k : Nat, composing wire-negation invariance with potential_induction_step preserves B2 elimination gain >= 3.",
                                "barrier_analysis": "Conditional compositional lemma over B2Circuit; respects NC-17..22.",
                                "workbench_test": None,
                            }
                        ]
                    txt = json.dumps({"hypotheses": hyps})
                    return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(50, 50)

                if "R:HYPOTHESIS_GENERATOR" in sys_t:
                    if "[ACTIVE WING]: LOWER_WING" in pt:
                        hyps = [
                            {
                                "track": "MCSP_CIRCUIT",
                                "title": "Support-Tight Three-Gate 4-Bit Cascade",
                                "claim": "The 4-bit cascade has minimum B2 circuit size 3 gates.",
                                "barrier_analysis": "Trivial support ceiling.",
                                "workbench_test": {
                                    "tool": "z3_mcsp",
                                    "truth_table": [0, 1] * 8,
                                    "basis": "B2",
                                    "max_gates": 4,
                                    "metric": "min_gates",
                                    "relation": "eq",
                                    "predicted": 3,
                                },
                            }
                        ]
                        txt = json.dumps({"hypotheses": hyps})
                        return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(30, 30)
                    return Extracted(ParseStatus.OK, raw='{"hypotheses": []}', cleaned='{"hypotheses": []}'), Usage(20, 10)

                if "R:ADVERSARY" in sys_t:
                    txt = "VERDICT: PASS\nCRITIQUE: Imports FrontierLean.B2Circuit faithfully with no semantic gap."
                    return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(20, 15)

                if "R:PROOF_ENGINEER" in sys_t:
                    good = "```lean\ntheorem fallback_k (k : Nat) : k + 0 = k := by omega\n```"
                    return Extracted(ParseStatus.OK, raw=good, cleaned=good), Usage(20, 20)

                cid = re.search(r"\[CLAIM_ID\]:\s*([^\s<]+)", sys_t).group(1)
                if "[GOAL TREE LEAF]: GE_L1_NORMALIZATION" in pt:
                    lean_mod = (
                        "import FrontierLean.B2Circuit\n\n"
                        "theorem norm_wire_flip (k : Nat) (fn1 fn2 : Fin 16) (a b c : Bool) :\n"
                        "    FrontierLean.B2Circuit.evalOp (FrontierLean.B2Circuit.negOpLhs fn2)\n"
                        "      (FrontierLean.B2Circuit.evalOp (FrontierLean.B2Circuit.negOpOut fn1) a b) c =\n"
                        "    FrontierLean.B2Circuit.evalOp fn2 (FrontierLean.B2Circuit.evalOp fn1 a b) c ∧ k ≥ 0 := by\n"
                        "  refine ⟨?_, by omega⟩\n"
                        "  rw [FrontierLean.B2Circuit.evalOp_negOpLhs, FrontierLean.B2Circuit.evalOp_negOpOut, Bool.not_not]\n"
                    )
                else:
                    # Extract verified L1 module name dynamically from import catalog in prompt!
                    m_imp = re.search(r"import\s+(FrontierLean\.Verified\.[A-Za-z0-9_]+)", pt)
                    imp_line = f"import {m_imp.group(1)}\n" if m_imp else ""
                    thm_call = "norm_wire_flip k fn1 fn2 a b c" if m_imp else "True.intro"
                    lean_mod = (
                        "import FrontierLean.B2Circuit\n"
                        f"{imp_line}\n"
                        "theorem l2_composed_step (k : Nat) (fn1 fn2 : Fin 16) (a b c : Bool)\n"
                        "    (phi : Nat → Nat) (hstep : ∀ t, phi (t + 1) ≥ phi t + 3) :\n"
                        "    phi k ≥ phi 0 + 3 * k ∧\n"
                        "    FrontierLean.B2Circuit.evalOp (FrontierLean.B2Circuit.negOpLhs fn2)\n"
                        "      (FrontierLean.B2Circuit.evalOp (FrontierLean.B2Circuit.negOpOut fn1) a b) c =\n"
                        "    FrontierLean.B2Circuit.evalOp fn2 (FrontierLean.B2Circuit.evalOp fn1 a b) c := by\n"
                        f"  exact ⟨FrontierLean.B2Circuit.potential_induction_step phi 3 hstep k, ({thm_call}).1⟩\n"
                    )
                resp = (
                    f"[CLAIM_ID]: {cid}\n"
                    "[STATEMENT]: Compositional theorem proved over FrontierLean.B2Circuit.\n"
                    "[ARGUMENT]: Direct compositional Lean 4 proof.\n"
                    "[VERIFICATION_CODE]:\n```python\nimport sympy as sp\nk = sp.symbols('k', integer=True, nonnegative=True)\nRESULT_VALUE = 3*k\nVERIFIED = bool(sp.simplify(RESULT_VALUE - 3*k) == 0)\n```\n"
                    f"[LEAN4_PROOF]:\n```lean\n{lean_mod}```\n"
                    "[CONCLUSION]: \\boxed{VERIFIED_COMPOSITIONAL}"
                )
                return Extracted(ParseStatus.OK, raw=resp, cleaned=resp), Usage(70, 80)

        mock_v2 = _V2GoalTreeMockModel()
        out = run_frontier_research(
            duration_minutes=5,
            max_waves=2,
            hypotheses_per_wing=1,
            workers=2,
            stagger_s=0.0,
            enable_adversary_review=True,
            enable_literature_check=False,
            online_literature_check=False,
            enable_inductive_bridge=False,
            inductive_per_wave=0,
            enable_trivial_filter=True,
            enable_goal_tree=True,
            goal_leaves_per_wave=1,
            lean_lib_dir=lean_dir,
            db_path=self.tmp_path / "v2_e2e.db",
            reports_dir=rdir,
            kb_path=self.tmp_path / "kb_v2.json",
            model_override=mock_v2,
        )
        self.assertEqual(out["status"], "COMPLETED")
        self.assertEqual(out["completed_waves"], 2)
        self.assertEqual(out["outcome_counts"].get("HYPOTHESIS_CONFIRMED"), 2, out["outcome_counts"])

        # 1) Trivial n-1 proposal was blocked cleanly
        j_data = json.loads((rdir / "hypothesis_journal.json").read_text(encoding="utf-8"))
        self.assertEqual(j_data["counts"]["trivial_rejected"], 1)

        # 2) Wave 1 promoted GE_L1_NORMALIZATION into Lake library, unlocked Tier 2, and Wave 2 imported it!
        lib_idx = json.loads((lean_dir / "library_index.json").read_text(encoding="utf-8"))
        self.assertEqual(lib_idx["verified_count"], 2)
        self.assertIn("FrontierLean.Verified.", mock_v2.wave_seen_imports[1])
        gt_data = json.loads((rdir / "goal_tree.json").read_text(encoding="utf-8"))
        nodes_by_id = {n["node_id"]: n for n in gt_data["nodes"]}
        self.assertEqual(nodes_by_id["GE_L1_NORMALIZATION"]["status"], "VERIFIED")
        self.assertEqual(nodes_by_id["GE_L2_AFFINE_SUBST_PRESERVATION"]["status"], "VERIFIED")


if __name__ == "__main__":
    unittest.main()
