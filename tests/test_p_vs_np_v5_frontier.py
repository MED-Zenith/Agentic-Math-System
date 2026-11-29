"""Verification tests for REINMANN V5: 3-front super-polynomial architecture
(Williams CAPP/#SAT, MCSP/Magnification, Algebraic VP vs VNP & Z-PIT) with Lean 4 + Mathlib.
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "src"
SCRIPTS_DIR = ROOT / "scripts"
for _p in (str(SRC_DIR), str(SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from reinmann.core.response import Extracted, ParseStatus
from reinmann.experiments.p_vs_np_frontier_governance import (
    CompositionalLeanLibrary,
    FrontierGoalTree,
    verify_kernel_axiom_output,
)
from reinmann.experiments.p_vs_np_hypothesis_engine import (
    FrontierHypothesis,
    HypothesisJournal,
    evaluate_workbench_hypothesis,
    resolve_track_convention,
    synthesize_goal_tree_hypotheses,
    synthesize_v5_frontier_hypotheses,
)
from reinmann.experiments.p_vs_np_strategist import V5_FRONTS, V5TripleFrontStrategist
from reinmann.experiments.p_vs_np_workbench import (
    verify_algebraic_pit_rank,
    verify_capp_acc0_probe,
    verify_mcsp_magnification_check,
)
from reinmann.graph.firewall import VerificationFirewall
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.speculation_graph import SpeculationGraph
from reinmann.knowledge.p_vs_np_kb import get_p_vs_np_kb
from reinmann.llm.base import Request, Usage
from scripts.run_p_vs_np_frontier_research import reconcile_frontier_state, run_frontier_research


class _V5MockModel:
    model_id = "mock-v5-nim"

    def health(self) -> dict:
        return {"ok": True, "model_id": self.model_id}

    def generate(self, req: Request) -> tuple[Extracted, Usage]:
        sys_t = req.system or ""
        prompt_t = req.prompt or ""
        if "You are R:ADVERSARY" in sys_t:
            txt = (
                "VERDICT: PASS\n"
                "CRITIQUE: V5 front hypothesis verified cleanly within NC-17..NC-22 bounds.\n"
                "BARRIERS: RELATIVIZING=PASS; NATURAL_PROOFS=PASS; ALGEBRIZING=PASS"
            )
            return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(20, 20)

        if "GOAL-DIRECTED TREE MODE" in sys_t:
            requested_ids = re.findall(r'goal_node_id:\s*"([^"]+)"', prompt_t)
            hyps = []
            for nid in requested_ids:
                if "F1" in nid:
                    hyps.append({
                        "goal_node_id": nid,
                        "track": "WILLIAMS_CAPP_LB",
                        "title": "ACC0 o THR CAPP Savings Probe",
                        "claim": "Non-trivial ACC0 o THR CAPP savings of 8.0 exponent bits at n=64 satisfies Williams bridge.",
                        "barrier_analysis": "NC-17..NC-22: Non-natural diagonalization via CAPP savings; scoped to ACC0 o THR.",
                        "workbench_test": {
                            "tool": "capp_acc0_probe",
                            "circuit_class": "ACC0_THR",
                            "n": 64,
                            "depth": 3,
                            "modulus": 6,
                            "poly_deg": 4,
                            "savings_exp": 8.0,
                            "metric": "savings_exp",
                            "relation": "ge",
                            "predicted": 6.0,
                        },
                    })
                elif "F2" in nid:
                    hyps.append({
                        "goal_node_id": nid,
                        "track": "MCSP_MAGNIFICATION",
                        "title": "Partial-MCSP Sublinear Locality Witness",
                        "claim": "Partial-MCSP at n=10 with k=16, q=12 achieves >4x locality magnification gap.",
                        "barrier_analysis": "NC-17..NC-22: Sparse threshold s=64 <= n^4 evades dense natural proofs.",
                        "workbench_test": {
                            "tool": "mcsp_magnification_check",
                            "problem": "PARTIAL_MCSP",
                            "n": 10,
                            "size_threshold_s": 64,
                            "locality_k": 16,
                            "oracle_queries_q": 12,
                            "metric": "magnification_gap",
                            "relation": "ge",
                            "predicted": 4.0,
                        },
                    })
                else:
                    hyps.append({
                        "goal_node_id": nid,
                        "track": "ALGEBRAIC_VP_VNP",
                        "title": "Constant-Free Z-PIT Degree & Bit Bound",
                        "claim": "Constant-free Z-PIT at n=16, deg=12, size=32 satisfies low-degree separation disjunction.",
                        "barrier_analysis": "NC-17..NC-22: Scoped to constant-free Z-PIT vs NE disjunction.",
                        "workbench_test": {
                            "tool": "algebraic_pit_rank",
                            "mode": "Z_PIT_DEGREE",
                            "n_vars": 16,
                            "degree_d": 12,
                            "circuit_size_s": 32,
                            "max_coeff_bits": 128,
                            "metric": "required_test_bits",
                            "relation": "ge",
                            "predicted": 128.0,
                        },
                    })
            txt = json.dumps({"hypotheses": hyps})
            return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(40, 50)

        if "REINMANN V5 TRIPLE-FRONT" in sys_t:
            if "[FRONT]: WILLIAMS_CAPP" in prompt_t:
                hyps = [{
                    "track": "WILLIAMS_CAPP_LB",
                    "title": "TIME[t] <= SPACE[O(sqrt(t log t))] Tree-Eval Bound",
                    "claim": "Multitape TIME[1024] admits space simulation within 2*sqrt(1024*10) = 202.4.",
                    "barrier_analysis": "NC-17..NC-22: Scoped to deterministic time-space tradeoff.",
                    "workbench_test": {
                        "tool": "capp_acc0_probe",
                        "circuit_class": "TIME_SPACE",
                        "time_t": 1024,
                        "space_s": 256.0,
                        "constant_c": 2.0,
                        "metric": "ratio",
                        "relation": "ge",
                        "predicted": 2.0,
                    },
                }]
            elif "[FRONT]: MCSP_MAGNIFICATION" in prompt_t:
                hyps = [{
                    "track": "MCSP_MAGNIFICATION",
                    "title": "GapK^t Sublinear Locality Magnification Probe",
                    "claim": "GapK^t at n=8 with k=8, q=8 achieves 4.0x locality amplification.",
                    "barrier_analysis": "NC-17..NC-22: Sublinear locality magnification scope.",
                    "workbench_test": {
                        "tool": "mcsp_magnification_check",
                        "problem": "GAP_KT",
                        "n": 8,
                        "size_threshold_s": 32,
                        "locality_k": 8,
                        "oracle_queries_q": 8,
                        "metric": "magnification_gap",
                        "relation": "ge",
                        "predicted": 4.0,
                    },
                }]
            else:
                hyps = [{
                    "track": "ALGEBRAIC_VP_VNP",
                    "title": "Set-Multilinear Relative Rank Matrix Witness",
                    "claim": "Explicit 3x3 full-rank integer partial-derivative matrix has Q-rank 3.",
                    "barrier_analysis": "NC-17..NC-22: Algebraic rank witness over Q; not P != NP.",
                    "workbench_test": {
                        "tool": "algebraic_pit_rank",
                        "mode": "SET_MULTILINEAR_RANK",
                        "matrix": [[1, 0, 2], [0, 3, 1], [2, 1, 0]],
                        "metric": "exact_rank",
                        "relation": "eq",
                        "predicted": 3.0,
                    },
                }]
            txt = json.dumps({"hypotheses": hyps})
            return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(40, 50)

        if "You are R:MATHEMATICIAN" in sys_t:
            m_cid = re.search(r"\[CLAIM_ID\]:\s*([^\s<\r\n]+)", sys_t)
            cid = m_cid.group(1) if m_cid else "MOCK_V5"
            ch_tag = "[CHALLENGE_TO_LOWER_WING]" if "[CHALLENGE_TO_LOWER_WING]" in sys_t else "[CHALLENGE_TO_UPPER_WING]"
            txt = (
                f"[CLAIM_ID]: {cid}\n"
                "[STATEMENT]: V5 deterministic front witness verified.\n"
                "[ARGUMENT]: Exact symbolic calculation matches workbench constraints.\n"
                "[VERIFICATION_CODE]:\n```python\nimport sympy as sp\n"
                "x = sp.symbols('x', positive=True)\n"
                "RESULT_VALUE = sp.simplify(x + 1 - x)\n"
                "VERIFIED = bool(RESULT_VALUE == 1)\n```\n"
                f"{ch_tag}: Verify barrier scoping on peer wing.\n"
                "[CONCLUSION]: \\boxed{VERIFIED}"
            )
            return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(60, 80)

        return Extracted(ParseStatus.OK, raw="[CONCLUSION]: \\boxed{OK}", cleaned="OK"), Usage(10, 10)


class TestPvsNPV5Frontier(unittest.TestCase):
    def test_01_v5_workbench_verifiers(self) -> None:
        capp_ok = verify_capp_acc0_probe({
            "circuit_class": "ACC0_THR",
            "n": 64,
            "depth": 3,
            "modulus": 6,
            "poly_deg": 4,
            "savings_exp": 8.0,
        })
        self.assertTrue(capp_ok["sound"])
        self.assertFalse(capp_ok["is_sufficient_for_p_neq_np"])

        capp_bad = verify_capp_acc0_probe({
            "circuit_class": "TIME_SPACE",
            "time_t": 1024,
            "space_s": 50.0,
            "constant_c": 2.0,
        })
        self.assertFalse(capp_bad["sound"])

        mcsp_ok = verify_mcsp_magnification_check({
            "problem": "PARTIAL_MCSP",
            "n": 10,
            "size_threshold_s": 64,
            "locality_k": 16,
            "oracle_queries_q": 12,
        })
        self.assertTrue(mcsp_ok["sound"])
        self.assertGreater(mcsp_ok["measured_value"], 5.0)

        mcsp_bad = verify_mcsp_magnification_check({
            "problem": "MCSP",
            "n": 6,
            "size_threshold_s": 16,
            "locality_k": 8,
            "oracle_queries_q": 16,
        })
        self.assertFalse(mcsp_bad["sound"])

        alg_ok = verify_algebraic_pit_rank({
            "mode": "SET_MULTILINEAR_RANK",
            "matrix": [[1, 0, 2], [0, 3, 1], [2, 1, 0]],
        })
        self.assertTrue(alg_ok["sound"])
        self.assertEqual(alg_ok["exact_rank"], 3)

        zpit_ok = verify_algebraic_pit_rank({
            "mode": "Z_PIT_DEGREE",
            "n_vars": 16,
            "degree_d": 12,
            "circuit_size_s": 32,
            "max_coeff_bits": 128,
        })
        self.assertTrue(zpit_ok["sound"])

    def test_02_frontier_lean_v5_mathlib_build_and_axioms(self) -> None:
        v5_root = ROOT / "proofs" / "frontier_lean_v5"
        if not (v5_root / ".lake" / "packages" / "mathlib").exists():
            self.skipTest("Mathlib package not cached in proofs/frontier_lean_v5 yet")
        lib = CompositionalLeanLibrary(v5_root, profile="v5")
        lib.ensure_initialized()
        vf_olean = v5_root / ".lake" / "build" / "lib" / "lean" / "FrontierLeanV5" / "V5Foundations.olean"
        self.assertTrue(vf_olean.exists())

        thms = [
            "FrontierLeanV5.ComplexityClasses.v5_capp_savings_nontrivial",
            "FrontierLeanV5.ComplexityClasses.v5_mcsp_locality_sublinear",
            "FrontierLeanV5.AlgebraicVP.v5_zpit_low_degree_bound",
            "FrontierLeanV5.V5Foundations.v5_williams_capp_to_separation_bridge",
            "FrontierLeanV5.V5Foundations.v5_mcsp_magnification_amplification_bridge",
            "FrontierLeanV5.V5Foundations.v5_algebraic_lst_or_zpit_separation_bridge",
        ]
        ax_src = (
            "import FrontierLeanV5.V5Foundations\n"
            + "\n".join(f"#print axioms {t}" for t in thms)
            + "\n"
        )
        tmp_file = lib.candidates_dir / "test_v5_axioms.lean"
        try:
            tmp_file.write_text(ax_src, encoding="utf-8")
            ok, rc, out = lib._run_lake_build("FrontierLeanV5.Candidates.test_v5_axioms", timeout_s=240)
            self.assertTrue(ok, msg=f"rc={rc}\n{out}")
            ax_ok, bad, msg = verify_kernel_axiom_output(out, thms)
            self.assertTrue(ax_ok, msg=f"{msg} (bad={bad})\n{out}")
        finally:
            lib._cleanup_candidate_artifacts("test_v5_axioms", tmp_file)

    def test_03_v5_triple_front_strategist_and_goal_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            gt = FrontierGoalTree(tmp / "goal_tree.json", program_name="v5", preverify_foundations=True)
            self.assertEqual(gt.program_name, "B2_FRONTIER_V5_TRIPLE_FRONT")
            sm = gt.summary_dict()
            self.assertEqual(sm["total_nodes"], 12)
            self.assertEqual(sm["verified_nodes"], 3)
            self.assertEqual(sm["ready_open_leaves"], 3)
            self.assertEqual(sm["blocked_by_dependencies"], 6)

            strat = V5TripleFrontStrategist(tmp / "strategist_state.json")
            plan = strat.plan_wave(wave_idx=1, workers=4, goal_tree=gt)
            self.assertEqual(plan.phase, "PHASE_1_2_V5_HYBRID")
            self.assertEqual(plan.goal_leaf_slots + sum(plan.front_slots.values()), 4)

            dummy = FrontierHypothesis(
                hypothesis_id="H_V5_1",
                wave=1,
                track="WILLIAMS_CAPP_LB",
                wing="LOWER_WING",
                title="Test Williams",
                claim="Test",
                convention_id="WILLIAMS_ALGORITHMS_TO_LOWER_BOUNDS",
            )
            strat.record_attempt_outcome(1, dummy, "HYPOTHESIS_CONFIRMED", type("W", (), {"measured_value": 8.0})())
            self.assertEqual(strat.confirmed_counts["WILLIAMS_CAPP"], 1)
            self.assertEqual(strat.best_metrics["WILLIAMS_CAPP"], 8.0)

    def test_04_end_to_end_v5_multiwave_runner_mock_llm(self) -> None:
        v5_root = ROOT / "proofs" / "frontier_lean_v5"
        if not (v5_root / ".lake" / "packages" / "mathlib").exists():
            self.skipTest("Mathlib package not cached in proofs/frontier_lean_v5 yet")
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            reports_dir = tmp / "reports_v5"
            out = run_frontier_research(
                duration_minutes=10,
                max_waves=2,
                hypotheses_per_wing=0,
                workers=4,
                stagger_s=0.0,
                enable_adversary_review=True,
                enable_literature_check=False,
                enable_inductive_bridge=False,
                inductive_per_wave=0,
                enable_trivial_filter=True,
                enable_goal_tree=True,
                goal_leaves_per_wave=3,
                goal_program="v5",
                lean_lib_dir=v5_root,
                db_path=reports_dir / "frontier.db",
                reports_dir=reports_dir,
                kb_path=reports_dir / "p_vs_np_kb.json",
                model_override=_V5MockModel(),
            )
            self.assertEqual(out["status"], "COMPLETED")
            self.assertEqual(out["completed_waves"], 2)
            self.assertGreaterEqual(out["outcome_counts"].get("HYPOTHESIS_CONFIRMED", 0), 4)
            self.assertTrue((reports_dir / "heartbeat_frontier.txt").exists())
            self.assertTrue((reports_dir / "runner_state.json").exists())
            strat = json.loads((reports_dir / "strategist_state.json").read_text(encoding="utf-8"))
            self.assertGreaterEqual(sum(strat["confirmed_counts"].values()), 4)

    def test_05_v5_scoped_intermediate_lemma_survives_adversary_barrier_flags_while_gaps_and_overreach_fail(
        self,
    ) -> None:
        class _ScopedBarrierMockModel:
            model_id = "mock-v5-barrier-scope"

            def health(self) -> dict:
                return {"ok": True, "model_id": self.model_id}

            def generate(self, req: Request) -> tuple[Extracted, Usage]:
                sys_t = req.system or ""
                prompt_t = req.prompt or ""
                if "You are R:ADVERSARY" in sys_t:
                    if "GAP_CASE_CAPP" in prompt_t:
                        txt = (
                            "VERDICT: REJECT_GAP\n"
                            "CRITIQUE: Missing inductive step in CAPP formalization.\n"
                            "BARRIERS: RELATIVIZING=FAIL; NATURAL_PROOFS=PASS; ALGEBRIZING=FAIL"
                        )
                    else:
                        txt = (
                            "VERDICT: PASS\n"
                            "CRITIQUE: Scoped finite step verified without gaps.\n"
                            "BARRIERS: RELATIVIZING=FAIL; NATURAL_PROOFS=PASS; ALGEBRIZING=FAIL"
                        )
                    return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(20, 20)

                if "GOAL-DIRECTED TREE MODE" in sys_t:
                    requested_ids = re.findall(r'goal_node_id:\s*"([^"]+)"', prompt_t)
                    hyps = []
                    for nid in requested_ids:
                        if "F1" in nid:
                            hyps.append({
                                "goal_node_id": nid,
                                "track": "WILLIAMS_CAPP_LB",
                                "title": "GAP_CASE_CAPP Savings Witness",
                                "claim": "GAP_CASE_CAPP fixed-parameter ACC0_THR savings probe at n=64.",
                                "barrier_analysis": "NC-17..NC-22 scoped probe.",
                                "workbench_test": {
                                    "tool": "capp_acc0_probe",
                                    "circuit_class": "ACC0_THR",
                                    "n": 64,
                                    "depth": 3,
                                    "modulus": 6,
                                    "poly_deg": 4,
                                    "savings_exp": 8.0,
                                    "metric": "savings_exp",
                                    "relation": "ge",
                                    "predicted": 6.0,
                                },
                            })
                        elif "F2" in nid:
                            hyps.append({
                                "goal_node_id": nid,
                                "track": "MCSP_MAGNIFICATION",
                                "title": "SCOPED_MCSP Locality Witness",
                                "claim": "SCOPED_MCSP at n=10, k=16, q=12 achieves >4x locality margin and makes no unconditional P != NP claim.",
                                "barrier_analysis": "NC-17..NC-22 scoped probe.",
                                "workbench_test": {
                                    "tool": "mcsp_magnification_check",
                                    "problem": "PARTIAL_MCSP",
                                    "n": 10,
                                    "size_threshold_s": 64,
                                    "locality_k": 16,
                                    "oracle_queries_q": 12,
                                    "metric": "magnification_gap",
                                    "relation": "ge",
                                    "predicted": 4.0,
                                },
                            })
                        else:
                            hyps.append({
                                "goal_node_id": nid,
                                "track": "ALGEBRAIC_VP_VNP",
                                "title": "OVERREACH_ZPIT Unconditional Separation",
                                "claim": "OVERREACH_ZPIT examines constant-free Z-PIT at n=16, deg=12, size=32.",
                                "barrier_analysis": "Test unconditional VP != VNP rejection.",
                                "workbench_test": {
                                    "tool": "algebraic_pit_rank",
                                    "mode": "Z_PIT_DEGREE",
                                    "n_vars": 16,
                                    "degree_d": 12,
                                    "circuit_size_s": 32,
                                    "max_coeff_bits": 128,
                                    "metric": "required_test_bits",
                                    "relation": "ge",
                                    "predicted": 128.0,
                                },
                            })
                    txt = json.dumps({"hypotheses": hyps})
                    return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(40, 50)

                if "REINMANN V5 TRIPLE-FRONT" in sys_t:
                    if "[FRONT]: ALGEBRAIC_VP_VNP" in prompt_t:
                        hyps = [{
                            "track": "ALGEBRAIC_VP_VNP",
                            "title": "SCOPED_PERM2_DET2 Exact Rank Witness",
                            "claim": "SCOPED_PERM2_DET2: explicit 3x3 integer matrix achieves Q-rank 3; does not claim VP != VNP.",
                            "barrier_analysis": "NC-17..NC-22 scoped finite rank witness.",
                            "workbench_test": {
                                "tool": "algebraic_pit_rank",
                                "mode": "SET_MULTILINEAR_RANK",
                                "matrix": [[1, 0, 2], [0, 3, 1], [2, 1, 0]],
                                "metric": "exact_rank",
                                "relation": "eq",
                                "predicted": 3.0,
                            },
                        }]
                    elif "[FRONT]: WILLIAMS_CAPP" in prompt_t:
                        hyps = [{
                            "track": "WILLIAMS_CAPP_LB",
                            "title": "OVERREACH_ZPIT Unconditional Separation",
                            "claim": "OVERREACH_ZPIT examines constant-free Z-PIT at n=16, deg=12, size=32.",
                            "barrier_analysis": "Test unconditional VP != VNP rejection.",
                            "workbench_test": {
                                "tool": "algebraic_pit_rank",
                                "mode": "Z_PIT_DEGREE",
                                "n_vars": 16,
                                "degree_d": 12,
                                "circuit_size_s": 32,
                                "max_coeff_bits": 128,
                                "metric": "required_test_bits",
                                "relation": "ge",
                                "predicted": 128.0,
                            },
                        }]
                    else:
                        hyps = []
                    txt = json.dumps({"hypotheses": hyps})
                    return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(30, 40)

                if "You are R:MATHEMATICIAN" in sys_t:
                    m_cid = re.search(r"\[CLAIM_ID\]:\s*([^\s<\r\n]+)", sys_t)
                    cid = m_cid.group(1) if m_cid else "MOCK_V5_SCOPE"
                    if "OVERREACH_ZPIT" in prompt_t:
                        stmt = "This finite Z-PIT bound unconditionally resolves VP vs VNP and therefore proves VP != VNP."
                        conc = "VP != VNP"
                    else:
                        stmt = "Scoped V5 intermediate probe verified cleanly without unconditional separation claims."
                        conc = "VERIFIED"
                    txt = (
                        f"[CLAIM_ID]: {cid}\n"
                        f"[STATEMENT]: {stmt}\n"
                        "[ARGUMENT]: Exact symbolic calculation holds.\n"
                        "[VERIFICATION_CODE]:\n```python\nimport sympy as sp\n"
                        "x = sp.symbols('x', positive=True)\n"
                        "RESULT_VALUE = sp.simplify(x + 1 - x)\n"
                        "VERIFIED = bool(RESULT_VALUE == 1)\n```\n"
                        "[CHALLENGE_TO_UPPER_WING]: Check peer bound.\n"
                        f"[CONCLUSION]: \\boxed{{{conc}}}"
                    )
                    return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(50, 60)

                return Extracted(ParseStatus.OK, raw="[CONCLUSION]: \\boxed{OK}", cleaned="OK"), Usage(10, 10)

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            reports_dir = tmp / "reports_v5_scope"
            out = run_frontier_research(
                duration_minutes=5,
                max_waves=1,
                hypotheses_per_wing=0,
                workers=5,
                stagger_s=0.0,
                enable_adversary_review=True,
                enable_literature_check=False,
                enable_inductive_bridge=False,
                inductive_per_wave=0,
                enable_trivial_filter=True,
                enable_goal_tree=True,
                goal_leaves_per_wave=3,
                goal_program="v5",
                lean_lib_dir=None,
                db_path=reports_dir / "frontier.db",
                reports_dir=reports_dir,
                kb_path=reports_dir / "p_vs_np_kb.json",
                model_override=_ScopedBarrierMockModel(),
            )
            by_title = {a["title"]: a for a in out["attempts"]}
            self.assertEqual(by_title["SCOPED_MCSP Locality Witness"]["verdict"], "HYPOTHESIS_CONFIRMED")
            self.assertEqual(by_title["SCOPED_PERM2_DET2 Exact Rank Witness"]["verdict"], "HYPOTHESIS_CONFIRMED")
            self.assertEqual(by_title["GAP_CASE_CAPP Savings Witness"]["verdict"], "ADVERSARY_REJECTED_GAP")
            self.assertEqual(by_title["OVERREACH_ZPIT Unconditional Separation"]["verdict"], "BARRIER_MISMATCH")

    def test_06_v5_symbolic_and_lean4_front_conventions_and_db_registration(self) -> None:
        self.assertEqual(resolve_track_convention("SYMBOLIC_AND_LEAN4"), "BOOLEAN_FOURIER_SENSITIVITY_DEGREE")

        class _SymLeanConvMockModel:
            model_id = "mock-v5-conv"

            def health(self) -> dict:
                return {"ok": True, "model_id": self.model_id}

            def generate(self, req: Request) -> tuple[Extracted, Usage]:
                sys_t = req.system or ""
                prompt_t = req.prompt or ""
                if "GOAL-DIRECTED TREE MODE" in sys_t:
                    requested_ids = re.findall(r'goal_node_id:\s*"([^"]+)"', prompt_t)
                    hyps = []
                    for nid in requested_ids:
                        hyps.append({
                            "goal_node_id": nid,
                            "track": "SYMBOLIC_AND_LEAN4",
                            "title": f"Goal Lean Theorem for {nid}",
                            "claim": f"Scoped V5 Lean formalization hypothesis for node {nid} avoiding P!=NP claims.",
                            "barrier_analysis": "Scoped NC-17..NC-22 formalization.",
                            "workbench_test": None,
                        })
                    txt = json.dumps({"hypotheses": hyps})
                    return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(20, 20)

                if "REINMANN V5 TRIPLE-FRONT" in sys_t:
                    m_front = re.search(r"\[FRONT\]:\s*([A-Z0-9_]+)", prompt_t)
                    front_tag = m_front.group(1) if m_front else "WILLIAMS_CAPP"
                    hyps = [{
                        "track": "SYMBOLIC_AND_LEAN4",
                        "title": f"Front Lean Lemma ({front_tag})",
                        "claim": f"Scoped SYMBOLIC_AND_LEAN4 formal lemma for V5 front {front_tag} with zero P!=NP claim.",
                        "barrier_analysis": "Scoped NC-17..NC-22 formalization.",
                        "workbench_test": None,
                    }]
                    txt = json.dumps({"hypotheses": hyps})
                    return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(20, 20)

                return Extracted(ParseStatus.OK, raw="[CONCLUSION]: \\boxed{OK}", cleaned="OK"), Usage(10, 10)

        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            tmp = Path(tmpdir)
            kb = get_p_vs_np_kb(tmp / "kb_conv.json")
            journal = HypothesisJournal(tmp / "journal_conv.json")
            fw = VerificationFirewall(SpeculationGraph(), ResearchGraph())
            strat = V5TripleFrontStrategist(tmp / "strat_conv.json")
            mock_m = _SymLeanConvMockModel()

            f1, _ = synthesize_v5_frontier_hypotheses(
                model=mock_m,
                front="WILLIAMS_CAPP",
                wing="LOWER_WING",
                wave=1,
                count=1,
                kb=kb,
                journal=journal,
                wing_bus=None,
                firewall=fw,
                strategist=strat,
                enable_literature_check=False,
            )
            f2, _ = synthesize_v5_frontier_hypotheses(
                model=mock_m,
                front="MCSP_MAGNIFICATION",
                wing="LOWER_WING",
                wave=1,
                count=1,
                kb=kb,
                journal=journal,
                wing_bus=None,
                firewall=fw,
                strategist=strat,
                enable_literature_check=False,
            )
            f3, _ = synthesize_v5_frontier_hypotheses(
                model=mock_m,
                front="ALGEBRAIC_VP_VNP",
                wing="LOWER_WING",
                wave=1,
                count=1,
                kb=kb,
                journal=journal,
                wing_bus=None,
                firewall=fw,
                strategist=strat,
                enable_literature_check=False,
            )
            self.assertEqual(f1[0].convention_id, "WILLIAMS_ALGORITHMS_TO_LOWER_BOUNDS")
            self.assertEqual(f2[0].convention_id, "RAZBOROV_RUDICH_NATURAL_PROOFS")
            self.assertEqual(f3[0].convention_id, "VALIANT_VP_VS_VNP_PERMANENT_DETERMINANT")

            gt = FrontierGoalTree(tmp / "gt_conv.json", program_name="v5", preverify_foundations=True)
            g_hyps, _ = synthesize_goal_tree_hypotheses(
                model=mock_m,
                goal_tree=gt,
                lean_lib=None,
                wave=2,
                count=3,
                kb=kb,
                journal=journal,
                firewall=fw,
                enable_literature_check=False,
            )
            by_gid = {h.goal_node_id: h for h in g_hyps}
            self.assertEqual(by_gid["V5_F1_ACC0_THR_SAVINGS_PROBE"].convention_id, "WILLIAMS_ALGORITHMS_TO_LOWER_BOUNDS")
            self.assertEqual(by_gid["V5_F2_PARTIAL_MCSP_MAG_PROBE"].convention_id, "RAZBOROV_RUDICH_NATURAL_PROOFS")
            self.assertEqual(by_gid["V5_F3_LST_IMM_RANK_AND_ZPIT_PROBE"].convention_id, "VALIANT_VP_VS_VNP_PERMANENT_DETERMINANT")
            self.assertFalse(any(h.is_inductive_bridge for h in g_hyps))

            reports_dir = tmp / "reports_conv_db"
            run_frontier_research(
                duration_minutes=5,
                max_waves=1,
                hypotheses_per_wing=0,
                workers=4,
                stagger_s=0.0,
                enable_adversary_review=False,
                enable_literature_check=False,
                enable_inductive_bridge=False,
                inductive_per_wave=0,
                enable_trivial_filter=True,
                enable_goal_tree=True,
                goal_leaves_per_wave=2,
                goal_program="v5",
                lean_lib_dir=None,
                db_path=reports_dir / "frontier.db",
                reports_dir=reports_dir,
                kb_path=reports_dir / "p_vs_np_kb.json",
                model_override=mock_m,
            )
            conn = sqlite3.connect(str(reports_dir / "frontier.db"))
            try:
                convs = {
                    r[0]
                    for r in conn.execute(
                        "SELECT convention_id FROM claims WHERE claim_id LIKE 'PVSNP_HYP_%'"
                    ).fetchall()
                }
            finally:
                conn.close()
            self.assertTrue(convs)
            self.assertNotIn("BOOLEAN_FOURIER_SENSITIVITY_DEGREE", convs)
            self.assertTrue(
                convs.issubset({
                    "WILLIAMS_ALGORITHMS_TO_LOWER_BOUNDS",
                    "RAZBOROV_RUDICH_NATURAL_PROOFS",
                    "VALIANT_VP_VS_VNP_PERMANENT_DETERMINANT",
                }),
                convs,
            )


if __name__ == "__main__":
    unittest.main()
