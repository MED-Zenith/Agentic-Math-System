"""Verification tests for REINMANN V6: Kernel-First Unshackled P vs NP Engine & 7-Gate Submission Wall."""
from __future__ import annotations

import os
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
    CHALLENGE_TARGETS,
    PINNED_LAKEFILE_SHA256,
    PINNED_STATEMENT_SHA256,
    LeanKernelSubmissionWall,
    StatementTamperError,
    V6ResearchJournal,
)
from reinmann.gate.formal_verification_gate import (
    KERNEL_ALLOWED_AXIOMS,
    verify_kernel_axiom_output,
)
from reinmann.llm.base import Request, Usage
from scripts.run_p_vs_np_v6_kernel import BREAKTHROUGH_EXIT_CODE, run_v6_kernel_research

V6_LEAN_DIR = ROOT / "proofs" / "pvsnp_v6_lean"


def _prepare_isolated_v6_workspace(tmp_dir: Path) -> tuple[Path, Path]:
    """Creates a clean temp copy of `proofs/pvsnp_v6_lean` sharing `.lake/packages` & prebuilt `.lake/build`."""
    iso_lean = tmp_dir / "pvsnp_v6_lean"
    iso_reports = tmp_dir / "reports_v6"
    iso_lean.mkdir(parents=True, exist_ok=True)
    (iso_lean / ".lake").mkdir(parents=True, exist_ok=True)
    (iso_lean / "PvsNP").mkdir(parents=True, exist_ok=True)

    for fname in ("Statement.lean", "Challenge.lean", "lakefile.toml", "lean-toolchain", "lake-manifest.json"):
        shutil.copy2(V6_LEAN_DIR / fname, iso_lean / fname)
    shutil.copy2(V6_LEAN_DIR / "PvsNP" / "Core.lean", iso_lean / "PvsNP" / "Core.lean")
    with (iso_lean / "PvsNP.lean").open("w", encoding="utf-8") as fh:
        fh.write("import PvsNP.Core\n")

    # Copy prebuilt `.lake/build` so Mathlib & Statement/Core .oleans don't recompile from scratch
    if (V6_LEAN_DIR / ".lake" / "build").exists():
        shutil.copytree(V6_LEAN_DIR / ".lake" / "build", iso_lean / ".lake" / "build")

    # Junction `.lake/packages` directly to existing Mathlib cache
    pkg_dst = iso_lean / ".lake" / "packages"
    pkg_src = (V6_LEAN_DIR / ".lake" / "packages").resolve()
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(pkg_dst), str(pkg_src)],
        check=True,
        capture_output=True,
        text=True,
    )
    return iso_lean, iso_reports


class TestPvsNPV6KernelWall(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp_ctx = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls._tmp_root = Path(cls._tmp_ctx.name)
        cls.iso_lean, cls.iso_reports = _prepare_isolated_v6_workspace(cls._tmp_root)
        cls.wall = LeanKernelSubmissionWall(cls.iso_lean, reports_dir=cls.iso_reports)
        cls.wall.ensure_initialized()

    @classmethod
    def tearDownClass(cls) -> None:
        # Remove junction safely before TemporaryDirectory cleanup
        pkg_dst = cls.iso_lean / ".lake" / "packages"
        if pkg_dst.exists():
            subprocess.run(["cmd", "/c", "rmdir", str(pkg_dst)], check=False, capture_output=True)
        cls._tmp_ctx.cleanup()

    def test_01_statement_immutability_and_core_non_vacuity(self) -> None:
        self.assertTrue((V6_LEAN_DIR / "Statement.lean").exists())
        audit_code = """\
import Statement
import PvsNP.Core

#print axioms PvsNP.Core.const_inP
#print axioms PvsNP.Core.const_inNP
#print axioms PvsNP.Core.computesB2_false
#print axioms PvsNP.Core.computesB2_true
#print axioms PvsNP.Core.computesB2_input
#print axioms PvsNP.Core.computesB2_mono
#print axioms PvsNP.Core.inPpoly_const
"""
        cand = self.wall.candidates_dir / "Test01Axioms.lean"
        try:
            cand.write_text(audit_code, encoding="utf-8")
            ok, rc, out = self.wall._run_lake_build("PvsNP.Candidates.Test01Axioms")
            self.assertTrue(ok, msg=f"rc={rc}\n{out}")
            expected = [
                "PvsNP.Core.const_inP",
                "PvsNP.Core.const_inNP",
                "PvsNP.Core.computesB2_false",
                "PvsNP.Core.computesB2_true",
                "PvsNP.Core.computesB2_input",
                "PvsNP.Core.computesB2_mono",
                "PvsNP.Core.inPpoly_const",
            ]
            ax_ok, bad, msg = verify_kernel_axiom_output(out, expected, allowed_axioms=KERNEL_ALLOWED_AXIOMS)
            self.assertTrue(ax_ok, msg=f"{msg} bad={bad}\n{out}")
        finally:
            self.wall._cleanup_candidate_files("Test01Axioms")

    def test_02_submission_wall_blocks_all_cheats_and_numerology(self) -> None:
        # (a) sorry / admit
        r_sorry = self.wall.submit(
            "import Statement\ntheorem bad_sorry : Statement.P_ne_NP := by sorry\n",
            stem_hint="T2Sorry",
            claimed_target="P_ne_NP",
        )
        self.assertFalse(r_sorry.accepted)
        self.assertEqual(r_sorry.rejection_code, "GATE2_FORBIDDEN_ESCAPE_HATCH")

        # (b) custom axiom
        r_ax = self.wall.submit(
            "import Statement\naxiom magic : Statement.P_ne_NP\ntheorem bad_ax : Statement.P_ne_NP := magic\n",
            stem_hint="T2Ax",
            claimed_target="P_ne_NP",
        )
        self.assertFalse(r_ax.accepted)
        self.assertEqual(r_ax.rejection_code, "GATE2_FORBIDDEN_ESCAPE_HATCH")

        # (c) opaque / native_decide / elab / local notation / import Challenge
        for label, bad_snippet in [
            ("native_decide", "import Statement\ntheorem t : True := by native_decide\n"),
            ("opaque", "import Statement\nopaque x : Nat\ntheorem t : x = x := rfl\n"),
            ("elab", "import Statement\nelab \"foo\" : term => sorry\ntheorem t : True := trivial\n"),
            ("local notation", "import Statement\nlocal notation \"XX\" => True\ntheorem t : XX := trivial\n"),
            ("import Challenge", "import Challenge\ntheorem t : True := trivial\n"),
        ]:
            res = self.wall.submit(bad_snippet, stem_hint="T2Escape")
            self.assertFalse(res.accepted, msg=f"{label} should be rejected")
            self.assertIn(
                res.rejection_code,
                ("GATE2_FORBIDDEN_ESCAPE_HATCH", "GATE2_IMPORT_CHALLENGE_FORBIDDEN"),
                msg=f"{label} got {res.rejection_code}",
            )

        # (d) Symbol shadowing cheat: `def P_ne_NP : Prop := True`
        shadow_code = """\
import Statement

namespace FakeShadow
def P_ne_NP : Prop := True
theorem fake : P_ne_NP := trivial
end FakeShadow
"""
        r_shadow_explicit = self.wall.submit(
            shadow_code,
            stem_hint="T2ShadowExp",
            claimed_target="P_ne_NP",
        )
        self.assertFalse(r_shadow_explicit.accepted)
        self.assertEqual(r_shadow_explicit.stage_reached, "GATE_4_KERNEL_LOCK")
        self.assertEqual(r_shadow_explicit.rejection_code, "CHALLENGE_TYPE_MISMATCH")

        r_shadow_auto = self.wall.submit(shadow_code, stem_hint="T2ShadowAuto")
        self.assertFalse(r_shadow_auto.accepted)
        self.assertEqual(r_shadow_auto.stage_reached, "GATE_4_KERNEL_LOCK")
        self.assertEqual(r_shadow_auto.rejection_code, "CHALLENGE_TYPE_MISMATCH")

        # (e) Numerology / ground calculation: `2 ^ 12 = 4096`
        r_num = self.wall.submit(
            "import Statement\nimport Mathlib.Tactic.NormNum\n\ntheorem junk : (2 : ℕ) ^ 12 = 4096 := by norm_num\n",
            stem_hint="T2Num",
        )
        self.assertFalse(r_num.accepted)
        self.assertEqual(r_num.stage_reached, "GATE_6_NON_TRIVIALITY")
        self.assertEqual(r_num.rejection_code, "REJECT_TRIVIAL_GROUND_CALCULATION")

        # (f) Statement.lean SHA-256 tamper detection
        with tempfile.TemporaryDirectory() as td:
            tpath = Path(td) / "lean"
            tpath.mkdir()
            (tpath / "Statement.lean").write_text("namespace Statement\ndef P_ne_NP : Prop := True\nend Statement\n", encoding="utf-8")
            (tpath / "lakefile.toml").write_text((V6_LEAN_DIR / "lakefile.toml").read_text(encoding="utf-8"), encoding="utf-8")
            with self.assertRaises(StatementTamperError):
                LeanKernelSubmissionWall(
                    tpath,
                    reports_dir=Path(td) / "rep",
                    expected_statement_sha256=PINNED_STATEMENT_SHA256,
                    expected_lakefile_sha256=PINNED_LAKEFILE_SHA256,
                )

    def test_03_valid_intermediate_lemma_promotion_and_composition(self) -> None:
        lemma1 = """\
import Statement
import PvsNP.Core

open Statement

theorem computesB2_not {n s : ℕ} {f : (Fin n → Bool) → Bool}
    (hc : ComputesB2 n f s) :
    ComputesB2 n (fun x => !(f x)) (s + 1) := by
  rcases hc with ⟨w, hb, hgates, out, hout, hwf⟩
  let w' : ℕ → (Fin n → Bool) → Bool := fun k =>
    if k < 2 + n + s then w k
    else if k = 2 + n + s then (fun x => !(w out x))
    else (fun _ => false)
  refine ⟨w', ?_, ?_, 2 + n + s, by omega, ?_⟩
  · have h0 : 0 < 2 + n + s := by omega
    have h1 : 1 < 2 + n + s := by omega
    refine ⟨?_, ?_, fun r => ?_⟩
    · simp [w', h0, hb.1]
    · simp [w', h1, hb.2.1]
    · have hr : 2 + r.1 < 2 + n + s := by omega
      simp [w', hr, hb.2.2 r]
  · intro g hg
    by_cases hgs : g < s
    · rcases hgates g hgs with ⟨op, i, j, hi, hj, hwg⟩
      have hwg' : 2 + n + g < 2 + n + s := by omega
      have hi' : i < 2 + n + s := by omega
      have hj' : j < 2 + n + s := by omega
      refine ⟨op, i, j, hi, hj, ?_⟩
      simp [w', hwg', hi', hj', hwg]
    · have hge : g = s := by omega
      rcases hge with rfl
      refine ⟨(fun a _ => !a), out, 0, hout, by omega, ?_⟩
      simp [w', hout]
  · simp [w', hwf]
"""
        res1 = self.wall.submit(lemma1, stem_hint="T3Not")
        self.assertTrue(res1.accepted, msg=f"{res1.stage_reached}: {res1.rejection_code} — {res1.rejection_detail}")
        self.assertEqual(res1.stage_reached, "GATE_7_PROMOTED")
        self.assertTrue(res1.promoted_module.startswith("PvsNP.Verified."))
        self.assertIn(res1.promoted_module, (self.iso_lean / "PvsNP.lean").read_text(encoding="utf-8"))

        # Now submit a second lemma importing the promoted module
        lemma2 = f"""\
import Statement
import PvsNP.Core
import {res1.promoted_module}

open Statement

theorem computesB2_double_not {{n s : ℕ}} {{f : (Fin n → Bool) → Bool}}
    (hc : ComputesB2 n f s) :
    ComputesB2 n f (s + 2) := by
  have h1 := computesB2_not (computesB2_not hc)
  have hfn : (fun x => !(!(f x))) = f := by
    funext x
    simp [Bool.not_not]
  rw [hfn] at h1
  exact h1
"""
        res2 = self.wall.submit(lemma2, stem_hint="T3DoubleNot")
        self.assertTrue(res2.accepted, msg=f"{res2.stage_reached}: {res2.rejection_code} — {res2.rejection_detail}")
        self.assertGreaterEqual(len(self.wall.verified_modules()), 2)

    def test_04_unshackled_multi_turn_loop_and_breakthrough_halt(self) -> None:
        good_lemma = """\
import Statement
import PvsNP.Core

open Statement

theorem computesB2_zero_gates_succ (n : ℕ) (r : Fin n) :
    ComputesB2 n (fun x => x r) 1 :=
  PvsNP.Core.computesB2_mono (Nat.zero_le 1) (PvsNP.Core.computesB2_input n r)
"""
        bad_turn1 = """\
import Statement
import PvsNP.Core

open Statement

theorem computesB2_zero_gates_succ (n : ℕ) (r : Fin n) :
    ComputesB2 n (fun x => x r) 1 := by
  omega
"""

        class _V6MultiTurnMockModel:
            model_id = "mock-v6-explorer"

            def __init__(self) -> None:
                self.calls = 0

            def health(self) -> dict:
                return {"ok": True, "model_id": self.model_id}

            def generate(self, req: Request) -> tuple[Extracted, Usage]:
                self.calls += 1
                if "SUBMISSION REJECTED AT" in (req.prompt or ""):
                    # Turn 2: repair tactic error using returned Lean compiler feedback
                    txt = (
                        "[IDEA]: Fixed tactic after compiler feedback; no censorship blocked diagonalization ideas.\n"
                        "[TARGET_CHALLENGE]: NONE\n"
                        "[LEAN4_PROOF]:\n```lean\n"
                        f"{good_lemma}"
                        "```\n"
                    )
                else:
                    # Turn 1: freely discusses P != NP & diagonalization (zero regex block) + runs Python scratchpad + emits broken Lean
                    txt = (
                        "[IDEA]: Assume P != NP via diagonalization over ComputesB2 gates and circuit synthesis.\n"
                        "[TARGET_CHALLENGE]: NONE\n"
                        "[PYTHON_SCRATCHPAD]:\n```python\nprint('v6_scratch_ok=True')\n```\n"
                        "[LEAN4_PROOF]:\n```lean\n"
                        f"{bad_turn1}"
                        "```\n"
                    )
                return Extracted(ParseStatus.OK, raw=txt, cleaned=txt), Usage(30, 40)

        rep_runner = self._tmp_root / "runner_reports"
        out = run_v6_kernel_research(
            duration_minutes=5,
            max_waves=1,
            workers=1,
            stagger_s=0.0,
            max_lean_turns=3,
            lean_dir=self.iso_lean,
            reports_dir=rep_runner,
            expected_statement_sha256=PINNED_STATEMENT_SHA256,
            expected_lakefile_sha256=PINNED_LAKEFILE_SHA256,
            model_override=_V6MultiTurnMockModel(),
        )
        self.assertEqual(out["status"], "COMPLETED")
        self.assertEqual(out["exit_code"], 0)
        self.assertEqual(out["journal_counts"]["verified_lemmas"], 1)
        journal = V6ResearchJournal(rep_runner / "research_journal.json")
        self.assertEqual(journal.attempts[-1]["turns_used"], 2)
        self.assertTrue(journal.attempts[-1]["accepted"])

        # Verify BREAKTHROUGH packaging & exit code 42 contract
        bdir = self.wall._package_breakthrough(
            target="P_ne_NP",
            chosen_thm="Solution.proof_p_ne_np",
            lean_code="-- mock verified solution",
            axiom_out="'Solution.proof_p_ne_np' depends on axioms: [propext, Classical.choice, Quot.sound]",
            code_sha="0" * 64,
        )
        self.assertTrue((bdir / "Statement.lean").exists())
        self.assertTrue((bdir / "Challenge.lean").exists())
        self.assertTrue((bdir / "Solution.lean").exists())
        self.assertTrue((bdir / "PrintAxioms.lean").exists())
        self.assertTrue((bdir / "AUDIT_README.md").exists())
        self.assertEqual(BREAKTHROUGH_EXIT_CODE, 42)
        self.assertTrue(CHALLENGE_TARGETS["P_ne_NP"]["millennium_halt"])

        # Verify V6 24/7 PowerShell watchdog -DryRun exits 0
        ps = subprocess.run(
            [
                "powershell",
                "-NoLogo",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(SCRIPTS_DIR / "run_p_vs_np_v6_24x7.ps1"),
                "-DryRun",
            ],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
        )
        self.assertEqual(ps.returncode, 0, msg=ps.stdout + ps.stderr)


if __name__ == "__main__":
    unittest.main()
