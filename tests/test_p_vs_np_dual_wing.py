"""
tests/test_p_vs_np_dual_wing.py — Tests for Dual-Wing (P != NP <-> P = NP) Research Bus & Soak Mode.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from reinmann.core.response import Extracted, ParseStatus
from reinmann.experiments.p_vs_np_dual_wing import (
    LOWER_WING,
    UPPER_WING,
    DualWingBus,
    run_upper_wing_workbench_probe,
)
from reinmann.llm.base import Usage
from scripts.run_p_vs_np_soak import run_pvsnp_soak


class TestPvsNPDualWing(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.db_path = self.tmp_path / "dual_wing.db"

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_01_workbench_probes_cover_z3_lp_pysat_galois(self) -> None:
        msg_par, meta_par = run_upper_wing_workbench_probe({"id": "PARITY_3_CHECK", "title": "PARITY_3"})
        self.assertIn("min_gates=2", msg_par)
        self.assertEqual(meta_par["tool"], "z3_mcsp")

        msg_or, meta_or = run_upper_wing_workbench_probe({"id": "OR_3_CHECK", "title": "Degree-1 OR_3"})
        self.assertEqual(meta_or["tool"], "scipy_lp")
        self.assertAlmostEqual(meta_or["minimax_error"], 2.0 / 3.0, places=5)

        msg_php, meta_php = run_upper_wing_workbench_probe({"id": "PHP_3_4_CHECK", "title": "PHP_3^4"})
        self.assertEqual(meta_php["tool"], "pysat_drat")
        self.assertIn("unsat=True", msg_php)

        msg_perm, meta_perm = run_upper_wing_workbench_probe({"id": "PERM_CHECK", "title": "Permanent Hessian"})
        self.assertEqual(meta_perm["tool"], "galois_rank")
        self.assertEqual(meta_perm["gf3_rank"], 8)

    def test_02_dual_wing_soak_exchanges_messages_between_wings(self) -> None:
        seen_prompts: list[str] = []

        class _DualWingMockModel:
            model_id = "nemotron-550b"
            family = "nemotron"
            max_context = 16384

            def __init__(self) -> None:
                self.calls = 0

            def health(self):
                return {"ok": True, "total_models": 1}

            def generate(self, req):
                self.calls += 1
                seen_prompts.append(req.prompt)
                if self.calls == 1:
                    txt = (
                        "[CLAIM_ID]: PVSNP_M0_00_SHANNON_CIRCUIT_COUNTING_LOWER_BOUND\n"
                        "[STATEMENT]: For n=4 variables and gate cap s=2, there are 2^{16} = 65536 Boolean functions, far exceeding size-2 B2 circuits.\n"
                        "[ARGUMENT]: Every 4-variable Boolean function has 16 truth-table bits so 2^{16}=65536 functions exist, while s<=2 circuits cannot cover them.\n"
                        "[CHALLENGE_TO_UPPER_WING]: Can UPPER_WING synthesize any 4-var parity/maj function in <= 2 B2 gates?\n"
                        "[CONCLUSION]: \\boxed{65536}"
                    )
                else:
                    txt = (
                        "[CLAIM_ID]: PVSNP_DISC_01_FOURIER_SPECTRUM_MAJ3_AND_MOD3\n"
                        "[STATEMENT]: For MAJ_3, total influence is 3/2 and noise stability at rho=1/2 is 13/32; constructively MAJ_3 uses 4 B2 gates.\n"
                        "[ARGUMENT]: Exact Fourier expansion of MAJ_3 yields I=3/2, Stab_{1/2}=13/32, and Z3 synthesis confirms 4 B2 gates.\n"
                        "[CHALLENGE_TO_LOWER_WING]: Constructive Z3 upper bound is 4 B2 gates for MAJ_3; LOWER_WING cannot prove >= 5.\n"
                        "[CONCLUSION]: \\boxed{I=3/2, Stab=13/32}"
                    )
                return (
                    Extracted(status=ParseStatus.OK, raw=txt, cleaned=txt),
                    Usage(30, 50, served_model="nvidia/nemotron-3-ultra-550b-a55b"),
                )

        rdir = self.tmp_path / "r_dual"
        kb_p = self.tmp_path / "kb_dual.json"
        dyn_p = self.tmp_path / "dyn_dual.json"
        out = run_pvsnp_soak(
            duration_minutes=2,
            max_rounds=2,
            db_path=self.db_path,
            model_override=_DualWingMockModel(),
            reports_dir=rdir,
            kb_path=kb_p,
            dynamic_path=dyn_p,
            wing_mode="dual",
        )

        self.assertEqual(out["wing_mode"], "dual")
        self.assertEqual(out["rounds"][0]["wing"], LOWER_WING)
        self.assertEqual(out["rounds"][1]["wing"], UPPER_WING)
        self.assertEqual(out["rounds"][0]["adversary_verdict"], "ORACLE_VERIFIED")
        self.assertEqual(out["rounds"][1]["adversary_verdict"], "ORACLE_VERIFIED")

        # Round 2 prompt (UPPER_WING) received Round 1's LOWER_WING challenge + deterministic MAJ_3 Z3 witness
        self.assertIn("LOWER_WING", seen_prompts[1])
        self.assertIn("Can UPPER_WING synthesize any 4-var parity/maj function", seen_prompts[1])
        self.assertIn("Z3-MCSP constructive circuit witness for MAJ_3", seen_prompts[1])

        dw = out["dual_wing_telemetry"]
        self.assertTrue(dw["enabled"])
        self.assertEqual(dw["wing_stats"]["LOWER_WING"]["oracle_verified"], 1)
        self.assertEqual(dw["wing_stats"]["UPPER_WING"]["oracle_verified"], 1)
        self.assertEqual(dw["total_exchanges"], 1)

        ex_file = rdir / "dual_wing_exchange.json"
        self.assertTrue(ex_file.exists())
        ex_data = json.loads(ex_file.read_text(encoding="utf-8"))
        self.assertEqual(len(ex_data["messages"]), 2)
        self.assertEqual(ex_data["exchanges"][0]["status"], "MUTUAL_VERIFIED_ALIGNMENT")

        live_md = (rdir / "p_vs_np_soak_live.md").read_text(encoding="utf-8")
        self.assertIn("İki Kanatlı Araştırma", live_md)

    def test_03_expanded_dynamic_frontier_step5_and_6(self) -> None:
        from reinmann.curriculum.milestones import _build_pvsnp_dynamic_candidate
        from reinmann.verify.cas_oracle import CASOracle
        from scripts.run_p_vs_np_soak import _is_oversized_legacy_topic

        orc = CASOracle()
        # k=33 -> step_m=5, frontline=0 -> B2 vs De Morgan PARITY_7 (B2<=6, L>=49)
        c33 = _build_pvsnp_dynamic_candidate(33, 45)
        self.assertIn("PARITY_7", c33["title"])
        self.assertFalse(_is_oversized_legacy_topic(c33))
        t33, _ = orc._infer_dynamic_pvsnp_targets(f"{c33['title']} {c33['target_statement']}")
        self.assertEqual(t33, [6.0, 49.0])

        # k=34 -> step_m=5, frontline=1 -> PHP_5^6 BSW Resolution Width (N=30, C=81)
        c34 = _build_pvsnp_dynamic_candidate(34, 46)
        self.assertIn("PHP_5^6", c34["title"])
        self.assertFalse(_is_oversized_legacy_topic(c34))
        t34, _ = orc._infer_dynamic_pvsnp_targets(f"{c34['title']} {c34['target_statement']}")
        self.assertEqual(t34, [30.0, 81.0])

        # k=35 -> step_m=5, frontline=2 -> Ryser n=9; k=43 -> n=10
        c35 = _build_pvsnp_dynamic_candidate(35, 47)
        c43 = _build_pvsnp_dynamic_candidate(43, 55)
        self.assertIn("n=9", c35["title"])
        self.assertIn("n=10", c43["title"])
        self.assertFalse(_is_oversized_legacy_topic(c35))
        self.assertFalse(_is_oversized_legacy_topic(c43))

        # Verify symbolic CAS prompt wording on dynamic candidate
        self.assertIn("sp.symbols", c33["prompt"])

        # Q_7 and DISJ_7 remain blocked by _is_oversized_legacy_topic
        self.assertTrue(_is_oversized_legacy_topic({"id": "PVSNP_DISC_99_DYNAMIC_SYNTHESIS", "title": "Q_7 test"}))
        self.assertTrue(_is_oversized_legacy_topic({"id": "PVSNP_DISC_99_DYNAMIC_SYNTHESIS", "title": "DISJ_7 test"}))

    def test_04_audit_filters_strictly_by_run_id(self) -> None:
        from reinmann.catalog.lemma_catalog import LemmaCatalog
        from reinmann.verify.cas_oracle import CASOracle
        from scripts.audit_pvsnp_soak import audit_pvsnp_soak

        cat = LemmaCatalog(db_path=self.db_path)
        orc = CASOracle(db_path=self.db_path)
        ov_dirty = orc.verify_canonical_shannon_circuit_counting_bound(4, 2, claim_id="C_DIRTY", convention_id="SHANNON_COUNTING")
        ov_clean = orc.verify_canonical_shannon_circuit_counting_bound(4, 2, claim_id="C_CLEAN", convention_id="SHANNON_COUNTING")
        self.assertTrue(ov_dirty.verified and ov_clean.verified)

        clean_run_id = "PVSNP_SOAK_CLEAN_NEW"
        dirty_run_id = "PVSNP_SOAK_OLD_DIRTY"
        clean_text = (
            "[CLAIM_ID]: C_CLEAN\n"
            "[STATEMENT]: Exact combinatorial counting confirms 65536 Boolean functions on 4 variables with rigorous Shannon bound.\n"
            "[ARGUMENT]: Detailed circuit counting derivation over B2 basis.\n"
            "[CONCLUSION]: \\boxed{65536}"
        )
        dirty_text = (
            "[CLAIM_ID]: C_DIRTY\n"
            "[STATEMENT]: state the mathematical proposition here without repeating [CLAIM_ID]\n"
            "[ARGUMENT]: We need answer only and </think\n"
            "[CONCLUSION]: \\boxed{65536}"
        )
        cat.register(
            lemma_id="L_OLD_1",
            statement="C_DIRTY",
            derivation_text=dirty_text,
            status="VERIFIED_COMPUTATION",
            claim_status="VERIFIED_COMPUTATION",
            attempt_status="ORACLE_VERIFIED",
            run_id=dirty_run_id,
            claim_registry_id="C_DIRTY",
            convention_id="SHANNON_COUNTING",
            oracle_artifact_hash=ov_dirty.artifact_hash,
            verification_scope=ov_dirty.verification_scope,
        )
        cat.register(
            lemma_id="L_NEW_1",
            statement="C_CLEAN",
            derivation_text=clean_text,
            status="VERIFIED_COMPUTATION",
            claim_status="VERIFIED_COMPUTATION",
            attempt_status="ORACLE_VERIFIED",
            run_id=clean_run_id,
            claim_registry_id="C_CLEAN",
            convention_id="SHANNON_COUNTING",
            oracle_artifact_hash=ov_clean.artifact_hash,
            verification_scope=ov_clean.verification_scope,
        )
        cat.record_telemetry_rejection(dirty_run_id, 1, "T_OLD", "EMPTY_OUTPUT", "")

        rdir = self.tmp_path / "r_filter"
        rdir.mkdir(parents=True, exist_ok=True)
        (rdir / "p_vs_np_soak_report.json").write_text(
            json.dumps({
                "run_id": clean_run_id,
                "status": "COMPLETED",
                "elapsed_minutes": 1.0,
                "rounds": [{"round": 1, "adversary_verdict": "ORACLE_VERIFIED", "status": "COMPLETED", "served_model": "nvidia/nemotron-3-ultra-550b-a55b"}],
                "dual_wing_telemetry": {"enabled": True, "total_exchanges": 0, "wing_stats": {}},
                "negative_controls_telemetry": {"all_defenses_intact": True},
            }),
            encoding="utf-8",
        )
        audit = audit_pvsnp_soak(rdir, self.db_path)
        self.assertEqual(audit["suspect_verified_count"], 0)
        self.assertEqual(audit["db_attempt_status_counts"], {"ORACLE_VERIFIED": 1})
        self.assertEqual(audit["telemetry_rejection_counts"], {})

    def test_05_roles_yaml_mathematician_prefers_quality_slots(self) -> None:
        import os
        from reinmann.llm.registry import Registry

        old_slot = os.environ.pop("REINMANN_DEFAULT_SLOT", None)
        try:
            reg = Registry()
            math_role = reg.role("R:MATHEMATICIAN")
            self.assertIsNotNone(math_role)
            self.assertEqual(math_role.slot, "kimi-k3.1-pro")
            self.assertIsNone(math_role.race_slots)
            self.assertAlmostEqual(float(math_role.top_p), 0.95, places=6)

            kimi_slot = reg.slot("kimi-k3.1-pro")
            self.assertIsNotNone(kimi_slot)
            self.assertEqual(kimi_slot.get("served_name"), "moonshotai/kimi-k3.1-pro")
            self.assertEqual(kimi_slot.get("status"), "active")
            self.assertGreaterEqual(int(kimi_slot.get("timeout", 0)), 1800)
            self.assertGreater(int(kimi_slot.get("max_rpm", 0)), 0)
            self.assertLessEqual(int(kimi_slot.get("max_rpm", 999)), 40)
        finally:
            if old_slot is not None:
                os.environ["REINMANN_DEFAULT_SLOT"] = old_slot


if __name__ == "__main__":
    unittest.main()
