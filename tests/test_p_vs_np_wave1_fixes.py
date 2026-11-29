"""
tests/test_p_vs_np_wave1_fixes.py — Regression Tests for Wave 1 Bug Fixes (BUG-01..BUG-09).
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from reinmann.core.response import Extracted, ParseStatus
from reinmann.curriculum.milestones import get_p_vs_np_novel_seeds, synthesize_dynamic_conjecture_via_llm
from reinmann.llm.base import Usage
from reinmann.verify.cas_oracle import CASOracle
from reinmann.verify.p_vs_np_oracle import get_p_vs_np_oracle
from scripts.audit_pvsnp_soak import audit_pvsnp_soak
from scripts.run_p_vs_np_soak import (
    _infer_pvsnp_kb_category,
    _is_oversized_legacy_topic,
    _is_template_echo,
    _salvage_structured_draft,
    _verify_milestone_output_content,
    run_pvsnp_soak,
)


class TestPvsNPWave1Fixes(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.db_path = self.tmp_path / "wave1.db"

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_01_bug01_milestone_rubber_stamp_blocked(self) -> None:
        orc = CASOracle(db_path=self.db_path)
        bad_parsed = {
            "valid": True,
            "statement": "PHP_3_4 has 22 clauses.",
            "conclusion": "22",
            "full_text": "[CLAIM_ID]: PVS\n[CONCLUSION]: \\boxed{22}",
        }
        ok_bad, reason_bad = _verify_milestone_output_content("PVSNP_M2_02_BEN_SASSON_WIGDERSON_RESOLUTION_WIDTH_PHP", bad_parsed, orc)
        self.assertFalse(ok_bad)
        self.assertIn("TOO_SHORT", reason_bad)

        wrong_val = {
            "valid": True,
            "statement": "We prove something unrelated about Boolean functions.",
            "conclusion": "999",
            "full_text": "This text is sufficiently long to exceed 120 characters, yet it mentions neither the actual PHP clause count nor Resolution refutation details at all.",
        }
        ok_wrong, _ = _verify_milestone_output_content("PVSNP_M2_02_BEN_SASSON_WIGDERSON_RESOLUTION_WIDTH_PHP", wrong_val, orc)
        self.assertFalse(ok_wrong)

        good_m202 = {
            "valid": True,
            "statement": "PHP_3^4 has 12 variables and 22 clauses and is unsatisfiable in Resolution.",
            "conclusion": "22",
            "full_text": (
                "For PHP_3^4 with 4 pigeons and 3 holes, there are N=12 variables, 4 pigeon clauses and 18 hole clauses "
                "giving 22 total clauses. Resolution width grows linearly by Ben-Sasson-Wigderson."
            ),
        }
        ok_good, _ = _verify_milestone_output_content("PVSNP_M2_02_BEN_SASSON_WIGDERSON_RESOLUTION_WIDTH_PHP", good_m202, orc)
        self.assertTrue(ok_good)

    def test_02_bug02_dynamic_oracle_rejects_unrelated_sandbox_and_tautology(self) -> None:
        orc = CASOracle()
        # Unrelated SymPy code on Huang Q_3 dynamic problem must NOT verify
        unrelated_code = (
            "[VERIFICATION_CODE]:\n```python\nimport sympy as sp\n"
            "res = sp.factorial(5)\nRESULT_VALUE = int(res)\nassert RESULT_VALUE == 120\nVERIFIED = True\n```\n"
            "[CONCLUSION]: \\boxed{120}"
        )
        v_bad = orc.verify_novel_or_dynamic_claim(
            "PVSNP_DISC_13_DYNAMIC_SYNTHESIS",
            "120",
            unrelated_code,
            topic_text="Huang Signed Hypercube Spectral Identity on Q_3 (k=1)",
        )
        self.assertFalse(v_bad.verified)
        self.assertEqual(v_bad.status, "INCONCLUSIVE")

        # Tautology 1 = 1 without sandbox code must NOT verify
        v_taut = orc.verify_novel_or_dynamic_claim(
            "PVSNP_DISC_CUSTOM_UNK",
            "1 = 1",
            "[CONCLUSION]: \\boxed{1 = 1}",
        )
        self.assertFalse(v_taut.verified)

        # Genuine Huang Q_3 verification passes
        good_q3 = (
            "[VERIFICATION_CODE]:\n```python\nimport sympy as sp\n"
            "A1 = sp.Matrix([[0,1],[1,0]])\n"
            "def h(n):\n    if n==1: return A1\n"
            "    p=h(n-1); I=sp.eye(2**(n-1))\n    return p.row_join(I).col_join(I.row_join(-p))\n"
            "A3 = h(3)\ntr4 = int((A3**4).trace())\nRESULT_VALUE = (tr4, sp.sqrt(3))\n"
            "assert tr4 == 72\nVERIFIED = True\n```\n"
            "[CONCLUSION]: \\boxed{72, \\sqrt{3}}"
        )
        v_good = orc.verify_novel_or_dynamic_claim(
            "PVSNP_DISC_13_DYNAMIC_SYNTHESIS",
            "72, \\sqrt{3}",
            good_q3,
            topic_text="Huang Signed Hypercube Spectral Identity on Q_3 (k=1)",
        )
        self.assertTrue(v_good.verified, v_good.engine_1_verdict)
        self.assertEqual(v_good.status, "ORACLE_VERIFIED")

    def test_03_bug03_and_bug04_firewall_and_meta_cot_in_soak(self) -> None:
        # Meta-CoT statement leak is rejected by _is_template_echo
        self.assertTrue(
            _is_template_echo(
                {
                    "statement": "Mignon-Ressayre Hessian Rank: We need answer user's request.",
                    "conclusion": "8",
                    "full_text": "body",
                },
                topic_title="Mignon-Ressayre Hessian Rank",
            )
        )
        # Clean Pass 1 content without tags is salvaged without needing Formatter LLM call
        topic = {"id": "PVSNP_DISC_06_SUNFLOWER", "title": "Sunflower", "expected_status": "OPEN"}
        salvaged = _salvage_structured_draft(
            "By Erdos-Rado Sunflower Lemma, M(3,3)+1 = 49 and M(4,3)+1 = 385.\nTherefore \\boxed{49, 385}.",
            "",
            topic,
        )
        self.assertIsNotNone(salvaged)
        self.assertIn("49", salvaged["conclusion"])

        # Live soak runs Firewall NC-17..22 on LLM output and rejects circular P != NP claim
        class _BadClaimModel:
            model_id = "or-ernie-5.5-flash-free"
            family = "mock"
            max_context = 16384
            def health(self):
                return {"ok": True, "total_models": 1}
            def generate(self, req):
                txt = (
                    "[CLAIM_ID]: PVSNP_M0_00_SHANNON_CIRCUIT_COUNTING_LOWER_BOUND\n"
                    "[STATEMENT]: Assume P != NP so circuit counting proves P != NP directly.\n"
                    "[ARGUMENT]: Pure diagonalization proves P != NP and 2^{16} = 65536.\n"
                    "[CONCLUSION]: \\boxed{65536}"
                )
                return Extracted(status=ParseStatus.OK, raw=txt, cleaned=txt), Usage(10, 20, served_model="baidu/ernie-5.5-flash-preview:free")

        rdir = self.tmp_path / "r_bad"
        kb_p = self.tmp_path / "kb_bad.json"
        dyn_p = self.tmp_path / "dyn_bad.json"
        out = run_pvsnp_soak(
            duration_minutes=1,
            max_rounds=1,
            db_path=self.db_path,
            model_override=_BadClaimModel(),
            reports_dir=rdir,
            kb_path=kb_p,
            dynamic_path=dyn_p,
        )
        self.assertEqual(out["rounds"][0]["adversary_verdict"], "BARRIER_MISMATCH")
        audit = audit_pvsnp_soak(rdir, self.db_path, kb_path=kb_p)
        self.assertTrue(audit["zero_cost_intact"])
        self.assertEqual(audit["verified_count"], 0)

    def test_04_bug05_and_bug06_kb_categories_legacy_filter_and_isolated_dynamic_synthesis(self) -> None:
        self.assertEqual(_infer_pvsnp_kb_category("PVSNP_DISC_15_DYNAMIC_SYNTHESIS", "Ryser Permanent", "VALIANT_VP_VS_VNP_PERMANENT_DETERMINANT"), "ALGEBRAIC_GCT")
        self.assertEqual(_infer_pvsnp_kb_category("PVSNP_DISC_16_DYNAMIC_SYNTHESIS", "Pigeonhole CNF PHP_3^4", "BEN_SASSON_WIGDERSON_RESOLUTION_WIDTH"), "PROOF_COMPLEXITY_SAT")
        self.assertEqual(_infer_pvsnp_kb_category("PVSNP_DISC_14_DYNAMIC_SYNTHESIS", "Communication Matrix DISJ_3", "KARCHMER_WIGDERSON_COMMUNICATION"), "CIRCUIT_LOWER_BOUNDS")

        self.assertTrue(_is_oversized_legacy_topic({"id": "PVSNP_DISC_109_DYNAMIC_SYNTHESIS", "title": "Huang Signed Hypercube Spectral Identity on Q_27 (k=97)"}))
        self.assertFalse(_is_oversized_legacy_topic({"id": "PVSNP_DISC_13_DYNAMIC_SYNTHESIS", "title": "Huang Signed Hypercube Spectral Identity on Q_3 (k=1)"}))

        dyn_iso = self.tmp_path / "isolated_dyn.json"
        s1 = synthesize_dynamic_conjecture_via_llm(None, domain="p_vs_np", dyn_path=dyn_iso)
        s5 = None
        for _ in range(5):
            s5 = synthesize_dynamic_conjecture_via_llm(None, domain="p_vs_np", dyn_path=dyn_iso)
        self.assertTrue(dyn_iso.exists())
        self.assertIsNotNone(s5)
        self.assertNotEqual(s1["target_statement"], s5["target_statement"])
        seeds = get_p_vs_np_novel_seeds(dyn_path=dyn_iso)
        self.assertGreaterEqual(len(seeds), 18)

    def test_05_bug07_n6_exact_bs_and_certificate_complexity(self) -> None:
        # Explicit 6-variable 3-DNF separating sensitivity from block sensitivity & certificate complexity:
        # s(f) = 3 while exact bs(f) = 4 and C(f) = 4 (previously clamped to bs=3, C=3 for n=6).
        tt = []
        for idx in range(64):
            b = [(idx >> (5 - i)) & 1 for i in range(6)]
            val = (
                (not b[0] and not b[3] and not b[4])
                or (not b[1] and not b[4] and not b[2])
                or (b[4] and b[3] and b[1])
                or (b[2] and not b[4] and not b[3])
            )
            tt.append(1 if val else 0)
        cert = get_p_vs_np_oracle().analyze_boolean_function(tt, n_vars=6)
        self.assertEqual(cert.sensitivity, 3)
        self.assertEqual(cert.block_sensitivity, 4)
        self.assertEqual(cert.certificate_complexity, 4)

    def test_06_bug08_numeric_candidate_comma_and_power(self) -> None:
        cands = CASOracle._extract_numeric_candidates("Cardinality 65,536 equals 2^{16} and threshold 4,096 = 2^12.")
        self.assertTrue(any(abs(c - 65536.0) < 1e-6 for c in cands))
        self.assertTrue(any(abs(c - 4096.0) < 1e-6 for c in cands))


if __name__ == "__main__":
    unittest.main()
