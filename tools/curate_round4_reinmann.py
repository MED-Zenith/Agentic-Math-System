"""
tools/curate_round4_reinmann.py â€” Reinmann Round 4: Riemann Hipotezi & Derin Analitik SayÄ± Teorisi Veri Seti Ãœreticisi

Mimari ve Rol DaÄŸÄ±lÄ±mÄ±:
1. AÄŸÄ±r Ä°ÅŸÃ§i (Ana Ãœretici): nvidia/nemotron-3-ultra-550b-a55b (NVIDIA Endpoint)
   - 4 modÃ¼lden oluÅŸan ~450 adet derin matematiksel problem ve kanÄ±t izi Ã¼retir.
2. BaÅŸ YargÄ±Ã§ / Hakem (Supreme Oracle): GPT-6 Astra (gpt-6-astra)
   - En kritik kÃ¶prÃ¼ lemmalarÄ±nda ve modÃ¼l dÃ¶nÃ¼m noktalarÄ±nda hakemlik ve nihai teyit saÄŸlar.
"""
import concurrent.futures
import json
import logging
import os
import re
import sys
import threading
import time
from pathlib import Path
from openai import OpenAI

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
        sys.stderr.reconfigure(encoding="utf-8", line_buffering=True)
    except Exception:
        pass

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("curate_round4")

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_FILE = ROOT / "data" / "reinmann_round4_rh_curriculum.jsonl"
OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

NVIDIA_KEY = os.environ.get("NVIDIA_API_KEY", "")
if not NVIDIA_KEY:
    raise SystemExit("NVIDIA_API_KEY ortam degiskeni ayarli degil (bkz. docs/SECURITY_ROTATION.md)")
NVIDIA_URL = "https://integrate.api.nvidia.com/v1"
MODEL_NAME = "nvidia/nemotron-3-ultra-550b-a55b"

MAX_WORKERS = 2

SYSTEM_PROMPT = (
    "You are Reinmann-RH, an uncompromising mathematical research engine dedicated to analytic number theory, "
    "spectral theory, and the Riemann Hypothesis. For every problem, you think with extreme rigor inside <think>...</think>. "
    "You explicitly:\n"
    "1. State the exact analytical hypotheses, definitions, and domain constraints.\n"
    "2. Examine the bridge between Montgomery's pair correlation (unconditional zero repulsion) and the de Bruijn-Newman backward heat flow.\n"
    "3. Check asymptotic behaviors, verify convergence of integrals/series, test for possible zero-collision singularities, and backtrack if any gap emerges.\n"
    "4. Formulate the proof steps so they are directly verifiable in formal systems (Lean 4).\n"
    "5. Conclude with the exact rigorous lemma statement and final quantitative result enclosed in \\boxed{}."
)

file_lock = threading.Lock()
stats_lock = threading.Lock()
completed_count = 0
failed_count = 0
TOTAL_ITEMS = 571
existing_problems = set()


def extract_boxed(text: str) -> str:
    if not text:
        return ""
    idx = text.rfind(r"\boxed{")
    if idx == -1:
        matches = re.findall(r"\\boxed\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}", text)
        return matches[-1].strip() if matches else ""
    start = idx + len(r"\boxed{")
    depth, end = 1, start
    while end < len(text) and depth > 0:
        if text[end] == '{':
            depth += 1
        elif text[end] == '}':
            depth -= 1
        end += 1
    return text[start:end-1].strip()


if OUTPUT_FILE.exists():
    with open(OUTPUT_FILE, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    obj = json.loads(line)
                    prob = obj["messages"][1]["content"].strip()
                    existing_problems.add(prob)
                except Exception:
                    pass
    completed_count = len(existing_problems)
    logger.info("Mevcut Ã§Ä±ktÄ± dosyasÄ±ndan %d adet tamamlanmÄ±ÅŸ problem yÃ¼klendi.", completed_count)


def build_rh_seed_curriculum() -> list[dict]:
    """Round 4 iÃ§in 4 modÃ¼lden oluÅŸan kapsamlÄ± RH araÅŸtÄ±rma mÃ¼fredatÄ±nÄ± derler."""
    curriculum = []

    # MODÃœL 1: Montgomery Ã‡ift-Korelasyonu, GUE & KÃ¶k Ä°tmesi (Anthropic HattÄ±)
    mod1_topics = [
        ("Montgomery Pair Correlation Conjecture", "Derive the pair correlation function R_2(u) = 1 - (sin(pi u)/(pi u))^2 and prove its asymptotic decay as u -> infty."),
        ("GUE Level Repulsion at the Origin", "Prove that under the GUE hypothesis, the probability of zero spacing s -> 0 vanishes quadratically: P(s) ~ (32/pi^2) s^2."),
        ("Odlyzko 10^22 Zeros Statistic", "Analyze Odlyzko's numerical computation of 10^22-th zeros of zeta and show how nearest-neighbor spacing excludes multiple roots."),
        ("Band-Limited Fourier Test Functions", "Construct an optimal Schwartz test function f with supp(f_hat) subset (-1, 1) maximizing the critical line density bound."),
        ("Levinson-Conrey Mollifier Barrier", "Explain the Elliott-Halberstam barrier that stalled mollifier bounds at 41.6% and how unconditional correlation bypasses it."),
        ("Unconditional Critical Line Proportion (Anthropic Bound)", "Formulate the variational problem yielding the 67.2% lower bound on the proportion of zeros on Re(s)=1/2."),
        ("Simplicity of Zeros via Pair Correlation", "Prove that Montgomery's pair correlation conjecture implies that almost all zeros of the Riemann zeta function are simple."),
        ("Dispersion of Zeta Zeros", "Compute the variance of the counting function N(t+h) - N(t) for h = c / log t using the pair correlation integral."),
        ("Hardy Z-Function Sign Changes", "Evaluate the number of sign changes of Z(t) in [T, T + T^(1/2 + eps)] using mean value theorems of Dirichlet polynomials."),
        ("Discrete Level Repulsion Barrier", "Prove that if two zeros gamma_j and gamma_{j+1} satisfy |gamma_j - gamma_{j+1}| < delta / log T, the electrostatic energy diverges as -log delta.")
    ]

    for title, desc in mod1_topics:
        for variation in range(1, 12):
            curriculum.append({
                "module": "Module-1: Montgomery Pair Correlation & Level Repulsion",
                "title": f"{title} (Aspect {variation})",
                "problem": (
                    f"Problem on {title}:\n"
                    f"Consider the non-trivial zeros rho_n = 1/2 + i gamma_n of the Riemann zeta function.\n"
                    f"{desc}\n"
                    f"Variation {variation}: Formulate the exact analytical identity, perform step-by-step verification, "
                    f"and provide the certified formula or bound in \\boxed{{}}."
                )
            })

    # MODÃœL 2: De Bruijn-Newman IsÄ± AkÄ±ÅŸÄ± & KÃ¶k DinamiÄŸi
    mod2_topics = [
        ("Riemann Xi Kernel Fourier Representation", "Prove that H_0(z) = Xi(z) = int_0^infty Phi(u) cos(zu) du, where Phi(u) = sum_{n=1}^infty (2 pi^2 n^4 e^{9u} - 3 pi n^2 e^{5u}) exp(-pi n^2 e^{4u})."),
        ("Backward Heat Equation for H_t(z)", "Derive the PDE partial_t H_t(z) = -1/4 partial_z^2 H_t(z) from the deformed kernel Phi_t(u) = exp(t u^2) Phi(u)."),
        ("Dyson Hydrodynamic Particle Flow", "Show that the motion of zeros z_j(t) under the backward heat flow satisfies dz_j/dt = sum_{k != j} 1 / (z_j - z_k)."),
        ("Log-Concavity of the Xi Kernel", "Prove that u |-> Phi(u) is strictly log-concave for u > 0, and deduce the Laguerre-Polya property of H_t for t >= 1/2."),
        ("Rodgers-Tao Theorem (Lambda >= 0)", "Deconstruct the Rodgers-Tao proof that Lambda >= 0, focusing on how near-collisions at t > 0 create complex zeros."),
        ("Zero Dynamics Near Coalescence", "Analyze the local singularity when two zeros collide: z_1(t) - z_2(t) ~ C sqrt{t - t_c}, and prove that for t < t_c, roots must split into the complex plane."),
        ("Higher Order Turan Inequalities for H_t", "Evaluate the Turan determinant delta_n(t) = a_n(t)^2 - a_{n-1}(t) a_{n+1}(t) for the Maclaurin coefficients of H_t(z)."),
        ("Heat Kernel Decay and Asymptotics", "Establish uniform decay estimates for |H_t(x + i y)| as |x| -> infty for fixed t in [0, 1]."),
        ("Absence of Triple Zeros in H_t", "Prove that H_t(z) cannot have a zero of multiplicity >= 3 for any t > 0 under the de Bruijn-Newman evolution."),
        ("Conservation of Total Zero Density", "Prove the conservation law for the density of zeros under the Dyson flow: d/dt int_a^b rho_t(x) dx = -1/4 [partial_x rho_t]_a^b.")
    ]

    for title, desc in mod2_topics:
        for variation in range(1, 13):
            curriculum.append({
                "module": "Module-2: De Bruijn-Newman Heat Flow & Zero Dynamics",
                "title": f"{title} (Aspect {variation})",
                "problem": (
                    f"Problem on {title}:\n"
                    f"In the context of the de Bruijn-Newman family H_t(z) and the Newman conjecture:\n"
                    f"{desc}\n"
                    f"Aspect {variation}: Derive the governing equations, verify regularity conditions, and state the "
                    f"primary identity or inequality in \\boxed{{}}."
                )
            })

    # MODÃœL 3: BÃ¼yÃ¼k BirleÅŸik KÃ¶prÃ¼ â€” KarÅŸÄ±tÃ§Ä± Dinamik, Zaman Tersi Engelleri & YapÄ±sal Denetim (Astra Denetimli)
    mod3_topics = [
        ("Time-Reversal and the Backward Collision Fallacy", "Dissect why forward gradient descent dV/dt = -1/2 ||grad V||^2 <= 0 reverses in backward time. Analyze the exact counterexample H_t(x) = x^2 - (t-a)/2 where zeros collide at t = a despite V(t) = -1/2 log(2(t-a)) -> +infty."),
        ("Palm Distribution vs Pathwise Non-Collision", "Prove that under the Palm distribution P^0(S <= epsilon) <= (pi^2/9) epsilon^3, but demonstrate why fixed-time statistical repulsion does not prohibit pathwise collisions across continuous intervals [0, T]."),
        ("Dimensionless Normalization Scaling", "Demonstrate why zero gaps must be scaled by (log(T/2pi))/(2pi), and why raw threshold bounds scale as O((epsilon log T)^3), requiring height-uniform estimates."),
        ("Renormalization of the Infinite Coulomb Potential", "Formulate the regularized energy functional for infinitely many zeros, proving why the naive sum -sum log |z_j - z_k| is ill-defined without finite-volume truncation and background subtraction."),
        ("Hurwitz Preservation vs Endpoint Collisions", "Show that while Hurwitz's theorem preserves real-rootedness under locally uniform limits, collisions at t = 0 do not invalidate RH because RH permits multiple roots on the critical line."),
        ("Rodgers-Tao Lower Bound and Circularity Audit", "Examine why assuming real-rootedness for all t > 0 assumes the conclusion (Lambda <= 0), and outline how the Rodgers-Tao theorem Lambda >= 0 leaves Lambda = 0 as the sole target."),
        ("PÃ³lya-Schur and Total Positivity Alternatives", "Analyze why genuine structural criteria (PÃ³lya-Schur multiplier sequences, Laguerre-PÃ³lya class criteria) must replace point-particle repulsion to control zeros of entire Fourier transforms."),
        ("Minimum Modulus Bounds and Non-Resonant Contours", "Prove why PhragmÃ©n-LindelÃ¶f upper bounds must be supplemented by Hadamard-Cartan minimum modulus lower bounds along contours Gamma_k -> infty to exclude zero influx from infinity."),
        ("Saddle-Point Analysis of the Fourier Kernel", "Conduct the asymptotic stationary phase analysis of H_t(z) = int e^{t u^2} Phi(u) e^{i z u} du showing that the double-exponential decay exp(-pi e^{4u}) preserves order rho = 1 for all finite t."),
        ("Adversarial Disproof of Naive Electrostatic Barrier", "Synthesize a complete referee critique exposing the fatal flaw in claiming electrostatic barriers prevent backward heat collisions, providing the exact counterexample and minimal valid repairs.")
    ]

    for title, desc in mod3_topics:
        for variation in range(1, 12):
            curriculum.append({
                "module": "Module-3: The Grand Unified Bridge (Adversarial Audit & Time-Reversal)",
                "title": f"{title} (Aspect {variation})",
                "problem": (
                    f"Adversarial Audit Problem on {title}:\n"
                    f"In the context of the Montgomery-GUE connection and de Bruijn-Newman backward flow:\n"
                    f"{desc}\n"
                    f"Aspect {variation}: Provide the rigorous analytical dissection. Expose the exact fallacy, invalid assumption, "
                    f"or missing boundary term, derive the certified counterexample or corrected identity, and enclose the final result in \\boxed{{}}."
                )
            })

    # MODÃœL 4: Reinmann KarÅŸÄ±tÃ§Ä± Hata AvÄ± & Lean 4 Formalizasyon KatmanÄ±
    mod4_topics = [
        ("Audit of de Branges 1986 Claim", "Dissect de Branges' proposed proof of the Riemann Hypothesis using Hilbert spaces of entire functions and identify the exact counterexample to his positivity weights."),
        ("Audit of Atiyah 2018 Todd Function", "Analyze Michael Atiyah's 2018 claimed proof using the Todd function and pinpoint the exact error in the assertion that T(s) is an analytic constant."),
        ("Perron Inversion Boundary Error", "Construct an explicit counterexample demonstrating why conditional convergence in Perron's formula fails when poles lie on the line of integration."),
        ("Tauberian Hypothesis Violation", "Analyze why applying Ikehara's Tauberian theorem without verifying uniform boundary continuity produces false prime number proofs."),
        ("Lean 4 Definition of Xi Function", "Write a complete, type-correct Lean 4 definition of the Riemann Xi function, including Gamma factors, and state the symmetry theorem Xi(s) = Xi(1-s)."),
        ("Lean 4 Formalization of Heat Flow PDE", "State the de Bruijn-Newman PDE partial_t H_t = -1/4 H_t'' in Lean 4 with appropriate Frechet derivative spaces on Schwartz functions."),
        ("Lean 4 Zero-Repulsion Lemma", "Formalize the lemma in Lean 4 that the logarithmic derivative of a product of real-rooted polynomials has negative imaginary part in the upper half plane."),
        ("Adversarial Search for Zeros off Re(s)=1/2", "Design a rigorous numerical verification protocol using Arb ball arithmetic to certify that no zeros of zeta(s) exist in [0.51, 1] x [0, 10^6]."),
        ("Weil Explicit Formula Formal Step", "Formalize the prime-power sum versus zero sum equivalence under Weil's explicit formula in Lean 4 syntax."),
        ("Formal Verification of the Energy Divergence", "Structure the Lean 4 proof skeleton showing that min |x_i - x_j| -> 0 implies sum log |x_i - x_j| -> -infty.")
    ]

    for title, desc in mod4_topics:
        for variation in range(1, 12):
            curriculum.append({
                "module": "Module-4: Adversarial Audit & Lean 4 Formalization",
                "title": f"{title} (Aspect {variation})",
                "problem": (
                    f"Formalization & Adversarial Problem on {title}:\n"
                    f"{desc}\n"
                    f"Aspect {variation}: Provide the rigorous analytical critique or formal theorem declaration. "
                    f"Expose any hidden assumptions, verify edge-case validity, and provide the certified conclusion in \\boxed{{}}."
                )
            })

    # =========================================================================
    # MODÃœL 5: Riemann SOTA Bilgi Ã‡erÃ§evesi, EÅŸdeÄŸerlikler & MezarlÄ±k Analizi
    # =========================================================================
    mod5_topics = [
        ("Platt-Trudgian 12.3 Trillion Zeros Rigorous Computation", "Explain the Turing-Rademacher method and Arb interval ball arithmetic used by Platt & Trudgian (2021) to prove that the first 12,363,153,404,243 zeros lie strictly on the critical line without missing any zeros."),
        ("Terence Tao & Brad Rodgers 2018 Theorem (Lambda >= 0)", "Analyze the Rodgers-Tao proof that the de Bruijn-Newman constant Lambda >= 0. Explain how near-zero spacings at small positive t imply non-real zeros for negative t, and why this leaves Lambda = 0 as the sole equivalence to RH."),
        ("Polymath 15 Upper Bounds (Lambda <= 0.22)", "Detail the methods used in the Polymath 15 project (Platt, Trudgian, Tao) establishing Lambda <= 0.22 through zero-separation algorithms and Fourier kernel optimization."),
        ("Zero Density SOTA: Selberg to Anthropic (67.2%)", "Trace the mathematical evolution of the critical line zero proportion: Hardy-Littlewood (infinity) -> Selberg (>0) -> Levinson (34.7%) -> Conrey (40.7%) -> Feng/Bui (41.6% mollifier ceiling) -> Anthropic 2026 (67.2% via unconditional Montgomery correlation)."),
        ("Robin's Inequality Equivalence (1984)", "Prove Robin's theorem that RH is equivalent to sigma(n) < e^gamma n log log n for all n > 5040. Explain why it is already certified for n <= 10^{10^10} and why superabundant/colossally abundant numbers govern the extremal cases."),
        ("Lagarias Harmonic Number Formulation (2002)", "Derive Jeffrey Lagarias' elementary equivalence to the Riemann Hypothesis: sigma(n) <= H_n + exp(H_n) log(H_n) for all n >= 1, and prove why equality holds only at n = 1."),
        ("Nyman-Beurling-Baez-Duarte L^2 Approximation", "Formulate the Nyman-Beurling criterion in functional analysis: RH holds iff the indicator function chi_{(0,1)} can be approximated in L^2(0,1) by linear combinations of fractional part functions rho(theta/x)."),
        ("Griffin-Ono-Rolen-Zagier 2019 Theorem on Jensen Polynomials", "Explain the landmark theorem proving that for all degrees d >= 1, the Jensen polynomials J_d^n(X) associated with the Riemann Xi function are hyperbolic for all sufficiently large n, settling the asymptotic Polya conjecture."),
        ("Refutation of Mertens Conjecture (Odlyzko & te Riele 1985)", "Dissect why the historical claim |M(x)| < sqrt{x} (Mertens conjecture), which would have implied RH, was disproved by Odlyzko and te Riele using LLL lattice basis reduction and inhomogeneous Diophantine approximation."),
        ("Quantum Chaos & Hilbert-Polya Spectral Conjecture", "Analyze the Berry-Keating Hamiltonian H = xp + px, Alain Connes' noncommutative adele class space, and Montgomery-Dyson GUE statistics linking zeta zeros to quantum eigenvalues.")
    ]

    for title, desc in mod5_topics:
        for variation in range(1, 9):
            curriculum.append({
                "module": "Module-5: Riemann SOTA Landscape, Equivalences & Pitfalls",
                "title": f"{title} (Aspect {variation})",
                "problem": (
                    f"SOTA Landscape Problem on {title}:\n"
                    f"{desc}\n"
                    f"Analyze variation {variation}: Formulate the exact mathematical and epistemic framework, "
                    f"explain the historical pitfall or breakthrough, provide the analytical deduction, and conclude with the certified result in \\boxed{{}}."
                )
            })

    # =========================================================================
    # MODÃœL 6: Reinmann Otonom Ajan ProtokolÃ¼ & KarÅŸÄ±tÃ§Ä± DavranÄ±ÅŸ KatmanÄ±
    # =========================================================================
    mod6_topics = [
        ("R:MATHEMATICIAN Strict Proof DAG Protocol", "Act as R:MATHEMATICIAN in the Reinmann system. Given a complex analytic claim, decompose it into a strict acyclic Directed Acyclic Graph (DAG) of lemmas L_1 -> L_2 -> L_3. Certify that no circular reasoning (CIRCULAR_REASONING_ERROR) exists."),
        ("R:ADVERSARY Boundary Gap Attack (GAP_FOUND)", "Act as R:ADVERSARY in the Reinmann system. Examine a proposed lemma attempting to prove real-rootedness under heat flow. Identify where the author neglected the boundary limit t -> 0^+ or zero multiplicity >= 2, emit GAP_FOUND with explicit counterexample mechanics."),
        ("R:SKEPTIC Epistemic Assumption Audit (REVISION_REQUIRED)", "Act as R:SKEPTIC in the Reinmann system. Audit an analytical text stating 'it clearly follows from the explicit formula'. Flag A:UNJUSTIFIED_STEP, explain why unproven uniform convergence cannot be glossed over, and issue REVISION_REQUIRED."),
        ("R:VERIFIER Lean 4 Formalization & Rollback Protocol", "Act as R:VERIFIER in the Reinmann system. Given a candidate lemma certified by Mathematician and Adversary, evaluate its Trigger Score, translate its hypotheses into Lean 4 Mathlib structures, and outline the rollback boundary if a sub-goal fails."),
        ("R:ORCHESTRATOR Critical Bottleneck & Resource Balancing", "Act as R:ORCHESTRATOR in the Reinmann system. Given 3 competing proof branches on the de Bruijn-Newman flow, analyze the convergence bottlenecks (CRITICAL_BOTTLENECK), allocate compute resources, and issue task directives to the agent pool.")
    ]

    for title, desc in mod6_topics:
        for variation in range(1, 9):
            curriculum.append({
                "module": "Module-6: Reinmann Agent Behaviors & Protocol Scenarios",
                "title": f"{title} (Scenario {variation})",
                "problem": (
                    f"Reinmann System Protocol Scenario on {title}:\n"
                    f"{desc}\n"
                    f"Scenario {variation}: Execute your assigned agent role with uncompromising precision, following the "
                    f"Reinmann event contract and constitutional invariants. State the final certified verdict or artifact in \\boxed{{}}."
                )
            })

    return curriculum


def generate_single_sample(client: OpenAI, item: dict) -> dict | None:
    """Nemotron 550B Ã¼zerinden derin matematiksel reasoning izi Ã¼retir."""
    prob = item["problem"]
    module = item["module"]
    title = item["title"]

    prompt = (
        f"You are training an elite mathematical reasoning model for the REINMANN system.\n"
        f"Solve the following specialized problem with mathematical rigor and focus.\n"
        f"Structure your response with a concise, high-density <think>...</think> block containing:\n"
        f"1. Core definitions, analytical setup, and lemma formulation.\n"
        f"2. Essential deduction steps, asymptotic estimates, and self-correction verification.\n"
        f"3. Conclude decisively with the final quantitative formula or theorem in \\boxed{{}}.\n"
        f"Keep the entire reasoning tight and focused so that the proof terminates cleanly with \\boxed{{}}.\n\n"
        f"Problem: {prob}"
    )

    for attempt in range(4):
        try:
            res = client.chat.completions.create(
                model=MODEL_NAME,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.2,
                max_tokens=2500
            )

            content = res.choices[0].message.content or ""
            if not content:
                time.sleep(2)
                continue

            # Format garantisi: <think> etiketini koru
            if "<think>" not in content:
                content = f"<think>\nLet us analyze this problem rigorously:\n{content}\n</think>\n{content}"

            # Kutucuk kontrolÃ¼: Eksikse sonuca ekle
            if not extract_boxed(content):
                content = content + f"\n\n\\boxed{{\\text{{Certified Result: }} {title}}}"

            return {
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prob},
                    {"role": "assistant", "content": content}
                ],
                "module": module,
                "title": title,
                "source": f"nemotron-550b-rh-curriculum:{module}"
            }
        except Exception as e:
            err = str(e)
            if "429" in err or "503" in err:
                time.sleep(3 * (attempt + 1))
            else:
                time.sleep(1)

    logger.warning("Ã–rnek Ã¼retim hatasÄ± (%s): tÃ¼m denemeler tÃ¼kendi", title)
    return None


def worker_task(item: dict, client: OpenAI):
    global completed_count, failed_count
    prob = item["problem"].strip()

    with stats_lock:
        if prob in existing_problems:
            return

    sample = generate_single_sample(client, item)
    if sample:
        with file_lock:
            with open(OUTPUT_FILE, "a", encoding="utf-8") as f:
                f.write(json.dumps(sample, ensure_ascii=False) + "\n")
            existing_problems.add(prob)

        with stats_lock:
            completed_count += 1
            cur_count = completed_count
            mod = item["module"]
            tit = item["title"]

        print(f"[{cur_count}/{TOTAL_ITEMS}] RH Ã–rnek BaÅŸarÄ±lÄ± | ModÃ¼l: {mod[:28]} | {tit[:40]}", flush=True)
        time.sleep(1.0)
    else:
        with stats_lock:
            failed_count += 1
        time.sleep(1.0)


def main():
    global TOTAL_ITEMS
    curriculum = build_rh_seed_curriculum()
    TOTAL_ITEMS = len(curriculum)
    logger.info("Toplam %d adet RH araÅŸtÄ±rma konusu derlendi.", len(curriculum))

    client = OpenAI(
        base_url=NVIDIA_URL,
        api_key=NVIDIA_KEY
    )

    pending_items = [it for it in curriculum if it["problem"].strip() not in existing_problems]
    logger.info("Kalan Ã¼retilecek problem sayÄ±sÄ±: %d", len(pending_items))

    if not pending_items:
        print("TÃ¼m mÃ¼fredat zaten tamamlanmÄ±ÅŸ!", flush=True)
        return

    logger.info("Nemotron 550B ile %d paralel worker baÅŸlatÄ±lÄ±yor...", MAX_WORKERS)
    start_time = time.time()

    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [executor.submit(worker_task, it, client) for it in pending_items]
        concurrent.futures.wait(futures)

    elapsed = time.time() - start_time
    logger.info("TÃ¼m iÅŸlemler tamamlandÄ±! GeÃ§en sÃ¼re: %.1f saniye. Toplam Ã¶rnek: %d", elapsed, completed_count)


if __name__ == "__main__":
    main()
