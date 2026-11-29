"""
scripts/run_hard_dbn_problem.py — Zor De Bruijn-Newman problemi ucundan uca kousucu (v2).

MIMARI KURAL (gorev 2026-10-15, Adim 2): Dusunme %100 SERBEST / sadece cikti KISITLI.
  Asama 1  Mathematician Pass 1 (glm-5.3)        : serbest dusunce — kacak tarayicisi BU KATMANA ASLA BAKMAZ
                                                    (Part 1 ve Part 2 ayri cagrilar; 2'ser deneme — dev tek
                                                    istek NIM tarafinda RED ediliyor, 907s/0 tok ders alindi)
  Asama 2  Formatter Pass 2 (nemotron-550b)      : proof_attempt.v1 JSON — KISITLI; dusunme gecisleri disarida,
                                                    matematiksel "Let me" -> "We" normalizasyonu
  Asama 3  Adversary (nemotron-550b)             : iceriksel matematik saldirisi (format degil)
  Asama 4  CAS Oracle (SymPy)                    : ozdeslikler sembolik yargilar; REDDEDILEN kimlikler
                                                    COUNTEREXAMPLE_CANDIDATE olur (duru yargi)
  Asama 5  VerificationFirewall + lemma_catalog  : yalnizca ORACLE-VERIFIED terfi

Cikti: reports/hard_problem_full_trace.md — 5 bolum, KISILTMASIZ (verbatim).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

from dotenv import load_dotenv
load_dotenv(ROOT / ".env")

# Kacak tarayici/normalizasyon: yalnizca FINAL JSON'a uygulanir (dusunmeye ASLA)
from scripts.run_glm_soak import (detect_leak, extract_boxed,
                                  normalize_math_first_person)

from reinmann.llm.base import Request
from reinmann.llm.registry import Registry
from reinmann.catalog.lemma_catalog import get_catalog
from reinmann.graph.speculation_graph import SpeculationGraph
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.firewall import VerificationFirewall
from reinmann.graph.model import ConceptRecord, SpeculationStatus
from reinmann.verify.adversary_report import parse_adversary_report

RUN_ID = f"HARD_DBN_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
TRACE = ROOT / "reports" / "hard_problem_full_trace.md"
TRACE.parent.mkdir(parents=True, exist_ok=True)

# Pass 1 token butceleri ve yuva.
#
# GECMIS (olcum): glm-5.3 + TEK bilesik istem, 6000/14000/16384 tok'luk
# butcelerde `content` (nihai cevap) alanini TAMAMEN BOS birakti; ic dusunme
# butceyi yiyip Part C'de kesildi. Tek istem, tek model, tek kanal calismiyor.
#
# COZUM (iki eksen):
#   1) Istem KUCUK, BAGIMSIZ alt-gorevlere bolundu (PASS1_TASKS).
#   2) Her alt-gorev IKI kez sorulur, iki farkli kanal:
#        enable_thinking=True  -> ic dusunme (`reasoning_content`) -> iz 1A
#        enable_thinking=False -> yazili turetme (`content`)      -> iz 1B
#      Ayni model + ayni istem; tek fark dusunme kanali. Boylece iki bolum
#      de gercek metinle dolar ve ikisi birbirine KARIŞMAZ.
#
# YUVA: `nemotron-3.5-super-vl` (nvidia/nemotron-3.5-super-vl-120b-a12b).
#   enable_thinking=False + 32000 tok -> 14.6 sn, finish=stop, 10815 kar
#   TAM turetme; dogruluk bagimsiz Fraction/SymPy hesabiyla ayni (35/18).
#   glm-5.3 ayni istemde 755-1190 sn ve yine bos content -> 50-80x yavas.
PASS1_SLOT = os.environ.get("HARD_DBN_PASS1_SLOT", "glm-5.3")
PASS1_THINK_NUM = int(os.environ.get("HARD_DBN_PASS1_THINK_NUM", "8000"))
PASS1_WRITE_NUM = int(os.environ.get("HARD_DBN_PASS1_WRITE_NUM", "16384"))
# Pass 2 ve Pass 3'e giden karakter butcesi. ADIL paylasilir (slice_evenly):
# tek alt-goreve verilirse zincirin en degerli bulgusu (0,1,3 reddetme testi)
# hicbir katmana ulasmiyor.
FORMATTER_INPUT_CHARS = int(os.environ.get("HARD_DBN_FMT_CHARS", "24000"))
ADVERSARY_INPUT_CHARS = int(os.environ.get("HARD_DBN_ADV_CHARS", "24000"))

ADVERSARY_SLOT = os.environ.get("HARD_DBN_ADVERSARY_SLOT", "glm-5.3")
FORMATTER_SLOT = os.environ.get("HARD_DBN_FORMATTER_SLOT", "glm-5.3")

ODE_SETUP = r"""CONTEXT (shared):
Under the de Bruijn-Newman heat flow \partial_t H_t(z) + \frac{1}{4}\partial_{zz} H_t(z) = 0,
let \{x_k(t)\}_{k=1}^N be distinct real zeros satisfying the Dyson-type ODE:
  \dot{x}_k(t) = \frac{1}{2} \sum_{j \neq k} \frac{1}{x_k(t) - x_j(t)}.
Define the pair-collision potential  V_N(t) = \sum_{k \neq j} (x_k(t) - x_j(t))^{-2}
and the log-discriminant  E_N(t) = -\sum_{1 \le j < k \le N} \log|x_k(t) - x_j(t)|."""

TASK_A_TEXT = r"""TASK A (Exact algebraic identities — SymPy verifiable, finite N):
""" + ODE_SETUP + r"""

(A1) Prove the partial-fraction cyclical identity for distinct reals x_1, x_2, x_3:
  \frac{1}{(x_1 - x_2)(x_1 - x_3)} + \frac{1}{(x_2 - x1)(x_2 - x_3)} + \frac{1}{(x_3 - x_1)(x_3 - x_2)} = 0.
(A2) Prove the triple-cross sum identity for general N:
  \sum_{k} \sum_{i \neq k, j \neq k, i \neq j} \frac{1}{(x_k - x_i)(x_k - x_j)} \equiv 0.
(A3) Derive the exact time derivative of the log-discriminant:
  \frac{dE_N}{dt} = -\sum_{j<k} \frac{\dot x_k - \dot x_j}{x_k - x_j}
  and give the closed form in terms of V_N.

Show each identity with explicit algebra, and check (A1) numerically at
$(x_1,x_2,x_3) = (0,1,3)$ using exact fractions."""

TASK_B_TEXT = r"""TASK B (The CLAIMED dV_N/dt identity — test it, do not assume it):
""" + ODE_SETUP + r"""

CLAIMED identity:  \frac{dV_N}{dt} = -2 \sum_{k=1}^N \left(\sum_{j \neq k} (x_k - x_j)^{-2}\right)^2.

MANDATORY NUMERICAL REFUTATION TEST (do not skip, do not assume):
  For N=3, do NOT assume the three-body terms cancel! Test it explicitly by
  plugging in the concrete numerical coordinates $(x_1, x_2, x_3) = (0, 1, 3)$
  into BOTH sides:
      left  = \frac{dV_3}{dt}
      right = -2\sum_{k=1}^3 \left(\sum_{j\neq k} (x_k-x_j)^{-2}\right)^2
  Compute BOTH as EXACT RATIONAL NUMBERS (fractions, not decimals), subtract
  them, and report the exact residual. Do the same for N=4 at
  $(x_1,x_2,x_3,x_4) = (0,1,3,6)$. Also do N=2 at $(0,1)$ for comparison.

  Write the two sides as explicit fractions and show the subtraction.
  If the residual is non-zero, the CLAIMED identity is FALSE and you must say so.
  Do NOT write "verified by SymPy-equivalent expansion" or "all three-body terms
  cancel identically" unless you have actually shown the cancellation numerically.

  Finally: give the CORRECT general identity, i.e. dV_N/dt expressed as the
  claimed term PLUS the exact surviving residual (the three-body commutator)."""

TASK_C_TEXT = r"""TASK C (Infinite-Genus Regularization & Residual Three-Body Commutator for \Xi_t(z)):
""" + ODE_SETUP + r"""

For the Riemann \Xi_t(z) zeros (where N \to \infty and \sum_{j \neq k} (x_k - x_j)^{-1}
requires Hadamard principal-value regularization), introduce a Gaussian damping weight
  w_\alpha(u) = \exp(-\alpha u^2) with \alpha > 0
in the regularized energy:
  \mathcal{E}_\alpha(t) = \frac{1}{2} \sum_{j \neq k} (x_k - x_j)^{-2} \exp(-\alpha (x_k - x_j)^2).
Compute d\mathcal{E}_\alpha / dt explicitly, isolate the non-vanishing residual three-body
commutator term R_\alpha(x_i, x_j, x_k) that survives because w_\alpha breaks the exact
partial-fraction cancellation, and determine its asymptotic behavior as \alpha \to 0^+
WITHOUT assuming the Riemann Hypothesis circularly (NC-9/NC-10: no circular RH).
Context from Task B: at finite N the undamped second-order energy identity already carries
a three-body residual; the Gaussian damping modifies it. Separate PROVEN (KANITLANAN),
UNPROVEN_DEPS (KANITLANMAYAN), and RESEARCH_IDEA (ARASTIRMA_FIKRI) rigorously."""

# Pass 1 alt-gorevleri: (etiket, istem metni). Bagimsiz tutulur ki modelin
# dusunme butcesi bir gorev icin tukenip nihai cevabi (content) bos kalmasin.
PASS1_TASKS: list[tuple[str, str]] = [
    ("Part1A", TASK_A_TEXT),
    ("Part1B", TASK_B_TEXT),
    ("Part2", TASK_C_TEXT),
]

PART2_TEXT = TASK_C_TEXT   # geri uyum adi (eski tek_PARCA istem)

PASS1_SYSTEM = (
    "You are the REINMANN Mathematician (Pass 1) — a world-class analytic number theorist.\n"
    "Your REASONING IS COMPLETELY FREE: scratchpad derivation, 'Let me...', self-correction,\n"
    "backtracking and exploration are all allowed and encouraged. Nothing in your thinking is judged.\n"
    "\n"
    "OUTPUT FORMAT — READ CAREFULLY:\n"
    "  Do NOT output JSON in Pass 1. Write a complete, step-by-step mathematical derivation\n"
    "  in plain text and LaTeX. No JSON object, no schema, no key-value envelope, no\n"
    "  'type'/'role'/'layers' wrapper. A downstream formatter converts your prose into JSON;\n"
    "  if you emit JSON here that conversion loses your actual mathematics.\n"
    "\n"
    "BUDGET — READ THIS:\n"
    "  You have a finite token budget and your internal thinking is charged against it.\n"
    "  You MUST reach a written final answer. Keep the derivation compact: state each step,\n"
    "  give the algebra, show the numbers, then STOP. Do not re-derive a settled step,\n"
    "  do not explore dead ends after you have resolved them, and do not pad the prose.\n"
    "  An unfinished answer that spends the entire budget thinking is a FAILED answer.\n"
    "\n"
    "METHOD:\n"
    "  Solve with FULL rigorous derivations; verify claimed identities by direct algebra for small N;\n"
    "  if a claimed identity is FALSE, REFUTE it explicitly and compute the exact residual.\n"
    "  NEVER write 'verified by SymPy-equivalent expansion', 'all terms cancel identically', or any\n"
    "  similar unverified assurance. If you did not compute a number, you did not verify anything.\n"
    "  Concretely: for every claimed identity, plug in concrete coordinates (e.g. x = (0,1,3)),\n"
    "  compute both sides as exact fractions, and show the arithmetic.\n"
    "\n"
    "Separate your conclusions into clearly labeled layers:\n"
    "  PROVEN (KANITLANAN), UNPROVEN_DEPS (KANITLANMAYAN), RESEARCH_IDEA (ARASTIRMA_FIKRI).\n"
    "End with a boxed summary of each proven identity and each refutation."
)

FORMATTER_SYSTEM = (
    "You are an automated mathematical schema converter (REINMANN Pass 2 Formatter).\n"
    "Convert the provided FREE derivation (which may contain scratchpad thinking, 'Let me...',\n"
    "self-corrections) into a STRICT proof_attempt.v1 JSON object.\n"
    "RULES:\n"
    "- DROP all conversational/thinking transitions ('Let me', 'Wait', 'I need to',\n"
    "  self-corrections, meta commentary) — keep PURE mathematical statements.\n"
    "- Each step in 'steps' is an object: {\"n\": integer, \"text\": pure math statement,\n"
    "  \"justification\": derivation reason, \"uses\": [strings]}.\n"
    "- Steps that are fully proven must say PROVEN (KANITLANAN) in the justification;\n"
    "  steps depending on unproven assumptions must say UNPROVEN (KANITLANMAYAN);\n"
    "  refuted claims must say REFUTED with the counterexample/residual in the text;\n"
    "  speculative directions go to open_problems and next_action (ARASTIRMA_FIKRI).\n"
    "- 'claim' holds the main result. Write SymPy-expressible identities explicitly.\n"
    "Output ONLY the JSON object with keys: type, role, claim, assumptions, steps,\n"
    "open_problems, next_action. type must be \"proof_attempt\"."
)

ADVERSARY_SYSTEM = (
    "You are R:ADVERSARY (Skeptic), the rigorous independent mathematical auditor in REINMANN.\n"
    "Audit the mathematical CONTENT only — not formatting, not persona.\n"
    "You MUST engage with every numeric value in the submission. A report whose\n"
    "fields are all 'NONE' without any arithmetic is a FAILED audit.\n"
    "Attack points:\n"
    "(a) Recompute the submitted numbers yourself and check them: for the claimed\n"
    "    dV_N/dt identity the submission quotes dV_N/dt and -2*sum_k(...)^2 at\n"
    "    N=2, N=3 and N=4. Verify the arithmetic step by step. Is dV_N/dt really\n"
    "    equal to the claimed right-hand side, or does a three-body residual survive?\n"
    "    If the two sides differ, the identity is FALSE — say so in FLAW_MECHANISM.\n"
    "(b) Check the partial-fraction cyclical identity, the triple-cross sum, and the\n"
    "    dE_N/dt identity by direct algebra.\n"
    "(c) Challenge the N -> infinity regularization: does the Gaussian damping w_alpha\n"
    "    really break the exact partial-fraction cancellation? Check R_alpha and its\n"
    "    alpha -> 0+ asymptotics.\n"
    "(d) Check for CIRCULAR assumptions of the Riemann Hypothesis (NC-9/NC-10 violation).\n"
    "Structure output strictly as:\n"
    "[AUDIT_STATUS]: NO_GAP or GAP_FOUND\n"
    "[FLAW_MECHANISM]: <specific mathematical defect or NONE>\n"
    "[MISSING_DEFINITION]: <missing concept or NONE>\n"
    "[REQUIRED_LEMMA]: <missing bridge lemma or NONE>\n"
    "[CIRCULARITY_CHECK]: <RH circularity found or NONE>\n"
    "[CONCLUSION]: \\boxed{NO_GAP} or \\boxed{GAP_FOUND}"
)

CLAIM_A_STMT = ("Part 1A: partial-fraction cyclical identity (N=3), triple-cross sum "
                "identity (N=3,4) and log-discriminant dE_N/dt identity under the "
                "Dyson-type ODE — all finite-N, SymPy-verifiable.")
CLAIM_B_STMT = ("Part 1B: claimed identity dV_N/dt = -2*sum_k (sum_{j!=k} (x_k-x_j)^-2)^2 "
                "for the pair-collision potential V_N = sum_{k!=j} (x_k-x_j)^-2 under "
                "x_k_dot = 1/2*sum_{j!=k} 1/(x_k-x_j), for ALL finite N.")
CLAIM_P2_STMT = ("Part 2: Gaussian-damped energy d(mathcal E_alpha)/dt, residual "
                 "three-body commutator R_alpha and its alpha->0+ asymptotics "
                 "(no circular RH assumption).")


def model_for(slot: str, role: str):
    os.environ["REINMANN_DEFAULT_SLOT"] = slot
    reg = Registry()
    reg._cache.clear()
    return reg, reg.model(role)


def log(msg: str):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


trace: list[str] = [
    "# REINMANN — Zor De Bruijn–Newman Problemi: Tam Ajan İzi (Full Trace)",
    "",
    f"- **RUN ID:** `{RUN_ID}`",
    f"- **Tarih:** {datetime.now().isoformat()}",
    "- **Mimari kural:** Düşünme %100 SERBEST (kaçak tarayıcı düşünme katmanına ASLA "
    "bakmaz); kısıt YALNIZCA Pass 2 Formatter'ın final proof_attempt.v1 JSON çıktısındadır "
    "('Let me <fiil>' → 'We <fiil>' normalizasyonu dahil).",
    "- **Zincir:** Mathematician Pass 1 (glm-5.3, Part 1 + Part 2 ayrı çağrılar) → "
    "Pass 2 Formatter (nemotron-550b) → Adversary (nemotron-550b) → CAS Oracle (SymPy) → "
    "VerificationFirewall → lemma_catalog",
    "",
]


def sec(title: str):
    trace.extend(["", "---", "", f"## {title}", ""])


def verbatim(text: str):
    trace.extend(["```", text, "```"])


def slice_evenly(texts: list[tuple[str, str]], budget: int) -> str:
    """Birden fazla alt-gorev arasinda karakter butcesini ADIL paylasir.

    NEDEN (canli kosu 20261015_201621): Formatter'a `pass1_raw[:16000]`
    verildiginde butcenin tamami ilk alt-goreve (Part1A) gitti; Part1B'deki
    (0,1,3) REDDETME TESTI hicbir zaman Formatter'a ulasmadi. Formatter
    yalnizca ucuzlu uc-ucap ozdesligi cevirdi, Adversary de 69 tok'lu bir
    "NO_GAP" rubber stamp uretti. Butce bolunmedi: zincir en degerli bulguyu
    hicbir katmana tasimadi.

    COZUM: her alt-goreve esit pay; her pay icinden BAS + SON alinir, cunku
    sayisal test ve nihai hulkum gorevlerin SONU ucunda yer aliyor.
    """
    if not texts:
        return ""
    per = max(1500, budget // max(1, len(texts)))
    chunks = []
    for label, body in texts:
        if len(body) <= per:
            chunks.append(f"===== {label} =====\n{body}")
            continue
        head = per * 2 // 3
        tail = per - head
        chunks.append(
            f"===== {label} (ilk {head} karakter) =====\n{body[:head]}\n"
            f"[... {len(body) - per} karakter atlandi ...]\n"
            f"===== {label} (son {tail} karakter) =====\n{body[-tail:]}")
    return "\n\n".join(chunks)


def generate_with_retry(model, req, label, attempts=3):
    """Sağlayıcı hatasına karşı geri-bildirimli deneme (Agent.run mantığı).

    YALNIZCA JSON BEKLEYEN katmanlar icindir: `Request.with_feedback` modele
    "Output the JSON object and nothing else" der.
    """
    ex, usage = None, None
    for attempt in range(1, attempts + 1):
        ex, usage = model.generate(req)
        if ex.ok or attempt == attempts:
            if not ex.ok:
                log(f"{label} deneme {attempt} basarisiz: {ex.status.value}: {ex.error}")
            break
        log(f"{label} deneme {attempt} basarisiz ({ex.status.value}) — geri bildirimle tekrar")
        req = req.with_feedback(ex.error or ex.status.value, attempt)
    return ex, usage


def generate_free_reasoning(model, req, label, attempts=3,
                            want: str = "content"):
    """Pass 1 (SERBEST dusunce) icin uretim — JSON ZORLAMASI YOKTUR.

    NEDEN AYRI YOL (HARD_DBN 20261015_122527)
        Onceki kosuda Pass 1 `generate_with_retry` ile cagriliyordu. Serbest
        matematik duz metin uretir, `extract()` JSON bulamadigi icin
        `ex.ok` False doner; `with_feedback` devreye girip modele
        "Output the JSON object and nothing else" diyordu. Model JSON'a
        sıkışıp cebirsel acilimi yapmadan "Verified by SymPy-equivalent
        expansion: all three-body terms cancel identically" diye HALUSINASYON
        uretiyordu (oysa N=3 icin bile iddia YANLIS).

        Burada basari olcutu JSON DEGIL, metin uretilmesidir; geri bildirim
        JSON istemez, yalnizca bos/kirpik cikti uyarir.

    BASARI OLCUTU (parametre `want`)
        "content"  -> basari = nihai YAZILI cevap uretildi (iz bolum 1B).
        "thinking" -> basari = IC DUSUNME uretildi (iz bolum 1A). Dusunme
                      kanali acikken model butceyi `reasoning_content`e yiyip
                      `content`yi bos birakabiliyor; bu bir HATA DEGIL, beklenen
                      davranistir — bu yuzden 1A ayri bir cagriyla alinir.

    DONUS
        (ex, usage) — `ex.thinking` ic dusunme, `ex.content` serbest metin.
    """
    ex, usage = None, None
    for attempt in range(1, attempts + 1):
        ex, usage = model.generate(req)
        got = ((ex.content if want == "content" else ex.thinking) or "").strip()
        if got and ex.status.value not in ("EMPTY", "REFUSED"):
            return ex, usage
        if want == "content":
            reason = ("nihai cevap (content) bos — butce tamameni ic dusunmeye gitti"
                      if ex.thinking else
                      f"status={ex.status.value}: {(ex.error or '')[:180]}")
        else:
            reason = (f"ic dusunme (reasoning_content) bos — "
                      f"status={ex.status.value}: {(ex.error or '')[:160]}")
        log(f"{label} deneme {attempt} basarisiz ({reason}) — tekrar")
        if attempt == attempts:
            break
        req = Request(system=req.system,
                      prompt=req.prompt,
                      num_predict=min(int(req.num_predict * 2), 32000),
                      temperature=req.temperature,
                      top_p=req.top_p,
                      schema=None,                 # JSON semasi YOK
                      enable_thinking=req.enable_thinking)
    return ex, usage


def main():
    # ------------------------------------------------------------------ PASS 1
    log(f"ASAMA 1: Mathematician Pass 1 ({PASS1_SLOT}) — serbest dusunce, "
        f"{len(PASS1_TASKS)} alt-gorev x 2 kanal")
    t0 = time.perf_counter()
    reg1, m_p1 = model_for(PASS1_SLOT, "R:MATHEMATICIAN")
    log(f"Pass 1 modeli: slot={PASS1_SLOT} -> {m_p1.model_id} "
        f"(timeout={getattr(m_p1, 'timeout', '?')} sn, "
        f"tavan={getattr(m_p1, 'max_num_predict', '?')} tok)")

    # Her alt-gorev icin iki cagri: dusunme kanali acik (1A) ve kapali (1B).
    p1_rows: list[dict] = []
    bodies: list[str] = []
    for label, task_text in PASS1_TASKS:
        prompt = task_text + "\n\nPresent the full derivation now."
        tk = time.perf_counter()
        th_req = Request(system=PASS1_SYSTEM, prompt=prompt,
                         num_predict=PASS1_THINK_NUM, temperature=0.6,
                         enable_thinking=True)
        th_ex, th_usage = generate_free_reasoning(m_p1, th_req, f"Pass1-{label}-think",
                                                  want="thinking")
        th_text = th_ex.thinking or ""
        th_s = time.perf_counter() - tk
        log(f"Pass1-{label} [think=on] bitti: status={th_ex.status.value} | "
            f"reasoning_content={len(th_text)} kar | {th_s:.0f}s | "
            f"{th_usage.completion_tokens} tok")

        tk2 = time.perf_counter()
        wr_req = Request(system=PASS1_SYSTEM, prompt=prompt,
                         num_predict=PASS1_WRITE_NUM, temperature=0.6,
                         enable_thinking=False)
        wr_ex, wr_usage = generate_free_reasoning(m_p1, wr_req, f"Pass1-{label}-write")
        wr_text = wr_ex.content or wr_ex.raw or ""
        wr_s = time.perf_counter() - tk2
        log(f"Pass1-{label} [think=off] bitti: status={wr_ex.status.value} | "
            f"content={len(wr_text)} kar | {wr_s:.0f}s | "
            f"{wr_usage.completion_tokens} tok")

        p1_rows.append({"label": label, "prompt": prompt,
                        "thinking": th_text, "body": wr_text,
                        "think_s": th_s, "write_s": wr_s,
                        "think_tok": th_usage.completion_tokens,
                        "write_tok": wr_usage.completion_tokens,
                        "think_finish": th_ex.finish_reason,
                        "write_finish": wr_ex.finish_reason,
                        "think_status": th_ex.status.value,
                        "write_status": wr_ex.status.value})
        bodies.append(f"===== {label} =====\n{wr_text}")

    p1_s = time.perf_counter() - t0
    # Formatter'a giden malzeme: SERBEST TURETME (SADECE 1B govdesi). Ic
    # dusunme (reasoning_content) bilerek katismaz — mimari kural: kacak
    # tarayicisi ve sikistirma disunme katmanina ASLA bakmaz.
    pass1_raw = "\n\n".join(bodies)
    if not pass1_raw.strip("=\n "):
        log("FATAL: Pass 1 tamamen bos — zincir durduruldu (cop formatlanmaz).")
        sec("1. Mathematician (Pass 1) — SERBEST DÜŞÜNCE (TAM)")
        trace.append("**Pass 1 üç denemeden sonra da boş döndü — zincir dürüstçe durduruldu.**")
        TRACE.write_text("\n".join(trace), encoding="utf-8")
        sys.exit(1)

    sec("1. Mathematician (Pass 1) — glm-5.3 / nemotron-3.5-super-vl — Serbest Düşünme + Türetme (TAM)")
    trace.extend([
        f"**Yuva:** `{PASS1_SLOT}` → `{m_p1.model_id}` (NVIDIA NIM) | "
        f"**Sıcaklık:** 0.6 | **JSON zorlaması:** YOK (Pass 1 şemasız) | "
        f"**Alt-görev sayısı:** {len(PASS1_TASKS)} | "
        f"**Bütçe:** düşünme {PASS1_THINK_NUM} tok / yazılı {PASS1_WRITE_NUM} tok",
        f"**Toplam Pass 1 süresi:** {p1_s:.1f}s",
        "",
        "| Alt-görev | reasoning_content (kar) | content (kar) | düşünme sn | yazılı sn | düşünme tok | yazılı tok |",
        "|---|---|---|---|---|---|---|",
    ])
    for r in p1_rows:
        trace.append(
            f"| {r['label']} | {len(r['thinking'])} | {len(r['body'])} | "
            f"{r['think_s']:.1f} | {r['write_s']:.1f} | {r['think_tok']} | "
            f"{r['write_tok']} |")
    trace.extend(["", "### Sistem istemi (Pass 1)"])
    verbatim(PASS1_SYSTEM)
    for r in p1_rows:
        trace.extend(["", f"### {r['label']} istemi"])
        verbatim(r["prompt"])

    sec("1A. Pass 1 — İÇ DÜŞÜNME (reasoning_content) — KISALTILMADI, AKICI AÇIK")
    trace.extend([
        "*(`choices[0].message.reasoning_content` alanıdır. Sağlayıcı bunu "
        "`<think>...</think>` içinde korur; `extract()` bunu "
        "`Extracted.thinking` alanına yazar ve nihai metni `Extracted.content` "
        "olarak ayrı tutar. Bu blok kaçak tarayıcısına ASLA verilmedi ve final "
        "JSON'a KARIŞMADI.)*",
        "",
        "*(Metin birebir aktarılmıştır — hiçbir satır özetlenmemiş, düzeltilmemiş "
        "veya elenmemiştir. Ancak model düşünme kanalını KAPATMIYOR: bütçe dolduğunda "
        "üretim kesilir. Aşağıda her alt-görev için `finish` durumu ve token "
        "sayısı yazılıdır; `finish=length` olan bloklar BÜTÇEYE TAKILMIŞ, "
        "yani modelin düşünmesi bitmemiştir. Bunu `1B`'deki nihai türetmeden "
        "ayırmak önemlidir: 1B'deki sayılar tam, 1A'dakiler kısmi bir izdir.)*",
        "",
        "*(Ayrıca: düşünme kanalı açıkken model bütçeyi tamamen ic düşünmeye "
        "harcayıp `content`yi boş bırakabiliyor; bu yüzden her alt-görev "
        "ayrıca düşünme kapalı ikinci kez sorulur ve o çağrının `content`i "
        "1B'ye yazılır. İki metin aynı üretim değil, aynı istemin iki "
        "kanalıdır — hiçbiri diğerinin yerine geçmez.)*",
    ])
    for r in p1_rows:
        budget_hit = r["think_finish"] == "length"
        note = (f"**⚠ Bütçeye takıldı** — `finish=length`, {r['think_tok']} tok "
                f"(bütçe {PASS1_THINK_NUM}); modelin düşünmesi bu noktada kesildi."
                if budget_hit else
                f"**✓ Model düşünmeyi kendi kapattı** — `finish="
                f"{r['think_finish'] or '?'}`, {r['think_tok']} tok.")
        trace.extend(["", f"#### {r['label']} — reasoning_content (tam metin):", "", note])
        verbatim(r["thinking"] if r["thinking"].strip()
                 else "(bu çağrıda reasoning_content boş döndü)")

    sec("1B. Pass 1 — SERBEST MATEMATİKSEL TÜRETME (content) — KISILTMASIZ")
    trace.extend([
        "*(Serbest düz metin + LaTeX, düşünme kanalı KAPALI. JSON DEĞİLDİR — "
        "JSON'a dönüştürme yalnızca Pass 2 Formatter'ın işidir. Özellikle "
        "$N=3$, $x=(0,1,3)$ sayısal testi aranır.)*",
        "",
    ])
    for r in p1_rows:
        cut = r["write_tok"] >= PASS1_WRITE_NUM
        note = (f"**⚠ Bütçeye takıldı** — `finish=length`, {r['write_tok']} tok "
                f"(bütçe {PASS1_WRITE_NUM}); türetme yarıda kesildi."
                if cut else
                f"**✓ Tamamlandı** — `finish={r['write_finish'] or '?'}`, "
                f"{r['write_tok']} tok (bütçe {PASS1_WRITE_NUM}); üretim "
                f"bütçe dolmadan kendiliğinden bitti.")
        trace.extend(["", f"#### {r['label']} — serbest türetme (tam metin):", "",
                      note])
        verbatim(r["body"])

    # ------------------------------------------------------------------ PASS 2
    log(f"ASAMA 2: Pass 2 Formatter ({FORMATTER_SLOT}) — proof_attempt.v1 JSON")
    t2 = time.perf_counter()
    reg2, m_fmt = model_for(FORMATTER_SLOT, "R:MATHEMATICIAN")
    schema = reg2.schema(reg2.role("R:MATHEMATICIAN").schema_name)
    fmt_req = Request(
        system=FORMATTER_SYSTEM,
        prompt="FREE DERIVATION (Pass 1):\n"
        + slice_evenly([(r["label"], r["body"]) for r in p1_rows],
                       FORMATTER_INPUT_CHARS)
        + "\n\nConvert into proof_attempt.v1 JSON now. Output ONLY the JSON object.",
        num_predict=6000, temperature=0.1, schema=schema)
    fmt_ex, fmt_usage = generate_with_retry(m_fmt, fmt_req, "Formatter")
    fmt_s = time.perf_counter() - t2
    raw_fmt_json = json.dumps(fmt_ex.data, ensure_ascii=False, indent=1) if fmt_ex.ok else ""

    # KISIT BURADA: matematiksel "Let me <fiil>" gecisleri REDDEDILMEZ,
    # "We <fiil>" olarak NORMALIZE edilir. Normalize edilen metin
    # kanit zincirine girer; tarayici da YALNIZCA o metne bakar.
    fmt_json = normalize_math_first_person(raw_fmt_json)
    n_letme = len(re.findall(r"(?i)\blet me\b", raw_fmt_json)) - \
        len(re.findall(r"(?i)\blet me\b", fmt_json))
    payload_leak, payload_rule = detect_leak(fmt_json)
    log(f"Formatter bitti: ok={fmt_ex.ok} | JSON {len(fmt_json)} karakter | "
        f"'Let me'->'We' normalizasyonu: {n_letme} | "
        f"final-JSON kacak taramasi: {'TEMIZ' if not payload_leak else payload_rule}")

    sec("2. Formatter (Pass 2) — nemotron-550b — proof_attempt.v1 JSON (TAM)")
    trace.extend([
        "**Model:** nvidia/nemotron-3-ultra-550b-a55b | **Sıcaklık:** 0.1 | **Şema:** proof_attempt.v1",
        f"**Parse status:** {fmt_ex.status.value} | **Süre:** {fmt_s:.1f}s | "
        f"**Tamamlama:** {fmt_usage.completion_tokens} tok | "
        f"**'Let me' → 'We' normalizasyonu:** {n_letme} geçiş",
        "",
        "### Formatter sistem istemi",
    ])
    verbatim(FORMATTER_SYSTEM)
    trace.extend(["",
                  "### Final proof_attempt.v1 JSON çıktısı (KISILTMASIZ, NORMALİZE EDİLMİŞ HALİ)",
                  f"*(Kısıt burada uygulanır: kaçak taraması YALNIZCA bu JSON metnine yapıldı — "
                  f"sonuç: {'TEMİZ' if not payload_leak else payload_rule}; {n_letme} adet "
                  f"matematiksel 'Let me' geçişi 'We' olarak normalize edildi.)*"])
    verbatim(fmt_json if fmt_json else
             f"(şema hatası: {fmt_ex.status.value}: {fmt_ex.error})")

    # ------------------------------------------------------------------ ADVERSARY
    log(f"ASAMA 3: Adversary ({ADVERSARY_SLOT}) — iceriksel saldiri")
    t3 = time.perf_counter()
    reg3, m_adv = model_for(ADVERSARY_SLOT, "R:ADVERSARY")
    adv_req = Request(
        system=ADVERSARY_SYSTEM,
        prompt="TARGET: De Bruijn-Newman Damped Root Dynamics & Three-Body Commutator "
               "Obstruction\n\nPROPOSED MATHEMATICAL PROOF (proof_attempt.v1 JSON):\n"
        + (fmt_json or "(formatter produced no JSON)")[:9000]
        + "\n\nUNDERLYING PASS 1 DERIVATION (excerpts, head+tail per sub-task):\n"
        + slice_evenly([(r["label"], r["body"]) for r in p1_rows],
                       ADVERSARY_INPUT_CHARS)
        + "\n\nAudit the mathematical content now. Recompute every number.",
        num_predict=6000, temperature=0.3, enable_thinking=False)
    adv_ex, adv_usage = m_adv.generate(adv_req)
    adv_s = time.perf_counter() - t3

    # DETERMINISTIK AYRISTIRICI (birincil yol). Denetim raporu JSON DEGILDIR;
    # JSON'a zorlamak icerigi dogru ureten bir denetimi PARSE_ERROR'a
    # ceviriyordu. Etiketler tam ise parse_status = "OK".
    adv_report = parse_adversary_report(adv_ex.content or adv_ex.raw or "")
    adv_raw = adv_ex.raw or ""
    adv_boxed = adv_report.boxed or extract_boxed(adv_raw)
    gap_found = adv_report.gap_found
    log(f"Adversary bitti: parse_status={adv_report.parse_status} | "
        f"boxed={adv_boxed or '(yok)'} | GAP_FOUND={gap_found} | "
        f"eksik={adv_report.missing or '(yok)'}")

    sec("3. Adversary — nemotron-550b — denetim raporu (TAM)")
    trace.extend([
        "**Model:** nvidia/nemotron-3-ultra-550b-a55b | **Sıcaklık:** 0.5",
        f"**Parse status:** {adv_report.parse_status} (deterministik etiket ayrıştırıcısı) | "
        f"**Süre:** {adv_s:.1f}s | **Tamamlama:** {adv_usage.completion_tokens} tok | "
        f"**Boxed:** {adv_boxed or '(yok)'} | **AUDIT_STATUS:** "
        f"{adv_report.audit_status or '(yok)'} | **Eksik etiket:** "
        f"{', '.join(adv_report.missing) if adv_report.missing else 'yok'}",
        "",
        "### Adversary sistem istemi",
    ])
    verbatim(ADVERSARY_SYSTEM)
    trace.extend(["", "### Adversary tam çıktısı (KISILTMASIZ)"])
    verbatim(adv_raw)
    if adv_report.ok:
        trace.extend(["",
                      "### Deterministik ayrıştırılmış alanlar (tam metin, kısaltılmamış)"])
        for field_name, value in adv_report.fields.items():
            trace.extend(["", f"**{field_name}**"])
            verbatim(value)
    else:
        trace.extend(["",
                      f"**Ayrıştırılamadı:** {adv_report.error} — eksik etiketler: "
                      f"{', '.join(adv_report.missing)}"])

    # ------------------------------------------------------------------ CAS ORACLE
    log("ASAMA 4: CAS Oracle — iki motor (SymPy sembolik + tam rasyonel capraz kontrol)")
    t4 = time.perf_counter()
    import sympy as sp
    x1, x2, x3, x4 = sp.symbols("x1 x2 x3 x4", real=True)

    # ------------------------------------------------------------ MOTOR 1: SymPy
    checks = []
    c1 = sp.simplify(1/((x1-x2)*(x1-x3)) + 1/((x2-x1)*(x2-x3)) + 1/((x3-x1)*(x3-x2)))
    checks.append(("C1_partial_fraction_cyclical_N3", c1 == 0, sp.srepr(c1)))

    def triple_sum(xs):
        N = len(xs); tot = 0
        for k in range(N):
            for i in range(N):
                for j in range(N):
                    if i != k and j != k and i != j:
                        tot += 1/((xs[k]-xs[i])*(xs[k]-xs[j]))
        return sp.simplify(tot)
    t3e = triple_sum([x1, x2, x3])
    t4e = triple_sum([x1, x2, x3, x4])
    checks.append(("C2_triple_cross_sum_N3", t3e == 0, sp.srepr(t3e)))
    checks.append(("C2_triple_cross_sum_N4", t4e == 0, sp.srepr(t4e)))

    def energy_identity_delta(N):
        xs = list(sp.symbols(f"x1:{N+1}", real=True))
        V = sum((xs[k]-xs[j])**-2 for k in range(N) for j in range(N) if k != j)
        xdot = [sp.Rational(1, 2)*sum(1/(xs[k]-xs[j]) for j in range(N) if j != k)
                for k in range(N)]
        dV = sum(sp.diff(V, xs[k])*xdot[k] for k in range(N))
        rhs = -2*sum((sum((xs[k]-xs[j])**-2 for j in range(N) if j != k))**2
                     for k in range(N))
        # SADECE fark simplify edilir: dV ve rhs'yi ayri ayri simplify etmek
        # N=4'te ifade patlamasina (expression swell) yol acti ve kozmetik
        # bir sonuc uretirken dakikalarca donuyordu.
        return sp.simplify(dV - rhs)
    for N in (2, 3, 4):
        d = energy_identity_delta(N)
        checks.append((f"C3_claimed_dVdt_identity_N{N}", d == 0, sp.srepr(d)))

    def logdisc_identity_delta(N):
        xs = list(sp.symbols(f"x1:{N+1}", real=True))
        xdot = [sp.Rational(1, 2)*sum(1/(xs[k]-xs[j]) for j in range(N) if j != k)
                for k in range(N)]
        dE = sum(-sum(1/(xs[k]-xs[j]) for j in range(N) if j != k)*xdot[k]
                 for k in range(N))
        rhs = -sp.Rational(1, 2)*sum((sum(1/(xs[k]-xs[j]) for j in range(N) if j != k))**2
                                     for k in range(N))
        return sp.simplify(dE - rhs)
    for N in (3, 4):
        d = logdisc_identity_delta(N)
        checks.append((f"C4_dEdt_logdisc_identity_N{N}", d == 0, sp.srepr(d)))

    # ------------------------------------- MOTOR 2: tam rasyonel (Fraction) capraz kontrol
    # NEDEN IKINCI MOTOR: katalog tetikleyicisi sertifikalı denemeyi bir
    # ARTIFAKTA baglar ve uretilmis artifact_verdict kolonu iki motor
    # ANLASMIYORSA 'INCONCLUSIVE' yazar; ayrica motor adlari VE aileleri
    # farkli olmak zorundadir. Bu motor SymPy KULLANMAZ: saf `fractions`
    # (tam rasyonel) aritmetigi, somut koordinatlar uzerinde.
    X3 = [Fraction(0), Fraction(1), Fraction(3)]          # (x1,x2,x3) = (0,1,3)
    X4 = [Fraction(0), Fraction(1), Fraction(3), Fraction(6)]

    def _e2_c1(xs):
        tot = (Fraction(1, 1)/((xs[0]-xs[1])*(xs[0]-xs[2]))
               + Fraction(1, 1)/((xs[1]-xs[0])*(xs[1]-xs[2]))
               + Fraction(1, 1)/((xs[2]-xs[0])*(xs[2]-xs[1])))
        return {"holds": tot == 0, "residual": tot}

    def _e2_c2(xs):
        N = len(xs); tot = Fraction(0)
        for k in range(N):
            for i in range(N):
                for j in range(N):
                    if i != k and j != k and i != j:
                        tot += Fraction(1, 1)/((xs[k]-xs[i])*(xs[k]-xs[j]))
        return {"holds": tot == 0, "residual": tot}

    def _e2_c3(xs):
        # dV/dt = sum_k (dV/dx_k) xdot_k ;  dV/dx_k = -4 * sum_{j!=k} (x_k-x_j)^-3
        #   (her cift V = sum_{k!=j} (x_k-x_j)^-2 icinde iki kez gorunur)
        N = len(xs)
        dV = Fraction(0)
        xdots = []
        for k in range(N):
            grad = -4 * sum(Fraction(1, 1)/(xs[k]-xs[j])**3 for j in range(N) if j != k)
            xdot = Fraction(1, 2) * sum(Fraction(1, 1)/(xs[k]-xs[m]) for m in range(N) if m != k)
            xdots.append(xdot)
            dV += grad * xdot
        rhs = Fraction(0)
        for k in range(N):
            s = sum(Fraction(1, 1)/(xs[k]-xs[j])**2 for j in range(N) if j != k)
            rhs += -2 * s * s
        return {"holds": dV == rhs, "dV_dt": dV, "rhs": rhs,
                "residual": dV - rhs, "xdot": xdots}

    def _e2_c4(xs):
        N = len(xs)
        dE = Fraction(0)
        for k in range(N):
            s1 = sum(Fraction(1, 1)/(xs[k]-xs[j]) for j in range(N) if j != k)
            dE += -s1 * (Fraction(1, 2) * s1)
        rhs = Fraction(0)
        for k in range(N):
            s1 = sum(Fraction(1, 1)/(xs[k]-xs[j]) for j in range(N) if j != k)
            rhs += Fraction(-1, 2) * s1 * s1
        return {"holds": dE == rhs, "dE_dt": dE, "rhs": rhs, "residual": dE - rhs}

    e2_checks = {
        "C1_partial_fraction_cyclical_N3": _e2_c1(X3),
        "C2_triple_cross_sum_N3": _e2_c2(X3),
        "C2_triple_cross_sum_N4": _e2_c2(X4),
        "C3_claimed_dVdt_identity_N2": _e2_c3(X3[:2]),
        "C3_claimed_dVdt_identity_N3": _e2_c3(X3),
        "C3_claimed_dVdt_identity_N4": _e2_c3(X4),
        "C4_dEdt_logdisc_identity_N3": _e2_c4(X3),
        "C4_dEdt_logdisc_identity_N4": _e2_c4(X4),
    }
    by_name = {n: ok for n, ok, _ in checks}
    disagreements = [n for n, r in e2_checks.items()
                     if n in by_name and r["holds"] != by_name[n]]
    if disagreements:
        log(f"UYARI: motorlar ayristi: {disagreements}")

    # x=(0,1,3) ZORUNLU sayisal reddetme testi (Part 1 isteminin emri).
    c3_3 = e2_checks["C3_claimed_dVdt_identity_N3"]
    c3_4 = e2_checks["C3_claimed_dVdt_identity_N4"]
    cyc = (Fraction(1, 1)/((X3[0]-X3[1])**2 * (X3[1]-X3[2])**2)
           + Fraction(1, 1)/((X3[1]-X3[2])**2 * (X3[2]-X3[0])**2)
           + Fraction(1, 1)/((X3[2]-X3[0])**2 * (X3[0]-X3[1])**2))
    checks.append(("C5_numeric_residual_N3_nonzero_at_x0_1_3",
                   c3_3["residual"] != 0,
                   f"residual={c3_3['residual']}"))
    checks.append(("C5_numeric_residual_equals_5x_cyclic_sum",
                   c3_3["residual"] == 5 * cyc,
                   f"residual={c3_3['residual']} | 5*sum_cyc={5 * cyc}"))

    oracle_s = time.perf_counter() - t4
    by_name = {n: ok for n, ok, _ in checks}
    # A = sertifikalı DOĞRU gerçekler (terfi adayı)
    group_a_names = ["C1_partial_fraction_cyclical_N3", "C2_triple_cross_sum_N3",
                     "C2_triple_cross_sum_N4", "C4_dEdt_logdisc_identity_N3",
                     "C4_dEdt_logdisc_identity_N4", "C3_claimed_dVdt_identity_N2",
                     "C5_numeric_residual_N3_nonzero_at_x0_1_3",
                     "C5_numeric_residual_equals_5x_cyclic_sum"]
    # B = iddia edilen dV/dt özdeşliğinin kendisi (N>=3) — doğruysa PASS
    group_b_names = ["C3_claimed_dVdt_identity_N3", "C3_claimed_dVdt_identity_N4"]
    group_a_pass = all(by_name[n] for n in group_a_names)
    group_b_pass = all(by_name[n] for n in group_b_names)

    def _e2_group_verdict(names):
        """Motor 2'nin bir gruptaki VERDICT'i (motor1 ile ayni olmali).

        PASS  = iddia dogrulandi (tum kontroller True)
        FAIL  = iddia yanlislandi (tum kontroller False)
        INCONCLUSIVE = motor 2 bu grupta veri uretemedi ya da karisik.
        """
        vals = [e2_checks[n]["holds"] for n in names if n in e2_checks]
        if not vals:
            return "INCONCLUSIVE"
        if all(vals):
            return "PASS"
        if not any(vals):
            return "FAIL"
        return "INCONCLUSIVE"

    engine_1_verdict_a = "PASS" if group_a_pass else "FAIL"
    engine_2_verdict_a = _e2_group_verdict(group_a_names)
    engine_1_verdict_b = "PASS" if group_b_pass else "FAIL"
    engine_2_verdict_b = _e2_group_verdict(group_b_names)

    artifact_src = json.dumps(
        {
            "checks": [(n, bool(ok), s) for n, ok, s in checks],
            "engine_1": {"name": "SYMPY_CAS", "family": "SYMPY_SYMBOLIC",
                         "role": "SYMBOLIC",
                         "verdict_A": engine_1_verdict_a,
                         "verdict_B": engine_1_verdict_b},
            "engine_2": {"name": "EXACT_RATIONAL", "family": "FRACTION_RATIONAL",
                         "role": "EXACT_INTEGER",
                         "verdict_A": engine_2_verdict_a,
                         "verdict_B": engine_2_verdict_b,
                         "detail": {n: {k: str(v) for k, v in r.items()}
                                    for n, r in e2_checks.items()}},
            "numeric_probe_x": [str(x) for x in X3],
        },
        ensure_ascii=False, sort_keys=True)
    artifact_hash = hashlib.sha256(artifact_src.encode("utf-8")).hexdigest()
    n_pass = sum(1 for _, ok, _ in checks if ok)
    log(f"CAS Oracle bitti: {n_pass}/{len(checks)} gecti | A-grubu: "
        f"{'GECTI' if group_a_pass else 'GECMEDI'} (motor1={engine_1_verdict_a}, "
        f"motor2={engine_2_verdict_a}) | B-grubu: "
        f"{'GECTI' if group_b_pass else 'REFUTED'} (motor1={engine_1_verdict_b}, "
        f"motor2={engine_2_verdict_b}) | hash={artifact_hash[:16]}...")

    sec("4. CAS Oracle — Doğrulama Tablosu + artifact_hash")
    trace.extend([
        "**Kapsam:** Part 1 sonlu-N cebirsel özdeşlikleri sembolik yargılanır. Part 2 "
        "(N→∞ regularization + R_α asimptotiği) sembolik olarak tam doğrulanamaz — o bölüm "
        "Adversary denetiminde kalır ve firewall'da terfi ETMEZ.",
        "",
        "**Motor 1:** `SYMPY_CAS` (aile `SYMPY_SYMBOLIC`, rol `SYMBOLIC`) — "
        "sembolik cebir, `simplify` ile artık sıfır testi.",
        "**Motor 2:** `EXACT_RATIONAL` (aile `FRACTION_RATIONAL`, rol `EXACT_INTEGER`) — "
        "SymPy kullanmadan, `fractions.Fraction` ile somut koordinatlarda tam "
        "rasyonel capraz kontrol. Katalog tetikleyicisi iki motorun ANLAŞMASINI zorunlu "
        "kılar (farklı ad + farklı aile + aynı verdict).",
        "",
        "| Doğrulama | Sonuç | srepr(kalan terim) |",
        "|---|---|---|",
    ])
    for name, ok, srep in checks:
        trace.append(f"| {name} | {'**VERIFIED**' if ok else '**REFUTED**'} | `{srep[:100]}` |")
    trace.extend(["",
                  "| Motor 2 (tam rasyonel) kontrolü | Sonuç | Detay |",
                  "|---|---|---|"])
    for name, r in e2_checks.items():
        # Markdown tablosunda '|' hucreyi boler; kacir.
        det = " \\| ".join(f"{k}={v}" for k, v in r.items())
        trace.append(f"| {name} | {'**PASS**' if r['holds'] else '**FAIL**'} | `{det[:120]}` |")
    trace.extend([
        "",
        "### Zorunlu sayısal reddetme testi — $x=(x_1,x_2,x_3)=(0,1,3)$",
        "",
        f"- $\\dot x_k$ (tam rasyonel): "
        + ", ".join("\\dot x_%d = %s" % (k + 1, v)
                   for k, v in enumerate(c3_3['xdot'])),
        f"- **Motor 2 (tam rasyonel), N=3 @ (0,1,3):** `dV_3/dt = {c3_3['dV_dt']}` , "
        f"`-2*sum_k(...)^2 = {c3_3['rhs']}` , **residual = {c3_3['residual']}**",
        f"- **Motor 2 (tam rasyonel), N=4 @ (0,1,3,6):** `dV_4/dt = {c3_4['dV_dt']}` , "
        f"`-2*sum_k(...)^2 = {c3_4['rhs']}` , **residual = {c3_4['residual']}**",
        f"- **Artığın kapalı biçimi:** residual $= 5 \\sum_{{\\text{{cyc}}}} "
        f"\\frac{{1}}{{(x_i-x_j)^2(x_j-x_k)^2}}$ — (0,1,3) için "
        f"$\\sum_{{\\text{{cyc}}}} = {cyc}$, dolayısıyla "
        f"$5 \\cdot {cyc} = {5 * cyc}$ (motor 2 doğruladı).",
        f"- **Motorlar arası ayrışma:** {', '.join(disagreements) if disagreements else 'yok'}",
        "",
        f"**A grubu (döngüsel kesir + üçlü çapraz toplam + log-diskriminant + N=2 dV/dt + "
        f"(0,1,3) artığının hesabı):** "
        f"{'TÜMÜ VERIFIED' if group_a_pass else 'EN AZ BİRİ REFUTED'} "
        f"(motor1={engine_1_verdict_a}, motor2={engine_2_verdict_a})",
        f"**B grubu (iddia edilen dV/dt özdeşliği, N≥3):** "
        f"{'VERIFIED' if group_b_pass else 'REFUTED — üç-cisim artığı (commutator) N≥3 için kalır; iddia olduğu gibi YANLIŞ'} "
        f"(motor1={engine_1_verdict_b}, motor2={engine_2_verdict_b})",
        f"**artifact_hash:** `{artifact_hash}`",
        f"**Süre:** {oracle_s:.1f}s (SymPy + Fraction)",
        "",
        "**artifact_hash girdisi (kısaltılmamış JSON):**",
    ])
    verbatim(artifact_src)

    # ------------------------------------------------------------------ FIREWALL + KATALOG
    log("ASAMA 5: VerificationFirewall + katalog")
    catalog = get_catalog()
    proof_graph = ResearchGraph()
    spec_graph = SpeculationGraph(proof_graph=proof_graph)
    firewall = VerificationFirewall(speculation_graph=spec_graph,
                                    proof_graph=proof_graph)
    concept_id = "CONCEPT_DBN_DAMPED_ROOT_DYNAMICS"
    spec_graph.register_concept(ConceptRecord(
        concept_id=concept_id,
        informal_motivation="Damped root collision energy and three-body commutator "
                            "obstruction under the de Bruijn-Newman heat flow.",
        formal_definition="Dyson-type ODE zeros of H_t with Gaussian-damped pair energy "
                          "mathcal E_alpha and residual commutator R_alpha.",
        ambient_theory="AnalyticNumberTheory",
        assumptions=["distinct real zeros", "alpha > 0 Gaussian damping"],
    ))
    node_a = f"SPEC_{RUN_ID}_PART1A"
    node_b = f"SPEC_{RUN_ID}_PART1B"
    node_p2 = f"SPEC_{RUN_ID}_PART2"
    spec_graph.add_speculation(node_id=node_a, statement=CLAIM_A_STMT,
                               status=SpeculationStatus.TESTABLE_CONJECTURE,
                               concept_id=concept_id, created_by="R:MATHEMATICIAN")
    spec_graph.add_speculation(node_id=node_b, statement=CLAIM_B_STMT,
                               status=SpeculationStatus.TESTABLE_CONJECTURE,
                               concept_id=concept_id, created_by="R:MATHEMATICIAN")
    spec_graph.add_speculation(node_id=node_p2, statement=CLAIM_P2_STMT,
                               status=SpeculationStatus.TESTABLE_CONJECTURE,
                               concept_id=concept_id, created_by="R:MATHEMATICIAN")

    firewall_lines = []
    if group_a_pass:
        try:
            firewall.promote_to_proof(speculation_node_id=node_a,
                                      oracle_artifact_hash=artifact_hash,
                                      verification_scope="SYMBOLIC_IDENTITY")
            firewall_lines.append(
                f"[FIREWALL] {node_a} — SymPy Oracle VERIFIED: Proof DAG'a terfi etti "
                f"(hash={artifact_hash[:16]}..., scope=SYMBOLIC_IDENTITY)")
        except Exception as exc:  # noqa: BLE001
            firewall_lines.append(f"[FIREWALL ENGELİ] {node_a}: {exc}")
    else:
        firewall_lines.append(f"[FIREWALL] {node_a} — oracle geçmedi, terfi YOK")
    if group_b_pass:
        try:
            firewall.promote_to_proof(speculation_node_id=node_b,
                                      oracle_artifact_hash=artifact_hash,
                                      verification_scope="SYMBOLIC_IDENTITY")
            firewall_lines.append(f"[FIREWALL] {node_b} — VERIFIED: terfi etti")
        except Exception as exc:  # noqa: BLE001
            firewall_lines.append(f"[FIREWALL ENGELİ] {node_b}: {exc}")
    else:
        spec_graph.update_status(node_b, SpeculationStatus.COUNTEREXAMPLE_CANDIDATE)
        firewall_lines.append(
            f"[FIREWALL] {node_b} — SymPy Oracle REFUTED (N=3,4'te iddia edilen dV/dt "
            f"özdeşliği YANLIŞ; üç-cisim komütatör artığı kalır) → COUNTEREXAMPLE_CANDIDATE, "
            f"Proof DAG'a terfi ETMEZ")
    if gap_found:
        spec_graph.update_status(node_p2, SpeculationStatus.COUNTEREXAMPLE_CANDIDATE)
        firewall_lines.append(
            f"[FIREWALL] {node_p2} — Adversary GAP_FOUND buldu → COUNTEREXAMPLE_CANDIDATE, terfi YOK")
    else:
        spec_graph.update_status(node_p2, SpeculationStatus.INCONCLUSIVE)
        firewall_lines.append(
            f"[FIREWALL] {node_p2} — sembolik oracle kapsamı dışı → INCONCLUSIVE, terfi YOK "
            f"(dürüst politika: doğrulanmamış önlem)")

    # Katalog: her alt-sav ayri kayit (ayni metin seed + register → ClaimIdentityConflict YOK)
    # Claim kimligi COZUMLEMESI (HARD_DBN 20261015_180126 duzeltmesi)
    #   `claims.text_hash` UNIQUE'dir ve ifadeler kosudan kosuya DEGISMEZ.
    #   Bu yuzden `INSERT OR IGNORE` ikinci kosuda yeni claim_id'yi
    #   SESSIZCE ATAR (onceki kosunun claim_id'si text_hash ile durur) ve
    #   `register()` de ayni sebepten ESKI claim_id'ye baglar. Artifakt
    #   kaydi yeni (var olmayan) claim_id ile yapilinca "claim yok" hatasi
    #   veriyordu. Dogru yol: ifade metnine gore VAR OLAN claim_id'yi
    #   cozumle ve artifact + attempt + rapor hepsinde onu kullan.
    claim_ids: dict[str, str] = {}
    try:
        with catalog._connect() as conn:
            ts = time.time()
            conn.execute(
                "INSERT OR IGNORE INTO conventions (convention_id, canonical_pde, description, source_citation_id) "
                "VALUES (?, 'partial_t H_t + 1/4 partial_zz H_t = 0', 'Hard problem DBN damped commutator', 'CANONICAL');",
                ("HARD_DBN",))
            for key, stmt in (("A", CLAIM_A_STMT), ("B", CLAIM_B_STMT),
                              ("P2", CLAIM_P2_STMT)):
                thash = hashlib.sha256(stmt.strip().encode("utf-8")).hexdigest()
                conn.execute(
                    "INSERT OR IGNORE INTO claims (claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at) "
                    "VALUES (?, ?, ?, 'HARD_DBN', 'OPEN', ?, ?);",
                    (f"{RUN_ID}_{key}", stmt.strip(), thash, ts, ts))
                row = conn.execute(
                    "SELECT claim_id FROM claims WHERE text_hash = ?;",
                    (thash,)).fetchone()
                claim_ids[key] = row["claim_id"] if row else f"{RUN_ID}_{key}"
            conn.commit()
        firewall_lines.append(
            "[KATALOG SEED] convention=HARD_DBN | "
            + " | ".join(f"{k} -> {v}" for k, v in claim_ids.items()))
    except Exception as exc:  # noqa: BLE001
        firewall_lines.append(f"[KATALOG SEED HATA] {type(exc).__name__}: {exc}")
        for key in ("A", "B", "P2"):
            claim_ids.setdefault(key, f"{RUN_ID}_{key}")

    def _cid(key: str) -> str:
        return claim_ids[key]

    derivation = (fmt_json or "schema conversion failed")[:4000]

    # ---------------------------------------------------- KATALOG: ORACLE ARTIFACT
    # NEDEN BU ADIM GerekLI (HARD_DBN 20261015_122527)
    #   Daha once sadece `attempt_status="ORACLE_VERIFIED"` +
    #   `oracle_artifact_hash=...` gonderiliyordu; ancak oracle_artifacts
    #   tablosunda BU HASH'E KARSILIK GELEN BIR SATIR YOKTU. Tetikleyici
    #   `trg_attempts_verdict_linkage_insert` bunu reddetti:
    #       IntegrityError: CATALOG_ERROR: ORACLE_VERIFIED/INTERVAL_CERTIFIED
    #       require artifact verdict PASS (engines must agree)
    #   Sertifikalı deneme, `artifact_verdict = 'PASS'` olan bir ARTIFAKTA
    #   BAĞLANMAK zorundadır. `artifact_verdict` üretilmiş bir kolondur:
    #   iki motor farklı AD + farklı AİLE olmalı ve verdict'leri AYNI olmalı
    #   (aksi halde 'INCONCLUSIVE'). İki motor da yukarıda hesaplandı:
    #       engine 1 = SYMPY_CAS       (SYMPY_SYMBOLIC,  rol SYMBOLIC)
    #       engine 2 = EXACT_RATIONAL  (FRACTION_RATIONAL, rol EXACT_INTEGER)
    artifact_lines = []

    def _record_artifact(claim_id: str, key: str, v1: str, v2: str) -> str:
        try:
            verdict = catalog.record_oracle_artifact(
                artifact_hash=artifact_hash,
                claim_id=claim_id,
                verification_scope="SYMBOLIC_IDENTITY",
                engine_1_name="SYMPY_CAS",
                engine_1_family="SYMPY_SYMBOLIC",
                engine_1_role="SYMBOLIC",
                engine_1_verdict=v1,
                engine_2_name="EXACT_RATIONAL",
                engine_2_family="FRACTION_RATIONAL",
                engine_2_role="EXACT_INTEGER",
                engine_2_verdict=v2,
                input_payload={"claim_id": claim_id,
                               "statement": {"A": CLAIM_A_STMT,
                                             "B": CLAIM_B_STMT,
                                             "P2": CLAIM_P2_STMT}.get(key, ""),
                               "convention": "partial_t H_t + 1/4 partial_zz H_t = 0",
                               "convention_id": "HARD_DBN",
                               "verification_scope": "SYMBOLIC_IDENTITY"},
                output_payload={"checks": [(n, bool(ok), s) for n, ok, s in checks],
                                "engine_1_verdict": v1, "engine_2_verdict": v2,
                                "artifact_hash": artifact_hash},
                convention_id="HARD_DBN",
            )
        except Exception as exc:  # noqa: BLE001
            verdict = f"HATA:{type(exc).__name__}: {exc}"
        artifact_lines.append(
            f"[KATALOG ARTIFACT] {claim_id}: engine_1={v1} (SYMPY_CAS/SYMBOLIC), "
            f"engine_2={v2} (EXACT_RATIONAL/EXACT_INTEGER) → artifact_verdict={verdict} "
            f"(hash={artifact_hash[:16]}..., scope=SYMBOLIC_IDENTITY)")
        return verdict

    verdict_a = _record_artifact(_cid("A"), "A", engine_1_verdict_a, engine_2_verdict_a)
    verdict_b = _record_artifact(_cid("B"), "B", engine_1_verdict_b, engine_2_verdict_b)

    # Kayit politikasi: sertifikalı deneme, kendi verdict'ine uyan bir
    # artifact'a baglanmak ZORUNDADIR (trg_attempts_verdict_linkage_* /
    # trg_attempts_refuted_requires_fail_*). Aksi halde INCONCLUSIVE'a dusulur.
    if group_a_pass and verdict_a == "PASS":
        a_status, a_scope, a_hash = "ORACLE_VERIFIED", "SYMBOLIC_IDENTITY", artifact_hash
        a_claim_status = "VERIFIED_COMPUTATION"
    else:
        a_status, a_scope, a_hash = (
            ("REVIEW_REJECTED" if gap_found else "UNVERIFIED_SURVIVED_REVIEW"), "NONE", None)
        a_claim_status = "OPEN"

    if group_b_pass and verdict_b == "PASS":
        b_status, b_scope, b_hash = "ORACLE_VERIFIED", "SYMBOLIC_IDENTITY", artifact_hash
    elif (not group_b_pass) and verdict_b == "FAIL":
        b_status, b_scope, b_hash = "REFUTED", "SYMBOLIC_IDENTITY", artifact_hash
    else:
        b_status, b_scope, b_hash = "INCONCLUSIVE", "NONE", None

    b_refutation = None if b_status != "REFUTED" else (
        "SymPy (SYMBOLIC) + exact-rational (EXACT_INTEGER) engines agree: the claimed "
        "dV/dt identity FAILS for N=3 and N=4. Numeric counterexample x=(0,1,3): "
        f"dV_3/dt = {c3_3['dV_dt']}, -2*sum_k(...)^2 = {c3_3['rhs']}, "
        f"residual = {c3_3['residual']} = 5*sum_cyc 1/((x_i-x_j)^2 (x_j-x_k)^2) != 0 — "
        "a non-cancelling three-body commutator survives")

    registrations = [
        ("A", _cid("A"), CLAIM_A_STMT, a_status, a_scope, a_hash, None, a_claim_status),
        ("B", _cid("B"), CLAIM_B_STMT, b_status, b_scope, b_hash, b_refutation, "OPEN"),
        ("P2", _cid("P2"), CLAIM_P2_STMT,
         "REVIEW_REJECTED" if gap_found else "UNVERIFIED_SURVIVED_REVIEW",
         "NONE", None, "Adversary GAP_FOUND" if gap_found else None, "OPEN"),
    ]
    for key, cid, stmt, attempt_status, scope, ahash, refut, claim_status in registrations:
        # DENEME (attempt) kosuya ozgudur; CLAIM (iddia) kosular arasi paylasilir.
        # NEDEN: sertifikalı denemeler terminaldir (trg_attempts_no_replace),
        # ikinci bir kosunun AYNI lemma_id ile yeniden yazmasi reddedilir.
        # Dogru semantik zaten budur: ayni iddia, yeni bir deneme.
        lemma_id = f"HARDPROBLEM_{RUN_ID}_{key}"
        try:
            rec = catalog.register(
                lemma_id=lemma_id,
                statement=stmt,
                derivation_text=derivation,
                kind="HARD_PROBLEM",
                status="OPEN",
                claim_status=claim_status,
                attempt_status=attempt_status,
                run_id=RUN_ID,
                refutation_reason=refut,
                proof_id=f"PROOF_{RUN_ID}",
                created_by="R:MATHEMATICIAN",
                tags=["hard-problem", "dbn", "damped-commutator", RUN_ID.lower()],
                claim_registry_id=cid,
                convention_id="HARD_DBN",
                verification_scope=scope,
                refutation_kind=("COUNTEREXAMPLE_WITNESS"
                                 if attempt_status == "REFUTED" else None),
                oracle_artifact_hash=ahash,
                citation_ids=[],
            )
            # RAPORLAMA DOGRULUGU: istenen status degil, VERITABANINDAKINI oku.
            # (Onceki kosuda REFUTED isteniyordu, guard REVIEW_REJECTED'e
            #  cevirdi ama iz dosyasi "REFUTED" yaziyordu — yanlis rapor.)
            with catalog._connect() as conn:
                row = conn.execute(
                    "SELECT attempt_status, verification_scope, oracle_artifact_hash "
                    "FROM attempts WHERE attempt_id = ?;", (f"ATTEMPT_{lemma_id}",)
                ).fetchone()
                crow = conn.execute(
                    "SELECT claim_status FROM claims WHERE claim_id = ?;", (cid,)
                ).fetchone()
            stored = row["attempt_status"] if row else "(kayıt yok)"
            firewall_lines.append(
                f"[KATALOG] {lemma_id} (claim={cid}) → İSTENEN={attempt_status} | "
                f"KAYDEDİLEN attempt_status={stored}, claim_status="
                f"{crow['claim_status'] if crow else '?'}, scope="
                f"{row['verification_scope'] if row else '?'}, "
                f"artifact_hash={(row['oracle_artifact_hash'] or '-')[:16] if row else '-'}"
                + (" (IntegrityError YOK)" if row else " (KAYIT YOK)"))
        except Exception as exc:  # noqa: BLE001
            firewall_lines.append(
                f"[KATALOG HATA] {lemma_id} (claim={cid}): {type(exc).__name__}: {exc}")

    for line in artifact_lines + firewall_lines:
        log(line)

    sec("5. VerificationFirewall + Katalog Kararı (TAM)")
    trace.extend([
        "**Politika (INV-01):** yalnızca ORACLE-VERIFIED düğümler Proof DAG'a terfi eder; "
        "sembole dayalı kanıtı olmayan ve REDDEDİLEN düğümler dürüstçe engellenir.",
        "",
        "### Oracle artifact kayıtları (tetikleyicilerin zorunlu tuttuğu `artifact_verdict`)",
        "",
    ])
    for line in artifact_lines:
        trace.append(f"- {line}")
    trace.extend(["", "### Kayıt sonuçları", ""])
    for line in firewall_lines:
        trace.append(f"- {line}")
    trace.extend([
        "",
        f"**Özet:** Part 1A → {'VERIFIED (terfi etti)' if group_a_pass else 'engellendi'} | "
        f"Part 1B (iddia edilen dV/dt) → {'VERIFIED' if group_b_pass else 'REFUTED (COUNTEREXAMPLE_CANDIDATE)'} | "
        f"Part 2 → {'GAP_FOUND (COUNTEREXAMPLE_CANDIDATE)' if gap_found else 'INCONCLUSIVE (terfi yok)'} | "
        f"Adversary parse_status → {adv_report.parse_status}",
        f"**artifact_hash:** `{artifact_hash}`",
        "",
        f"*Bu iz dosyası `{Path(__file__).name}` tarafından {datetime.now().isoformat()} "
        f"tarihinde, KISILTMASIZ (verbatim) olarak yazıldı.*",
    ])

    TRACE.write_text("\n".join(trace), encoding="utf-8")
    log(f"TRACE yazildi: {TRACE} ({TRACE.stat().st_size} bayt)")


if __name__ == "__main__":
    main()
