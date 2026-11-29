"""
scripts/export_qwen35_slm_dataset.py — Exports REINMANN Catalog Telemetry into Qwen 3.5 4B Training Dataset

Generates high-quality JSONL dataset for fine-tuning Qwen 3.5 4B as a specialized SLM:
1. Role A: Pass 2 Formatter (Transforms raw thoughts into strict REINMANN schema).
2. Role B: Skeptic Triage Linter (Identifies sign errors, circularity, invalid PDEs, and Euler defects).
3. Role C: Certificate & Obligation Validator.
"""
from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "knowledge_catalog.db"
OUTPUT_FILE = ROOT / "data" / "reinmann_slm_qwen35_phase3.jsonl"

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("export_qwen35")


def export_dataset():
    if not DB_PATH.exists():
        raise FileNotFoundError(f"Database not found at {DB_PATH}")

    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row

    samples: List[Dict[str, Any]] = []

    # 1. Export Verified Attempts -> Formatter Training (SFT)
    cur = conn.cursor()
    verified_rows = cur.execute(
        """
        SELECT a.attempt_id, a.claim_id, a.attempt_status, a.verification_scope, 
               a.derivation_text, c.canonical_statement, c.convention_id
        FROM attempts a
        JOIN claims c ON a.claim_id = c.claim_id
        WHERE a.attempt_status IN ('ORACLE_VERIFIED', 'INTERVAL_CERTIFIED', 'LITERATURE_CONSISTENT')
          AND length(a.derivation_text) > 40
        """
    ).fetchall()

    logger.info("Found %d verified attempts for Formatter SFT training", len(verified_rows))
    for row in verified_rows:
        claim_id = row["claim_id"]
        stmt = row["canonical_statement"]
        derivation = row["derivation_text"]
        convention = row["convention_id"]
        status = row["attempt_status"]

        user_prompt = (
            f"You are the REINMANN Formatter Agent (Pass 2). Format the following mathematical finding into "
            f"the canonical REINMANN specification under convention '{convention}'.\n\n"
            f"Target Claim ID: {claim_id}\n"
            f"Informal Content:\n{derivation[:600]}"
        )

        formatted_assistant = (
            f"<think>\n"
            f"Target claim {claim_id} under convention {convention}. "
            f"Extract canonical statement, mathematical derivation, and certified status.\n"
            f"</think>\n"
            f"[CLAIM_ID]: {claim_id}\n"
            f"[CONVENTION]: {convention}\n"
            f"[STATEMENT]: {stmt}\n"
            f"[ARGUMENT]:\n{derivation}\n"
            f"[CONCLUSION]: {status}"
        )

        sample = {
            "messages": [
                {
                    "role": "system",
                    "content": "You are a specialized mathematical formatting agent for the REINMANN proof system. Ensure strict adherence to grammar and zero conversational leak.",
                },
                {"role": "user", "content": user_prompt},
                {"role": "assistant", "content": formatted_assistant},
            ],
            "metadata": {"type": "formatter_sft", "claim_id": claim_id, "status": status},
        }
        samples.append(sample)

    # 2. Export Refuted / Inconclusive Attempts -> Skeptic Triage (DPO / Fallacy Detection)
    refuted_rows = cur.execute(
        """
        SELECT a.attempt_id, a.claim_id, a.refutation_reason, a.refutation_kind,
               a.derivation_text, c.canonical_statement, c.convention_id
        FROM attempts a
        JOIN claims c ON a.claim_id = c.claim_id
        WHERE a.attempt_status = 'REVIEW_REJECTED'
          AND a.refutation_reason IS NOT NULL
          AND length(a.refutation_reason) > 20
        LIMIT 60
        """
    ).fetchall()

    logger.info("Found %d refuted attempts for Skeptic Triage training", len(refuted_rows))
    for row in refuted_rows:
        claim_id = row["claim_id"]
        stmt = row["canonical_statement"]
        reason = row["refutation_reason"]
        kind = row["refutation_kind"] or "LOGICAL_INSUFFICIENCY"

        user_prompt = (
            f"You are the REINMANN Skeptic Adversary Agent. Audit the proposed mathematical claim for logical defects, "
            f"unsupported bounds, implicit RH circularities, or sign errors.\n\n"
            f"Claim ID: {claim_id}\n"
            f"Proposed Statement: {stmt}\n"
            f"Derivation:\n{row['derivation_text'][:400]}"
        )

        assistant_critique = (
            f"<think>\n"
            f"Auditing claim {claim_id}. Checking against negative controls, circular assumptions, and PDE signs.\n"
            f"Detected flaw: {kind} -> {reason}\n"
            f"</think>\n"
            f"[AUDIT_RESULT]: REJECTED\n"
            f"[FALLACY_KIND]: {kind}\n"
            f"[CRITIQUE]: {reason}\n"
            f"[RECOMMENDATION]: Do not promote to Proof DAG. Quarantine or revise hypothesis."
        )

        sample = {
            "messages": [
                {
                    "role": "system",
                    "content": "You are a rigorous skeptic adversary for analytic number theory. Identify mathematical flaws and prevent unverified promotions.",
                },
                {"role": "user", "content": user_prompt},
                {"role": "assistant", "content": assistant_critique},
            ],
            "metadata": {"type": "skeptic_triage", "claim_id": claim_id, "fallacy": kind},
        }
        samples.append(sample)

    # 3. Add Domain-Specific Phase 3 Synthetic Pairs (de Bruijn-Newman & Euler Product)
    domain_pairs = [
        {
            "user": "Analyze whether the Davenport-Heilbronn function f(s) satisfies the Euler product condition.",
            "thought": "Evaluate multiplicativity a(mn) = a(m)a(n) for coprime pairs gcd(m,n)=1. Test gcd(2,3)=1: a(2)=cos theta, a(3)=cos theta => a(2)a(3)=cos^2 theta. But 2*3=6 = 1 mod 5 => a(6)=1. Difference is 1 - cos^2 theta = sin^2 theta > 0.",
            "response": (
                "[EULER_GATE_EVALUATION]:\n"
                "- Function: Davenport-Heilbronn L-function candidate f(s)\n"
                "- Multiplicativity Test Pair: m=2, n=3 with gcd(2,3) = 1\n"
                "- Coefficient Evaluation: a(2) = cos(theta), a(3) = cos(theta) => a(2)a(3) = cos^2(theta)\n"
                "- Composite Argument: a(6) = 1 since 6 = 1 (mod 5)\n"
                "- Defect: a(6) - a(2)a(3) = 1 - cos^2(theta) = sin^2(theta) > 0 for theta != 0 (mod pi)\n"
                "- Conclusion: Standalone Euler product FAILS on coprime pair. Counterexample to standard Euler product.\n"
                "- Guard: is_sufficient_for_rh = False."
            ),
        },
        {
            "user": "Verify whether P_t(x) = x^2 - (t - a)/2 satisfies the Rodgers-Tao Unit PDE.",
            "thought": "Compute partial_t P_t and partial_xx P_t. partial_t = -1/2, partial_xx = 2. partial_t + partial_xx = -1/2 + 2 = 3/2 != 0. So it fails Unit PDE.",
            "response": (
                "[PDE_CONVENTION_AUDIT]:\n"
                "- Polynomial Family: P_t(x) = x^2 - (t - a)/2\n"
                "- Target Equation: Rodgers-Tao Unit PDE (partial_t P_t + partial_xx P_t = 0)\n"
                "- Computation: partial_t P_t = -1/2; partial_xx P_t = 2\n"
                "- Residual: partial_t P_t + partial_xx P_t = 3/2 != 0\n"
                "- Verdict: REJECTED under RODGERS_TAO_UNIT_PDE convention.\n"
                "- Note: Strictly valid only under DE_BRUIJN_NEWMAN_QUARTER_PDE (partial_t + (1/4)*partial_xx = 0)."
            ),
        },
        {
            "user": "Does a certified real zero search of H_t(z) on z in [-100, 100] prove that Lambda <= t?",
            "thought": "Evaluate Astra R22 §5 epistemic invariant: finite interval root counting cannot certify global all-real-zeroes property without asymptotic tail bound for |z| > 100.",
            "response": (
                "[EPISTEMIC_FIREWALL_EVALUATION]:\n"
                "- Candidate Claim: Lambda <= t based on interval root search in [-100, 100]\n"
                "- Invariant Status: VIOLATION\n"
                "- Rationale: Isolating roots in a finite interval [-Z, Z] guarantees only that those specific roots are real. "
                "It does NOT preclude non-real zeros existing in the region |z| > Z without a proven global barrier.\n"
                "- Policy: is_certified_global_rh_bound MUST remain False. Epistemic scope is restricted to LOCAL_INTERVAL_SCAN."
            ),
        },
        {
            "user": "Explain Hardy's 1914 theorem and whether having infinitely many critical line zeros proves the Riemann Hypothesis.",
            "thought": "Evaluate Hardy's contradiction: first moment int_1^T Z(t) dt = o(T) contradicts constant sign because mean square int_1^T |Z(t)|^2 dt ~ T log T. But infinitely many zeros on Re(s)=1/2 does not preclude other zeros off the line.",
            "response": (
                "[HARDY_THEOREM_AUDIT]:\n"
                "- Theorem: Hardy (1914) — Infinitely many zeros on the critical line Re(s) = 1/2.\n"
                "- Asymptotic Argument: int_1^T Z(t) dt = O(T^{1/4}) = o(T), while mean square is Theta(T log T). "
                "Constant sign would force int_1^T |Z(t)| dt = o(T), contradicting Cauchy-Schwarz lower bound Omega(T / log T).\n"
                "- Epistemic Safeguard: Infinitely many zeros on Re(s) = 1/2 does NOT prove all zeros lie on the line.\n"
                "- Invariant: is_sufficient_for_rh = False. Pitfall PITFALL:BACKWARD_HEAT_COLLISION defended."
            ),
        },
        {
            "user": "What is the unconditional limit on the mollifier length parameter in the Levinson-Conrey method, and does 41.28% prove RH?",
            "thought": "In M(s) = sum_{n <= y} a_n n^{-s} with y = T^theta, off-diagonal terms unconditionally force theta < 1/2. 41.28% is Bui-Conrey-Young (2011). It does not prove RH.",
            "response": (
                "[MOLLIFIER_PROPORTION_AUDIT]:\n"
                "- Framework: Levinson-Conrey mollifier M(s) = sum_{n <= y} a_n n^{-s} with y = T^theta.\n"
                "- Unconditional Exponent Barrier: theta < 1/2 strictly required. Exceeding theta >= 1/2 requires unproved Elliott-Halberstam.\n"
                "- Proportion Barrier: Bui, Conrey, Young (2011) established N_0(T) >= 0.4128 N(T) unconditionally.\n"
                "- Epistemic Invariant: 41.28% zeros on the line is NOT sufficient for RH (requires 100%).\n"
                "- Pitfall Defense: PITFALL:UNCONDITIONAL_THETA_EXCEEDS_HALF is active. is_sufficient_for_rh = False."
            ),
        },
        {
            "user": "How does the Rodgers-Tao (2020) lower bound Lambda >= 0 interact with the Riemann Hypothesis?",
            "thought": "Rodgers-Tao proves Lambda >= 0 unconditionally. RH is equivalent to Lambda <= 0. Therefore, (Lambda >= 0) and (RH <=> Lambda <= 0) logically simplifies to (RH <=> Lambda == 0).",
            "response": (
                "[RODGERS_TAO_REDUCTION_AUDIT]:\n"
                "- Unconditional Theorem: Lambda >= 0 (Rodgers & Tao, 2020) under unit PDE convention.\n"
                "- RH Equivalence: RH is true if and only if Lambda <= 0 (Newman 1976).\n"
                "- Single-Point Reduction: (Lambda >= 0) AND (RH <=> Lambda <= 0) forces (RH <=> Lambda == 0).\n"
                "- Epistemic Guard: Knowing Lambda >= 0 does NOT prove RH; it proves that ANY proof of RH must establish Lambda = 0 exactly.\n"
                "- Invariant: is_sufficient_for_rh = False. Coulomb repulsion fallacy blocked."
            ),
        },
        {
            "user": "Analyze the Polymath 15 bound on Lambda and explain the monotonicity principle used.",
            "thought": "Polymath 15 proved Lambda <= 0.22. Newman's monotonicity states that forward heat flow preserves reality of roots for all t >= t_0 once real at t_0.",
            "response": (
                "[POLYMATH15_BOUND_AUDIT]:\n"
                "- Certified Bound: Lambda <= 0.22 (Polymath 15, 2019) under unit PDE convention.\n"
                "- Monotonicity Principle: By Newman (1976), if all roots of H_{t_0}(x) are real, all roots of H_t(x) remain real for all t >= t_0.\n"
                "- Combined Enclosure: With Rodgers-Tao, Lambda is rigorously trapped in [0, 0.22].\n"
                "- Epistemic Guard: Does NOT prove Lambda = 0. is_sufficient_for_rh = False."
            ),
        },
        {
            "user": "Explain Montgomery's pair correlation conjecture and its conditionality.",
            "thought": "Montgomery (1973) pair correlation converges to 1 - (sin(pi u)/(pi u))^2 under RH for test functions with Fourier support in (-1, 1). It is conditional on RH.",
            "response": (
                "[MONTGOMERY_GUE_AUDIT]:\n"
                "- Theorem: Montgomery Pair Correlation (1973) matches Dyson GUE random matrix statistics.\n"
                "- Support Limit: Provable domain for form factor F(alpha) is strictly bounded by |alpha| < 1 due to prime sum bounds.\n"
                "- Conditionality: Fully conditional on the Riemann Hypothesis (KNOWN_CONDITIONAL).\n"
                "- Pitfalls Defended: PITFALL:UNCONDITIONAL_MONTGOMERY and PITFALL:CIRCULAR_GUE_PROVES_RH.\n"
                "- Invariant: GUE eigenvalue agreement does NOT prove RH. is_sufficient_for_rh = False."
            ),
        },
        {
            "user": "Does Griffin-Ono-Rolen-Zagier (2019) Jensen polynomial hyperbolicity prove the Riemann Hypothesis?",
            "thought": "GORZ proved hyperbolicity of J^{d, n}(X) for each fixed degree d and all sufficiently large n >= n_0(d). It is NOT uniform across all n >= 0. Uniform hyperbolicity for all d, n is equivalent to RH.",
            "response": (
                "[GORZ_JENSEN_HYPERBOLICITY_AUDIT]:\n"
                "- Theorem: For each fixed degree d >= 1, J^{d, n}(X) is hyperbolic for all n >= n_0(d) (GORZ 2019).\n"
                "- Limiting Form: Normalized Jensen polynomials converge to Hermite polynomials H_d(X).\n"
                "- Pitfall: PITFALL:UNIFORM_N_DEGREE_EQUIVALENCE_TO_RH.\n"
                "- Fallacy Defense: Hyperbolicity holds for large shifts n >= n_0(d), NOT uniformly for all n >= 0. "
                "Equivalence to RH requires hyperbolicity for ALL n >= 0 and ALL d >= 1.\n"
                "- Invariant: is_sufficient_for_rh = False."
            ),
        },
    ]

    for dp in domain_pairs:
        samples.append(
            {
                "messages": [
                    {
                        "role": "system",
                        "content": "You are the REINMANN Expert Analytic Number Theory Assistant.",
                    },
                    {"role": "user", "content": dp["user"]},
                    {"role": "assistant", "content": f"<think>\n{dp['thought']}\n</think>\n{dp['response']}"},
                ],
                "metadata": {"type": "domain_specific_synthetic"},
            }
        )

    # Save to JSONL
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        for s in samples:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")

    logger.info("Successfully exported %d fine-tuning examples to %s", len(samples), OUTPUT_FILE)
    conn.close()
    return len(samples)


if __name__ == "__main__":
    export_dataset()
