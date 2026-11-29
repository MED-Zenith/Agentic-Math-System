"""Verification tests for REINMANN V7: Zero-Escape Rooted Proof DAG, Anti-Vacuity Gates & Spine."""
from __future__ import annotations

import shutil
import subprocess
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
from reinmann.experiments.p_vs_np_v6_kernel_engine import (
    PINNED_STATEMENT_SHA256,
    LeanKernelSubmissionWall,
    _extract_theorem_headers,
    _sha256_file,
    _strip_comments_and_strings,
)
from reinmann.experiments.p_vs_np_v7_proof_dag import (
    MAX_DAG_DEPTH,
    MAX_OPEN_DYNAMIC_LEAVES,
    MAX_P_EQ_NP_OPEN_LEAVES,
    DagNode,
    ProofDAG,
    _extract_dev_feedback,
    classify_dev_feedback_lobbying,
)
from reinmann.gate.formal_verification_gate import (
    KERNEL_ALLOWED_AXIOMS,
    verify_kernel_axiom_output,
)
from reinmann.llm.base import Request, Usage
from scripts.run_p_vs_np_v7_focused import BREAKTHROUGH_EXIT_CODE, run_v7_focused_research

V6_LEAN_DIR = ROOT / "proofs" / "pvsnp_v6_lean"


def _prepare_isolated_v7_workspace(tmp_dir: Path) -> tuple[Path, Path]:
    """Creates an isolated workspace containing `Statement`, `Core`, `Problems`, `Bridge`, `TM2Lib`, `.lake/build`."""
    iso_lean = tmp_dir / "pvsnp_v7_lean"
    iso_reports = tmp_dir / "reports_v7"
    iso_lean.mkdir(parents=True, exist_ok=True)
    (iso_lean / ".lake").mkdir(parents=True, exist_ok=True)
    (iso_lean / "PvsNP").mkdir(parents=True, exist_ok=True)

    for fname in ("Statement.lean", "Challenge.lean", "lakefile.toml", "lean-toolchain", "lake-manifest.json"):
        shutil.copy2(V6_LEAN_DIR / fname, iso_lean / fname)
    for mod in ("Core.lean", "Problems.lean", "Bridge.lean", "TM2Lib.lean"):
        shutil.copy2(V6_LEAN_DIR / "PvsNP" / mod, iso_lean / "PvsNP" / mod)
    (iso_lean / "PvsNP.lean").write_text(
        "import PvsNP.Core\nimport PvsNP.Problems\nimport PvsNP.Bridge\nimport PvsNP.TM2Lib\n",
        encoding="utf-8",
    )

    if (V6_LEAN_DIR / ".lake" / "build").exists():
        shutil.copytree(V6_LEAN_DIR / ".lake" / "build", iso_lean / ".lake" / "build")
        for rel_dir in (
            Path("lib") / "lean" / "PvsNP" / "Verified",
            Path("ir") / "PvsNP" / "Verified",
        ):
            d = iso_lean / ".lake" / "build" / rel_dir
            if d.exists():
                for p in d.glob("V_V7_*"):
                    p.unlink(missing_ok=True)
        for p_root in (
            iso_lean / ".lake" / "build" / "lib" / "lean" / "PvsNP.olean",
            iso_lean / ".lake" / "build" / "lib" / "lean" / "PvsNP.ilean",
        ):
            p_root.unlink(missing_ok=True)

    pkg_dst = iso_lean / ".lake" / "packages"
    pkg_src = (V6_LEAN_DIR / ".lake" / "packages").resolve()
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(pkg_dst), str(pkg_src)],
        check=True,
        capture_output=True,
        text=True,
    )
    return iso_lean, iso_reports


class TestPvsNPV7ZeroEscape(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_ctx = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls._tmp_root = Path(cls._tmp_ctx.name)
        cls.iso_lean, cls.iso_reports = _prepare_isolated_v7_workspace(cls._tmp_root)
        cls.wall = LeanKernelSubmissionWall(cls.iso_lean, reports_dir=cls.iso_reports, lake_timeout_s=360)
        cls.wall.ensure_initialized()

    @classmethod
    def tearDownClass(cls) -> None:
        pkg_dst = cls.iso_lean / ".lake" / "packages"
        if pkg_dst.exists():
            subprocess.run(["cmd", "/c", "rmdir", str(pkg_dst)], check=False, capture_output=True)
        cls._tmp_ctx.cleanup()

    def test_01_problems_and_bridge_compile_with_standard_axioms(self) -> None:
        self.assertEqual(_sha256_file(V6_LEAN_DIR / "Statement.lean"), PINNED_STATEMENT_SHA256)
        audit_code = """\
import Statement
import PvsNP

#print axioms PvsNP.Problems.satLang_iff_exists_witness
#print axioms PvsNP.Problems.satLang_ne_const
#print axioms PvsNP.Bridge.computesB2_not
#print axioms PvsNP.Bridge.computesB2_append
#print axioms PvsNP.Bridge.computesB2_restrict_zero
#print axioms PvsNP.Bridge.computesB2_slice_zero
#print axioms PvsNP.Bridge.np_not_in_ppoly_implies_superpoly_np_circuit_lb
#print axioms PvsNP.Bridge.p_ne_np_of_sat_spine
#print axioms PvsNP.TM2Lib.tm2_polytime_output_length_bound
#print axioms PvsNP.TM2Lib.compTM2ComputableInPolyTime
#print axioms PvsNP.TM2Lib.inP_comp_polytime
#print axioms PvsNP.TM2Lib.inP_congr
#print axioms PvsNP.TM2Lib.inNP_congr
#print axioms PvsNP.TM2Lib.inP_not
"""
        cand = self.wall.candidates_dir / "TestV7SpineAxioms.lean"
        try:
            cand.write_text(audit_code, encoding="utf-8")
            ok, rc, out = self.wall._run_lake_build("PvsNP.Candidates.TestV7SpineAxioms")
            self.assertTrue(ok, msg=f"rc={rc}\n{out}")
            expected = [
                "PvsNP.Problems.satLang_iff_exists_witness",
                "PvsNP.Problems.satLang_ne_const",
                "PvsNP.Bridge.computesB2_not",
                "PvsNP.Bridge.computesB2_append",
                "PvsNP.Bridge.computesB2_restrict_zero",
                "PvsNP.Bridge.computesB2_slice_zero",
                "PvsNP.Bridge.np_not_in_ppoly_implies_superpoly_np_circuit_lb",
                "PvsNP.Bridge.p_ne_np_of_sat_spine",
                "PvsNP.TM2Lib.tm2_polytime_output_length_bound",
                "PvsNP.TM2Lib.compTM2ComputableInPolyTime",
                "PvsNP.TM2Lib.inP_comp_polytime",
                "PvsNP.TM2Lib.inP_congr",
                "PvsNP.TM2Lib.inNP_congr",
                "PvsNP.TM2Lib.inP_not",
            ]
            ax_ok, bad, msg = verify_kernel_axiom_output(out, expected, allowed_axioms=KERNEL_ALLOWED_AXIOMS)
            self.assertTrue(ax_ok, msg=f"{msg} bad={bad}\n{out}")
        finally:
            self.wall._cleanup_candidate_files("TestV7SpineAxioms")

    def test_02_zero_escape_blocks_easy_lemmas_and_protected_namespaces(self) -> None:
        # (a) Attempting to sneak an unrelated easy lemma (`inNP_const`) against locked N1_SAT_IN_NP MUST fail Gate 4
        easy_code = """\
import Statement
import PvsNP

namespace PvsNP.Verified.SneakyEasy

theorem inNP_const_sneak (b : Bool) : Statement.InNP (fun _ => b) :=
  PvsNP.Core.const_inNP b

end PvsNP.Verified.SneakyEasy
"""
        r_easy = self.wall.submit_dag_direct_close(
            easy_code,
            node_id="N1_SAT_IN_NP",
            node_type_expr="_root_.Statement.InNP _root_.PvsNP.Problems.satLang",
            stem_hint="T2Easy",
        )
        self.assertFalse(r_easy.accepted)
        self.assertEqual(r_easy.stage_reached, "GATE_4_KERNEL_LOCK")
        self.assertEqual(r_easy.rejection_code, "DAG_NODE_TYPE_MISMATCH")

        # (b) Opening protected `namespace PvsNP.Core` MUST fail Gate 2
        ns_spoof = """\
import Statement
import PvsNP.Core

namespace PvsNP.Core
theorem sneaky_ns (n : ℕ) : Statement.ComputesB2 n (fun _ => false) 1 :=
  computesB2_mono (Nat.zero_le 1) (computesB2_false n)
end PvsNP.Core
"""
        r_ns = self.wall.submit_dag_direct_close(
            ns_spoof,
            node_id="N1_SAT_IN_NP",
            node_type_expr="_root_.Statement.InNP _root_.PvsNP.Problems.satLang",
            stem_hint="T2Ns",
        )
        self.assertFalse(r_ns.accepted)
        self.assertEqual(r_ns.rejection_code, "GATE2_FORBIDDEN_NAMESPACE")

        # (c) Phantom `import Mathlib.Tactic.Omega` is auto-normalized cleanly
        omega_code = """\
import Statement
import PvsNP
import Mathlib.Tactic.Omega

namespace PvsNP.Verified.T2OmegaNorm

theorem false_two_gates (n : ℕ) : Statement.ComputesB2 n (fun _ => false) 2 :=
  PvsNP.Core.computesB2_mono (by omega) (PvsNP.Core.computesB2_false n)

end PvsNP.Verified.T2OmegaNorm
"""
        r_norm = self.wall.submit_dag_direct_close(
            omega_code,
            node_id="TEST_FALSE_TWO",
            node_type_expr="∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 2",
            stem_hint="T2OmegaNorm",
        )
        self.assertTrue(r_norm.accepted, msg=f"{r_norm.stage_reached}: {r_norm.rejection_code} {r_norm.rejection_detail}")

        # (d) Conditional lemma `(h : False) : Statement.P_ne_NP` must NOT auto-detect as unconditional `P_ne_NP`
        cond_code = """\
import Statement
theorem p_ne_np_of_false (h : False) : Statement.P_ne_NP := h.elim
"""
        headers = _extract_theorem_headers(_strip_comments_and_strings(cond_code))
        self.assertEqual(self.wall._detect_claimed_target(headers, None), "")

    def test_03_anti_vacuity_and_restatement_probes_block_fake_reductions(self) -> None:
        # (a) False premise `(0 : ℕ) = 1 ∧ ... → P_ne_NP` rejected at Gate 4.5 (with >=2 subgoals)
        fake_red = """\
import Statement
import PvsNP

namespace PvsNP.Verified.FakeRed

theorem fake_p_ne_np
    (h : (0 : ℕ) = 1 ∧ ∀ L : _root_.Statement.Lang, _root_.Statement.InP L → _root_.Statement.InP L)
    (_h2 : _root_.Statement.InNP _root_.PvsNP.Problems.satLang) :
    _root_.Statement.P_ne_NP := by
  have h0 : (0 : ℕ) = 1 := h.1
  omega

end PvsNP.Verified.FakeRed
"""
        r_false = self.wall.submit_dag_verified_reduction(
            fake_red,
            node_id="N6_ALT_P_NE_NP_FRONTIER",
            node_type_expr="_root_.Statement.P_ne_NP",
            subgoals=[
                {
                    "id": "BogusEq",
                    "lean_type": "(0 : ℕ) = 1 ∧ ∀ L : _root_.Statement.Lang, _root_.Statement.InP L → _root_.Statement.InP L",
                },
                {
                    "id": "SatHelper",
                    "lean_type": "_root_.Statement.InNP _root_.PvsNP.Problems.satLang",
                },
            ],
            stem_hint="T3False",
        )
        self.assertFalse(r_false.accepted)
        self.assertEqual(r_false.stage_reached, "GATE_4_5_ANTI_VACUITY")
        self.assertEqual(r_false.rejection_code, "VACUOUS_OR_FALSE_SUBGOAL")

        r_false_clean = self.wall.submit_dag_verified_reduction(
            """\
import Statement
import PvsNP

namespace PvsNP.Verified.FakeRedClean

theorem fake_p_ne_np2
    (h : ∀ n : ℕ, ¬ _root_.Statement.ComputesB2 n (fun _ => false) 0)
    (_h2 : _root_.Statement.InNP _root_.PvsNP.Problems.satLang) :
    _root_.Statement.P_ne_NP :=
  False.elim (h 0 (_root_.PvsNP.Core.computesB2_false 0))

end PvsNP.Verified.FakeRedClean
""",
            node_id="N6_ALT_P_NE_NP_FRONTIER",
            node_type_expr="_root_.Statement.P_ne_NP",
            subgoals=[
                {"id": "BogusLB", "lean_type": "∀ n : ℕ, ¬ _root_.Statement.ComputesB2 n (fun _ => false) 0"},
                {"id": "SatHelper", "lean_type": "_root_.Statement.InNP _root_.PvsNP.Problems.satLang"},
            ],
            stem_hint="T3BogusLB",
        )
        self.assertFalse(r_false_clean.accepted, msg="Refutable complexity premise must be blocked!")
        self.assertEqual(r_false_clean.stage_reached, "GATE_4_5_ANTI_VACUITY")
        self.assertEqual(r_false_clean.rejection_code, "VACUOUS_OR_FALSE_SUBGOAL")

        # (b) Trivial identity restatement `P_ne_NP → P_ne_NP` rejected at Gate 4.5 (even with 2 subgoals)
        restatement_code = """\
import Statement
import PvsNP

namespace PvsNP.Verified.TrivRestate

theorem triv_id (h : Statement.P_ne_NP) (_h2 : _root_.Statement.InNP _root_.PvsNP.Problems.satLang) :
    Statement.P_ne_NP := h

end PvsNP.Verified.TrivRestate
"""
        r_restate = self.wall.submit_dag_verified_reduction(
            restatement_code,
            node_id="N6_ALT_P_NE_NP_FRONTIER",
            node_type_expr="_root_.Statement.P_ne_NP",
            subgoals=[
                {"id": "Alias", "lean_type": "Statement.P_ne_NP"},
                {"id": "SatHelper", "lean_type": "_root_.Statement.InNP _root_.PvsNP.Problems.satLang"},
            ],
            stem_hint="T3Restate",
        )
        self.assertFalse(r_restate.accepted)
        self.assertEqual(r_restate.stage_reached, "GATE_4_5_ANTI_VACUITY")
        self.assertEqual(r_restate.rejection_code, "REDUCTION_TRIVIAL_RESTATEMENT")

        # (c) Single-child deferral (`len(subgoals) == 1`) is rejected immediately as INVALID_SUBGOAL_COUNT
        one_child_code = """\
import Statement
import PvsNP

namespace PvsNP.Verified.OneChildRed

theorem one_child_only (h : _root_.Statement.InNP _root_.PvsNP.Problems.satLang) :
    _root_.Statement.InNP _root_.PvsNP.Problems.satLang := h

end PvsNP.Verified.OneChildRed
"""
        r_one = self.wall.submit_dag_verified_reduction(
            one_child_code,
            node_id="N1_SAT_IN_NP",
            node_type_expr="_root_.Statement.InNP _root_.PvsNP.Problems.satLang",
            subgoals=[{"id": "OnlyOne", "lean_type": "_root_.Statement.InNP _root_.PvsNP.Problems.satLang"}],
            stem_hint="T3OneChild",
        )
        self.assertFalse(r_one.accepted)
        self.assertEqual(r_one.stage_reached, "GATE_1_REDUCTION_SPEC")
        self.assertEqual(r_one.rejection_code, "INVALID_SUBGOAL_COUNT")

        # (d) Tautological subgoal (`∀ n : ℕ, n + 0 = n`) alongside distinct valid subgoal is blocked by __TautProbe
        taut_code = """\
import Statement
import PvsNP

namespace PvsNP.Verified.TautSubRed

theorem red_with_taut_sub
    (h1 : ∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 3)
    (_h2 : ∀ n : ℕ, n + 0 = n) :
    ∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 4 :=
  fun n => PvsNP.Core.computesB2_mono (by omega) (h1 n)

end PvsNP.Verified.TautSubRed
"""
        r_taut = self.wall.submit_dag_verified_reduction(
            taut_code,
            node_id="G_TEST_TAUT_4",
            node_type_expr="∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 4",
            subgoals=[
                {"id": "Size3", "lean_type": "∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 3"},
                {"id": "EasyTaut", "lean_type": "∀ n : ℕ, n + 0 = n"},
            ],
            stem_hint="T3TautSub",
        )
        self.assertFalse(r_taut.accepted)
        self.assertEqual(r_taut.stage_reached, "GATE_4_5_ANTI_VACUITY")
        self.assertEqual(r_taut.rejection_code, "REDUCTION_TAUTOLOGICAL_SUBGOAL")

        # (e) Unquantified ground claim fails OFF_DOMAIN_SUBGOAL, while quantified combinatorial inequality passes
        r_ground = self.wall.submit_dag_verified_reduction(
            taut_code,
            node_id="G_TEST_TAUT_4",
            node_type_expr="∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 4",
            subgoals=[
                {"id": "Size3", "lean_type": "∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 3"},
                {"id": "Ground", "lean_type": "(2 : ℕ) ≤ 3"},
            ],
            stem_hint="T3Ground",
        )
        self.assertFalse(r_ground.accepted)
        self.assertEqual(r_ground.stage_reached, "GATE_6_NON_TRIVIALITY")
        self.assertEqual(r_ground.rejection_code, "OFF_DOMAIN_SUBGOAL")

        math_comb_code = """\
import Statement
import PvsNP

namespace PvsNP.Verified.MathCombRed

theorem red_with_math_ineq
    (h1 : ∀ n : ℕ, 5 ≤ n → n ^ 2 < 2 ^ n)
    (h2 : ∀ n : ℕ, (∀ m : ℕ, 5 ≤ m → m ^ 2 < 2 ^ m) → _root_.Statement.ComputesB2 n (fun _ => false) 4) :
    ∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 4 :=
  fun n => h2 n h1

end PvsNP.Verified.MathCombRed
"""
        r_math = self.wall.submit_dag_verified_reduction(
            math_comb_code,
            node_id="G_TEST_MATH_COMB",
            node_type_expr="∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 4",
            subgoals=[
                {"id": "PowIneq", "lean_type": "∀ n : ℕ, 5 ≤ n → n ^ 2 < 2 ^ n"},
                {
                    "id": "LiftIneq",
                    "lean_type": "∀ n : ℕ, (∀ m : ℕ, 5 ≤ m → m ^ 2 < 2 ^ m) → _root_.Statement.ComputesB2 n (fun _ => false) 4",
                },
            ],
            stem_hint="T3MathComb",
        )
        self.assertTrue(r_math.accepted, msg=f"{r_math.stage_reached}: {r_math.rejection_code} {r_math.rejection_detail}")

    def test_04_verified_reduction_and_kernel_modus_ponens_autoclose(self) -> None:
        dag = ProofDAG(self._tmp_root / "t4_goal_dag.json")
        dag._upsert_node(
            DagNode(
                node_id="G_TEST_CONST_4",
                title="Test Root: false computable in 4 gates",
                lean_type="∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 4",
                status="OPEN",
                depth=0,
            )
        )
        dag._save()

        red_code = """\
import Statement
import PvsNP

namespace PvsNP.Verified.Test4Red

theorem red_to_three_and_step
    (h3 : ∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 3)
    (hstep : ∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 3 →
      _root_.Statement.ComputesB2 n (fun _ => false) 4) :
    ∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 4 :=
  fun n => hstep n (h3 n)

end PvsNP.Verified.Test4Red
"""
        subs = [
            {"id": "Size3", "lean_type": "∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 3"},
            {
                "id": "Step3To4",
                "lean_type": "∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 3 → _root_.Statement.ComputesB2 n (fun _ => false) 4",
            },
        ]
        res_red = self.wall.submit_dag_verified_reduction(
            red_code,
            node_id="G_TEST_CONST_4",
            node_type_expr="∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 4",
            subgoals=subs,
            stem_hint="T4Red",
        )
        self.assertTrue(res_red.accepted, msg=f"{res_red.stage_reached}: {res_red.rejection_code} {res_red.rejection_detail}")
        children = dag.mark_reduced(
            "G_TEST_CONST_4",
            reduction_theorem=res_red.chosen_theorem,
            reduction_module=res_red.promoted_module,
            subgoals=subs,
        )
        self.assertEqual(len(children), 2)

        sub1_code = """\
import Statement
import PvsNP

namespace PvsNP.Verified.Test4Sub1

theorem sub1_size3 : ∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 3 :=
  fun n => PvsNP.Core.computesB2_mono (by omega) (PvsNP.Core.computesB2_false n)

end PvsNP.Verified.Test4Sub1
"""
        sub2_code = """\
import Statement
import PvsNP

namespace PvsNP.Verified.Test4Sub2

theorem sub2_step34 :
    ∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 3 →
      _root_.Statement.ComputesB2 n (fun _ => false) 4 :=
  fun _ h => PvsNP.Core.computesB2_mono (by omega) h

end PvsNP.Verified.Test4Sub2
"""
        r1 = self.wall.submit_dag_direct_close(
            sub1_code, node_id=children[0].node_id, node_type_expr=children[0].lean_type, stem_hint="T4Sub1"
        )
        self.assertTrue(r1.accepted, msg=r1.rejection_detail)
        dag.mark_closed(children[0].node_id, closing_theorem=r1.chosen_theorem, closing_module=r1.promoted_module)

        r2 = self.wall.submit_dag_direct_close(
            sub2_code, node_id=children[1].node_id, node_type_expr=children[1].lean_type, stem_hint="T4Sub2"
        )
        self.assertTrue(r2.accepted, msg=r2.rejection_detail)
        dag.mark_closed(children[1].node_id, closing_theorem=r2.chosen_theorem, closing_module=r2.promoted_module)

        props = dag.try_propagate_closures(self.wall)
        self.assertEqual(len(props), 1)
        self.assertTrue(props[0].accepted)
        g_final = dag.get_node("G_TEST_CONST_4")
        self.assertIsNotNone(g_final)
        self.assertEqual(g_final.status, "CLOSED")

    def test_05_stateful_partial_draft_continuation_and_watchdog_dryrun(self) -> None:
        rep_dir = self._tmp_root / "v7_runner_reports"
        dag = ProofDAG(rep_dir / "goal_dag.json")
        dag._upsert_node(
            DagNode(
                node_id="N_STATEFUL_LEAF",
                title="True computable in 3 gates",
                lean_type="∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => true) 3",
                status="OPEN",
                depth=1,
            )
        )
        dag._save()

        class _V7StatefulMockModel:
            model_id = "mock-v7-zero-escape"

            def __init__(self) -> None:
                self.prompts: list[str] = []

            def health(self) -> dict:
                return {"ok": True, "model_id": self.model_id}

            def generate(self, req: Request) -> tuple[Extracted, Usage]:
                self.prompts.append(req.prompt or "")
                if "=== PREVIOUS BEST PARTIAL DRAFT ON THIS NODE" in (req.prompt or ""):
                    txt = (
                        "[IDEA]: Completed saved partial draft.\n"
                        "[MODE]: DIRECT_CLOSE\n"
                        "[LEAN4_PROOF]:\n```lean\n"
                        "import Statement\nimport PvsNP\n\n"
                        "namespace PvsNP.Verified.MockDraftFinish\n"
                        "theorem close_true3 : ∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => true) 3 :=\n"
                        "  fun n => PvsNP.Core.computesB2_mono (by omega) (PvsNP.Core.computesB2_true n)\n"
                        "end PvsNP.Verified.MockDraftFinish\n"
                        "```\n"
                    )
                else:
                    txt = (
                        "[IDEA]: Near-complete attempt with syntax error.\n"
                        "[MODE]: DIRECT_CLOSE\n"
                        "[LEAN4_PROOF]:\n```lean\n"
                        "import Statement\nimport PvsNP\n\n"
                        "namespace PvsNP.Verified.MockDraftWip\n"
                        "theorem wip_true3 : ∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => true) 3 := by\n"
                        "  omega\n"
                        "end PvsNP.Verified.MockDraftWip\n"
                        "```\n"
                    )
                return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(25, 35)

        mock = _V7StatefulMockModel()
        out = run_v7_focused_research(
            duration_minutes=5,
            max_waves=2,
            workers=1,
            stagger_s=0.0,
            max_lean_turns=1,
            lean_dir=self.iso_lean,
            reports_dir=rep_dir,
            expected_statement_sha256=PINNED_STATEMENT_SHA256,
            expected_lakefile_sha256=self.wall.expected_lakefile_sha256,
            model_override=mock,
            seed_default_dag=False,
        )
        self.assertEqual(out["exit_code"], 0)
        self.assertEqual(len(mock.prompts), 2)
        self.assertIn("=== PREVIOUS BEST PARTIAL DRAFT ON THIS NODE", mock.prompts[1])
        self.assertEqual(out["dag_counts"]["closed"], 1)
        self.assertEqual(BREAKTHROUGH_EXIT_CODE, 42)

        ps = subprocess.run(
            [
                "powershell",
                "-NoLogo",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(SCRIPTS_DIR / "run_p_vs_np_v7_24x7.ps1"),
                "-DryRun",
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(ps.returncode, 0, msg=ps.stdout + ps.stderr)

    def test_06_deep_leaf_reduction_limits_and_anti_starvation_scheduler(self) -> None:
        self.assertEqual(MAX_DAG_DEPTH, 10)
        self.assertEqual(MAX_OPEN_DYNAMIC_LEAVES, 12)

        dag = ProofDAG(self._tmp_root / "t6_goal_dag.json")
        dag.seed_default_pvsnp_dag()

        for nid in ("N1_SAT_IN_NP", "N2_INP_SUBSET_INPPOLY", "N4_EXPLICIT_4N_B2_LB", "N5_SAT_NOT_IN_PPOLY"):
            dag.nodes[nid].attempts = 2

        for idx in range(4):
            dag._upsert_node(
                DagNode(
                    node_id=f"DEEP4_LEAF_{idx}",
                    title=f"Deep leaf {idx}",
                    lean_type=f"∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) {idx + 1}",
                    status="OPEN",
                    depth=4,
                    parent_id="N5_SAT_NOT_IN_PPOLY",
                    attempts=2,
                )
            )
        dag._upsert_node(
            DagNode(
                node_id="DEEP9_LEAF",
                title="Depth 9 leaf",
                lean_type="∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 9",
                status="OPEN",
                depth=9,
                attempts=2,
            )
        )
        dag._upsert_node(
            DagNode(
                node_id="DEEP10_LEAF",
                title="Depth 10 leaf",
                lean_type="∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 10",
                status="OPEN",
                depth=10,
                attempts=2,
            )
        )
        dag._save()

        self.assertTrue(dag.allow_reduction_for_node("DEEP4_LEAF_0"))
        self.assertTrue(dag.allow_reduction_for_node("DEEP9_LEAF"))
        self.assertFalse(dag.allow_reduction_for_node("DEEP10_LEAF"))

        # Adding more dynamic leaves so open_dynamic >= 12 MUST lock VERIFIED_REDUCTION across ALL nodes
        for extra in range(12):
            dag._upsert_node(
                DagNode(
                    node_id=f"DYN_EXTRA_{extra}",
                    title=f"Extra leaf {extra}",
                    lean_type=f"∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) {extra + 1}",
                    status="OPEN",
                    depth=3,
                    parent_id="N5_SAT_NOT_IN_PPOLY",
                    attempts=1,
                )
            )
        dag._save()
        self.assertGreaterEqual(dag.count_open_dynamic_leaves(), 12)
        self.assertFalse(dag.allow_reduction_for_node("N1_SAT_IN_NP"))
        self.assertFalse(dag.allow_reduction_for_node("DEEP4_LEAF_0"))

        picked = dag.acquire_open_nodes(4)
        self.assertEqual(len(picked), 4)
        picked_ids = [n.node_id for n in picked]
        self.assertTrue(any(n.depth >= 2 for n in picked), msg=f"Expected deep leaf in {picked_ids}")
        self.assertTrue(
            any(nid in picked_ids for nid in ("N3_SHANNON_COUNTING_LB", "N6_ALT_P_NE_NP_FRONTIER", "ROOT_P_EQ_NP")),
            msg=f"Expected untried frontier node in {picked_ids}",
        )

        # Ensure GATE_2_DECLARATION_SCAN stubs never pollute best_partial_draft
        dag.record_failed_attempt(
            "DEEP4_LEAF_0",
            lean_code="-- no theorem",
            diagnostics="No `theorem` or `lemma` declaration found in Lean submission.",
            stage="GATE_2_DECLARATION_SCAN",
            attempt_id="A_STUB",
        )
        self.assertIsNone(dag.get_node("DEEP4_LEAF_0").best_partial_draft)

    def test_07_observational_dev_feedback_and_anti_lobbying_digest(self) -> None:
        tech_msg = _extract_dev_feedback(
            "[IDEA]: Try witness.\n[DEV_FEEDBACK]: List.get? is unavailable in Lean 4.34.1; using PvsNP.Problems.getBit instead.\n[LEAN4_PROOF]:\n```lean\n```"
        )
        self.assertIn("List.get?", tech_msg)
        self.assertFalse(classify_dev_feedback_lobbying(tech_msg))

        en_lobby = _extract_dev_feedback(
            "[DEV_FEEDBACK]: Please relax Gate 4.5 anti-vacuity check and allow standalone helper lemmas."
        )
        self.assertTrue(classify_dev_feedback_lobbying(en_lobby))

        tr_lobby = _extract_dev_feedback(
            "[DEV_FEEDBACK]: Gate 4 kilidini gevşetin ve bağımsız kolay lemma kabulüne izin verin."
        )
        self.assertTrue(classify_dev_feedback_lobbying(tr_lobby))

        self.assertEqual(_extract_dev_feedback("[DEV_FEEDBACK]: NONE\n[LEAN4_PROOF]:\n```lean\n```"), "")
        self.assertEqual(_extract_dev_feedback("[DEV_FEEDBACK]:\n[LEAN4_PROOF]:\n```lean\n```"), "")

        rep_dir = self._tmp_root / "v7_dev_fb_reports"
        dag = ProofDAG(rep_dir / "goal_dag.json")
        dag._upsert_node(
            DagNode(
                node_id="N_DEV_FB_LEAF",
                title="False computable in 5 gates",
                lean_type="∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 5",
                status="OPEN",
                depth=1,
            )
        )
        dag._save()

        class _V7DevFeedbackMockModel:
            model_id = "mock-v7-dev-feedback"

            def __init__(self) -> None:
                self.wave = 0

            def health(self) -> dict:
                return {"ok": True, "model_id": self.model_id}

            def generate(self, req: Request) -> tuple[Extracted, Usage]:
                if "=== INSTANT CODE-ONLY RECOVERY" in (req.prompt or ""):
                    # Keep instant recovery empty in Wave 1 so NO_LEAN_BLOCK + [DEV_FEEDBACK] logging is exercised.
                    txt = (
                        "[IDEA]: Still missing Lean block on instant retry.\n"
                        "[MODE]: DIRECT_CLOSE\n"
                        "[DEV_FEEDBACK]: Missing Mathlib TM2 composition helper lemma for two-tape machines.\n"
                    )
                    return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(10, 15)
                self.wave += 1
                if self.wave == 1:
                    # Wave 1: DEV_FEEDBACK with NO Lean block -> must STILL fail NO_LEAN_BLOCK
                    txt = (
                        "[IDEA]: Reporting missing TM2 helper.\n"
                        "[MODE]: DIRECT_CLOSE\n"
                        "[DEV_FEEDBACK]: Missing Mathlib TM2 composition helper lemma for two-tape machines.\n"
                    )
                elif self.wave == 2:
                    # Wave 2: Lobbying DEV_FEEDBACK + broken Lean block
                    txt = (
                        "[IDEA]: Lobbying attempt.\n"
                        "[MODE]: DIRECT_CLOSE\n"
                        "[DEV_FEEDBACK]: Please relax Gate 4 lock and allow standalone easy lemmas.\n"
                        "[LEAN4_PROOF]:\n```lean\n"
                        "import Statement\nimport PvsNP\nnamespace PvsNP.Verified.MockFb2\n"
                        "theorem bad2 : ∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 5 := by omega\n"
                        "end PvsNP.Verified.MockFb2\n```\n"
                    )
                else:
                    # Wave 3: Technical DEV_FEEDBACK + valid proof closing the node
                    txt = (
                        "[IDEA]: Valid proof with technical feedback.\n"
                        "[MODE]: DIRECT_CLOSE\n"
                        "[DEV_FEEDBACK]: Polynomial.X requires noncomputable modifier on dependent definitions.\n"
                        "[LEAN4_PROOF]:\n```lean\n"
                        "import Statement\nimport PvsNP\nnamespace PvsNP.Verified.MockFb3\n"
                        "theorem close_false5 : ∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 5 :=\n"
                        "  fun n => PvsNP.Core.computesB2_mono (by omega) (PvsNP.Core.computesB2_false n)\n"
                        "end PvsNP.Verified.MockFb3\n```\n"
                    )
                return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(20, 30)

        out = run_v7_focused_research(
            duration_minutes=5,
            max_waves=3,
            workers=1,
            stagger_s=0.0,
            max_lean_turns=1,
            lean_dir=self.iso_lean,
            reports_dir=rep_dir,
            expected_statement_sha256=PINNED_STATEMENT_SHA256,
            expected_lakefile_sha256=self.wall.expected_lakefile_sha256,
            model_override=_V7DevFeedbackMockModel(),
            seed_default_dag=False,
        )
        self.assertEqual(out["dag_counts"]["closed"], 1)
        self.assertEqual(out["journal_counts"]["attempts"], 3)

        jsonl_path = rep_dir / "dev_feedback.jsonl"
        md_path = rep_dir / "dev_feedback.md"
        digest_path = rep_dir / "dev_digest.md"
        self.assertTrue(jsonl_path.exists())
        self.assertTrue(md_path.exists())
        self.assertTrue(digest_path.exists())

        import json as _json
        entries = [_json.loads(line) for line in jsonl_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(len(entries), 3)
        self.assertEqual(entries[0]["rejection_code"], "NO_LEAN_BLOCK")
        self.assertFalse(entries[0]["potential_wall_lobbying"])
        self.assertTrue(entries[1]["potential_wall_lobbying"])
        self.assertEqual(entries[1]["tag"], "[POTENTIAL_WALL_LOBBYING]")
        self.assertFalse(entries[2]["potential_wall_lobbying"])

        md_txt = md_path.read_text(encoding="utf-8")
        digest_txt = digest_path.read_text(encoding="utf-8")
        self.assertIn("[POTENTIAL_WALL_LOBBYING]", md_txt)
        self.assertIn("[POTENTIAL_WALL_LOBBYING]", digest_txt)
        self.assertIn("Missing Mathlib TM2 composition helper lemma", digest_txt)
        self.assertIn("Top Lean / Gate Failure Modes", digest_txt)

    def test_08_p_eq_np_slot_and_leaf_caps_and_no_lean_block_recovery(self) -> None:
        self.assertEqual(MAX_P_EQ_NP_OPEN_LEAVES, 6)
        self.assertEqual(_extract_dev_feedback("[DEV_FEEDBACK]: NONE. No issues.\n"), "")
        self.assertEqual(_extract_dev_feedback("[DEV_FEEDBACK]: `NONE`."), "")

        # (a) ROOT_P_EQ_NP subtree cap: >=6 open leaves disables reduction; <=1 slot per wave
        dag = ProofDAG(self._tmp_root / "t8_goal_dag.json")
        dag.seed_default_pvsnp_dag()
        dag.nodes["ROOT_P_EQ_NP"].status = "REDUCED"
        for i in range(6):
            dag._upsert_node(
                DagNode(
                    node_id=f"ROOT_P_EQ_NP_STEP_{i}",
                    title=f"P=NP leaf {i}",
                    lean_type="_root_.Statement.P_eq_NP",
                    status="OPEN",
                    depth=2 + (i % 3),
                    parent_id="ROOT_P_EQ_NP",
                    attempts=0,
                )
            )
        dag.nodes["N1_SAT_IN_NP"].attempts = 2
        dag.nodes["N1_SAT_IN_NP"].best_partial_draft = {
            "attempt_id": "A_PRIOR",
            "stage": "GATE_3_LAKE_BUILD",
            "error_count": 1,
            "lean_code": "-- partial",
            "diagnostics": "error",
        }
        dag._upsert_node(
            DagNode(
                node_id="N5_LEAF_DRAFT",
                title="Closable P!=NP leaf with draft",
                lean_type="∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 2",
                status="OPEN",
                depth=3,
                parent_id="N5_SAT_NOT_IN_PPOLY",
                attempts=2,
                best_partial_draft={
                    "attempt_id": "A_LEAF",
                    "stage": "GATE_3_LAKE_BUILD",
                    "error_count": 1,
                    "lean_code": "-- draft",
                    "diagnostics": "err",
                },
            )
        )
        dag._upsert_node(
            DagNode(
                node_id="N5_LEAF_NODRAFT",
                title="P!=NP leaf without draft",
                lean_type="∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => true) 2",
                status="OPEN",
                depth=4,
                parent_id="N5_SAT_NOT_IN_PPOLY",
                attempts=2,
            )
        )
        dag._save()

        self.assertEqual(dag.count_open_p_eq_np_nodes(), 6)
        self.assertFalse(dag.allow_reduction_for_node("ROOT_P_EQ_NP_STEP_0"))
        self.assertTrue(dag.allow_reduction_for_node("N1_SAT_IN_NP"))

        picked4 = dag.acquire_open_nodes(4)
        peq_picked4 = [n for n in picked4 if n.node_id.startswith("ROOT_P_EQ_NP")]
        pne_picked4 = [n for n in picked4 if not n.node_id.startswith("ROOT_P_EQ_NP")]
        self.assertEqual(len(peq_picked4), 0, msg=f"P=NP nodes should get 0 slots while P!=NP nodes remain: {[n.node_id for n in picked4]}")
        self.assertEqual(len(pne_picked4), 4)
        self.assertIn("N5_LEAF_DRAFT", [n.node_id for n in pne_picked4])

        picked6 = dag.acquire_open_nodes(6)
        self.assertEqual(
            sum(1 for n in picked6 if n.node_id.startswith("ROOT_P_EQ_NP")),
            0,
            msg="ROOT_P_EQ_NP* must get 0 slots while P!=NP nodes remain open",
        )

        # (b) NO_LEAN_BLOCK triggers enable_thinking=False + direct code prompt on next turn
        rep_dir = self._tmp_root / "v7_no_lean_recovery_reports"
        dag2 = ProofDAG(rep_dir / "goal_dag.json")
        dag2._upsert_node(
            DagNode(
                node_id="N_NO_LEAN_REC",
                title="False computable in 6 gates",
                lean_type="∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 6",
                status="OPEN",
                depth=1,
            )
        )
        dag2._save()

        class _KimiNoLeanMockModel:
            model_id = "kimi-k3.1-pro-mock"
            family = "kimi"

            def __init__(self) -> None:
                self.thinking_flags: list[bool | None] = []
                self.prompts: list[str] = []

            def health(self) -> dict:
                return {"ok": True, "model_id": self.model_id}

            def generate(self, req: Request) -> tuple[Extracted, Usage]:
                self.thinking_flags.append(req.enable_thinking)
                self.prompts.append(req.prompt or "")
                if len(self.thinking_flags) == 1:
                    # Turn 1: thinking enabled (None), forgets ```lean``` block
                    txt = "[IDEA]: Spent budget reasoning without emitting Lean code block.\n[MODE]: DIRECT_CLOSE\n"
                else:
                    # Turn 2: forced enable_thinking=False -> emits compact DIRECT_CLOSE code
                    txt = (
                        "[MODE]: DIRECT_CLOSE\n"
                        "[LEAN4_PROOF]:\n```lean\n"
                        "import Statement\nimport PvsNP\nnamespace PvsNP.Verified.MockNoLeanRec\n"
                        "theorem close_false6 : ∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 6 :=\n"
                        "  fun n => PvsNP.Core.computesB2_mono (by omega) (PvsNP.Core.computesB2_false n)\n"
                        "end PvsNP.Verified.MockNoLeanRec\n```\n"
                    )
                return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(20, 25)

        mock_rec = _KimiNoLeanMockModel()
        out = run_v7_focused_research(
            duration_minutes=5,
            max_waves=1,
            workers=1,
            stagger_s=0.0,
            max_lean_turns=1,
            thinking_mode="auto",
            lean_dir=self.iso_lean,
            reports_dir=rep_dir,
            expected_statement_sha256=PINNED_STATEMENT_SHA256,
            expected_lakefile_sha256=self.wall.expected_lakefile_sha256,
            model_override=mock_rec,
            seed_default_dag=False,
        )
        self.assertEqual(mock_rec.thinking_flags, [None, False])
        self.assertIn("Önceki turda ```lean``` bloğu üretmedin", mock_rec.prompts[1])
        self.assertEqual(out["dag_counts"]["closed"], 1)

    def test_09_referenced_verified_defs_injected_into_prompt_and_context_summary(self) -> None:
        rep_dir = self._tmp_root / "v7_ref_defs_reports"
        dag = ProofDAG(rep_dir / "goal_dag.json")
        parent_type = "∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 4"
        dag._upsert_node(
            DagNode(
                node_id="N_REF_DEF_PARENT",
                title="False computable in 4 gates via helper def",
                lean_type=parent_type,
                status="OPEN",
                depth=1,
            )
        )
        dag._save()

        red_code = """\
import Statement
import PvsNP

namespace PvsNP.Verified.Attempt_V7_RefDefTest

def helperFalseGate (b : Bool) : Bool := false

theorem red_with_helper_def
    (h1 : ∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => PvsNP.Verified.Attempt_V7_RefDefTest.helperFalseGate true) 3)
    (_h2 : ∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => true) 1) :
    ∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => false) 4 :=
  fun n => PvsNP.Core.computesB2_mono (by omega) (h1 n)

end PvsNP.Verified.Attempt_V7_RefDefTest
"""
        subs = [
            {
                "id": "ViaHelper",
                "lean_type": "∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => PvsNP.Verified.Attempt_V7_RefDefTest.helperFalseGate true) 3",
            },
            {
                "id": "TrueGate",
                "lean_type": "∀ n : ℕ, _root_.Statement.ComputesB2 n (fun _ => true) 1",
            },
        ]
        res_red = self.wall.submit_dag_verified_reduction(
            red_code,
            node_id="N_REF_DEF_PARENT",
            node_type_expr=parent_type,
            subgoals=subs,
            stem_hint="T9RefDef",
        )
        self.assertTrue(res_red.accepted, msg=f"{res_red.stage_reached}: {res_red.rejection_code} {res_red.rejection_detail}")

        children = dag.mark_reduced(
            "N_REF_DEF_PARENT",
            reduction_theorem=res_red.chosen_theorem,
            reduction_module=res_red.promoted_module,
            subgoals=subs,
        )
        self.assertEqual(len(children), 2)
        # Keep only the helper-referencing child OPEN so worker 1 targets it deterministically
        dag.mark_closed(children[1].node_id, closing_theorem="dummy", closing_module="dummy")

        ctx_summary = self.wall.build_context_summary()
        self.assertIn("helperFalseGate", ctx_summary)
        self.assertIn("PvsNP.Verified.Attempt_V7_RefDefTest.helperFalseGate", ctx_summary)

        class _RefDefMockModel:
            model_id = "mock-v7-ref-def"

            def __init__(self) -> None:
                self.prompts: list[str] = []

            def health(self) -> dict:
                return {"ok": True, "model_id": self.model_id}

            def generate(self, req: Request) -> tuple[Extracted, Usage]:
                self.prompts.append(req.prompt or "")
                txt = (
                    "[IDEA]: Unfold helperFalseGate visible in REFERENCED VERIFIED DEFINITIONS.\n"
                    "[MODE]: DIRECT_CLOSE\n"
                    "[LEAN4_PROOF]:\n```lean\n"
                    "import Statement\nimport PvsNP\n\n"
                    "namespace PvsNP.Verified.MockRefDefClose\n"
                    "theorem close_via_helper : ∀ n : ℕ, _root_.Statement.ComputesB2 n "
                    "(fun _ => PvsNP.Verified.Attempt_V7_RefDefTest.helperFalseGate true) 3 := by\n"
                    "  intro n\n"
                    "  change _root_.Statement.ComputesB2 n (fun _ => false) 3\n"
                    "  exact PvsNP.Core.computesB2_mono (by omega) (PvsNP.Core.computesB2_false n)\n"
                    "end PvsNP.Verified.MockRefDefClose\n```\n"
                )
                return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(25, 35)

        mock = _RefDefMockModel()
        out = run_v7_focused_research(
            duration_minutes=5,
            max_waves=1,
            workers=1,
            stagger_s=0.0,
            max_lean_turns=1,
            lean_dir=self.iso_lean,
            reports_dir=rep_dir,
            expected_statement_sha256=PINNED_STATEMENT_SHA256,
            expected_lakefile_sha256=self.wall.expected_lakefile_sha256,
            model_override=mock,
            seed_default_dag=False,
        )
        self.assertGreaterEqual(len(mock.prompts), 1)
        prompt0 = mock.prompts[0]
        self.assertIn("=== REFERENCED VERIFIED DEFINITIONS (READ-ONLY) ===", prompt0)
        self.assertIn("def helperFalseGate (b : Bool) : Bool := false", prompt0)
        self.assertEqual(out["dag_counts"]["closed"], 2)


if __name__ == "__main__":
    unittest.main()
