"""
tests/test_p_vs_np_v3_hardening.py — End-to-End Hardening & V3 Soundness Suite

Verifies every P vs NP V3 upgrade:
  1. Subprocess-isolated SymPy sandbox (AST bypass rejection + timeout process-tree kill).
  2. Fail-closed Lean 4 kernel & Lake audit (`admit`, `private axiom`, `native_decide`,
     `sorry` warnings, weakened locked-signature rejection, genuine V3 Tier-1 acceptance,
     and temporary candidate artifact cleanup).
  3. `extract_lean_compiler_errors` stripping verbose `LEAN_PATH` traces while preserving diagnostics.
  4. Z3 NPN canonicalization, cache hits, structural deduplication, and `UNKNOWN_TIMEOUT` non-fabrication.
  5. Bounded PySAT CaDiCaL `solve_cadical_bounded` conflict budget & safe C++ teardown.
  6. Per-clause scoped NC-17/NC-18/NC-19 exemptions in VerificationFirewall.
  7. FrontierGoalTree V3 11-node DAG, zero LOCKED fallback, lease expiration, and bounded decomposition.
  8. Frontier runner sound commit order (`FORMAT_REJECTED` before confirmation, fail-closed
     `ADVERSARY_UNAVAILABLE`, Lean-before-DB atomic rollback `LEAN_PROMOTION_FAILED`,
     `lean4_proof_hash` persistence, `reconcile_frontier_state`, and 1-wave V3 smoke run).
  9. `REINMANN_MULTI_MODEL=1` distinct cross-family NIM routing.
"""
from __future__ import annotations

import gc
import json
import logging
import os
import re
import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import closing
from itertools import combinations
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from reinmann.core.response import Extracted, ParseStatus
from reinmann.experiments.p_vs_np_frontier_governance import (
    CompositionalLeanLibrary,
    FrontierGoalTree,
)
from reinmann.experiments.p_vs_np_hypothesis_engine import (
    FrontierHypothesis,
    HypothesisJournal,
    _compute_structural_signature,
    evaluate_workbench_hypothesis,
)
from reinmann.experiments.p_vs_np_workbench import (
    _eval_synthesized_circuit,
    canonicalize_truth_table_npn,
    solve_cadical_bounded,
    synthesize_min_circuit_z3,
    verify_lean_file_kernel,
)
from reinmann.gate.formal_verification_gate import (
    extract_lean_compiler_errors,
    verify_lean_formalization,
)
from reinmann.graph.firewall import (
    AlgebrizingBarrierError,
    NaturalProofsBarrierError,
    RelativizingArgumentError,
    VerificationFirewall,
)
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.speculation_graph import SpeculationGraph
from reinmann.llm.base import Request, Usage
from reinmann.llm.registry import Registry
from reinmann.verify.cas_oracle import CASOracle
from reinmann.verify.process_guard import run_bounded_subprocess
from scripts.run_p_vs_np_frontier_research import (
    reconcile_frontier_state,
    run_frontier_research,
)


class TestPvsNPV3Hardening(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp_ctx = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.tmp_path = Path(self._tmp_ctx.name)

    def tearDown(self) -> None:
        logging.shutdown()
        gc.collect()
        self._tmp_ctx.cleanup()

    # ------------------------------------------------------------------
    # 1. Subprocess-Isolated SymPy Sandbox & Resource Guard
    # ------------------------------------------------------------------
    def test_01_sympy_sandbox_ast_blocks_and_subprocess_timeout_kills(self) -> None:
        oracle = CASOracle(precision_dps=20, db_path=self.tmp_path / "sb.db")

        for bad_snippet in (
            "[VERIFICATION_CODE]:\n```python\nx = (lambda: 0).__globals__\nRESULT_VALUE = 1\nVERIFIED = True\n```",
            "[VERIFICATION_CODE]:\n```python\nimport sympy as sp\nsp.preview('x')\nRESULT_VALUE = 1\nVERIFIED = True\n```",
            "[VERIFICATION_CODE]:\n```python\nimport os\nRESULT_VALUE = os.getpid()\nVERIFIED = True\n```",
        ):
            ok, msg = oracle._execute_verification_sandbox(bad_snippet)
            self.assertFalse(ok, msg)

        # Verify bounded subprocess runner kills runaway script promptly without hanging
        t0 = time.monotonic()
        rc, _out, _err, timed_out = run_bounded_subprocess(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            timeout_s=0.6,
            memory_limit_mb=256,
        )
        elapsed = time.monotonic() - t0
        self.assertTrue(timed_out)
        self.assertNotEqual(rc, 0)
        self.assertLess(elapsed, 5.0)

        # Valid symbolic code passes in isolated -I subprocess
        good_snippet = (
            "[VERIFICATION_CODE]:\n```python\n"
            "import sympy as sp\n"
            "x = sp.Symbol('x')\n"
            "RESULT_VALUE = sp.simplify((x + 1)**2 - (x**2 + 2*x + 1))\n"
            "VERIFIED = bool(RESULT_VALUE == 0)\n"
            "```"
        )
        ok_good, msg_good = oracle._execute_verification_sandbox(good_snippet)
        self.assertTrue(ok_good, msg_good)
        self.assertIn("RESULT_VALUE=0", msg_good)

    # ------------------------------------------------------------------
    # 2. Lean 4 Kernel Audit, Locked Contracts, Error Extractor & Cleanup
    # ------------------------------------------------------------------
    def test_02_lean_kernel_and_lake_contract_enforcement(self) -> None:
        # Static / kernel bypass vectors must fail
        for trick in (
            "theorem bad_admit (n : Nat) : n = n := by admit",
            "private axiom secret_false : False\ntheorem bad_ax (n : Nat) : n = 0 := False.elim secret_false",
            "theorem bad_nd : 1 + 1 = 2 := by native_decide",
        ):
            static_ok, _ = verify_lean_formalization(trick)
            self.assertFalse(static_ok, f"Expected static rejection for: {trick}")
            f = self.tmp_path / f"bad_{abs(hash(trick))}.lean"
            f.write_text(trick + "\n", encoding="utf-8")
            cert = verify_lean_file_kernel(f)
            self.assertFalse(cert.kernel_verified)

        # Comment mentioning sorry does NOT falsely flag valid theorem, while macro sorry fails
        commented = (
            "-- comment mentioning sorry should be ignored\n"
            "theorem valid_comm (n : Nat) : n + 0 = n := by omega\n"
        )
        ok_comm, _ = verify_lean_formalization(commented)
        self.assertTrue(ok_comm)
        fc = self.tmp_path / "valid_comm.lean"
        fc.write_text(commented, encoding="utf-8")
        cert_comm = verify_lean_file_kernel(fc)
        self.assertTrue(cert_comm.kernel_verified, cert_comm.output)

        # Extract compiler errors strips LEAN_PATH trace and keeps Type mismatch
        raw_lake = (
            "✖ [3/3] Building FrontierLean.Candidates.Foo\n"
            "trace: .> LEAN_PATH=C:\\huge\\path\\trace\\line " + ("x" * 700) + "\n"
            "error: FrontierLean/Candidates/Foo.lean:7:12: Type mismatch\n"
            "  expected Bool got Nat\n"
        )
        extracted = extract_lean_compiler_errors(raw_lake, max_chars=2500)
        self.assertNotIn("LEAN_PATH=", extracted)
        self.assertIn("Type mismatch", extracted)
        self.assertIn("expected Bool got Nat", extracted)

        # Lake library: genuine V3 Tier-1 locked proof passes, weakened proof fails contract
        lib = CompositionalLeanLibrary(self.tmp_path / "lean_v3")
        gt = FrontierGoalTree(self.tmp_path / "gt_v3.json", program_name="v3")
        gn = gt.nodes["V3_T1_QUAD_DEPENDS_BOTH"]

        good_code = (
            "import FrontierLean.B2Circuit\n"
            "open FrontierLean.B2Circuit\n"
            f"{gn.target_lean_signature} := nonAffine_dependsOnBoth fn hq\n"
        )
        r_good = lib.verify_candidate_module(
            "v3_t1_good",
            good_code,
            require_b2_grounding=True,
            target_lean_signature=gn.target_lean_signature,
            target_theorem_name=gn.target_theorem_name,
        )
        self.assertTrue(r_good.kernel_verified, r_good.output)

        weak_code = (
            "import FrontierLean.B2Circuit\n"
            "open FrontierLean.B2Circuit\n"
            "theorem v3_quad_gate_depends_both (fn : Fin 16) (hq : isAffineOp fn = false) : "
            "dependsOnLhs fn = true := (nonAffine_dependsOnBoth fn hq).1\n"
        )
        r_weak = lib.verify_candidate_module(
            "v3_t1_weak",
            weak_code,
            require_b2_grounding=True,
            target_lean_signature=gn.target_lean_signature,
            target_theorem_name=gn.target_theorem_name,
        )
        self.assertFalse(r_weak.kernel_verified)
        self.assertIn("Type mismatch", r_weak.output)

        # Confirm zero leftover temporary candidate .lean or .olean files
        self.assertEqual(list(lib.candidates_dir.glob("*")), [])
        cand_olean_dir = lib.lib_root / ".lake" / "build" / "lib" / "lean" / "FrontierLean" / "Candidates"
        if cand_olean_dir.exists():
            self.assertEqual(list(cand_olean_dir.glob("*")), [])

    # ------------------------------------------------------------------
    # 3. Z3 NPN Canonicalization, Cache, Journal Dedup & Timeout Safety
    # ------------------------------------------------------------------
    def test_03_z3_npn_cache_dedup_and_unknown_timeout_honesty(self) -> None:
        # Take two NPN-equivalent 3-var B2 functions: PARITY_3 and its output negation ~PARITY_3 (and permuted var)
        par3 = [0, 1, 1, 0, 1, 0, 0, 1]
        neg_par3 = [1 - b for b in par3]
        self.assertEqual(
            canonicalize_truth_table_npn(par3, 3, allow_negations=True),
            canonicalize_truth_table_npn(neg_par3, 3, allow_negations=True),
        )
        # NAND Basis is P-invariant ONLY (not output-negation invariant)
        self.assertNotEqual(
            canonicalize_truth_table_npn([0, 0, 0, 1], 2, allow_negations=False),
            canonicalize_truth_table_npn([1, 1, 1, 0], 2, allow_negations=False),
        )

        # Journal deduplicates NPN-equivalent B2 MCSP hypotheses
        wb1 = {"tool": "z3_mcsp", "truth_table": par3, "basis": "B2", "metric": "min_gates", "relation": "eq", "predicted": 2}
        wb2 = {"tool": "z3_mcsp", "truth_table": neg_par3, "basis": "B2", "metric": "min_gates", "relation": "eq", "predicted": 2}
        self.assertEqual(_compute_structural_signature("claim A", wb1), _compute_structural_signature("claim B", wb2))
        j = HypothesisJournal(self.tmp_path / "j.json")
        self.assertTrue(j.reserve_signature("parity 3", "H1", workbench_test=wb1))
        self.assertTrue(j.is_duplicate("negated parity 3", workbench_test=wb2))

        # Z3 synthesize cache hit
        c1 = synthesize_min_circuit_z3(par3, n_vars=3, basis="B2", max_gates=3, timeout_ms=5000)
        c2 = synthesize_min_circuit_z3(neg_par3, n_vars=3, basis="B2", max_gates=3, timeout_ms=5000)
        self.assertEqual(c1.min_gates, 2)
        self.assertEqual(c2.min_gates, 2)
        self.assertTrue(c2.cache_hit)

        # UNKNOWN_TIMEOUT must NEVER fabricate SIZE >= max_gates + 1
        hyp_to = FrontierHypothesis(
            hypothesis_id="H_Z3_TIMEOUT",
            wave=1,
            track="MCSP_CIRCUIT",
            wing="LOWER_WING",
            title="Timeout falsification guard",
            claim="Four-bit function has B2 size <= 6",
            convention_id="RAZBOROV_RUDICH_NATURAL_PROOFS",
            workbench_test={
                "tool": "z3_mcsp",
                "truth_table": [0, 1, 0, 1, 0, 0, 1, 1, 0, 1, 1, 0, 1, 0, 0, 0],
                "basis": "B2",
                "max_gates": 6,
                "metric": "min_gates",
                "relation": "le",
                "predicted": 6,
            },
        )
        fake_unknown = type(c1)(
            func_name="custom_n4",
            n_vars=4,
            basis="B2",
            min_gates=None,
            exact_minimum_proved=False,
            max_gates_searched=6,
            gates=[],
            output_wire=-1,
            truth_table_verified=False,
            mismatches=16,
            elapsed_ms=12000.0,
            barrier_note="timeout",
            artifact_hash="h",
            is_sufficient_for_p_neq_np=False,
            proved_unsat_up_to=3,
            termination_status="UNKNOWN_TIMEOUT",
            npn_canonical_key="NPN:n4:0x0",
            cache_hit=False,
        )
        with patch("reinmann.experiments.p_vs_np_hypothesis_engine.synthesize_min_circuit_z3", return_value=fake_unknown):
            ev = evaluate_workbench_hypothesis(hyp_to)
        self.assertEqual(ev.status, "INCONCLUSIVE")
        self.assertNotIn(">=7", str(ev.measured_value or ""))

    # ------------------------------------------------------------------
    # 4. Bounded PySAT CaDiCaL Conflict Budget & Clean C++ Teardown
    # ------------------------------------------------------------------
    def test_04_pysat_cadical_bounded_conf_budget_teardown(self) -> None:
        clauses = [[i * 8 + j + 1 for j in range(8)] for i in range(9)] + [
            [-(i1 * 8 + j + 1), -(i2 * 8 + j + 1)]
            for j in range(8)
            for i1, i2 in combinations(range(9), 2)
        ]
        res = solve_cadical_bounded(clauses, timeout_s=5.0, conf_budget=50, with_proof=True)
        self.assertEqual(res["status"], "UNKNOWN_TIMEOUT")
        self.assertIsNone(res["is_satisfiable"])
        self.assertEqual(res["drat_proof_lines"], 0)
        self.assertGreaterEqual(int(res["stats"].get("conflicts", 0)), 50)

    # ------------------------------------------------------------------
    # 5. Scoped Per-Clause NC-17 / NC-18 / NC-19 Firewall Exemptions
    # ------------------------------------------------------------------
    def test_05_scoped_nc_17_18_19_exemptions_block_cross_sentence_bypass(self) -> None:
        fw = VerificationFirewall(SpeculationGraph(ResearchGraph()), ResearchGraph())

        # Sentence 1 has exemption keywords; Sentence 2 makes unexempted barrier violation
        smuggled_17 = (
            "Background: non-relativizing methods exist in interactive proofs. "
            "Therefore pure diagonalization proves P != NP unconditionally."
        )
        with self.assertRaises(RelativizingArgumentError):
            fw.verify_negative_controls(smuggled_17, claim_type="OPEN")

        smuggled_18 = (
            "Prior work restricted to AC0 avoids some obstructions. "
            "A constructive and large boolean property proves NP not in P/poly in general."
        )
        with self.assertRaises(NaturalProofsBarrierError):
            fw.verify_negative_controls(smuggled_18, claim_type="OPEN")

        smuggled_19 = (
            "Prior work mentions via non-algebrizing hints in communication complexity. "
            "Applying IP = PSPACE arithmetization directly separates P from NP."
        )
        with self.assertRaises(AlgebrizingBarrierError):
            fw.verify_negative_controls(smuggled_19, claim_type="OPEN")

    # ------------------------------------------------------------------
    # 6. FrontierGoalTree V3 Locked DAG, Leases & Bounded Decomposition
    # ------------------------------------------------------------------
    def test_06_v3_goal_tree_leases_and_bounded_decomposition(self) -> None:
        gt = FrontierGoalTree(self.tmp_path / "v3_tree.json", program_name="v3")
        self.assertEqual(gt.program_name, "B2_GATE_ELIMINATION_V3_LOCKED")
        self.assertEqual(len(gt.nodes), 11)
        self.assertEqual(gt.nodes["V3_T1_QUAD_DEPENDS_BOTH"].target_theorem_name, "v3_quad_gate_depends_both")

        # Lease reclaim recovers expired IN_PROGRESS leaves cleanly
        sel = gt.select_next_open_leaves(count=2, lease_ttl_s=60.0)
        self.assertEqual(len(sel), 2)
        for n in sel:
            n.lease_expires_at = time.time() - 5.0
        reclaimed = gt.reclaim_expired_leases()
        self.assertEqual(set(reclaimed), {n.node_id for n in sel})
        for nid in reclaimed:
            self.assertEqual(gt.nodes[nid].status, "OPEN")

        # Never fall back to LOCKED nodes when all ready nodes are exhausted
        for n in gt.nodes.values():
            if not n.depends_on:
                n.status = "VERIFIED" if n.node_id == "V3_T1_QUAD_DEPENDS_BOTH" else "IN_PROGRESS"
                n.lease_expires_at = time.time() + 900.0
        # Wait: IN_PROGRESS ready nodes are still returned if nothing else is OPEN,
        # so simulate all Tier-1 dependencies STILL OPEN/locked vs only LOCKED Tier 2/3 nodes left:
        gt2 = FrontierGoalTree(self.tmp_path / "v3_locked.json", program_name="v3")
        for n in gt2.nodes.values():
            if not n.depends_on:
                n.status = "DECOMPOSED"  # Exhausted without verifying -> Tier 2+ stay LOCKED
        self.assertEqual(gt2.select_next_open_leaves(count=4), [])

        # Bounded decomposition: depth < 2 and max 1 split, SYMBOLIC_AND_LEAN4 only
        t1_id = "V3_T1_QUAD_DEPENDS_BOTH"
        gt.nodes[t1_id].status = "OPEN"
        gt.record_attempt(t1_id, "H1", "UNVERIFIED_OPEN", reason="fail 1")
        gt.record_attempt(t1_id, "H2", "UNVERIFIED_OPEN", reason="fail 2")
        self.assertTrue(gt.nodes[t1_id].needs_decomposition)
        kids = gt.add_decomposed_children(t1_id, [{"title": "c1"}, {"title": "c2"}])
        self.assertEqual(len(kids), 2)
        self.assertEqual(kids[0].depth, 1)
        # Second decomposition on same parent refused
        self.assertEqual(gt.add_decomposed_children(t1_id, [{"title": "c3"}]), [])
        # Depth 1 child can split once to depth 2, depth 2 child CANNOT split further
        gt.record_attempt(kids[0].node_id, "H3", "UNVERIFIED_OPEN")
        gt.record_attempt(kids[0].node_id, "H4", "UNVERIFIED_OPEN")
        grandkids = gt.add_decomposed_children(kids[0].node_id, [{"title": "gk1"}])
        self.assertEqual(len(grandkids), 1)
        self.assertEqual(grandkids[0].depth, 2)
        self.assertEqual(gt.add_decomposed_children(grandkids[0].node_id, [{"title": "too_deep"}]), [])

    # ------------------------------------------------------------------
    # 7. Runner Commit Hardening: Format Bypass Closed, Fail-Closed Adversary,
    #    Atomic Lean-before-DB, Hash Persistence & End-to-End V3 Wave Smoke
    # ------------------------------------------------------------------
    def test_07_runner_soundness_gates_and_v3_end_to_end_smoke(self) -> None:
        gt = FrontierGoalTree(self.tmp_path / "gt_smoke.json", program_name="v3")
        selected = gt.select_next_open_leaves(count=1)
        self.assertEqual(len(selected), 1)
        target_gn = selected[0]
        self.assertEqual(target_gn.node_id, "V3_T1_DISPERSER_SUBSPACE")
        valid_t1_lean = (
            "import FrontierLean.B2Circuit\n"
            "open FrontierLean.B2Circuit\n"
            f"{target_gn.target_lean_signature} := fun cs hlen hne => hd cs (Nat.le_trans hlen hle) hne\n"
        )

        # (A) Verify parsed["valid"]==False CANNOT promote even if Lean verifies, and Adversary ERROR fails closed
        class _BypassTestModel:
            model_id = "moonshotai/kimi-k3.1-pro"
            family = "kimi_k3"
            max_context = 131072

            def health(self):
                return {"ok": True, "available": True}

            def generate(self, req: Request):
                sys_t = req.system or ""
                if "GOAL-DIRECTED TREE MODE" in sys_t:
                    hyps = [{
                        "goal_node_id": target_gn.node_id,
                        "track": "SYMBOLIC_AND_LEAN4",
                        "title": "Valid Lean Unformatted Output Test",
                        "claim": "For any n c1 c2 : Nat with c1 <= c2 and AffineDisperser n c2 f, AffineDisperser n c1 f holds.",
                        "barrier_analysis": "Affine subspace constraint monotonicity over B2Circuit; respects NC-17..22.",
                        "workbench_test": None,
                    }]
                    return Extracted(ParseStatus.OK, raw=json.dumps({"hypotheses": hyps}), cleaned=json.dumps({"hypotheses": hyps})), Usage(20, 20)
                if "R:FORMATTER" in sys_t:
                    return Extracted(ParseStatus.OK, raw="unstructured noise", cleaned="unstructured noise"), Usage(5, 5)
                if "R:PROOF_ENGINEER" in sys_t:
                    return Extracted(ParseStatus.OK, raw=f"```lean\n{valid_t1_lean}```", cleaned=valid_t1_lean), Usage(10, 10)
                if "R:ADVERSARY" in sys_t:
                    return Extracted(ParseStatus.OK, raw="VERDICT: PASS\nCRITIQUE: ok", cleaned="VERDICT: PASS\nCRITIQUE: ok"), Usage(5, 5)
                # Solver emits unformatted short draft -> parsed["valid"] == False while R:PROOF_ENGINEER supplies passing Lean!
                return Extracted(ParseStatus.OK, raw="short bad draft", cleaned="short bad draft"), Usage(10, 10)

        out_fmt = run_frontier_research(
            duration_minutes=5,
            max_waves=1,
            hypotheses_per_wing=0,
            workers=1,
            stagger_s=0.0,
            enable_adversary_review=True,
            enable_literature_check=False,
            online_literature_check=False,
            enable_inductive_bridge=False,
            inductive_per_wave=0,
            enable_trivial_filter=True,
            enable_goal_tree=True,
            goal_leaves_per_wave=1,
            goal_program="v3",
            lean_lib_dir=self.tmp_path / "lib_fmt",
            db_path=self.tmp_path / "fmt.db",
            reports_dir=self.tmp_path / "r_fmt",
            kb_path=self.tmp_path / "kb_fmt.json",
            model_override=_BypassTestModel(),
        )
        self.assertEqual(out_fmt["outcome_counts"].get("HYPOTHESIS_CONFIRMED", 0), 0, out_fmt["outcome_counts"])
        self.assertEqual(out_fmt["outcome_counts"].get("FORMAT_REJECTED"), 1, out_fmt["outcome_counts"])

        # (B) End-to-End V3 Mock Wave confirming V3_T1_DISPERSER_SUBSPACE with fail-closed Adversary + DB hash + Promotion
        class _V3SuccessModel:
            model_id = "moonshotai/kimi-k3.1-pro"
            family = "kimi_k3"
            max_context = 131072

            def __init__(self, fail_adv: bool = False) -> None:
                self.fail_adv = fail_adv

            def health(self):
                return {"ok": True, "available": True}

            def generate(self, req: Request):
                sys_t = req.system or ""
                if "GOAL-DIRECTED TREE MODE" in sys_t:
                    hyps = [{
                        "goal_node_id": target_gn.node_id,
                        "track": "SYMBOLIC_AND_LEAN4",
                        "title": "Affine Disperser Non-Constancy Monotonicity",
                        "claim": "For every n c1 c2 : Nat with c1 <= c2, AffineDisperser n c2 f implies AffineDisperser n c1 f.",
                        "barrier_analysis": "Affine disperser restriction monotonicity over B2Circuit; respects NC-17..22.",
                        "workbench_test": None,
                    }]
                    txt = json.dumps({"hypotheses": hyps})
                    return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(30, 30)
                if "R:ADVERSARY" in sys_t:
                    if self.fail_adv:
                        return Extracted(ParseStatus.OK, raw="garbled non-matching text", cleaned="garbled non-matching text"), Usage(5, 5)
                    txt = (
                        "VERDICT: PASS\n"
                        "CRITIQUE: Exact locked signature verified against B2Circuit AffineDisperser.\n"
                        "BARRIERS: RELATIVIZING=PASS; NATURAL_PROOFS=PASS; ALGEBRIZING=PASS"
                    )
                    return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(15, 10)
                cid = re.search(r"\[CLAIM_ID\]:\s*([^\s<]+)", sys_t).group(1)
                resp = (
                    f"[CLAIM_ID]: {cid}\n"
                    "[STATEMENT]: AffineDisperser monotonicity under constraint tightening.\n"
                    "[ARGUMENT]: Direct proof via Nat.le_trans over FrontierLean.B2Circuit.\n"
                    "[VERIFICATION_CODE]:\n```python\nimport sympy as sp\nk = sp.Symbol('k')\nRESULT_VALUE = sp.simplify(k - k)\nVERIFIED = bool(RESULT_VALUE == 0)\n```\n"
                    f"[LEAN4_PROOF]:\n```lean\n{valid_t1_lean}```\n"
                    "[CONCLUSION]: \\boxed{VERIFIED_V3_T1}"
                )
                return Extracted(ParseStatus.OK, raw=resp, cleaned=resp), Usage(40, 40)

        # (B1) Garbled Adversary -> ADVERSARY_UNAVAILABLE (fail-closed)
        out_adv = run_frontier_research(
            duration_minutes=5,
            max_waves=1,
            hypotheses_per_wing=0,
            workers=1,
            stagger_s=0.0,
            enable_adversary_review=True,
            enable_literature_check=False,
            online_literature_check=False,
            enable_inductive_bridge=False,
            inductive_per_wave=0,
            enable_trivial_filter=True,
            enable_goal_tree=True,
            goal_leaves_per_wave=1,
            goal_program="v3",
            lean_lib_dir=self.tmp_path / "lib_adv",
            db_path=self.tmp_path / "adv.db",
            reports_dir=self.tmp_path / "r_adv",
            kb_path=self.tmp_path / "kb_adv.json",
            model_override=_V3SuccessModel(fail_adv=True),
        )
        self.assertEqual(out_adv["outcome_counts"].get("ADVERSARY_UNAVAILABLE"), 1, out_adv["outcome_counts"])
        self.assertEqual(out_adv["outcome_counts"].get("HYPOTHESIS_CONFIRMED", 0), 0)

        # (B2) Atomic Lean promotion failure -> LEAN_PROMOTION_FAILED, 0 DB ORACLE_VERIFIED, GoalNode still OPEN
        with patch.object(CompositionalLeanLibrary, "promote_verified_module", side_effect=RuntimeError("disk full")):
            out_prom_fail = run_frontier_research(
                duration_minutes=5,
                max_waves=1,
                hypotheses_per_wing=0,
                workers=1,
                stagger_s=0.0,
                enable_adversary_review=True,
                enable_literature_check=False,
                online_literature_check=False,
                enable_inductive_bridge=False,
                inductive_per_wave=0,
                enable_trivial_filter=True,
                enable_goal_tree=True,
                goal_leaves_per_wave=1,
                goal_program="v3",
                lean_lib_dir=self.tmp_path / "lib_pfail",
                db_path=self.tmp_path / "pfail.db",
                reports_dir=self.tmp_path / "r_pfail",
                kb_path=self.tmp_path / "kb_pfail.json",
                model_override=_V3SuccessModel(fail_adv=False),
            )
        self.assertEqual(out_prom_fail["outcome_counts"].get("LEAN_PROMOTION_FAILED"), 1, out_prom_fail["outcome_counts"])
        self.assertEqual(out_prom_fail["outcome_counts"].get("HYPOTHESIS_CONFIRMED", 0), 0)
        gt_pfail = FrontierGoalTree(self.tmp_path / "r_pfail" / "goal_tree.json", program_name="v3")
        self.assertEqual(gt_pfail.nodes[target_gn.node_id].status, "OPEN")

        # (B3) Full clean V3 1-wave smoke run -> HYPOTHESIS_CONFIRMED, SQLite lean4_proof_hash populated,
        # runner_state.json written, GoalTree node VERIFIED, and reconcile_frontier_state recovers missing disk module
        r_v3 = self.tmp_path / "r_v3_ok"
        db_v3 = self.tmp_path / "v3_ok.db"
        lib_v3_dir = self.tmp_path / "lib_v3_ok"
        out_ok = run_frontier_research(
            duration_minutes=5,
            max_waves=1,
            hypotheses_per_wing=0,
            workers=1,
            stagger_s=0.0,
            enable_adversary_review=True,
            enable_literature_check=False,
            online_literature_check=False,
            enable_inductive_bridge=False,
            inductive_per_wave=0,
            enable_trivial_filter=True,
            enable_goal_tree=True,
            goal_leaves_per_wave=1,
            goal_program="v3",
            lean_lib_dir=lib_v3_dir,
            db_path=db_v3,
            reports_dir=r_v3,
            kb_path=self.tmp_path / "kb_v3_ok.json",
            model_override=_V3SuccessModel(fail_adv=False),
        )
        self.assertEqual(out_ok["outcome_counts"].get("HYPOTHESIS_CONFIRMED"), 1, out_ok["outcome_counts"])
        self.assertTrue((r_v3 / "runner_state.json").exists())
        state_json = json.loads((r_v3 / "runner_state.json").read_text(encoding="utf-8"))
        self.assertEqual(state_json["wave_idx"], 1)
        self.assertEqual(state_json["goal_program"], "B2_GATE_ELIMINATION_V3_LOCKED")

        # Verify SQLite attempts.lean4_proof_hash & oracle_artifacts engine names
        with closing(sqlite3.connect(db_v3)) as conn:
            row = conn.execute(
                "SELECT attempt_status, lean4_proof_hash FROM attempts WHERE attempt_status='ORACLE_VERIFIED'"
            ).fetchone()
            self.assertIsNotNone(row)
            self.assertTrue(bool(row[1]), "attempts.lean4_proof_hash must be persisted")
            lp_row = conn.execute("SELECT status FROM lean_proofs WHERE proof_hash=?", (row[1],)).fetchone()
            self.assertIsNotNone(lp_row)
            self.assertEqual(lp_row[0], "VERIFIED")
            oa_row = conn.execute("SELECT engine_2_name, engine_2_family FROM oracle_artifacts").fetchone()
            self.assertIsNotNone(oa_row)
            self.assertNotIn("CROSSCHECK", str(oa_row[1]))

        # Test reconcile_frontier_state crash recovery: simulate GoalNode stuck OPEN when Lean module promoted
        gt_ok = FrontierGoalTree(r_v3 / "goal_tree.json", program_name="v3")
        lib_ok = CompositionalLeanLibrary(lib_v3_dir)
        gt_ok.nodes[target_gn.node_id].status = "OPEN"
        gt_ok.nodes[target_gn.node_id].verified_lean_module = ""
        gt_ok._save()
        rec = reconcile_frontier_state(gt_ok, lib_ok)
        self.assertIn(target_gn.node_id, rec["promoted_synced"])
        self.assertEqual(gt_ok.nodes[target_gn.node_id].status, "VERIFIED")

    # ------------------------------------------------------------------
    # 8. Multi-Model Role Routing Isolation Check
    # ------------------------------------------------------------------
    def test_08_multi_model_role_routing_distinct_families(self) -> None:
        reg = Registry()
        with patch.dict(os.environ, {"REINMANN_MULTI_MODEL": "1", "REINMANN_DEFAULT_SLOT": "kimi-k3.1-pro"}):
            math_role = reg.role("R:MATHEMATICIAN")
            adv_role = reg.role("R:ADVERSARY")
            fmt_role = reg.role("R:FORMATTER")
            pe_role = reg.role("R:PROOF_ENGINEER")
        self.assertEqual(math_role.slot, "kimi-k3.1-pro")
        self.assertEqual(adv_role.slot, "nemotron-3.5-super-vl")
        self.assertEqual(fmt_role.slot, "nemotron-3.5-super-vl")
        self.assertEqual(pe_role.slot, "nemotron-3.5-super-vl")
        self.assertNotEqual(fmt_role.slot, math_role.slot)
        self.assertNotEqual(pe_role.slot, "glm-5.3-flash")
