"""
scripts/run_p_vs_np_soak.py — Autonomous P vs NP & Computational Complexity Research Soak Runner

Follows the REINMANN Two-Pass Formatter & Epistemic Firewall Architecture:
  1. Two-Pass Deduction: R:MATHEMATICIAN (free reasoning) -> R:FORMATTER (strict schema, 0 leaks)
  2. Three Great Barriers Gate: Relativization, Natural Proofs, Algebrization + NC-17..NC-22
  3. Non-LLM Oracle Arbitration: CASOracle + PvsNPComplexityOracle (SymPy, exact rational Fourier,
     Karchmer-Wigderson rank, Mignon-Ressayre Hessian rank, constructive Resolution DAG)
  4. Normalized SQLite Schema v12/v13 Catalog + Dual-Graph VerificationFirewall promotion
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import logging
import os
import re
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

_soak_slot = os.environ.get("REINMANN_SOAK_SLOT")
if _soak_slot and "REINMANN_DEFAULT_SLOT" not in os.environ:
    os.environ["REINMANN_DEFAULT_SLOT"] = _soak_slot

from reinmann.catalog.lemma_catalog import LemmaCatalog, get_catalog
from reinmann.core.response import ParseStatus, strip_think
from reinmann.curriculum.citation_resolver import CANONICAL_CITATIONS
from reinmann.curriculum.complexity_barrier_validator import validate_complexity_barrier_convention
from reinmann.curriculum.conventions import CANONICAL_CONVENTIONS
from reinmann.curriculum.milestones import (
    get_p_vs_np_curriculum,
    get_p_vs_np_novel_seeds,
    synthesize_dynamic_conjecture_via_llm,
)
from reinmann.experiments.p_vs_np_barriers import PvsNPNegativeControlsSuite
from reinmann.experiments.p_vs_np_dual_wing import (
    DualWingBus,
    UPPER_WING,
    run_upper_wing_workbench_probe,
)
from reinmann.gate.complexity_barrier_gate import ComplexityBarrierGate
from reinmann.graph.firewall import VerificationFirewall
from reinmann.graph.model import ConceptRecord, SpeculationStatus
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.speculation_graph import SpeculationGraph
from reinmann.knowledge.p_vs_np_kb import get_p_vs_np_kb
from reinmann.llm.base import Request, Usage
from reinmann.llm.providers.fallback import FallbackModel
from reinmann.llm.providers.openrouter import is_free_openrouter_model
from reinmann.llm.registry import get_registry
from reinmann.verify.cas_oracle import get_cas_oracle
from scripts.run_nemotron_soak import (
    detect_leak,
    extract_adversary_flaw,
    extract_boxed,
    normalize_math_first_person,
    parse_structured_math_output,
)

FREE_OPENROUTER_CHAIN: tuple[str, ...] = (
    "or-ernie-5.5-flash-free",
    "or-nemotron-550b-free",
    "or-nemotron-120b-free",
    "or-nemotron-lightning-free",
    "or-nemotron-nano-30b-free",
    "or-gemma4-31b-free",
    "or-openrouter-free",
)


def _build_free_openrouter_model(reg, primary_slot: str | None = None):
    order: list[str] = []
    if primary_slot and primary_slot in FREE_OPENROUTER_CHAIN:
        order.append(primary_slot)
    elif primary_slot:
        s_meta = reg.slot(primary_slot)
        if s_meta and is_free_openrouter_model(str(s_meta.get("served_name") or "")):
            order.append(primary_slot)
    for slot_id in FREE_OPENROUTER_CHAIN:
        if slot_id not in order:
            order.append(slot_id)
    chain = None
    for slot_id in reversed(order):
        m = reg._create_from_slot(slot_id)
        if m is None:
            continue
        chain = m if chain is None else FallbackModel(m, chain, slot_id, "free-openrouter-chain")
    return chain


def _compress_draft_for_formatter(text: str, max_chars: int = 5000) -> str:
    raw = (text or "").strip()
    if len(raw) <= max_chars:
        return raw
    head_len = max_chars // 2 - 40
    tail_len = max_chars - head_len - 40
    return f"{raw[:head_len]}\n\n[... INTERMEDIATE ALGEBRA OMITTED ...]\n\n{raw[-tail_len:]}"


_TEMPLATE_PLACEHOLDERS = (
    "<result>",
    "<exact",
    "<proposition>",
    "<proof>",
    "<precise",
    "<rigorous",
    "<final",
    "<answer>",
    "state the mathematical proposition here",
    "state the proof steps here",
    "put exact final result here",
    "without repeating [claim_id]",
)

_META_COT_SUBSTRINGS = (
    "we need answer",
    "they want output",
    "they provided",
    "four labeled sections",
    "need output only",
    "user's request",
    "output only the four",
    "format mathematical draft",
    "let's check what",
    "need maybe ",
    "need infer ",
    "need produce ",
    "need decide ",
    "need include ",
    "need likely ",
    "need no meta",
    "we must output only",
    "the user provided a draft",
    "we need infer",
    "</think",
)


def _strip_topic_prefix(stmt: str, title: str = "") -> str:
    s = (stmt or "").strip()
    if title and s.lower().startswith(title.strip().lower() + ":"):
        return s[len(title.strip()) + 1:].strip()
    return s


def _is_template_echo(parsed: dict, topic_title: str = "") -> bool:
    """Reject template-echoed, meta-CoT-polluted, or malformed outputs."""
    if not parsed:
        return True
    stmt = str(parsed.get("statement") or "").strip()
    concl = str(parsed.get("conclusion") or "").strip()
    body = str(parsed.get("full_text") or "").strip()
    core_stmt = _strip_topic_prefix(stmt, topic_title)
    combined = f"{stmt}\n{concl}\n{body}".lower()
    if any(tok in combined for tok in _TEMPLATE_PLACEHOLDERS):
        return True
    if any(mc in combined for mc in _META_COT_SUBSTRINGS):
        return True
    if stmt.upper().startswith("[CLAIM_ID]") or core_stmt.upper().startswith("[CLAIM_ID]"):
        return True
    core_low = core_stmt.lower()
    if any(tag in core_low for tag in ("[claim_id]:", "[statement]:", "[argument]:", "[conclusion]:")):
        return True
    body_low = body.lower()
    if body_low.count("[statement]:") > 1 or body_low.count("[conclusion]:") > 1:
        return True
    if core_stmt and len(core_stmt) < 15:
        return True
    if concl in ("...", "…"):
        return True
    if concl.count("{") != concl.count("}"):
        return True
    if concl.startswith("<") and concl.endswith(">"):
        return True
    return False


_COT_META_PREFIXES = (
    "we need",
    "the user",
    "user ",
    "let's ",
    "i need",
    "i'm ",
    "i should",
    "to solve this",
    "first, let",
    "wait,",
    "let me ",
    "need output",
    "need follow",
    "need produce",
    "they want",
    "they provided",
    "actually user",
)


def _salvage_structured_draft(
    content_text: str,
    thinking_text: str,
    topic: dict,
    extra_text: str = "",
) -> dict | None:
    """Non-hallucinating structural extraction if model produced clean math + \\boxed{} (or theorem body) without proper tags."""
    candidates = [t for t in (content_text, extra_text, thinking_text) if t and t.strip()]
    is_milestone = topic.get("expected_status") in ("KNOWN_THEOREM", "KNOWN_CONDITIONAL")
    for raw in candidates:
        cleaned, _ = strip_think(raw)
        body = (cleaned or raw).strip()
        clean_lines = [
            ln for ln in body.splitlines()
            if not ln.strip().upper().startswith(("[CLAIM_ID]:", "[STATEMENT]:", "[ARGUMENT]:", "[CONCLUSION]:"))
        ]
        clean_body = "\n".join(clean_lines).strip()
        clean_low = clean_body.lower()
        if any(mc in clean_low for mc in _META_COT_SUBSTRINGS):
            continue
        if any(tok in clean_low for tok in _TEMPLATE_PLACEHOLDERS):
            continue

        boxed = (extract_boxed(body) or extract_boxed(raw) or "").strip()
        if boxed and (
            (boxed.startswith("<") and boxed.endswith(">"))
            or boxed in ("...", "…")
            or boxed.count("{") != boxed.count("}")
            or any(tok in boxed.lower() for tok in _TEMPLATE_PLACEHOLDERS)
            or any(mc in boxed.lower() for mc in _META_COT_SUBSTRINGS)
        ):
            boxed = ""
        if not boxed:
            if is_milestone and len(clean_body) >= 120:
                boxed = "THEOREM_VERIFIED"
            else:
                continue
        lines = [ln.strip().lstrip("*#- ") for ln in clean_lines if len(ln.strip()) >= 20]
        stmt = ""
        for ln in lines:
            low = ln.lower()
            if low.startswith(_COT_META_PREFIXES):
                continue
            if any(mc in low for mc in _META_COT_SUBSTRINGS):
                continue
            if any(tok in low for tok in _TEMPLATE_PLACEHOLDERS):
                continue
            if not detect_leak(ln)[0]:
                stmt = ln[:900]
                break
        if not stmt or len(clean_body) < 40:
            continue
        stmt = normalize_math_first_person(stmt)
        if detect_leak(f"{stmt}\n{boxed}")[0]:
            continue
        arg_text = clean_body[:9000]
        m_code = re.search(r"```(?:python|py)?\s*\n.*?\n```", raw, re.DOTALL | re.IGNORECASE)
        if m_code and m_code.group(0) not in arg_text:
            arg_text = f"{arg_text}\n\n[VERIFICATION_CODE]:\n{m_code.group(0)}"
        wrapped = (
            f"[CLAIM_ID]: {topic['id']}\n"
            f"[STATEMENT]: {stmt}\n"
            f"[ARGUMENT]:\n{arg_text}\n"
            f"[CONCLUSION]: \\boxed{{{boxed}}}"
        )
        res = parse_structured_math_output(wrapped, topic["id"], topic["title"])
        if res.get("valid") and not _is_template_echo(res, topic.get("title", "")):
            return res
    return None


def _infer_pvsnp_kb_category(tid: str, title: str, conv_id: str) -> str:
    """Maps a P vs NP oracle discovery to its true scientific KB category."""
    blob = f"{tid} {title} {conv_id}".upper()
    if any(k in blob for k in ("PERMANENT", "RYSER", "HESSIAN", "VALIANT", "VP_VS_VNP", "GCT")):
        return "ALGEBRAIC_GCT"
    if any(k in blob for k in ("RESOLUTION", "PHP_", "PIGEONHOLE", "BSW", "DRAT", "3SAT", "CNF")):
        return "PROOF_COMPLEXITY_SAT"
    if any(k in blob for k in ("MCSP", "META_COMPLEXITY", "MIN_CIRCUIT")):
        return "META_COMPLEXITY_MCSP"
    if any(
        k in blob
        for k in (
            "FOURIER", "HASTAD", "TRIBES", "MOD3", "SMOLENSKY", "HUANG",
            "SENSITIVITY", "KARCHMER", "WIGDERSON", "DISJ_", "SUNFLOWER",
            "MONOTONE", "CIRCUIT", "SHANNON", "APPROX_DEGREE", "KHRAPCHENKO",
        )
    ):
        return "CIRCUIT_LOWER_BOUNDS"
    return "BARRIERS_AND_MAGNIFICATION"


def _is_oversized_legacy_topic(topic: dict) -> bool:
    """Identifies legacy high-dimension dynamic seeds (>64x64) that cause SymPy timeouts."""
    tid = str(topic.get("id", ""))
    if not tid.startswith("PVSNP_DISC_") or "DYNAMIC" not in tid:
        return False
    title = str(topic.get("title", ""))
    m_q = re.search(r"\bQ_(\d+)\b", title)
    if m_q and int(m_q.group(1)) > 6:
        return True
    m_d = re.search(r"\bDISJ_(\d+)\b", title)
    if m_d and int(m_d.group(1)) > 6:
        return True
    m_r = re.search(r"Ryser[^\n]*\bn=(\d+)", title)
    if m_r and int(m_r.group(1)) > 12:
        return True
    m_p = re.search(r"PHP_(\d+)\^(\d+)", title)
    if m_p and int(m_p.group(2)) > 12:
        return True
    return False


def _verify_milestone_output_content(tid: str, parsed: dict, oracle: Any) -> tuple[bool, str]:
    """Prevents rubber-stamp ORACLE_VERIFIED for milestones by checking the LLM's actual derived content."""
    full_text = str(parsed.get("full_text") or "").strip()
    concl = str(parsed.get("conclusion") or "").strip()
    if len(full_text) < 120:
        return False, f"MILESTONE_TOO_SHORT (len={len(full_text)} < 120)"
    combined = f"{concl} {full_text}"
    low = combined.lower()

    if tid == "PVSNP_M0_00_SHANNON_CIRCUIT_COUNTING_LOWER_BOUND":
        ok, missing = oracle._values_present(combined, [65536.0], rel_tol=1e-5)
        return (ok, "OK" if ok else f"missing {missing}")
    if tid == "PVSNP_M0_01_COOK_LEVIN_3SAT_GADGET_REDUCTION":
        ok_nums, _ = oracle._values_present(combined, [3.0, 4.0], rel_tol=1e-5)
        ok_sym = ("k-3" in low.replace(" ", "") and "k-2" in low.replace(" ", ""))
        ok = bool(ok_nums or ok_sym)
        return (ok, "OK" if ok else "missing k=6 gadget counts (3, 4) or (k-3, k-2)")
    if tid == "PVSNP_M0_02_BAKER_GILL_SOLOVAY_RELATIVIZATION_BARRIER":
        ok = ("pspace" in low) and ("tqbf" in low or "oracle" in low)
        return (ok, "OK" if ok else "missing PSPACE/TQBF separation argument")
    if tid == "PVSNP_M0_03_KARP_LIPTON_CONDITIONAL_PH_COLLAPSE":
        ok = (
            any(k in low for k in ("sigma_2", "\\sigma_2", "sigma2", "pi_2", "\\pi_2", "second level", "σ_2", "π_2"))
            and ("p/poly" in low or "nonuniform" in low or "non-uniform" in low)
        )
        return (ok, "OK" if ok else "missing Sigma_2^P collapse or P/poly conditionality")
    if tid == "PVSNP_M1_01_SMOLENSKY_AC0_PARITY_POLYNOMIAL_DEGREE":
        ok = (
            any(k in low for k in ("f_3", "\\mathbb{f}_3", "mod 3", "gf(3)", "f3"))
            and ("degree" in low or "deg" in low)
        )
        return (ok, "OK" if ok else "missing F_3 polynomial degree derivation")
    if tid == "PVSNP_M1_02_RAZBOROV_SUNFLOWER_MONOTONE_CLIQUE":
        ok_n, _ = oracle._values_present(combined, [49.0], rel_tol=1e-5)
        ok = ok_n and ("tardos" in low or "monotone" in low)
        return (ok, "OK" if ok else "missing Sunflower bound 49 or Tardos/monotone note")
    if tid == "PVSNP_M1_03_KARCHMER_WIGDERSON_FORMULA_DEPTH_COMMUNICATION":
        ok_16, _ = oracle._values_present(combined, [16.0], rel_tol=1e-5)
        ok = ok_16 and ("khrapchenko" in low or "5" in combined or "rank" in low)
        return (ok, "OK" if ok else "missing Khrapchenko bound 16 or KW rank")
    if tid == "PVSNP_M2_01_MIGNON_RESSAYRE_PERMANENT_HESSIAN_RANK":
        ok_8, _ = oracle._values_present(combined, [8.0], rel_tol=1e-5)
        ok = ok_8 and ("hessian" in low or "perm" in low)
        return (ok, "OK" if ok else "missing Hessian rank 8")
    if tid == "PVSNP_M2_02_BEN_SASSON_WIGDERSON_RESOLUTION_WIDTH_PHP":
        ok_22, _ = oracle._values_present(combined, [22.0], rel_tol=1e-5)
        ok = ok_22 and ("php" in low or "resolution" in low or "12" in combined)
        return (ok, "OK" if ok else "missing PHP_3^4 clause count 22 or Resolution derivation")
    if tid == "PVSNP_M2_03_HUANG_SENSITIVITY_DEGREE_HYPERCUBE_SPECTRAL":
        ok_vals, _ = oracle._values_present(combined, [2.0, 256.0], rel_tol=1e-5)
        ok = ok_vals or ("256" in combined and ("sqrt(4)" in low.replace(" ", "") or "eigenvalue" in low))
        return (ok, "OK" if ok else "missing Huang Q_4 bound (256, 2)")
    if tid == "PVSNP_M3_01_RAZBOROV_RUDICH_NATURAL_PROOFS_BARRIER":
        ok_4096, _ = oracle._values_present(combined, [4096.0], rel_tol=1e-5)
        ok = ok_4096 and ("natural" in low or "largeness" in low or "prf" in low)
        return (ok, "OK" if ok else "missing largeness threshold 4096")
    if tid == "PVSNP_M3_02_AARONSON_WIGDERSON_ALGEBRIZATION_BARRIER":
        ok = (
            any(k in low for k in ("multilinear", "algebriz", "low-degree", "low degree"))
            and ("degree" in low or "deg" in low or "n" in low)
        )
        return (ok, "OK" if ok else "missing multilinear/algebrization degree bound")
    return True, "OK"

REPORTS_DIR = ROOT / "reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)
REPORT_JSON = REPORTS_DIR / "p_vs_np_soak_report.json"
REPORT_MD = REPORTS_DIR / "p_vs_np_soak_live.md"
REPORT_LOG = REPORTS_DIR / "p_vs_np_soak_run.log"
HEARTBEAT_FILE = REPORTS_DIR / "heartbeat_p_vs_np.txt"


def _setup_logging(out_dir: Path | None = None) -> None:
    log_dir = Path(out_dir) if out_dir is not None else REPORTS_DIR
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "p_vs_np_soak_run.log"
    logging.basicConfig(
        level=logging.INFO,
        format="[%(asctime)s] %(levelname)s [%(name)s]: %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(str(log_path), mode="w", encoding="utf-8"),
        ],
    )


logger = logging.getLogger("reinmann.p_vs_np_soak_runner")


def _atomic_write_text(path: Path, text: str) -> None:
    """Thread-safe atomic file replacement on POSIX/Windows."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".{path.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _is_kimi_model(model: Any) -> bool:
    model_id = str(getattr(model, "model_id", "") or "").lower()
    family = str(getattr(model, "family", "") or "").lower()
    return ("kimi" in model_id) or family.startswith("kimi")


def _resolve_pass1_thinking_and_budget(
    model: Any,
    thinking_mode: str = "auto",
) -> tuple[bool | None, int, float]:
    """Returns (enable_thinking, num_predict, top_p) for Pass 1 generation."""
    mode = (thinking_mode or "auto").strip().lower()
    is_kimi = _is_kimi_model(model)
    top_p = 0.95 if is_kimi else 1.0
    if mode == "on":
        return (None, 16384, top_p)
    if mode == "off":
        return (False, 8192, top_p)
    if is_kimi:
        return (None, 16384, 0.95)
    return (False, 8192, 1.0)


def update_live_markdown(data: dict, report_md_path: Path = REPORT_MD) -> None:
    funnel = data.get("yield_funnel", {})
    t_acc = data.get("token_accounting", {})
    nc = data.get("negative_controls_telemetry", {})
    dg = data.get("dual_graph_telemetry", {})
    md = [
        "# REINMANN — P vs NP & Hesaplamalı Karmaşıklık Otonom Araştırma Koşusu",
        "",
        f"- **Koşu ID:** `{data['run_id']}`",
        f"- **Durum:** `{data['status']}`",
        f"- **Model / Slot:** `{data.get('model_identifier', 'N/A')}`",
        f"- **İşçi / Düşünme Modu:** `workers={data.get('workers', 1)}` | `thinking={data.get('thinking_mode', 'auto')}` | `adversary={data.get('enable_adversary_review', False)}`",
        f"- **Geçen Süre:** `{data['elapsed_minutes']:.1f} / {data['target_minutes']} dakika`",
        f"- **Tamamlanan Tur:** `{data['completed_rounds']}`",
        "",
        "## Token & Format Muhasebesi",
        f"- **Toplam Token:** `{t_acc.get('total_tokens', 0):,}` (Prompt: `{t_acc.get('prompt_tokens', 0):,}`, Completion: `{t_acc.get('completion_tokens', 0):,}`)",
        f"- **Format Reddi Oranı:** `{data.get('format_rejection_rate_pct', 0.0)}%` (`{funnel.get('format_rejected', 0)}` / `{funnel.get('rounds_attempted', 0)}`)",
        "",
        "## Monotonik Verim Hunisi",
        f"- **Rounds Attempted:** `{funnel.get('rounds_attempted', 0)}`",
        f"- **Well-Formed (2-Pass, Leaks=0):** `{funnel.get('well_formed', 0)}`",
        f"- **CAS/Complexity Oracle Evaluated:** `{funnel.get('cas_oracle_evaluated', 0)}`",
        f"- **Literature Matched:** `{funnel.get('literature_matched', 0)}`",
        f"- **Inconclusive / Review Rejected:** `{funnel.get('inconclusive_attempts', 0)}`",
        f"- **Novel Promoted:** `{funnel.get('novel_claims_promoted', 0)}`",
        "",
        "## Üç Büyük Engel & Negatif Kontroller (NC-17..NC-22)",
        f"- **Negatif Kontrol Savunması:** `{nc.get('passed_rejections', 0)} / {nc.get('total_negative_controls', 8)}` (`all_defenses_intact={nc.get('all_defenses_intact', False)}`)",
        f"- **Proof DAG Terfi:** `{dg.get('promoted_to_proof_dag', 0)}` | **Engellenen:** `{dg.get('blocked_unverified', 0)}`",
        "",
    ]
    dw = data.get("dual_wing_telemetry") or {}
    if dw.get("enabled"):
        ws = dw.get("wing_stats", {})
        lw = ws.get("LOWER_WING", {})
        uw = ws.get("UPPER_WING", {})
        md.extend([
            "## İki Kanatlı Araştırma (`P != NP` <-> `P = NP`)",
            f"- **Kanat A (`P != NP` Alt Sınır):** Tur `{lw.get('rounds', 0)}` | Onay `{lw.get('oracle_verified', 0)}` | Engel/Red `{lw.get('blocked', 0) + lw.get('format_rejected', 0)}`",
            f"- **Kanat B (`P = NP` Üst Sınır/Sıkıştırma):** Tur `{uw.get('rounds', 0)}` | Onay `{uw.get('oracle_verified', 0)}` | Engel/Red `{uw.get('blocked', 0) + uw.get('format_rejected', 0)}`",
            f"- **Kanatlar Arası İletişim:** `{dw.get('total_exchanges', 0)}` mesaj alışverişi",
            "",
        ])
    md.extend([
        "## Son Turlar",
        "",
        "| Tur | Kanat | Konu | Karar | Kapsam | Token | Durum |",
        "|:---:|:---:|:---|:---:|:---:|:---:|:---:|",
    ])
    for r in data["rounds"][-10:]:
        wing_lbl = r.get("wing", "STD")
        md.append(
            f"| {r['round']} | `{wing_lbl}` | {r['topic_title']} | {r.get('adversary_verdict', 'N/A')} | "
            f"`{r.get('verification_scope', 'NONE')}` | {r.get('tokens', 0)} | `{r.get('status', 'N/A')}` |"
        )
    _atomic_write_text(report_md_path, "\n".join(md))


def _resolve_effective_claim_id(catalog, default_cid: str, target_stmt: str) -> str:
    """Resolves canonical claim_id by text_hash so CASOracle and LemmaCatalog never split claim_id."""
    clean_stmt = (target_stmt or "").strip()
    if not clean_stmt:
        return default_cid
    thash = hashlib.sha256(clean_stmt.encode("utf-8")).hexdigest()
    try:
        with catalog._connect() as conn:
            row = conn.execute("SELECT claim_id FROM claims WHERE text_hash = ?;", (thash,)).fetchone()
            if row and row[0]:
                return str(row[0])
    except Exception:  # noqa: BLE001
        pass
    return default_cid


def _seed_pvsnp_claims(catalog, topics: list[dict]) -> None:
    """Seeds canonical citations, conventions, and OPEN P vs NP claims cleanly."""
    with catalog._connect() as conn:
        conn.execute(
            "INSERT OR IGNORE INTO citations (citation_id, authors, title, venue, year) "
            "VALUES ('CANONICAL', 'System', 'Canonical Math Corpus', 'Reinmann', 2026);"
        )
        for cid, cit in CANONICAL_CITATIONS.items():
            conn.execute(
                "INSERT OR IGNORE INTO citations (citation_id, authors, title, venue, year, arxiv_id, doi, url) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?);",
                (cid, cit.authors, cit.title, cit.venue, cit.year, cit.arxiv_id, cit.doi, cit.url),
            )
        for conv_id, conv in CANONICAL_CONVENTIONS.items():
            src_cit = conv.source_citation_id if conv.source_citation_id in CANONICAL_CITATIONS else "CANONICAL"
            conn.execute(
                "INSERT OR IGNORE INTO conventions (convention_id, canonical_pde, description, source_citation_id) "
                "VALUES (?, ?, ?, ?);",
                (conv_id, conv.canonical_pde, conv.description, src_cit),
            )
        for m in topics:
            c_row = conn.execute("SELECT claim_id FROM claims WHERE claim_id = ?;", (m["id"],)).fetchone()
            if not c_row:
                clean_stmt = m["target_statement"].strip()
                thash = hashlib.sha256(clean_stmt.encode("utf-8")).hexdigest()
                t_row = conn.execute("SELECT claim_id FROM claims WHERE text_hash = ?;", (thash,)).fetchone()
                conv = m.get("convention_id", "STANDARD")
                now_ts = time.time()
                if t_row and t_row[0]:
                    target_cid = str(t_row[0])
                else:
                    target_cid = m["id"]
                    conn.execute(
                        "INSERT OR IGNORE INTO conventions (convention_id, canonical_pde, description, source_citation_id) "
                        "VALUES (?, 'N/A', 'Auto-registered P vs NP convention', 'CANONICAL');",
                        (conv,),
                    )
                    conn.execute(
                        "INSERT OR IGNORE INTO claims (claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at) "
                        "VALUES (?, ?, ?, ?, 'OPEN', ?, ?);",
                        (target_cid, clean_stmt, thash, conv, now_ts, now_ts),
                    )
                for cit in m.get("citation_ids", []):
                    conn.execute(
                        "INSERT OR IGNORE INTO citations (citation_id, authors, title, venue, year) "
                        "VALUES (?, 'System', 'Complexity Reference', 'Reinmann', 2026);",
                        (cit,),
                    )
                    conn.execute("INSERT OR IGNORE INTO claim_citations (claim_id, citation_id) VALUES (?, ?);", (target_cid, cit))
                target_status = m.get("expected_status", "OPEN")
                if target_status in ("KNOWN_THEOREM", "KNOWN_CONDITIONAL"):
                    conn.execute("UPDATE claims SET claim_status = ?, updated_at = ? WHERE claim_id = ?;", (target_status, now_ts, target_cid))
        conn.commit()


def run_pvsnp_soak(
    duration_minutes: int = 30,
    max_rounds: int | None = None,
    db_path: Path | None = None,
    model_override=None,
    reports_dir: Path | None = None,
    kb_path: Path | None = None,
    free_openrouter_only: bool = False,
    dynamic_path: Path | None = None,
    skip_oversized_legacy: bool = True,
    wing_mode: str = "standard",
    workers: int = 1,
    thinking_mode: str = "auto",
    enable_adversary_review: bool = False,
    stagger_s: float = 0.0,
) -> dict:
    workers = max(1, int(workers))
    run_id = f"PVSNP_SOAK_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    logger.info("=" * 75)
    logger.info("REINMANN OTONOM P vs NP ARAŞTIRMA KOŞUSU [RUN ID: %s]", run_id)
    logger.info(
        "Hedef Süre: %d dakika | Max Tur: %s | Workers: %d | Thinking: %s | Adversary: %s",
        duration_minutes,
        max_rounds or "sinirsiz",
        workers,
        thinking_mode,
        enable_adversary_review,
    )
    logger.info("=" * 75)

    out_dir = Path(reports_dir) if reports_dir is not None else REPORTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    report_json = out_dir / "p_vs_np_soak_report.json"
    report_md = out_dir / "p_vs_np_soak_live.md"
    heartbeat_file = out_dir / "heartbeat_p_vs_np.txt"

    milestones = get_p_vs_np_curriculum()
    all_novel_seeds = get_p_vs_np_novel_seeds(dyn_path=dynamic_path)
    novel_seeds = (
        [s for s in all_novel_seeds if not _is_oversized_legacy_topic(s)]
        if skip_oversized_legacy
        else all_novel_seeds
    )
    if skip_oversized_legacy and len(novel_seeds) < len(all_novel_seeds):
        logger.info(
            "Eski buyuk boyutlu dinamik tohum filtrelendi: %d -> %d tohum",
            len(all_novel_seeds), len(novel_seeds),
        )
    topics: list[dict] = []
    for idx in range(max(len(milestones), len(novel_seeds))):
        if idx < len(milestones):
            topics.append(milestones[idx])
        if idx < len(novel_seeds):
            topics.append(novel_seeds[idx])
    seen_topic_ids = {t["id"] for t in topics}
    start_time = time.time()
    target_seconds = duration_minutes * 60
    catalog = LemmaCatalog(db_path=db_path) if db_path is not None else get_catalog()
    reg = get_registry()
    req_slot = os.environ.get("REINMANN_DEFAULT_SLOT", "")
    if model_override is not None:
        model = model_override
    elif free_openrouter_only or req_slot.startswith("or-"):
        model = _build_free_openrouter_model(reg, primary_slot=req_slot or None)
        logger.info("Ucretsiz OpenRouter zinciri aktif (%s)", getattr(model, "model_id", "unknown"))
    else:
        model = reg.model("R:MATHEMATICIAN")

    adv_model = None
    if enable_adversary_review:
        if model_override is not None or free_openrouter_only or req_slot.startswith("or-"):
            adv_model = model
        else:
            adv_model = reg.model("R:ADVERSARY") or model

    oracle = get_cas_oracle()
    if db_path is not None:
        from reinmann.verify.cas_oracle import CASOracle
        oracle = CASOracle(precision_dps=35, db_path=db_path)
    proof_graph = ResearchGraph()
    spec_graph = SpeculationGraph(proof_graph=proof_graph)
    firewall = VerificationFirewall(speculation_graph=spec_graph, proof_graph=proof_graph)

    health = model.health()
    if not health.get("ok"):
        logger.error("Model saglik kontrolu basarisiz: %s", health.get("error"))
        return {"status": "HEALTH_FAILED", "error": health.get("error")}

    nc_suite = PvsNPNegativeControlsSuite(firewall=firewall, spec_graph=spec_graph, proof_graph=proof_graph)
    nc_report = nc_suite.run_all_negative_controls()
    barrier_cert = ComplexityBarrierGate.generate_barrier_gate_certificate(n_vars=4)
    logger.info("NC-17..22 Savunma Matrisi: %d/%d | BarrierCert=%s",
                nc_report["passed_rejections"], nc_report["total_negative_controls"], barrier_cert.certificate_hash[:12])

    _seed_pvsnp_claims(catalog, topics)
    kb = get_p_vs_np_kb(kb_path=kb_path)
    wing_bus = DualWingBus(exchange_path=out_dir / "dual_wing_exchange.json") if wing_mode == "dual" else None

    soak_data: dict = {
        "run_id": run_id,
        "domain": "p_vs_np",
        "wing_mode": wing_mode,
        "workers": workers,
        "thinking_mode": thinking_mode,
        "enable_adversary_review": enable_adversary_review,
        "status": "RUNNING",
        "model_identifier": getattr(model, "model_id", "unknown"),
        "start_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "target_minutes": duration_minutes,
        "elapsed_minutes": 0.0,
        "completed_rounds": 0,
        "format_rejected_count": 0,
        "provider_refusals_count": 0,
        "dynamic_conjectures_added": 0,
        "kb_discoveries_added": 0,
        "format_rejection_rate_pct": 0.0,
        "token_accounting": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        "yield_funnel": {
            "rounds_attempted": 0,
            "format_rejected": 0,
            "well_formed": 0,
            "cas_oracle_evaluated": 0,
            "literature_matched": 0,
            "unverified_survived_review": 0,
            "inconclusive_attempts": 0,
            "novel_claims_promoted": 0,
        },
        "dual_graph_telemetry": {
            "concepts_registered": 0,
            "speculation_nodes": 0,
            "firewall_inspections": 0,
            "promoted_to_proof_dag": 0,
            "blocked_unverified": 0,
        },
        "negative_controls_telemetry": nc_report,
        "barrier_gate_certificate_hash": barrier_cert.certificate_hash,
        "knowledge_base_stats": kb.stats(),
        "per_topic_stats": {},
        "catalog_stats": {},
        "rounds": [],
    }

    state_lock = threading.RLock()
    oracle_lock = threading.Lock()
    in_flight_topic_ids: set[str] = set()
    pending_dynamic: list[dict] = []
    next_round_idx = 0

    def _flush_progress_locked(r_rec: dict) -> None:
        soak_data["rounds"].append(r_rec)
        soak_data["rounds"].sort(key=lambda r: int(r.get("round", 0)))
        completed_n = len(soak_data["rounds"])
        soak_data["completed_rounds"] = completed_n
        soak_data["elapsed_minutes"] = round((time.time() - start_time) / 60, 2)
        soak_data["last_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        soak_data["catalog_stats"] = catalog.stats()
        soak_data["format_rejection_rate_pct"] = round(
            (soak_data["format_rejected_count"] / max(1, completed_n)) * 100.0, 1
        )
        _atomic_write_text(report_json, json.dumps(soak_data, ensure_ascii=False, indent=2))
        update_live_markdown(soak_data, report_md)

    def _try_synthesize_dynamic_topic_locked() -> bool:
        try:
            dyn = synthesize_dynamic_conjecture_via_llm(model, domain="p_vs_np", dyn_path=dynamic_path)
            if dyn and dyn.get("id") and dyn["id"] not in seen_topic_ids:
                clean_dyn_stmt = str(dyn.get("target_statement") or "").strip()
                dyn_thash = hashlib.sha256(clean_dyn_stmt.encode("utf-8")).hexdigest()
                with catalog._connect() as _c_chk:
                    _dup_row = _c_chk.execute(
                        "SELECT claim_id FROM claims WHERE text_hash = ?;",
                        (dyn_thash,),
                    ).fetchone()
                if _dup_row and _dup_row[0] != dyn["id"]:
                    dyn["id"] = str(_dup_row[0])
                if dyn["id"] not in seen_topic_ids:
                    _seed_pvsnp_claims(catalog, [dyn])
                    topics.append(dyn)
                    pending_dynamic.append(dyn)
                    seen_topic_ids.add(dyn["id"])
                    soak_data["dynamic_conjectures_added"] += 1
                    logger.info("Yeni dinamik varsayim sentezlendi: %s", dyn["id"])
                    return True
        except Exception as exc:
            logger.warning("Dinamik varsayim sentezi atlandi: %s", exc)
        return False

    def _reserve_next_job() -> tuple[int, dict, str] | None:
        nonlocal next_round_idx
        with state_lock:
            if (time.time() - start_time) >= target_seconds:
                return None
            if max_rounds is not None and next_round_idx >= max_rounds:
                return None
            next_round_idx += 1
            r_idx = next_round_idx

            did_periodic_synth = False
            if r_idx > 1 and r_idx % 8 == 0 and (max_rounds is None or max_rounds >= 8):
                did_periodic_synth = True
                _try_synthesize_dynamic_topic_locked()

            avail_dyn_idx = next(
                (i for i, tp in enumerate(pending_dynamic) if tp["id"] not in in_flight_topic_ids),
                None,
            )
            if avail_dyn_idx is not None:
                topic = pending_dynamic.pop(avail_dyn_idx)
            elif pending_dynamic and workers == 1:
                topic = pending_dynamic.pop(0)
            else:
                def _topic_priority(item: tuple[int, dict]) -> tuple[int, int, int]:
                    idx_pos, tp = item
                    st = soak_data["per_topic_stats"].get(tp["id"], {})
                    # Prioritize topics below Firewall's 3-verification cap and with fewest attempts
                    return (1 if st.get("oracle_verified", 0) >= 3 else 0, st.get("attempts", 0), idx_pos)

                candidate_topics = [tp for tp in topics if tp["id"] not in in_flight_topic_ids] or topics
                _, topic = min(enumerate(candidate_topics), key=_topic_priority)
                best_verified = soak_data["per_topic_stats"].get(topic["id"], {}).get("oracle_verified", 0)
                if (
                    best_verified >= 3
                    and not did_periodic_synth
                    and (max_rounds is None or max_rounds >= 8)
                    and _try_synthesize_dynamic_topic_locked()
                ):
                    avail_after = next(
                        (i for i, tp in enumerate(pending_dynamic) if tp["id"] not in in_flight_topic_ids),
                        None,
                    )
                    if avail_after is not None:
                        topic = pending_dynamic.pop(avail_after)

            tid = topic["id"]
            in_flight_topic_ids.add(tid)
            t_stat = soak_data["per_topic_stats"].setdefault(
                tid, {"attempts": 0, "oracle_verified": 0, "format_rejected": 0, "tokens": 0}
            )
            t_stat["attempts"] += 1
            soak_data["yield_funnel"]["rounds_attempted"] += 1
            active_wing = wing_bus.select_wing(r_idx) if wing_bus is not None else "STANDARD"
            _atomic_write_text(
                heartbeat_file,
                f"Tur {r_idx} (in_flight={len(in_flight_topic_ids)}, wing={active_wing}) - {datetime.now().isoformat()}",
            )
            return r_idx, topic, active_wing

    def _execute_round(r_idx: int, topic: dict, active_wing: str) -> dict:
        """Executes network inference, workbench probes, and oracle verification outside state_lock."""
        r_t0 = time.perf_counter()
        tid = topic["id"]
        is_kimi = _is_kimi_model(model)
        p1_think, p1_budget, p1_top_p = _resolve_pass1_thinking_and_budget(model, thinking_mode)
        p2_top_p = 0.95 if is_kimi else 1.0
        p2_temp = 0.6 if is_kimi else 0.0

        round_record: dict = {
            "round": r_idx,
            "topic_id": tid,
            "topic_title": topic["title"],
            "wing": active_wing,
            "thinking_mode": thinking_mode,
            "tokens": 0,
            "served_model": getattr(model, "model_id", "unknown"),
            "adversary_verdict": "PENDING",
            "verification_scope": "NONE",
            "status": "IN_PROGRESS",
            "duration_s": 0.0,
        }
        prompt_tok_sum = 0
        comp_tok_sum = 0

        upper_witness = ""
        wing_briefing = ""
        if wing_bus is not None:
            if active_wing == UPPER_WING:
                upper_witness, _ = run_upper_wing_workbench_probe(topic)
            wing_briefing = wing_bus.build_cross_wing_briefing(
                active_wing,
                topic,
                upper_probe_summary=upper_witness,
            )

        conv_id = topic.get("convention_id", "STANDARD")
        topic_for_probe = dict(topic)
        if kb_path is not None:
            topic_for_probe["kb_path"] = kb_path
        with oracle_lock:
            pre_probe = oracle.run_computational_pre_probe(topic_for_probe) if topic.get("is_novel") else ""
        kb_context = kb.build_agent_context(f"{tid} {topic['title']} {conv_id}", max_entries=3)
        matrix_hint = ""
        prompt_low = f"{tid} {topic['title']} {topic['prompt']}".lower()
        if (
            "hessian" in prompt_low
            or "8x8" in prompt_low
            or "16x16" in prompt_low
            or "9x9" in prompt_low
            or "matrix" in prompt_low
            or "disj_" in prompt_low
            or "tensor" in prompt_low
        ):
            matrix_hint = (
                "\n[CONCISENESS HINT]: For large (>=4x4) matrices or Hessians, use structured block/symbolic reasoning "
                "instead of printing entry-by-entry arrays; state exact ranks/eigenvalues/traces cleanly in \\boxed{...}. "
                "In SymPy [VERIFICATION_CODE], use top-level sp.kronecker_product(A, B) (never .kron() or .tensor_product()) "
                "and keep explicit dense sp.Matrix checks to dimensions <= 32x32 (use symbolic n checks for larger dimensions) to stay fast under 12s.\n"
            )
        verif_hint = (
            "# REQUIRED for discovery/dynamic problems: MUST use symbolic SymPy constructs "
            "(sp.symbols('n'), sp.simplify(...), sp.Matrix, sp.solve, sp.binomial, or sp.factorial) — "
            "plain integer arithmetic without symbolic/CAS ops is rejected; set RESULT_VALUE = ... and VERIFIED = bool(...)"
            if topic.get("is_novel")
            else "# Optional SymPy verification using symbolic sp.symbols/sp.Matrix, RESULT_VALUE = ..., VERIFIED = bool(...)"
        )
        math_system = (
            "You are R:MATHEMATICIAN in the REINMANN P vs NP & Computational Complexity Research System.\n"
            "Obey the Three Great Barriers (Baker-Gill-Solovay Relativization, Razborov-Rudich Natural Proofs, Aaronson-Wigderson Algebrization) and Tardos (1988) monotone vs general circuit separation.\n"
            "Never claim P != NP or P = NP without full formal separation.\n"
            "Be mathematically rigorous yet concise so your full answer fits cleanly. Never echo template placeholders inside [STATEMENT] or \\boxed{}.\n"
            "Format strictly as:\n"
            f"[CLAIM_ID]: {tid}\n"
            "[STATEMENT]: <precise complexity proposition>\n"
            "[ARGUMENT]:\n<rigorous derivation>\n"
            f"[VERIFICATION_CODE]:\n```python\n{verif_hint}\n```\n"
            "[CONCLUSION]: \\boxed{<exact numerical/symbolic answer>}"
        )
        math_prompt = (
            f"[CONVENTION]: {conv_id}\n"
            f"{kb_context}\n\n"
            f"{pre_probe}\n\n"
            f"{wing_briefing}\n\n"
            f"{matrix_hint}"
            f"[TARGET PROBLEM]:\n{topic['prompt']}\n\n"
            "Present the formal derivation and exact \\boxed{...} answer now:"
        )

        try:
            m_ex, m_usage = model.generate(
                Request(
                    system=math_system,
                    prompt=math_prompt,
                    num_predict=p1_budget,
                    temperature=0.6 if is_kimi else 0.1,
                    top_p=p1_top_p,
                    enable_thinking=p1_think,
                )
            )
        except Exception as exc:
            logger.warning("Tur %d LLM uretim hatasi: %s", r_idx, exc)
            round_record["adversary_verdict"] = "PROVIDER_REFUSED"
            round_record["status"] = "PROVIDER_REFUSED"
            round_record["duration_s"] = round(time.perf_counter() - r_t0, 2)
            time.sleep(5.0)
            return {
                "round_idx": r_idx,
                "tid": tid,
                "topic": topic,
                "conv_id": conv_id,
                "active_wing": active_wing,
                "upper_witness": upper_witness,
                "round_record": round_record,
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "provider_refused": True,
                "parsed": {"valid": False},
                "current_raw": "",
            }

        prompt_tok_sum += m_usage.prompt_tokens
        comp_tok_sum += m_usage.completion_tokens
        round_record["tokens"] += m_usage.prompt_tokens + m_usage.completion_tokens
        if m_usage.served_model:
            round_record["served_model"] = m_usage.served_model

        if m_ex.status == ParseStatus.REFUSED and not (m_ex.content or m_ex.thinking or m_ex.raw or "").strip():
            logger.warning("Tur %d saglayici tarafindan reddedildi: %s", r_idx, m_ex.error)
            round_record["adversary_verdict"] = "PROVIDER_REFUSED"
            round_record["status"] = "PROVIDER_REFUSED"
            round_record["duration_s"] = round(time.perf_counter() - r_t0, 2)
            time.sleep(5.0)
            return {
                "round_idx": r_idx,
                "tid": tid,
                "topic": topic,
                "conv_id": conv_id,
                "active_wing": active_wing,
                "upper_witness": upper_witness,
                "round_record": round_record,
                "prompt_tokens": prompt_tok_sum,
                "completion_tokens": comp_tok_sum,
                "provider_refused": True,
                "parsed": {"valid": False},
                "current_raw": "",
            }

        current_raw = m_ex.content or m_ex.raw or ""
        parsed = parse_structured_math_output(current_raw, tid, topic["title"])
        if parsed["valid"] and _is_template_echo(parsed, topic["title"]):
            parsed = dict(parsed, valid=False, reason="TEMPLATE_ECHO_REJECTED")
        if not parsed["valid"] and not parsed.get("leaked"):
            # Try zero-cost deterministic salvage from clean Pass 1 content before invoking Pass 2 Formatter
            salvaged_p1 = _salvage_structured_draft(m_ex.content or "", "", topic)
            if salvaged_p1 is not None:
                parsed = salvaged_p1
        f_content = ""
        if not parsed["valid"] and not parsed.get("leaked"):
            formatter_sys = (
                "You are R:FORMATTER. Output ONLY the four labeled sections directly in minimal tokens with NO <think> block and NO placeholder strings. "
                "Preserve any ```python [VERIFICATION_CODE] block verbatim inside [ARGUMENT] if present. Do NOT write meta-commentary:\n"
                f"[CLAIM_ID]: {tid}\n"
                "[STATEMENT]: <proposition>\n"
                "[ARGUMENT]: <proof>\n"
                "[CONCLUSION]: \\boxed{<result>}"
            )
            draft = _compress_draft_for_formatter(m_ex.content or m_ex.thinking or m_ex.raw or "", max_chars=3000)
            if draft:
                try:
                    f_ex, f_usage = model.generate(
                        Request(
                            system=formatter_sys,
                            prompt=f"Draft:\n{draft}\n\nFormatted:",
                            num_predict=6144,
                            temperature=p2_temp,
                            top_p=p2_top_p,
                            enable_thinking=False,
                        )
                    )
                    prompt_tok_sum += f_usage.prompt_tokens
                    comp_tok_sum += f_usage.completion_tokens
                    round_record["tokens"] += f_usage.prompt_tokens + f_usage.completion_tokens
                    if f_usage.served_model:
                        round_record["served_model"] = f_usage.served_model
                    f_content = f_ex.content or f_ex.raw or ""
                    current_raw = f_content
                    parsed = parse_structured_math_output(current_raw, tid, topic["title"])
                    if parsed["valid"] and _is_template_echo(parsed, topic["title"]):
                        parsed = dict(parsed, valid=False, reason="TEMPLATE_ECHO_REJECTED")
                except Exception as exc:
                    logger.warning("Tur %d formatter hatasi: %s", r_idx, exc)

        if not parsed["valid"] and not parsed.get("leaked"):
            salvaged = _salvage_structured_draft(
                m_ex.content or "",
                m_ex.thinking or "",
                topic,
                extra_text=f_content,
            )
            if salvaged is not None:
                parsed = salvaged
        elif parsed["valid"] and _is_template_echo(parsed, topic["title"]):
            parsed = dict(parsed, valid=False, reason="TEMPLATE_ECHO_REJECTED")

        if (
            not parsed["valid"]
            and not parsed.get("leaked")
            and parsed.get("reason") in ("EMPTY_OUTPUT", "EMPTY_OUTPUT_AFTER_THINK")
        ):
            retry_prompt = (
                f"{math_prompt}\n\n"
                "[URGENT CONCISENESS OVERRIDE]: Your previous reply spent all tokens in <think> with empty output. "
                "Respond in <= 25 concise lines with [CLAIM_ID], [STATEMENT], [ARGUMENT], [VERIFICATION_CODE] (if required), "
                "and [CONCLUSION]: \\boxed{...}. Minimize <think>."
            )
            try:
                r_ex, r_usage = model.generate(
                    Request(
                        system=math_system,
                        prompt=retry_prompt,
                        num_predict=4096,
                        temperature=p2_temp,
                        top_p=p2_top_p,
                        enable_thinking=False,
                    )
                )
                prompt_tok_sum += r_usage.prompt_tokens
                comp_tok_sum += r_usage.completion_tokens
                round_record["tokens"] += r_usage.prompt_tokens + r_usage.completion_tokens
                if r_usage.served_model:
                    round_record["served_model"] = r_usage.served_model
                r_content = r_ex.content or r_ex.raw or ""
                if r_content.strip():
                    current_raw = r_content
                    parsed = parse_structured_math_output(current_raw, tid, topic["title"])
                    if parsed["valid"] and _is_template_echo(parsed, topic["title"]):
                        parsed = dict(parsed, valid=False, reason="TEMPLATE_ECHO_REJECTED")
                    if not parsed["valid"] and not parsed.get("leaked"):
                        salvaged_r = _salvage_structured_draft(r_ex.content or "", "", topic)
                        if salvaged_r is not None:
                            parsed = salvaged_r
            except Exception as exc:
                logger.warning("Tur %d bos-cikti toparlama hatasi: %s", r_idx, exc)

        if not parsed["valid"]:
            round_record["adversary_verdict"] = "FORMAT_REJECTED"
            round_record["status"] = "FORMAT_REJECTED"
            round_record["duration_s"] = round(time.perf_counter() - r_t0, 2)
            return {
                "round_idx": r_idx,
                "tid": tid,
                "topic": topic,
                "conv_id": conv_id,
                "active_wing": active_wing,
                "upper_witness": upper_witness,
                "round_record": round_record,
                "prompt_tokens": prompt_tok_sum,
                "completion_tokens": comp_tok_sum,
                "provider_refused": False,
                "parsed": parsed,
                "current_raw": current_raw,
            }

        m_statement = parsed["statement"]
        full_claim_text = f"{m_statement}\n{parsed['full_text']}"

        # Optional secondary Adversary critique pass (NC-17..22 & deductive gaps)
        if enable_adversary_review and adv_model is not None:
            adv_is_kimi = _is_kimi_model(adv_model)
            adv_system = (
                "You are R:ADVERSARY in REINMANN. Audit the candidate complexity proof ONLY for deductive gaps, "
                "quantifier drops, missing hypotheses, or Three Great Barriers violations (NC-17..NC-22). "
                "Reply strictly in 2 lines:\n"
                "VERDICT: PASS | REJECT_GAP\n"
                "CRITIQUE: <concise 1-sentence reason>"
            )
            adv_prompt = (
                f"[CLAIM_ID]: {tid}\n[CONVENTION]: {conv_id}\n"
                f"[STATEMENT]: {m_statement[:900]}\n"
                f"[ARGUMENT_EXCERPT]: {parsed.get('full_text', '')[:3500]}\n"
                f"[CONCLUSION]: {parsed.get('conclusion', '')[:300]}"
            )
            try:
                a_ex, a_usage = adv_model.generate(
                    Request(
                        system=adv_system,
                        prompt=adv_prompt,
                        num_predict=2048,
                        temperature=0.6 if adv_is_kimi else 0.2,
                        top_p=0.95 if adv_is_kimi else 1.0,
                        enable_thinking=False,
                    )
                )
                a_toks = a_usage.prompt_tokens + a_usage.completion_tokens
                prompt_tok_sum += a_usage.prompt_tokens
                comp_tok_sum += a_usage.completion_tokens
                round_record["tokens"] += a_toks
                a_raw = (a_ex.content or a_ex.raw or "").strip()
                m_v = re.search(r"VERDICT\s*:\s*(PASS|REJECT_GAP)", a_raw, re.IGNORECASE)
                m_c = re.search(r"CRITIQUE\s*:\s*(.+)", a_raw, re.IGNORECASE | re.DOTALL)
                adv_verdict = m_v.group(1).upper() if m_v else "PASS"
                adv_summary = (m_c.group(1).strip() if m_c else a_raw)[:300]
                round_record["adversary_critique"] = {
                    "verdict": adv_verdict,
                    "summary": adv_summary,
                    "tokens": a_toks,
                }
            except Exception as exc:
                logger.warning("Tur %d adversary denetim hatasi: %s", r_idx, exc)
                round_record["adversary_critique"] = {
                    "verdict": "ERROR",
                    "summary": str(exc)[:200],
                    "tokens": 0,
                }

        barrier_check = validate_complexity_barrier_convention(full_claim_text, conv_id)
        bp = dict(topic.get("barrier_properties") or {})
        gate_audit = ComplexityBarrierGate.audit_proof_strategy(
            technique_name=f"{topic['id']} ({conv_id})",
            uses_black_box_simulation=bool(bp.get("uses_black_box_simulation", False)),
            inspects_circuit_or_transition_table=bool(bp.get("inspects_circuit_or_transition_table", True)),
            n_vars=int(bp.get("n_vars", 4)),
            circuit_class=str(bp.get("circuit_class", "AC0")),
            property_fraction_log2=float(bp.get("property_fraction_log2", -8.0)),
            is_polytime_constructive=bool(bp.get("is_polytime_constructive", False)),
            uses_low_degree_extension_only=bool(bp.get("uses_low_degree_extension_only", False)),
            exploits_boolean_hypercube_bit_locality=bool(bp.get("exploits_boolean_hypercube_bit_locality", True)),
        )
        fw_rejected_reason = None
        try:
            firewall.verify_negative_controls(
                full_claim_text,
                claim_type=topic.get("expected_status", "OPEN"),
            )
        except Exception as fw_exc:  # noqa: BLE001
            fw_rejected_reason = f"{type(fw_exc).__name__}: {fw_exc}"

        oracle_artifact_hash = None
        verification_scope = "NONE"
        refutation_reason = None
        refutation_kind = None
        claim_status = topic.get("expected_status", "OPEN")
        attempt_status = "UNVERIFIED_SURVIVED_REVIEW"
        verdict = "NO_GAP"
        ov = None
        milestone_content_ok = True
        barrier_rejected = False

        if not barrier_check["valid"] or not gate_audit.all_barriers_addressed or fw_rejected_reason:
            verdict = "BARRIER_MISMATCH"
            attempt_status = "REVIEW_REJECTED"
            barrier_rejected = True
            reasons = []
            if not barrier_check["valid"]:
                reasons.append(barrier_check["reason"])
            if not gate_audit.all_barriers_addressed:
                reasons.extend(gate_audit.blocking_barriers)
            if fw_rejected_reason:
                reasons.append(fw_rejected_reason)
            refutation_reason = "; ".join(reasons)
            refutation_kind = "ANALYTIC_OBSTRUCTION"
        else:
            with oracle_lock:
                effective_tid = _resolve_effective_claim_id(catalog, tid, topic["target_statement"])
                canonical_dispatch = {
                    "PVSNP_M0_00_SHANNON_CIRCUIT_COUNTING_LOWER_BOUND": lambda: oracle.verify_canonical_shannon_circuit_counting_bound(4, 2, claim_id=effective_tid, convention_id=conv_id),
                    "PVSNP_M0_01_COOK_LEVIN_3SAT_GADGET_REDUCTION": lambda: oracle.verify_canonical_cook_levin_3sat_gadget(claim_id=effective_tid, convention_id=conv_id),
                    "PVSNP_M0_02_BAKER_GILL_SOLOVAY_RELATIVIZATION_BARRIER": lambda: oracle.verify_canonical_complexity_barrier_theorem(claim_id=effective_tid, convention_id=conv_id),
                    "PVSNP_M0_03_KARP_LIPTON_CONDITIONAL_PH_COLLAPSE": lambda: oracle.verify_canonical_complexity_barrier_theorem(claim_id=effective_tid, convention_id=conv_id),
                    "PVSNP_M1_01_SMOLENSKY_AC0_PARITY_POLYNOMIAL_DEGREE": lambda: oracle.verify_canonical_p_vs_np_circuit_bound("PARITY", 4, claim_id=effective_tid, convention_id=conv_id),
                    "PVSNP_M1_02_RAZBOROV_SUNFLOWER_MONOTONE_CLIQUE": lambda: oracle.verify_canonical_razborov_sunflower_bound(3, 3, claim_id=effective_tid, convention_id=conv_id),
                    "PVSNP_M1_03_KARCHMER_WIGDERSON_FORMULA_DEPTH_COMMUNICATION": lambda: oracle.verify_canonical_p_vs_np_circuit_bound("PARITY", 4, claim_id=effective_tid, convention_id=conv_id),
                    "PVSNP_M2_01_MIGNON_RESSAYRE_PERMANENT_HESSIAN_RANK": lambda: oracle.verify_canonical_permanent_hessian_bound(3, claim_id=effective_tid, convention_id=conv_id),
                    "PVSNP_M2_02_BEN_SASSON_WIGDERSON_RESOLUTION_WIDTH_PHP": lambda: oracle.verify_canonical_resolution_php_unsat(3, 2, claim_id=effective_tid, convention_id=conv_id),
                    "PVSNP_M2_03_HUANG_SENSITIVITY_DEGREE_HYPERCUBE_SPECTRAL": lambda: oracle.verify_canonical_huang_sensitivity_bound(4, claim_id=effective_tid, convention_id=conv_id),
                    "PVSNP_M3_01_RAZBOROV_RUDICH_NATURAL_PROOFS_BARRIER": lambda: oracle.verify_canonical_complexity_barrier_theorem(claim_id=effective_tid, convention_id=conv_id),
                    "PVSNP_M3_02_AARONSON_WIGDERSON_ALGEBRIZATION_BARRIER": lambda: oracle.verify_canonical_complexity_barrier_theorem(claim_id=effective_tid, convention_id=conv_id),
                }
                if tid.startswith("PVSNP_DISC_") or tid.startswith("PVSNP_ATTACK_"):
                    ov = oracle.verify_novel_or_dynamic_claim(
                        claim_id=effective_tid,
                        boxed_expr=parsed.get("conclusion", ""),
                        full_text=parsed.get("full_text", ""),
                        convention_id=conv_id,
                        topic_text=f"{topic['title']} {topic['target_statement']}",
                    )
                elif tid in canonical_dispatch:
                    milestone_content_ok, m_reason = _verify_milestone_output_content(tid, parsed, oracle)
                    if milestone_content_ok:
                        ov = canonical_dispatch[tid]()
                    else:
                        refutation_reason = f"MILESTONE_OUTPUT_MISMATCH: {m_reason}"
                        logger.info("Tur %d milestone cikti uyumsuzlugu (%s): %s", r_idx, tid, m_reason)

            if ov is not None and ov.verified:
                verdict = "ORACLE_VERIFIED"
                attempt_status = "ORACLE_VERIFIED"
                verification_scope = ov.verification_scope
                oracle_artifact_hash = ov.artifact_hash
                if claim_status == "OPEN":
                    claim_status = "VERIFIED_COMPUTATION"
            elif claim_status in ("KNOWN_THEOREM", "KNOWN_CONDITIONAL") and milestone_content_ok:
                verdict = "LITERATURE_CONSISTENT"
                attempt_status = "LITERATURE_CONSISTENT"
                verification_scope = "LITERATURE_MATCH"
            else:
                if ov is not None and not refutation_reason:
                    refutation_reason = ov.engine_1_verdict

        round_record["adversary_verdict"] = verdict
        round_record["verification_scope"] = verification_scope
        round_record["status"] = "COMPLETED"
        round_record["duration_s"] = round(time.perf_counter() - r_t0, 2)

        return {
            "round_idx": r_idx,
            "tid": tid,
            "topic": topic,
            "conv_id": conv_id,
            "active_wing": active_wing,
            "upper_witness": upper_witness,
            "round_record": round_record,
            "prompt_tokens": prompt_tok_sum,
            "completion_tokens": comp_tok_sum,
            "provider_refused": False,
            "parsed": parsed,
            "current_raw": current_raw,
            "m_statement": m_statement,
            "claim_status": claim_status,
            "attempt_status": attempt_status,
            "verdict": verdict,
            "verification_scope": verification_scope,
            "refutation_reason": refutation_reason,
            "refutation_kind": refutation_kind,
            "oracle_artifact_hash": oracle_artifact_hash,
            "ov": ov,
            "milestone_content_ok": milestone_content_ok,
            "barrier_rejected": barrier_rejected,
        }

    def _commit_round(res: dict) -> None:
        r_idx = res["round_idx"]
        tid = res["tid"]
        topic = res["topic"]
        conv_id = res["conv_id"]
        active_wing = res["active_wing"]
        upper_witness = res["upper_witness"]
        round_record = res["round_record"]
        parsed = res["parsed"]
        current_raw = res["current_raw"]

        with state_lock:
            try:
                t_stat = soak_data["per_topic_stats"].setdefault(
                    tid, {"attempts": 0, "oracle_verified": 0, "format_rejected": 0, "tokens": 0}
                )
                soak_data["token_accounting"]["prompt_tokens"] += res["prompt_tokens"]
                soak_data["token_accounting"]["completion_tokens"] += res["completion_tokens"]
                soak_data["token_accounting"]["total_tokens"] += res["prompt_tokens"] + res["completion_tokens"]
                t_stat["tokens"] += round_record["tokens"]

                if res["provider_refused"]:
                    soak_data["provider_refusals_count"] += 1
                    if wing_bus is not None:
                        wing_bus.record_round_outcome(
                            round_idx=r_idx,
                            active_wing=active_wing,
                            topic=topic,
                            verdict="PROVIDER_REFUSED",
                            conclusion="",
                            full_text="",
                            workbench_witness=upper_witness,
                        )
                        soak_data["dual_wing_telemetry"] = wing_bus.state_summary()
                    _flush_progress_locked(round_record)
                    return

                if not parsed["valid"]:
                    soak_data["format_rejected_count"] += 1
                    soak_data["yield_funnel"]["format_rejected"] += 1
                    t_stat["format_rejected"] += 1
                    catalog.record_telemetry_rejection(run_id, r_idx, tid, parsed["reason"], current_raw)
                else:
                    soak_data["yield_funnel"]["well_formed"] += 1
                    verdict = res["verdict"]
                    claim_status = res["claim_status"]
                    attempt_status = res["attempt_status"]
                    verification_scope = res["verification_scope"]
                    refutation_reason = res["refutation_reason"]
                    refutation_kind = res["refutation_kind"]
                    oracle_artifact_hash = res["oracle_artifact_hash"]
                    ov = res["ov"]
                    m_statement = res["m_statement"]

                    if res["barrier_rejected"]:
                        soak_data["yield_funnel"]["inconclusive_attempts"] += 1
                    elif verdict == "ORACLE_VERIFIED":
                        t_stat["oracle_verified"] += 1
                        if topic.get("expected_status", "OPEN") == "OPEN":
                            soak_data["yield_funnel"]["novel_claims_promoted"] += 1
                        else:
                            soak_data["yield_funnel"]["cas_oracle_evaluated"] += 1
                        if tid.startswith("PVSNP_DISC_") or tid.startswith("PVSNP_ATTACK_"):
                            kb_entry_id = f"KB_{tid}"
                            if not kb.get_entry(kb_entry_id):
                                kb.add_entry(
                                    entry_id=kb_entry_id,
                                    title=topic["title"],
                                    category=_infer_pvsnp_kb_category(tid, topic["title"], conv_id),
                                    formal_statement=topic["target_statement"].strip(),
                                    authors="REINMANN Autonomous P vs NP Run",
                                    venue_or_arxiv=f"Run {run_id} ({verification_scope})",
                                    key_mechanism=f"Oracle verified artifact={oracle_artifact_hash[:16]}: {ov.enclosure_str}",
                                    verification_formula=str(parsed.get("conclusion", "")),
                                    convention_id=conv_id,
                                    tags=["autonomous_discovery", "oracle_verified", tid.lower()],
                                    epistemic_status="UNVERIFIED_INTAKE_NOTE",
                                    source="SOAK_ORACLE_DISCOVERY",
                                )
                                soak_data["kb_discoveries_added"] += 1
                                soak_data["knowledge_base_stats"] = kb.stats()
                    elif verdict == "LITERATURE_CONSISTENT":
                        soak_data["yield_funnel"]["literature_matched"] += 1
                    else:
                        soak_data["yield_funnel"]["unverified_survived_review"] += 1

                    effective_reg_id = _resolve_effective_claim_id(catalog, topic["id"], topic["target_statement"])
                    lemma_id = f"PVSNP_{topic['id']}_{run_id}_R{r_idx:02d}"
                    catalog.register(
                        lemma_id=lemma_id,
                        statement=topic["target_statement"].strip(),
                        derivation_text=parsed.get("full_text", m_statement)[:12000],
                        kind="MILESTONE",
                        status=claim_status,
                        claim_status=claim_status,
                        attempt_status=attempt_status,
                        run_id=run_id,
                        refutation_reason=refutation_reason,
                        proof_id=f"PROOF_{run_id}_R{r_idx:02d}",
                        created_by="R:MATHEMATICIAN",
                        tags=["p-vs-np", topic["id"].lower()],
                        claim_registry_id=effective_reg_id,
                        convention_id=conv_id,
                        verification_scope=verification_scope,
                        refutation_kind=refutation_kind,
                        oracle_artifact_hash=oracle_artifact_hash,
                        citation_ids=topic.get("citation_ids", []),
                    )

                    concept_id = f"CONCEPT_{topic['id']}"
                    spec_graph.register_concept(ConceptRecord(
                        concept_id=concept_id,
                        informal_motivation=topic["title"],
                        formal_definition=topic["target_statement"].strip(),
                        ambient_theory="ComputationalComplexity",
                        assumptions=[],
                    ))
                    soak_data["dual_graph_telemetry"]["concepts_registered"] = len(spec_graph.list_concepts())
                    spec_node_id = f"SPEC_{lemma_id}"
                    spec_graph.add_speculation(
                        node_id=spec_node_id,
                        statement=topic["target_statement"].strip(),
                        status=SpeculationStatus.TESTABLE_CONJECTURE,
                        concept_id=concept_id,
                        properties={"type": topic.get("expected_status", "OPEN")},
                        created_by="R:MATHEMATICIAN",
                    )
                    soak_data["dual_graph_telemetry"]["speculation_nodes"] += 1
                    soak_data["dual_graph_telemetry"]["firewall_inspections"] += 1
                    if verdict == "ORACLE_VERIFIED" and oracle_artifact_hash:
                        try:
                            firewall.promote_to_proof(
                                speculation_node_id=spec_node_id,
                                oracle_artifact_hash=oracle_artifact_hash,
                                verification_scope=verification_scope,
                            )
                            soak_data["dual_graph_telemetry"]["promoted_to_proof_dag"] += 1
                        except Exception as exc:
                            logger.warning("  [FIREWALL]: %s", exc)
                            soak_data["dual_graph_telemetry"]["blocked_unverified"] += 1
                    else:
                        soak_data["dual_graph_telemetry"]["blocked_unverified"] += 1

                if wing_bus is not None:
                    wing_bus.record_round_outcome(
                        round_idx=r_idx,
                        active_wing=active_wing,
                        topic=topic,
                        verdict=round_record["adversary_verdict"],
                        conclusion=str(parsed.get("conclusion", "")) if parsed.get("valid") else "",
                        full_text=str(parsed.get("full_text", "")) if parsed.get("valid") else current_raw,
                        workbench_witness=upper_witness,
                    )
                    soak_data["dual_wing_telemetry"] = wing_bus.state_summary()

                _flush_progress_locked(round_record)
            finally:
                in_flight_topic_ids.discard(tid)

    if workers == 1:
        while True:
            job = _reserve_next_job()
            if job is None:
                break
            r_idx, topic, active_wing = job
            res = _execute_round(r_idx, topic, active_wing)
            _commit_round(res)
    else:
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            pending: set[concurrent.futures.Future] = set()
            for idx in range(workers):
                job = _reserve_next_job()
                if job is None:
                    break
                if idx > 0 and stagger_s > 0:
                    time.sleep(stagger_s)
                r_idx, topic, active_wing = job
                pending.add(pool.submit(_execute_round, r_idx, topic, active_wing))

            while pending:
                done, pending = concurrent.futures.wait(
                    pending, return_when=concurrent.futures.FIRST_COMPLETED
                )
                for fut in done:
                    res = fut.result()
                    _commit_round(res)
                    while len(pending) < workers:
                        nxt = _reserve_next_job()
                        if nxt is None:
                            break
                        nr_idx, ntopic, nwing = nxt
                        pending.add(pool.submit(_execute_round, nr_idx, ntopic, nwing))

    soak_data["status"] = "COMPLETED"
    soak_data["elapsed_minutes"] = round((time.time() - start_time) / 60, 2)
    soak_data["last_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    _atomic_write_text(report_json, json.dumps(soak_data, ensure_ascii=False, indent=2))
    update_live_markdown(soak_data, report_md)
    return soak_data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Reinmann Otonom P vs NP Araştırma Koşusu")
    parser.add_argument("--duration", type=int, default=30, help="Koşu süresi (dakika)")
    parser.add_argument("--rounds", type=int, default=None, help="Maksimum tur sayısı")
    parser.add_argument("--slot", type=str, default=None, help="Kullanılacak model yuvası (or-* ücretsiz zinciri açar)")
    parser.add_argument("--db", type=Path, default=None, help="Opsiyonel izole SQLite katalog yolu")
    parser.add_argument("--kb-path", type=Path, default=None, help="Opsiyonel P vs NP KB JSON yolu")
    parser.add_argument("--reports-dir", type=Path, default=None, help="Opsiyonel izole rapor ve log klasörü")
    parser.add_argument("--dynamic-path", type=Path, default=None, help="Opsiyonel dinamik varsayım JSON yolu")
    parser.add_argument("--include-oversized-legacy", action="store_true", help="Eski dim>6 dinamik tohumları da dahil et")
    parser.add_argument("--free-openrouter-only", action="store_true", help="Yalnızca :free OpenRouter modellerini kullan")
    parser.add_argument("--wing-mode", choices=["standard", "dual"], default="standard", help="Araştırma modu: standard veya dual (P != NP <-> P = NP)")
    parser.add_argument("--workers", type=int, default=1, help="Eşzamanlı paralel tur işçisi sayısı (ör. NIM 40 RPM için 4-8)")
    parser.add_argument("--stagger-s", type=float, default=0.0, help="İlk paralel patlama için istekler arası bekleme (saniye)")
    parser.add_argument("--thinking", choices=["auto", "on", "off"], default="auto", help="Pass 1 düşünme modu: auto, on, off")
    parser.add_argument("--adversary-review", action="store_true", help="Pass 1 sonrası ikincil R:ADVERSARY engel/mantık boşluğu denetimini aç")
    args = parser.parse_args()
    _setup_logging(args.reports_dir)
    if args.slot:
        os.environ["REINMANN_DEFAULT_SLOT"] = args.slot
    run_pvsnp_soak(
        duration_minutes=args.duration,
        max_rounds=args.rounds,
        db_path=args.db,
        reports_dir=args.reports_dir,
        kb_path=args.kb_path,
        free_openrouter_only=args.free_openrouter_only,
        dynamic_path=args.dynamic_path,
        skip_oversized_legacy=(not args.include_oversized_legacy),
        wing_mode=args.wing_mode,
        workers=args.workers,
        thinking_mode=args.thinking,
        enable_adversary_review=args.adversary_review,
        stagger_s=args.stagger_s,
    )
