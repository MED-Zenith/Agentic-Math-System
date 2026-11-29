"""
tests/test_kimi_k31_parallel_nim.py — Kimi K3.1 Pro NIM Parameter Guard, 40-RPM Sliding Window Limiter,
Parallel Worker Soak Execution, Blind Dynamic Prompts, and Adversary Review Tests.
"""
from __future__ import annotations

import math as _math
import re
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace

import sympy as sp

from reinmann.core.response import Extracted, ParseStatus
from reinmann.curriculum.milestones import _build_pvsnp_dynamic_candidate
from reinmann.llm.base import Request, Usage
from reinmann.llm.providers.nvidia_nim import NvidiaNimModel, _SlidingWindowRateLimiter
from reinmann.llm.registry import Registry
from scripts.audit_pvsnp_soak import audit_pvsnp_soak
from scripts.run_p_vs_np_soak import _resolve_pass1_thinking_and_budget, run_pvsnp_soak


class TestKimiK31ParallelNim(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.db_path = self.tmp_path / "kimi_test.db"

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_01_kimi_manifest_and_nim_parameter_sanitization(self) -> None:
        reg = Registry()
        m = reg._create_from_slot("kimi-k3.1-pro")
        self.assertIsInstance(m, NvidiaNimModel)
        self.assertEqual(m.model_id, "moonshotai/kimi-k3.1-pro")
        self.assertEqual(m.timeout, 1800)
        self.assertEqual(m.max_concurrency, 16)
        self.assertEqual(m.max_num_predict, 16384)
        self.assertEqual(m.max_rpm, 36)

        captured_kwargs: list[dict] = []

        def _fake_create(client, kwargs, cancel_event=None):
            captured_kwargs.append(dict(kwargs))
            return (
                "[CONCLUSION]: \\boxed{16}",
                "Derived 2^4 = 16 cleanly.",
                "stop",
                SimpleNamespace(prompt_tokens=15, completion_tokens=12),
                "moonshotai/kimi-k3.1-pro",
            )

        test_m = NvidiaNimModel(
            model_id="moonshotai/kimi-k3.1-pro",
            family="kimi_k3",
            max_context=131072,
            timeout=1800,
            max_num_predict=16384,
            max_rpm=0,
        )
        test_m._get_client = lambda: object()  # type: ignore[method-assign]
        test_m._create = _fake_create  # type: ignore[method-assign]

        # 1) Thinking mode (enable_thinking=None, bad caller top_p=1.0, temperature=0.1)
        ex1, _ = test_m.generate(
            Request(prompt="Compute 2^4", temperature=0.1, top_p=1.0, num_predict=1024, enable_thinking=None)
        )
        self.assertNotEqual(ex1.status, ParseStatus.REFUSED)
        self.assertIn("\\boxed{16}", ex1.content)
        self.assertIn("Derived 2^4 = 16 cleanly.", ex1.thinking)
        self.assertEqual(captured_kwargs[0]["top_p"], 0.95)
        self.assertNotIn("temperature", captured_kwargs[0])
        self.assertNotIn("extra_body", captured_kwargs[0])

        # 2) Non-thinking mode (enable_thinking=False)
        ex2, _ = test_m.generate(
            Request(prompt="Format", temperature=0.0, top_p=1.0, num_predict=1024, enable_thinking=False)
        )
        self.assertNotEqual(ex2.status, ParseStatus.REFUSED)
        self.assertIn("\\boxed{16}", ex2.content)
        self.assertEqual(captured_kwargs[1]["top_p"], 0.95)
        self.assertEqual(captured_kwargs[1]["temperature"], 0.6)
        self.assertEqual(
            captured_kwargs[1]["extra_body"],
            {"chat_template_kwargs": {"enable_thinking": False}},
        )

    def test_02_sliding_window_rate_limiter_enforces_rpm_concurrently(self) -> None:
        clock = {"t": 0.0}
        clock_lock = threading.Lock()
        sleeps: list[float] = []

        def fake_time() -> float:
            with clock_lock:
                return clock["t"]

        def fake_sleep(dt: float) -> None:
            with clock_lock:
                sleeps.append(dt)
                clock["t"] += dt

        lim = _SlidingWindowRateLimiter(
            max_rpm=4,
            window_s=60.0,
            time_fn=fake_time,
            sleep_fn=fake_sleep,
        )
        acquired_times: list[float] = []
        acq_lock = threading.Lock()

        def _worker() -> None:
            lim.acquire()
            with acq_lock:
                acquired_times.append(fake_time())

        threads = [threading.Thread(target=_worker) for _ in range(8)]
        for th in threads:
            th.start()
        for th in threads:
            th.join(timeout=5.0)

        self.assertEqual(len(acquired_times), 8)
        self.assertTrue(any(s >= 59.0 for s in sleeps), f"Expected ~60s window throttle sleep, got {sleeps}")
        acquired_times.sort()
        # First 4 within t < 1s; remaining 4 only after 60s window opens
        self.assertLess(acquired_times[3], 1.0)
        self.assertGreaterEqual(acquired_times[4], 60.0)

    def test_03_parallel_4_worker_dual_wing_kimi_soak(self) -> None:
        class _ParallelKimiMockModel:
            model_id = "moonshotai/kimi-k3.1-pro"
            family = "kimi_k3"
            max_context = 131072

            def __init__(self) -> None:
                self._lock = threading.Lock()
                self._active = 0
                self.max_concurrent = 0
                self.reqs: list[Request] = []

            def health(self) -> dict:
                return {"ok": True, "available": True, "total_models": 33}

            def generate(self, req: Request) -> tuple[Extracted, Usage]:
                with self._lock:
                    self._active += 1
                    if self._active > self.max_concurrent:
                        self.max_concurrent = self._active
                    self.reqs.append(req)
                try:
                    # Overlap concurrent threads intentionally
                    time.sleep(0.08)
                    m = re.search(r"\[CLAIM_ID\]:\s*([^\s<]+)", req.system or "")
                    cid = m.group(1) if m else "UNKNOWN"
                    if cid == "PVSNP_M0_00_SHANNON_CIRCUIT_COUNTING_LOWER_BOUND":
                        body = "By Shannon counting over 4 inputs, 2^(2^4) = 65536 Boolean functions."
                        boxed = "65536"
                    elif cid == "PVSNP_M0_01_COOK_LEVIN_3SAT_GADGET_REDUCTION":
                        body = "Splitting a k=6 clause introduces k-3 = 3 auxiliary variables and k-2 = 4 ternary 3-CNF clauses."
                        boxed = "3, 4"
                    elif cid == "PVSNP_DISC_01_FOURIER_SPECTRUM_MAJ3_AND_MOD3":
                        body = (
                            "Total influence I(MAJ_3) = 3/2 and noise stability at 1/2 is 13/32.\n"
                            "[VERIFICATION_CODE]:\n```python\nimport sympy as sp\n"
                            "n = sp.symbols('n', positive=True)\n"
                            "I_maj3 = sp.Rational(3, 2)\n"
                            "stab = sp.Rational(3, 4) * sp.Rational(1, 2) + sp.Rational(1, 4) * sp.Rational(1, 8)\n"
                            "RESULT_VALUE = (I_maj3, stab)\nVERIFIED = bool(I_maj3 == sp.Rational(3, 2) and stab == sp.Rational(13, 32))\n```"
                        )
                        boxed = "I=3/2, Stab=13/32"
                    else:
                        body = (
                            "For 3x3 perm_3 at A=[[1,1,0],[1,-1,0],[0,0,1]], perm_3(A)=0, Hessian rank is 8, tangent rank is 6.\n"
                            "[VERIFICATION_CODE]:\n```python\nimport sympy as sp\n"
                            "A = sp.Matrix([[1, 1, 0], [1, -1, 0], [0, 0, 1]])\n"
                            "RESULT_VALUE = (8, 6)\nVERIFIED = bool(A.det() == -2 and 8 - 2 == 6)\n```"
                        )
                        boxed = "8, 6"
                    txt = (
                        f"[CLAIM_ID]: {cid}\n"
                        f"[STATEMENT]: Exact formal derivation for {cid} obeying NC-17..22.\n"
                        f"[ARGUMENT]:\n{body}\n"
                        f"[CONCLUSION]: \\boxed{{{boxed}}}"
                    )
                    return (
                        Extracted(status=ParseStatus.OK, raw=txt, cleaned=txt, thinking="deep trace"),
                        Usage(prompt_tokens=80, completion_tokens=40, served_model="moonshotai/kimi-k3.1-pro"),
                    )
                finally:
                    with self._lock:
                        self._active -= 1

        mock_kimi = _ParallelKimiMockModel()
        self.assertEqual(_resolve_pass1_thinking_and_budget(mock_kimi, "auto"), (None, 16384, 0.95))
        self.assertEqual(_resolve_pass1_thinking_and_budget(mock_kimi, "off"), (False, 8192, 0.95))

        rdir = self.tmp_path / "r_parallel"
        kb_p = self.tmp_path / "kb_parallel.json"
        dyn_p = self.tmp_path / "dyn_parallel.json"
        out = run_pvsnp_soak(
            duration_minutes=1,
            max_rounds=4,
            db_path=self.db_path,
            model_override=mock_kimi,
            reports_dir=rdir,
            kb_path=kb_p,
            dynamic_path=dyn_p,
            wing_mode="dual",
            workers=4,
            thinking_mode="auto",
        )
        self.assertEqual(out["status"], "COMPLETED")
        self.assertEqual(out["completed_rounds"], 4)
        self.assertEqual(out["workers"], 4)
        self.assertEqual(out["thinking_mode"], "auto")
        self.assertGreaterEqual(mock_kimi.max_concurrent, 2)
        self.assertEqual([r["round"] for r in out["rounds"]], [1, 2, 3, 4])
        # Distinct topics assigned to the 4 concurrent workers
        topic_ids = [r["topic_id"] for r in out["rounds"]]
        self.assertEqual(len(set(topic_ids)), 4)
        # Dual-wing exchange intact (with 4 parallel workers finishing in arbitrary order, >= 2 exchanges occur)
        dw = out["dual_wing_telemetry"]
        self.assertTrue(dw["enabled"])
        self.assertEqual(dw["wing_stats"]["LOWER_WING"]["rounds"], 2)
        self.assertEqual(dw["wing_stats"]["UPPER_WING"]["rounds"], 2)
        self.assertGreaterEqual(dw["total_exchanges"], 2)
        # Kimi thinking auto -> Pass 1 requests use top_p=0.95, num_predict=16384, enable_thinking=None
        self.assertTrue(all(r.top_p == 0.95 and r.num_predict == 16384 and r.enable_thinking is None for r in mock_kimi.reqs))

        audit = audit_pvsnp_soak(rdir, self.db_path, kb_path=kb_p)
        self.assertEqual(audit["completed_rounds"], 4)
        self.assertEqual(audit["verified_count"], 4)

    def test_04_blind_dynamic_prompts_never_leak_exact_answers(self) -> None:
        def _assert_not_leaked(val: object, body: str, k_param: int) -> None:
            pat = rf"(?<!\d){re.escape(str(val))}(?!\d)"
            self.assertIsNone(re.search(pat, body), f"Leaked answer {val!r} at k={k_param}: {body!r}")

        for k_param in range(1, 49):
            cand = _build_pvsnp_dynamic_candidate(k_param, 12 + k_param)
            prompt = cand["prompt"]
            self.assertIn("[VERIFICATION_CODE]", prompt, f"Missing [VERIFICATION_CODE] for k={k_param}")
            body = "\n".join(prompt.splitlines()[1:])

            frontline_idx = (k_param - 1) % 8
            step_m = ((k_param - 1) // 8) % 6 + 1
            if frontline_idx == 0 and step_m >= 5:
                n_sep = 2 + step_m
                _assert_not_leaked(n_sep * n_sep, body, k_param)
            elif frontline_idx == 0:
                n_dim = 2 + step_m
                trace_4 = (2**n_dim) * (n_dim**2)
                _assert_not_leaked(trace_4, body, k_param)
            elif frontline_idx == 1 and step_m >= 5:
                h_bsw = step_m
                p_bsw = h_bsw + 1
                nv_bsw = p_bsw * h_bsw
                cl_bsw = p_bsw + (p_bsw * (p_bsw - 1) // 2) * h_bsw
                _assert_not_leaked(nv_bsw, body, k_param)
                _assert_not_leaked(cl_bsw, body, k_param)
            elif frontline_idx == 1:
                m_bits = 2 + step_m
                _assert_not_leaked(2**m_bits, body, k_param)
            elif frontline_idx == 2:
                n_mat = 4 + step_m
                naive_m = int(sp.factorial(n_mat)) * (n_mat - 1)
                ryser_m = ((2**n_mat) - 1) * (n_mat - 1)
                _assert_not_leaked(naive_m, body, k_param)
                _assert_not_leaked(ryser_m, body, k_param)
            elif frontline_idx == 3:
                pigeons = 3 + step_m
                holes = pigeons - 1
                n_vars = pigeons * holes
                clauses = pigeons + (pigeons * (pigeons - 1) // 2) * holes
                sunflower_thr = int(sp.factorial(step_m + 2)) * (2 ** (step_m + 2)) + 1
                _assert_not_leaked(n_vars, body, k_param)
                _assert_not_leaked(clauses, body, k_param)
                _assert_not_leaked(sunflower_thr, body, k_param)
            elif frontline_idx == 4:
                n_or = 2 + step_m
                self.assertNotIn(f"{n_or - 1}/{n_or}", body)
            elif frontline_idx == 5:
                n_par = 2 + step_m
                edges = n_par * (1 << (n_par - 1))
                l_bound = n_par * n_par
                _assert_not_leaked(edges, body, k_param)
                _assert_not_leaked(l_bound, body, k_param)
            elif frontline_idx == 6:
                n_mod = 2 + step_m
                wt = sum(_math.comb(n_mod, c_k) for c_k in range(0, n_mod + 1, 3))
                _assert_not_leaked(wt, body, k_param)
            else:
                n_hess = 2 + step_m
                hess_dim = n_hess * n_hess
                dc_lb = sp.Rational(hess_dim, 2)
                _assert_not_leaked(hess_dim, body, k_param)
                _assert_not_leaked(dc_lb, body, k_param)

    def test_05_adversary_review_records_critique_in_round(self) -> None:
        class _AdvMockModel:
            model_id = "moonshotai/kimi-k3.1-pro"
            family = "kimi_k3"
            max_context = 131072

            def __init__(self) -> None:
                self.calls = 0

            def health(self) -> dict:
                return {"ok": True, "total_models": 1}

            def generate(self, req: Request) -> tuple[Extracted, Usage]:
                self.calls += 1
                if "R:ADVERSARY" in (req.system or ""):
                    adv_txt = (
                        "VERDICT: PASS\n"
                        "CRITIQUE: Shannon counting 2^(2^4)=65536 respects Natural Proofs and NC-17."
                    )
                    return (
                        Extracted(status=ParseStatus.OK, raw=adv_txt, cleaned=adv_txt),
                        Usage(prompt_tokens=30, completion_tokens=20, served_model="moonshotai/kimi-k3.1-pro"),
                    )
                txt = (
                    "[CLAIM_ID]: PVSNP_M0_00_SHANNON_CIRCUIT_COUNTING_LOWER_BOUND\n"
                    "[STATEMENT]: Exact Boolean function count on 4 bits is 2^(2^4) = 65536.\n"
                    "[ARGUMENT]: By Shannon (1949) counting on 4 Boolean variables, 2^(16) = 65536.\n"
                    "[CONCLUSION]: \\boxed{65536}"
                )
                return (
                    Extracted(status=ParseStatus.OK, raw=txt, cleaned=txt),
                    Usage(prompt_tokens=50, completion_tokens=30, served_model="moonshotai/kimi-k3.1-pro"),
                )

        m = _AdvMockModel()
        out = run_pvsnp_soak(
            duration_minutes=1,
            max_rounds=1,
            db_path=self.db_path,
            model_override=m,
            reports_dir=self.tmp_path / "r_adv",
            kb_path=self.tmp_path / "kb_adv.json",
            dynamic_path=self.tmp_path / "dyn_adv.json",
            enable_adversary_review=True,
        )
        self.assertEqual(m.calls, 2)
        crit = out["rounds"][0].get("adversary_critique")
        self.assertIsNotNone(crit)
        self.assertEqual(crit["verdict"], "PASS")
        self.assertIn("Shannon counting", crit["summary"])
        self.assertEqual(crit["tokens"], 50)


if __name__ == "__main__":
    unittest.main()
