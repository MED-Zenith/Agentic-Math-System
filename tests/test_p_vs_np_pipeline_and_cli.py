"""
tests/test_p_vs_np_pipeline_and_cli.py — End-to-End Pipeline, CASOracle, ToolExecutor,
Agents, AgentLoop, CLI, and P vs NP Soak Tests.
"""
from __future__ import annotations

import json
import random
import tempfile
import unittest
from pathlib import Path

from reinmann.agents.experimentalist.agent import Experimentalist
from reinmann.agents.mathematician.agent import Mathematician
from reinmann.cli import main as cli_main
from reinmann.core.response import Extracted, ParseStatus
from reinmann.curriculum.milestones import synthesize_dynamic_conjecture_via_llm
from reinmann.graph.research_graph import ResearchGraph
from reinmann.llm.base import Usage
from reinmann.llm.schemas.math_probe_v1 import ToolRequest
from reinmann.memory.discovery_journal import DiscoveryJournal
from reinmann.memory.episode_store import EpisodeState, EpisodeStore
from reinmann.memory.gap_tracker import GapTracker
from reinmann.orchestrator.agent_loop import AgentLoop, select_next_milestone
from reinmann.tools.tool_executor import ToolExecutor
from reinmann.verify.cas_oracle import CASOracle
from reinmann.verify.certificate import verify_certificate_integrity
from reinmann.verify.lean_scaffold import LEAN_P_VS_NP_SCAFFOLD
from scripts.run_p_vs_np_soak import run_pvsnp_soak


class TestPvsNPPipelineAndCLI(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.db_path = self.tmp_path / "test_pvsnp.db"

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_01_cas_oracle_canonical_p_vs_np_verifiers(self) -> None:
        from reinmann.catalog.lemma_catalog import LemmaCatalog
        LemmaCatalog(db_path=self.db_path)
        oracle = CASOracle(precision_dps=35, db_path=self.db_path)

        for fn in (
            lambda: oracle.verify_canonical_p_vs_np_circuit_bound("PARITY", 4),
            lambda: oracle.verify_canonical_permanent_hessian_bound(3),
            lambda: oracle.verify_canonical_resolution_php_unsat(3, 2),
            lambda: oracle.verify_canonical_huang_sensitivity_bound(4),
            lambda: oracle.verify_canonical_shannon_circuit_counting_bound(4, 2),
            lambda: oracle.verify_canonical_cook_levin_3sat_gadget(),
            lambda: oracle.verify_canonical_complexity_barrier_theorem(),
            lambda: oracle.verify_canonical_razborov_sunflower_bound(3, 3),
        ):
            v = fn()
            self.assertTrue(v.verified, v.details)
            self.assertEqual(v.status, "ORACLE_VERIFIED")
            self.assertIsNotNone(v.artifact_hash)

    def test_02_cas_oracle_all_12_pvsnp_novel_seeds(self) -> None:
        from reinmann.catalog.lemma_catalog import LemmaCatalog
        LemmaCatalog(db_path=self.db_path)
        oracle = CASOracle(precision_dps=35, db_path=self.db_path)

        cases = [
            ("PVSNP_DISC_01_FOURIER_SPECTRUM_MAJ3_AND_MOD3", "I=3/2, Stab=13/32"),
            ("PVSNP_DISC_02_PERMANENT_3X3_HESSIAN_RANK_LOWER_BOUND", "rank(H)=8, tangent=6"),
            ("PVSNP_DISC_03_KARCHMER_WIGDERSON_RAZBOROV_RANK_PARITY4", "rank=5, L>=16"),
            ("PVSNP_DISC_04_HUANG_HYPERCUBE_SIGNED_ADJACENCY_SPECTRUM", "Tr=256, eig>=2"),
            ("PVSNP_DISC_05_HASTAD_SWITCHING_LEMMA_RESTRICTION_PROBABILITY", "43/81, 79/243"),
            ("PVSNP_DISC_06_SUNFLOWER_ERDOS_RADO_EXACT_THRESHOLD", "49, 385"),
            ("PVSNP_DISC_07_RYSER_PERMANENT_INCLUSION_EXCLUSION_OPERATIONS", "126, 0, 124, 480"),
            ("PVSNP_DISC_08_RESOLUTION_WIDTH_SIZE_PIGEONHOLE_PHP3_4", "N=12, C=22, W=3"),
            ("PVSNP_ATTACK_01_POLYNOMIAL_THRESHOLD_DEGREE_TRIBES_2_2", "deg=4, s=2, 7/16"),
            ("PVSNP_ATTACK_02_ALGEBRAIC_IMMUNE_SYMMETRIC_DEGREE_MOD3_4", "weight=5, deg_F2=4"),
            ("PVSNP_ATTACK_03_COMMUNICATION_RANK_DISJOINTNESS_DISJ3", "det=1, rank=8, CC=3"),
            ("PVSNP_ATTACK_04_NATURAL_PROOFS_LARGENESS_VS_CIRCUIT_COUNT_N4", "65536, 4096"),
        ]
        for cid, boxed in cases:
            with self.subTest(cid=cid):
                v = oracle.verify_novel_or_dynamic_claim(cid, boxed, boxed)
                self.assertTrue(v.verified, f"{cid}: {v.engine_1_verdict}")
                self.assertEqual(v.status, "ORACLE_VERIFIED")

    def test_03_tool_executor_p_vs_np_and_real_lean4(self) -> None:
        executor = ToolExecutor()
        for engine, task, args in (
            ("p_vs_np_oracle", "boolean_fourier", {"func_spec": "MAJ", "n_vars": 3}),
            ("p_vs_np_oracle", "kw_communication", {"func_spec": "DISJ_3", "n_vars": 3}),
            ("p_vs_np_oracle", "permanent_hessian", {"dim": 3}),
            ("p_vs_np_oracle", "sat_resolution", {"instance": "PHP_2_3"}),
            ("p_vs_np_oracle", "shannon_counting", {"n_vars": 4, "max_gates": 2}),
            ("p_vs_np_oracle", "huang_sensitivity", {"n_vars": 4}),
            ("sympy", "permanent_hessian", {"dim": 3}),
            ("lean4", "verify_code", {"code": LEAN_P_VS_NP_SCAFFOLD}),
        ):
            with self.subTest(engine=engine, task=task):
                res = executor.execute(
                    ToolRequest(
                        engine=engine,
                        task=task,
                        args=args,
                        expected_artifact_type="CERTIFICATE",
                    ),
                    statement_context=f"Test {engine}:{task}",
                )
                self.assertTrue(res.success, res.error_message)
                self.assertIsNotNone(res.certificate)
                valid, reason = verify_certificate_integrity(res.certificate)
                self.assertTrue(valid, reason)

    def test_04_mathematician_to_experimentalist_pipeline(self) -> None:
        math_agent = Mathematician()
        exp_agent = Experimentalist()

        req1 = math_agent.request_circuit_complexity_inventory("PARITY", 4)
        ev1 = exp_agent.execute_experiment(req1)
        self.assertFalse(ev1.payload["certified_proof"])
        self.assertEqual(ev1.payload["result"]["parseval_residual"], 0)
        self.assertTrue(ev1.payload["result"]["huang_inequality_holds"])

        req2 = math_agent.request_sat_resolution_audit("PHP_2_3")
        ev2 = exp_agent.execute_experiment(req2)
        self.assertFalse(ev2.payload["certified_proof"])
        self.assertTrue(ev2.payload["result"]["resolution_refuted"])

        with self.assertRaises(PermissionError):
            exp_agent.execute_experiment(
                caller="R:FORMATTER",
                task_type="certified_circuit_analysis",
                params={"func_spec": "PARITY", "n_vars": 4},
            )

    def test_05_cli_p_vs_np_commands(self) -> None:
        self.assertEqual(cli_main(["analyze-circuit", "--func", "PARITY", "--n-vars", "4", "--json"]), 0)
        self.assertEqual(cli_main(["certify-permanent", "--dim", "3", "--json"]), 0)
        pilot_db = self.tmp_path / "cli_pvsnp_pilot.db"
        self.assertEqual(
            cli_main(["run-pvsnp-pilot", "--func", "PARITY", "--n-vars", "4", "--db", str(pilot_db)]),
            0,
        )

    def test_06_agent_loop_and_domain_selection_and_soak(self) -> None:
        pg = ResearchGraph()
        gt = GapTracker(db_path=self.db_path)
        selected = select_next_milestone(pg, gap_tracker=gt, rng=random.Random(42), domain="p_vs_np")
        self.assertTrue(
            selected.get("domain") == "p_vs_np" or str(selected.get("id", "")).startswith("PVSNP_"),
            f"Expected p_vs_np milestone, got {selected.get('id')}",
        )

        loop = AgentLoop(
            episode_store=EpisodeStore(db_path=self.db_path),
            discovery_journal=DiscoveryJournal(db_path=self.db_path),
            gap_tracker=gt,
            domain="p_vs_np",
        )
        valid_probe = {
            "episode_id": "EP_PVSNP_01",
            "role": "R:MATHEMATICIAN",
            "scratchpad": "Evaluate PARITY_4 Fourier spectrum and Smolensky F_3 degree.",
            "claims": [
                {
                    "claim_id": "CLM_PVSNP_PARITY4",
                    "type": "LEMMA",
                    "statement": "PARITY_4 on {0,1}^4 has Parseval energy 1 and exact F_3 degree 4.",
                    "definition_hash": "a" * 64,
                    "assumptions": [],
                    "formal_intent": "Boolean Fourier & Smolensky F_3 check",
                    "tool_requests": [
                        {
                            "engine": "p_vs_np_oracle",
                            "task": "boolean_fourier",
                            "args": {"func_spec": "PARITY", "n_vars": 4},
                            "expected_artifact_type": "SYMBOLIC_CERTIFICATE",
                        }
                    ],
                }
            ],
            "self_check": {
                "implicit_rh_detected": False,
                "circular_dependency_detected": False,
                "required_lemmas": [],
                "definition_hash_stable": True,
            },
        }
        res = loop.run_episode(
            episode_id="EP_PVSNP_01",
            target_hypothesis="Verify Smolensky F_3 degree of PARITY_4",
            llm_generator=lambda p, c: json.dumps(valid_probe),
        )
        self.assertEqual(res.final_state, EpisodeState.COMPLETED)
        self.assertIn("CLM_PVSNP_PARITY4", res.promoted_claims)

        # Mock soak run over 2 rounds using isolated temp DB and reports dir
        class _MockModel:
            model_id = "mock-pvsnp-model"
            family = "mock"
            max_context = 16384
            def health(self):
                return {"ok": True, "total_models": 1}
            def generate(self, req):
                import re
                m = re.search(r"\[CLAIM_ID\]:\s*([^\s<]+)", getattr(req, "system", ""))
                cid = m.group(1) if m else "PVSNP_M0_00_SHANNON_CIRCUIT_COUNTING_LOWER_BOUND"
                txt = (
                    f"[CLAIM_ID]: {cid}\n"
                    "[STATEMENT]: Exact Boolean circuit counting yields 2^(2^n) = 65536 for n=4, "
                    "and Boolean size lower bounds follow Fan-in-2 Shannon counting.\n"
                    "[ARGUMENT]: By Shannon (1949) counting on Fan-in-2 Boolean circuits over {0,1}^4, "
                    "there are 2^16 = 65536 Boolean functions.\n"
                    "[CONCLUSION]: \\boxed{65536}"
                )
                return (
                    Extracted(status=ParseStatus.OK, raw=txt, cleaned=txt),
                    Usage(prompt_tokens=100, completion_tokens=50),
                )

        soak_db = self.tmp_path / "soak_pvsnp.db"
        soak_reports = self.tmp_path / "reports"
        soak_out = run_pvsnp_soak(
            duration_minutes=1,
            max_rounds=2,
            db_path=soak_db,
            model_override=_MockModel(),
            reports_dir=soak_reports,
        )
        self.assertEqual(soak_out["status"], "COMPLETED")
        self.assertEqual(soak_out["completed_rounds"], 2)
        self.assertEqual(soak_out["format_rejection_rate_pct"], 0.0)
        self.assertTrue(soak_out["negative_controls_telemetry"]["all_defenses_intact"])
        self.assertTrue((soak_reports / "p_vs_np_soak_report.json").exists())

    def test_07_openrouter_free_only_guard_and_manifest_audit(self) -> None:
        from reinmann.llm.base import Request
        from reinmann.llm.providers.openrouter import OpenRouterModel, is_free_openrouter_model
        from reinmann.llm.registry import Registry

        for paid_id in ("moonshotai/kimi-k3", "openai/gpt-4o", "anthropic/claude-sonnet-4"):
            with self.assertRaises(ValueError):
                OpenRouterModel(model_id=paid_id)

        for free_id in ("baidu/ernie-5.5-flash-preview:free", "nvidia/nemotron-3-ultra-550b-a55b:free", "openrouter/free"):
            self.assertTrue(is_free_openrouter_model(free_id))
            m = OpenRouterModel(model_id=free_id)
            self.assertEqual(m.model_id, free_id)

        reg = Registry()
        active_or = [
            s for s in reg.active_slots()
            if str(s.get("provider", "")).lower() in ("openrouter", "open_router")
        ]
        self.assertGreaterEqual(len(active_or), 5)
        for s in active_or:
            served = str(s.get("served_name") or "")
            self.assertTrue(
                is_free_openrouter_model(served),
                f"Active OpenRouter slot {s.get('id')} uses non-free model {served}",
            )

        # Verify empty-thinking length retry upgrades enable_thinking=False and grows budget
        m = OpenRouterModel(model_id="baidu/ernie-5.5-flash-preview:free")
        seen_calls: list[tuple[int, object]] = []

        def _fake_once(req: Request):
            seen_calls.append((req.num_predict, req.enable_thinking))
            if len(seen_calls) == 1:
                return (
                    Extracted(
                        status=ParseStatus.PARSE_ERROR,
                        raw="<think>thinking only</think>",
                        cleaned="",
                        thinking="thinking only",
                        finish_reason="length",
                    ),
                    Usage(prompt_tokens=10, completion_tokens=512),
                )
            return (
                Extracted(
                    status=ParseStatus.OK,
                    raw="[CONCLUSION]: \\boxed{65536}",
                    cleaned="[CONCLUSION]: \\boxed{65536}",
                    finish_reason="stop",
                ),
                Usage(prompt_tokens=10, completion_tokens=64, served_model="baidu/ernie-5.5-flash-preview:free"),
            )

        m._generate_once = _fake_once  # type: ignore[method-assign]
        ex, usage = m.generate(Request(prompt="test", num_predict=1024))
        self.assertEqual(len(seen_calls), 2)
        self.assertEqual(seen_calls[1], (2048, False))
        self.assertEqual(ex.status, ParseStatus.OK)
        self.assertEqual(usage.completion_tokens, 576)
        self.assertEqual(usage.served_model, "baidu/ernie-5.5-flash-preview:free")

    def test_08_soak_template_echo_and_openrouter_reasoning_downgrade(self):
        import importlib.util
        from pathlib import Path
        from types import SimpleNamespace
        from reinmann.llm.base import Request
        from reinmann.llm.providers.openrouter import OpenRouterModel
        from reinmann.verify.cas_oracle import CASOracle

        repo_root = Path(__file__).resolve().parents[1]
        soak_path = repo_root / "scripts" / "run_p_vs_np_soak.py"
        spec = importlib.util.spec_from_file_location("_soak_mod_test", soak_path)
        self.assertIsNotNone(spec)
        soak_mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
        spec.loader.exec_module(soak_mod)  # type: ignore[union-attr]

        # 1) _is_template_echo rejects placeholder tokens and echoed [CLAIM_ID] in [STATEMENT]
        self.assertTrue(
            soak_mod._is_template_echo(
                {
                    "statement": "[CLAIM_ID]: PVSNP_DISC_02",
                    "conclusion": "<result>",
                    "full_text": "",
                }
            )
        )
        self.assertTrue(
            soak_mod._is_template_echo(
                {
                    "statement": "Hessian rank bound",
                    "conclusion": "<result>",
                    "full_text": "rank(H) = 8",
                }
            )
        )
        self.assertFalse(
            soak_mod._is_template_echo(
                {
                    "statement": "The 9x9 Hessian of perm_3 at A has rank 8 and tangent rank 6.",
                    "conclusion": "8, 6",
                    "full_text": "det=0, rank(H)=8, tangent_rank=6",
                }
            )
        )

        # 2) _salvage_structured_draft rejects <result> echo, salvages KNOWN_THEOREM body, requires real boxed for OPEN
        echo_draft = (
            "[CLAIM_ID]: PVSNP_DISC_02\n"
            "[STATEMENT]: [CLAIM_ID]: PVSNP_DISC_02\n"
            "[ARGUMENT]:\n\n"
            "[CONCLUSION]: \\boxed{<result>}"
        )
        self.assertIsNone(
            soak_mod._salvage_structured_draft(
                echo_draft,
                "",
                {"id": "PVSNP_DISC_02", "title": "Permanent Hessian Rank", "expected_status": "OPEN"},
            )
        )

        milestone_topic = {
            "id": "PVSNP_M0_03_KARP_LIPTON_CONDITIONAL_PH_COLLAPSE",
            "title": "Karp-Lipton Conditional PH Collapse",
            "expected_status": "KNOWN_THEOREM",
        }
        milestone_body = (
            "If NP is contained in P/poly, then polynomial-size advice circuits solve SAT via self-reducibility, "
            "allowing Sigma_2^P alternation to guess and verify a winning SAT circuit so PH collapses to Sigma_2^P."
        )
        salvaged_ms = soak_mod._salvage_structured_draft(milestone_body, "", milestone_topic)
        self.assertIsNotNone(salvaged_ms)
        self.assertEqual(salvaged_ms["conclusion"], "THEOREM_VERIFIED")

        open_topic = {
            "id": "PVSNP_DISC_05",
            "title": "Hastad Switching Lemma 3^6 Enumeration",
            "expected_status": "OPEN",
        }
        self.assertIsNone(soak_mod._salvage_structured_draft(milestone_body, "", open_topic))
        salvaged_open = soak_mod._salvage_structured_draft(
            "Exhaustive 3^6 enumeration gives non-constant probability 43/81 and \\boxed{\\frac{43}{81}} with DT>=2 79/243.",
            "",
            open_topic,
            extra_text=echo_draft,
        )
        self.assertIsNotNone(salvaged_open)
        self.assertIn("43", salvaged_open["conclusion"])

        # 3) OpenRouterModel._generate_once tries reasoning.enabled=False on enable_thinking=False, downgrades on 400 mandatory
        seen_ebs: list[object] = []

        class _FakeCompletions:
            def create(self, **kwargs):
                eb = kwargs.get("extra_body")
                seen_ebs.append(eb)
                if eb == {"reasoning": {"enabled": False}}:
                    raise RuntimeError(
                        "Error code: 400 - {'error': {'message': 'Reasoning is mandatory for this endpoint'}}"
                    )
                return SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            message=SimpleNamespace(content="[CONCLUSION]: \\boxed{65536}", reasoning=""),
                            finish_reason="stop",
                        )
                    ],
                    usage=SimpleNamespace(prompt_tokens=12, completion_tokens=18),
                    model="baidu/ernie-5.5-flash-preview:free",
                )

        m = OpenRouterModel(model_id="baidu/ernie-5.5-flash-preview:free")
        m._get_client = lambda: SimpleNamespace(chat=SimpleNamespace(completions=_FakeCompletions()))  # type: ignore[method-assign]
        ex, usage = m.generate(Request(prompt="format", enable_thinking=False, num_predict=1024))
        self.assertEqual(seen_ebs, [{"reasoning": {"enabled": False}}, {"reasoning": {"effort": "low"}}])
        self.assertEqual(ex.finish_reason, "stop")
        self.assertEqual(ex.thinking, "")
        self.assertIn("\\boxed{65536}", ex.content)
        self.assertEqual(usage.completion_tokens, 18)

        # 4) CASOracle.verify_novel_or_dynamic_claim matches combined derived values when boxed is truncated
        ov = CASOracle().verify_novel_or_dynamic_claim(
            "PVSNP_DISC_05_TEST",
            "",
            "Among 729 restrictions, P(non-constant) = 43/81 and P(DT >= 2) = 79/243.",
        )
        self.assertTrue(ov.verified)
        self.assertIn("43/81", ov.enclosure_str)
        self.assertIn("79/243", ov.enclosure_str)

    def test_09_post_6h_soak_ast_guard_openrouter_cache_and_scheduler(self):
        import importlib.util
        from pathlib import Path
        from types import SimpleNamespace
        from reinmann.llm.base import Request
        from reinmann.llm.providers.openrouter import OpenRouterModel
        from reinmann.verify.cas_oracle import CASOracle, audit_verification_code

        # 1) OpenRouterModel caches _no_think_rejected per instance so 2nd call skips 400 round-trip
        seen_ebs: list[object] = []

        class _CachingCompletions:
            def create(self, **kwargs):
                eb = kwargs.get("extra_body")
                seen_ebs.append(eb)
                if eb == {"reasoning": {"enabled": False}}:
                    raise RuntimeError(
                        "Error code: 400 - {'error': {'message': 'Reasoning is mandatory for this endpoint'}}"
                    )
                return SimpleNamespace(
                    choices=[
                        SimpleNamespace(
                            message=SimpleNamespace(content="[CONCLUSION]: \\boxed{49}", reasoning=""),
                            finish_reason="stop",
                        )
                    ],
                    usage=SimpleNamespace(prompt_tokens=10, completion_tokens=12),
                    model="baidu/ernie-5.5-flash-preview:free",
                )

        cached_model = OpenRouterModel(model_id="baidu/ernie-5.5-flash-preview:free")
        cached_model._get_client = lambda: SimpleNamespace(chat=SimpleNamespace(completions=_CachingCompletions()))  # type: ignore[method-assign]
        cached_model.generate(Request(prompt="p1", enable_thinking=False, num_predict=1024))
        cached_model.generate(Request(prompt="p2", enable_thinking=False, num_predict=1024))
        self.assertEqual(
            seen_ebs,
            [
                {"reasoning": {"enabled": False}},
                {"reasoning": {"effort": "low"}},
                {"reasoning": {"effort": "low"}},
            ],
        )

        # 2) VerificationASTGuard + CASOracle sandbox accept discrete/helper/assert/itertools/kronecker proofs
        orc = CASOracle()
        discrete_code = """
[VERIFICATION_CODE]:
```python
import sympy as sp
from itertools import combinations
from sympy.matrices.kronecker import kronecker_product

pigeons, holes = 4, 3
C = pigeons + holes * sp.binomial(pigeons, 2)
thr = sp.factorial(3) * (2 ** 3) + 1
pairs = list(combinations(range(pigeons), 2))
A = sp.Matrix([[1, 1], [1, 0]])
D2 = A.kron(A)
D2_k = kronecker_product(A, A)
assert D2 == D2_k and len(pairs) == 6
RESULT_VALUE = (int(C), int(thr), int(D2.det()))
assert RESULT_VALUE == (22, 49, 1)
VERIFIED = True
```
"""
        ok_d, msg_d = orc._execute_verification_sandbox(discrete_code)
        self.assertTrue(ok_d, msg_d)

        helper_code = """
[VERIFICATION_CODE]:
```python
import sympy as sp

def huang(n):
    if n == 1:
        return sp.Matrix([[0, 1], [1, 0]])
    A = huang(n - 1)
    I = sp.eye(2 ** (n - 1))
    return A.row_join(I).col_join(I.row_join(-A))

A3 = huang(3)
tr4 = (A3 ** 4).trace()
eigs = A3.eigenvals()
RESULT_VALUE = int(tr4)
VERIFIED = bool(tr4 == 72 and len(eigs) == 2)
```
"""
        ok_h, msg_h = orc._execute_verification_sandbox(helper_code)
        self.assertTrue(ok_h, msg_h)

        # Still rejects real reward hacking (no CAS assert) and trivial pure-Python arithmetic
        rh_ok, rh_msg = audit_verification_code(
            "import sympy as sp\nx = sp.Symbol('x')\ny = sp.simplify(x + x)\nRESULT_VALUE = 5\nVERIFIED = True\n"
        )
        self.assertFalse(rh_ok)
        self.assertIn("REJECT_REWARD_HACKING", rh_msg)

        triv_ok, triv_msg = audit_verification_code("x = 2 + 2\nVERIFIED = (x == 4)\n")
        self.assertFalse(triv_ok)
        self.assertIn("REJECT_TRIVIAL_ARITHMETIC", triv_msg)

        # 3) _is_template_echo does not misclassify empty conclusion, and CoT-prefixed milestone salvages cleanly
        repo_root = Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location("_soak_mod_test9", repo_root / "scripts" / "run_p_vs_np_soak.py")
        self.assertIsNotNone(spec)
        soak_mod = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
        spec.loader.exec_module(soak_mod)  # type: ignore[union-attr]

        self.assertFalse(
            soak_mod._is_template_echo(
                {"statement": "Valid proposition", "conclusion": "", "full_text": "proof steps"}
            )
        )
        cot_plus_proof = (
            "We need to prove Mignon-Ressayre permanent Hessian bound.\n"
            "For any 3x3 matrix with perm_3(A)=0, the 9x9 Hessian satisfies rank_Q(H) = 8 and tangent rank 6 on ker grad perm_3(A).\n"
            "Hence determinant lower bounds require quadratic dimension blowup."
        )
        ms_topic = {
            "id": "PVSNP_M2_01_MIGNON_RESSAYRE_PERMANENT_HESSIAN_RANK",
            "title": "Mignon-Ressayre Permanent Hessian Rank",
            "expected_status": "KNOWN_THEOREM",
        }
        salvaged = soak_mod._salvage_structured_draft("", cot_plus_proof, ms_topic)
        self.assertIsNotNone(salvaged)
        self.assertEqual(salvaged["conclusion"], "THEOREM_VERIFIED")
        self.assertIn("Mignon-Ressayre", salvaged["statement"])


if __name__ == "__main__":
    unittest.main()
