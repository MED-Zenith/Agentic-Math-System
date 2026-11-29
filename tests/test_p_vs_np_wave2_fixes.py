"""
tests/test_p_vs_np_wave2_fixes.py — Regression Tests for Wave 2 Bug Fixes (from Soak Cycle 1 Audit).
"""
from __future__ import annotations

import math
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from reinmann.core.response import Extracted, ParseStatus
from reinmann.curriculum.milestones import _build_pvsnp_dynamic_candidate
from reinmann.llm.base import Request, Usage
from reinmann.llm.providers.fallback import FallbackModel
from reinmann.llm.providers.openrouter import OpenRouterModel
from reinmann.verify.cas_oracle import CASOracle
from scripts.audit_pvsnp_soak import _SUSPECT_PATTERNS
from scripts.run_p_vs_np_soak import _is_template_echo, _salvage_structured_draft


class TestPvsNPWave2Fixes(unittest.TestCase):
    def test_01_dynamic_or_minimax_and_parity_kw_edges_fixed(self) -> None:
        orc = CASOracle()
        # Check OR_n (frontline_idx == 4: k in 5, 13, 21, 29 -> n = 3, 4, 5, 6)
        for step_m, k_param in enumerate((5, 13, 21, 29)):
            n_or = 3 + step_m
            cand = _build_pvsnp_dynamic_candidate(k_param, 17 + step_m)
            expected_eps = (n_or - 1) / float(n_or)
            self.assertIn(f"{n_or - 1}/{n_or}", cand["target_statement"])
            self.assertIn("[VERIFICATION_CODE]", cand["prompt"])
            targets, _ = orc._infer_dynamic_pvsnp_targets(cand["target_statement"])
            self.assertEqual(len(targets), 1)
            self.assertAlmostEqual(targets[0], expected_eps, places=9)

        # Check PARITY_n KW edges (frontline_idx == 5: k in 6, 14, 22, 30 -> n = 3, 4, 5, 6)
        expected_edges = {3: 12.0, 4: 32.0, 5: 80.0, 6: 192.0}
        for step_m, k_param in enumerate((6, 14, 22, 30)):
            n_par = 3 + step_m
            cand = _build_pvsnp_dynamic_candidate(k_param, 18 + step_m)
            self.assertIn(f"|E| = {int(expected_edges[n_par])}", cand["target_statement"])
            self.assertIn("[VERIFICATION_CODE]", cand["prompt"])
            targets, _ = orc._infer_dynamic_pvsnp_targets(cand["target_statement"])
            self.assertEqual(targets, [expected_edges[n_par], float(n_par * n_par)])

        # All 8 frontlines explicitly request SymPy [VERIFICATION_CODE]
        for k_param in range(1, 9):
            cand = _build_pvsnp_dynamic_candidate(k_param, 12 + k_param)
            self.assertIn("[VERIFICATION_CODE]", cand["prompt"], f"Missing verification code hint for k={k_param}")

    def test_02_latex_shorthand_fractions_and_dynamic_oracle_e2e(self) -> None:
        txt = r"We obtain \varepsilon = \tfrac23, upper \tfrac{3}{4}, check \frac23, scaled \dfrac{5}{6}, \sqrt3, \sqrt{5}."
        cands = CASOracle._extract_numeric_candidates(txt)
        for expected in (2.0 / 3.0, 3.0 / 4.0, 5.0 / 6.0, math.sqrt(3.0), math.sqrt(5.0)):
            self.assertTrue(
                any(abs(c - expected) < 1e-6 for c in cands),
                f"Expected {expected} in extracted candidates {cands}",
            )

        orc = CASOracle()
        or3_body = (
            "[ARGUMENT]: Solving a=1-eps, a+b=-1+eps, a+3*b=-1-eps gives \\varepsilon=\\tfrac23.\n"
            "[VERIFICATION_CODE]:\n```python\nimport sympy as sp\n"
            "a, b, eps = sp.symbols('a b eps')\n"
            "sol = sp.solve([a - (1 - eps), a + b - (-1 + eps), a + 3*b - (-1 - eps)], [a, b, eps])\n"
            "RESULT_VALUE = sol[eps]\nassert RESULT_VALUE == sp.Rational(2, 3)\nVERIFIED = True\n```\n"
            "[CONCLUSION]: \\boxed{\\tfrac23}"
        )
        v_or = orc.verify_novel_or_dynamic_claim(
            "PVSNP_DISC_17_DYNAMIC_SYNTHESIS",
            r"\tfrac23",
            or3_body,
            topic_text="Degree-1 Approximate Error Minimax Bound for OR_3 (k=5)",
        )
        self.assertTrue(v_or.verified, v_or.engine_1_verdict)

        kw3_body = (
            "[ARGUMENT]: |X|=|Y|=4, degree 3, so |E|=12 and Khrapchenko bound = 144/16 = 9.\n"
            "[VERIFICATION_CODE]:\n```python\nimport sympy as sp\n"
            "M = sp.ones(4, 4) - sp.eye(4)\n"
            "edges = sum(int(M[i, j]) for i in range(4) for j in range(4))\n"
            "bound = sp.Rational(edges * edges, 4 * 4)\n"
            "RESULT_VALUE = (edges, int(bound), int(M.rank()))\n"
            "VERIFIED = bool(edges == 12 and bound == 9 and M.rank() == 4)\n```\n"
            "[CONCLUSION]: \\boxed{|E|=12, L >= 9}"
        )
        v_kw = orc.verify_novel_or_dynamic_claim(
            "PVSNP_DISC_18_DYNAMIC_SYNTHESIS",
            "|E|=12, L >= 9",
            kw3_body,
            topic_text="Khrapchenko Formula Lower Bound & KW Edges for PARITY_3 (k=6)",
        )
        self.assertTrue(v_kw.verified, v_kw.engine_1_verdict)

    def test_03_template_echo_and_audit_reject_cycle1_leaks(self) -> None:
        # Round 44 template-echo leak
        r44_parsed = {
            "statement": "state the mathematical proposition here without repeating [CLAIM_ID]",
            "conclusion": "8, 6",
            "full_text": (
                "[CLAIM_ID]: PVSNP_M2_01_MIGNON_RESSAYRE_PERMANENT_HESSIAN_RANK\n"
                "[STATEMENT]: state the mathematical proposition here without repeating [CLAIM_ID]\n"
                "[ARGUMENT]: state the proof steps here\n"
                "We need Hessian of perm_3 at A... rank=8, tangent rank=6\n"
                "[CONCLUSION]: \\boxed{put exact final result here}"
            ),
        }
        self.assertTrue(_is_template_echo(r44_parsed, "Mignon-Ressayre Hessian"))

        # Round 14 duplicate section + "..." conclusion + meta-CoT
        r14_parsed = {
            "statement": "Karchmer-Wigderson Equivalence: For every Boolean f, d(f)=CC(KW_f).",
            "conclusion": "...",
            "full_text": (
                "[CLAIM_ID]: PVSNP_M1_03\n"
                "[STATEMENT]: clean line\n"
                "[ARGUMENT]: We must output only four sections.\n"
                "[STATEMENT]: second copy\n"
                "[CONCLUSION]: \\boxed{...}"
            ),
        }
        self.assertTrue(_is_template_echo(r14_parsed, "Karchmer-Wigderson"))

        # Round 04 stray </think and unbalanced brace conclusion
        r04_parsed = {
            "statement": "Permanent Hessian: rank(H(perm_3)(A)) = 8.",
            "conclusion": r"\operatorname{rank}\nabla^{8",
            "full_text": "[ARGUMENT]: perm_3(A)=0 ... rank=8\nNeed maybe include H matrix?\n</think",
        }
        self.assertTrue(_is_template_echo(r04_parsed, "Permanent Hessian"))
        self.assertIn("state the mathematical proposition here", _SUSPECT_PATTERNS)
        self.assertIn("</think", _SUSPECT_PATTERNS)

    def test_04_salvage_strips_nested_tags_and_preserves_verification_code(self) -> None:
        # Round 46 regression: short clause fragment wrapped in tags must NOT salvage as THEOREM_VERIFIED
        ms_topic = {"id": "PVSNP_M2_02_BSW_PHP", "title": "BSW PHP", "expected_status": "KNOWN_THEOREM"}
        r46_raw = (
            "[CLAIM_ID]: PVSNP_M2_02_BSW_PHP\n"
            "[STATEMENT]: Hole1: not x11 or not x21\n"
            "[ARGUMENT]:\n\n"
            "[CONCLUSION]: \\boxed{}"
        )
        self.assertIsNone(_salvage_structured_draft(r46_raw, "", ms_topic))

        # Long dynamic output preserves Python [VERIFICATION_CODE] even if body exceeds 9000 chars
        dyn_topic = {"id": "PVSNP_DISC_17_DYNAMIC_SYNTHESIS", "title": "OR_3 Minimax", "expected_status": "OPEN"}
        filler = "Detailed minimax proof step showing alternation on weights 0, 1, 3. " * 200  # > 9000 chars
        code_block = "```python\nimport sympy as sp\nRESULT_VALUE = sp.Rational(2, 3)\nVERIFIED = True\n```"
        long_raw = f"{filler}\n\n{code_block}\n\nTherefore \\boxed{{\\tfrac23}}"
        salvaged = _salvage_structured_draft(long_raw, "", dyn_topic)
        self.assertIsNotNone(salvaged)
        self.assertIn("RESULT_VALUE = sp.Rational(2, 3)", salvaged["full_text"])
        self.assertIn("\\tfrac23", salvaged["conclusion"])

    def test_05_openrouter_empty_200_retries_then_fails_over(self) -> None:
        class _BlankThenOkCompletions:
            def __init__(self) -> None:
                self.calls = 0

            def create(self, **kwargs):
                self.calls += 1
                if self.calls == 1:
                    return SimpleNamespace(
                        choices=[],
                        usage=SimpleNamespace(prompt_tokens=10, completion_tokens=0),
                        model="baidu/ernie-5.5-flash-preview:free",
                    )
                return SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            message=SimpleNamespace(content='{"conclusion": "\\boxed{12, 9}"}', reasoning=""),
                            finish_reason="stop",
                        )
                    ],
                    usage=SimpleNamespace(prompt_tokens=10, completion_tokens=8),
                    model="baidu/ernie-5.5-flash-preview:free",
                )

        m_once = OpenRouterModel(model_id="baidu/ernie-5.5-flash-preview:free")
        fake_c = _BlankThenOkCompletions()
        m_once._get_client = lambda: SimpleNamespace(chat=SimpleNamespace(completions=fake_c))  # type: ignore[method-assign]
        with patch("reinmann.llm.providers.openrouter.time.sleep", lambda _: None):
            ex_ok, usage_ok = m_once.generate(Request(prompt="test", num_predict=512))
        self.assertEqual(fake_c.calls, 2)
        self.assertEqual(ex_ok.status, ParseStatus.OK)
        self.assertIn("12, 9", ex_ok.raw)
        self.assertEqual(usage_ok.completion_tokens, 8)

        # Repeated empty HTTP 200 yields REFUSED with "OpenRouter API hatasi" so FallbackModel switches
        class _AlwaysBlankCompletions:
            def __init__(self) -> None:
                self.calls = 0

            def create(self, **kwargs):
                self.calls += 1
                return SimpleNamespace(
                    choices=[SimpleNamespace(message=SimpleNamespace(content="   ", reasoning=""), finish_reason="stop")],
                    usage=SimpleNamespace(prompt_tokens=10, completion_tokens=0),
                    model="baidu/ernie-5.5-flash-preview:free",
                )

        class _SecondaryHealthy:
            model_id = "nvidia/nemotron-3-ultra-550b-a55b:free"
            family = "openrouter"
            max_context = 32768

            def health(self):
                return {"ok": True}

            def generate(self, req):
                return (
                    Extracted(status=ParseStatus.OK, raw="ok \\boxed{72}", cleaned="ok \\boxed{72}"),
                    Usage(15, 10, served_model=self.model_id),
                )

        m_fail = OpenRouterModel(model_id="baidu/ernie-5.5-flash-preview:free")
        always_blank = _AlwaysBlankCompletions()
        m_fail._get_client = lambda: SimpleNamespace(chat=SimpleNamespace(completions=always_blank))  # type: ignore[method-assign]
        chain = FallbackModel(m_fail, _SecondaryHealthy(), "or-ernie", "or-nemotron")
        with patch("reinmann.llm.providers.openrouter.time.sleep", lambda _: None):
            ex_fb, usage_fb = chain.generate(Request(prompt="test", num_predict=512))
        self.assertEqual(always_blank.calls, 2)
        self.assertEqual(chain.fallback_count, 1)
        self.assertEqual(usage_fb.served_model, "nvidia/nemotron-3-ultra-550b-a55b:free")
        self.assertIn("72", ex_fb.content)


if __name__ == "__main__":
    unittest.main()
