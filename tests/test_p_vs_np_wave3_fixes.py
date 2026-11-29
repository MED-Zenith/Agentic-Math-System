"""
tests/test_p_vs_np_wave3_fixes.py — Regression Tests for Wave 3 Bug Fixes (from Soak Cycle 2 Audit).
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from reinmann.core.response import Extracted, ParseStatus
from reinmann.graph.firewall import VerificationFirewall
from reinmann.graph.model import EulerProductOutsideDomainError
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.speculation_graph import SpeculationGraph
from reinmann.llm.base import Usage
from reinmann.verify.cas_oracle import CASOracle, audit_verification_code
from scripts.audit_pvsnp_soak import audit_pvsnp_soak
from scripts.run_p_vs_np_soak import run_pvsnp_soak


class TestPvsNPWave3Fixes(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp_dir.name)
        self.db_path = self.tmp_path / "wave3.db"

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_01_firewall_nc11_unicode_product_allows_permanent_blocks_prime_euler(self) -> None:
        fw = VerificationFirewall(SpeculationGraph(), ResearchGraph())
        # Permanent formula containing Unicode product over matrix entries (must NOT trigger NC-11)
        perm_text = (
            "The permanent of X is perm_3(X) = sum_{sigma in S_3} ∏_{i=1}^3 X_{i, sigma(i)}, "
            "whose Hessian at A has rank 8 and tangent rank 6."
        )
        fw.verify_negative_controls(perm_text, claim_type="OPEN")

        # Genuine Unicode prime Euler product without Re(s) > 1 MUST still trigger NC-11
        zeta_bad = "We analytic-continue ζ(s) = ∏_p (1 - p^{-s})^{-1} directly inside 0 < Re(s) < 1."
        with self.assertRaises(EulerProductOutsideDomainError):
            fw.verify_negative_controls(zeta_bad, claim_type="OPEN")

        zeta_unbounded = "Consider the product ζ(s) = ∏_{p} (1 - p^{-s})^{-1} everywhere."
        with self.assertRaises(EulerProductOutsideDomainError):
            fw.verify_negative_controls(zeta_unbounded, claim_type="OPEN")

        # Bounded Re(s) > 1 is allowed
        zeta_ok = "For Re(s) > 1, ζ(s) = ∏_p (1 - p^{-s})^{-1} converges absolutely."
        fw.verify_negative_controls(zeta_ok, claim_type="KNOWN_THEOREM")

    def test_02_ast_guard_allows_combinatorial_rational_rejects_trivial_rational(self) -> None:
        # Cycle 2 Round 48 genuine SymPy combinatorial script using itertools.product + sp.Rational
        r48_code = (
            "import sympy as sp\n"
            "from itertools import product\n"
            "n = 3\n"
            "X = [x for x in product([0, 1], repeat=n) if sum(x) % 2 == 0]\n"
            "Y = [y for y in product([0, 1], repeat=n) if sum(y) % 2 == 1]\n"
            "E = [(x, y) for x in X for y in Y if sum(a != b for a, b in zip(x, y)) == 1]\n"
            "edges = len(E)\n"
            "khrapchenko_bound = sp.Rational(edges**2, len(X) * len(Y))\n"
            "RESULT_VALUE = (edges, khrapchenko_bound)\n"
            "VERIFIED = bool(edges == 12 and khrapchenko_bound == 9 and len(X) == 4 and len(Y) == 4)\n"
        )
        ok_r48, msg_r48 = audit_verification_code(r48_code)
        self.assertTrue(ok_r48, msg_r48)

        # End-to-end CASOracle check on PARITY_3 dynamic synthesis
        full_r48 = (
            "[ARGUMENT]: |X|=|Y|=4, degree 3, so |E|=12 and Khrapchenko bound = 9.\n"
            f"[VERIFICATION_CODE]:\n```python\n{r48_code}```\n"
            "[CONCLUSION]: \\boxed{|E|=12, L >= 9}"
        )
        ov = CASOracle().verify_novel_or_dynamic_claim(
            "PVSNP_DISC_18_DYNAMIC_SYNTHESIS",
            "|E|=12, L >= 9",
            full_r48,
            topic_text="Khrapchenko Formula Lower Bound & KW Edges for PARITY_3 (k=6)",
        )
        self.assertTrue(ov.verified, ov.engine_1_verdict)

        # Trivial non-loop sp.Rational arithmetic MUST still be rejected
        triv_code = "import sympy as sp\nx = sp.Rational(2, 3)\nRESULT_VALUE = x\nVERIFIED = bool(x == sp.Rational(2, 3))\n"
        ok_triv, msg_triv = audit_verification_code(triv_code)
        self.assertFalse(ok_triv)
        self.assertIn("REJECT_TRIVIAL_ARITHMETIC", msg_triv)

        # Sandbox permits read-only bit helpers bin() and format() in Boolean verification scripts
        bin_body = (
            "[VERIFICATION_CODE]:\n```python\nimport sympy as sp\n"
            "X = [tuple(int(b) for b in format(i, '03b')) for i in range(8) if bin(i).count('1') % 2 == 0]\n"
            "M = sp.ones(len(X), len(X)) - sp.eye(len(X))\n"
            "RESULT_VALUE = int(M.rank())\n"
            "VERIFIED = bool(len(X) == 4 and RESULT_VALUE == 4)\n```\n"
        )
        ok_bin, msg_bin = CASOracle()._execute_verification_sandbox(bin_body)
        self.assertTrue(ok_bin, msg_bin)

    def test_03_soak_recovers_from_empty_output_after_think(self) -> None:
        class _ThinkExhaustThenRecoverModel:
            model_id = "or-ernie-5.5-flash-free"
            family = "openrouter"
            max_context = 16384

            def __init__(self) -> None:
                self.calls = 0

            def health(self):
                return {"ok": True, "total_models": 1}

            def generate(self, req):
                self.calls += 1
                if self.calls <= 2:
                    # Both Pass 1 and Pass 2 Formatter exhaust budget inside <think>
                    raw = "<think>Long reasoning scratchpad overflowing without emitting content.</think>"
                    return (
                        Extracted(status=ParseStatus.OK, raw=raw, cleaned="", thinking=raw),
                        Usage(20, 100, served_model="baidu/ernie-5.5-flash-preview:free"),
                    )
                # Concise recovery retry succeeds
                ok_txt = (
                    "[CLAIM_ID]: PVSNP_M0_00_SHANNON_CIRCUIT_COUNTING_LOWER_BOUND\n"
                    "[STATEMENT]: For n=4 variables and gate cap s=2, there are 2^{16} = 65536 Boolean functions, far exceeding all size-2 circuits.\n"
                    "[ARGUMENT]: Every Boolean function on 4 variables has 2^4=16 truth-table entries, yielding 2^{16} = 65536 total functions, while Shannon counting of s<=2 fan-in-2 circuits covers strictly fewer functions.\n"
                    "[CONCLUSION]: \\boxed{65536}"
                )
                return (
                    Extracted(status=ParseStatus.OK, raw=ok_txt, cleaned=ok_txt),
                    Usage(25, 60, served_model="baidu/ernie-5.5-flash-preview:free"),
                )

        rdir = self.tmp_path / "r_rec"
        kb_p = self.tmp_path / "kb_rec.json"
        dyn_p = self.tmp_path / "dyn_rec.json"
        m = _ThinkExhaustThenRecoverModel()
        out = run_pvsnp_soak(
            duration_minutes=1,
            max_rounds=1,
            db_path=self.db_path,
            model_override=m,
            reports_dir=rdir,
            kb_path=kb_p,
            dynamic_path=dyn_p,
        )
        self.assertEqual(m.calls, 3)
        self.assertEqual(out["rounds"][0]["adversary_verdict"], "ORACLE_VERIFIED")
        self.assertEqual(out["format_rejected_count"], 0)
        audit = audit_pvsnp_soak(rdir, self.db_path, kb_path=kb_p)
        self.assertEqual(audit["suspect_verified_count"], 0)
        self.assertTrue(audit["zero_cost_intact"])

    def test_04_seed_pvsnp_claims_seeds_canonical_citation_first(self) -> None:
        from reinmann.catalog.lemma_catalog import LemmaCatalog
        from scripts.run_p_vs_np_soak import _seed_pvsnp_claims

        cat = LemmaCatalog(db_path=self.db_path)
        _seed_pvsnp_claims(
            cat,
            [
                {
                    "id": "PVSNP_TEST_SEED_1",
                    "target_statement": "Test seed statement for canonical citation FK.",
                    "convention_id": "KARCHMER_WIGDERSON_COMMUNICATION",
                    "citation_ids": ["KARCHMER_WIGDERSON_1990"],
                    "expected_status": "OPEN",
                }
            ],
        )
        with cat._connect() as conn:
            row = conn.execute("SELECT citation_id FROM citations WHERE citation_id = 'CANONICAL'").fetchone()
            self.assertIsNotNone(row)

    def test_05_legacy_db_without_deductive_gap_in_check_accepts_barrier_rejection(self) -> None:
        import sqlite3
        from reinmann.catalog.lemma_catalog import LemmaCatalog

        legacy_db = self.tmp_path / "legacy_v11_check.db"
        cat = LemmaCatalog(db_path=legacy_db)
        # Simulate legacy attempts table where CHECK allows only the 3 original refutation_kind values
        with cat._connect() as conn:
            conn.execute("DROP TABLE attempts;")
            conn.execute("""
                CREATE TABLE attempts (
                    attempt_id TEXT PRIMARY KEY,
                    claim_id TEXT NOT NULL REFERENCES claims(claim_id) ON DELETE RESTRICT,
                    run_id TEXT NOT NULL,
                    round_idx INTEGER NOT NULL,
                    attempt_status TEXT NOT NULL,
                    verification_scope TEXT NOT NULL,
                    oracle_artifact_hash TEXT,
                    lean4_proof_hash TEXT,
                    refutation_reason TEXT,
                    refutation_kind TEXT CHECK(refutation_kind IS NULL OR refutation_kind IN (
                        'COUNTEREXAMPLE_WITNESS', 'PDE_COLLISION_WITNESS', 'ANALYTIC_OBSTRUCTION'
                    )),
                    derivation_text TEXT NOT NULL,
                    timestamp REAL NOT NULL
                );
            """)
            conn.commit()
        rec = cat.register(
            lemma_id="L_LEGACY_BARRIER_R01",
            statement="Pure diagonalization barrier test claim",
            status="OPEN",
            claim_status="OPEN",
            attempt_status="REFUTED",
            run_id="R_LEG",
            refutation_reason="NC-17 barrier violation",
            refutation_kind="DEDUCTIVE_GAP",
        )
        self.assertIsNotNone(rec)
        with cat._connect() as conn:
            rk = conn.execute("SELECT refutation_kind FROM attempts WHERE attempt_id = 'ATTEMPT_L_LEGACY_BARRIER_R01'").fetchone()[0]
            self.assertEqual(rk, "ANALYTIC_OBSTRUCTION")


if __name__ == "__main__":
    unittest.main()
