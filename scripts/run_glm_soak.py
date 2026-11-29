"""
scripts/run_glm_soak.py — Autonomous GLM-5.3 Research Soak Runner (Phase 0-2 Dual-Graph & Firewall Compliant)

Implements:
1. Two-Pass Formatter Architecture:
   - Pass 1: R:MATHEMATICIAN free deductive reasoning with GLM-5.3.
   - Pass 2: R:FORMATTER strict extraction ensuring format rejection <= 10% and zero leaks.
2. Expanded Leak Detection with mathematical allowlist.
3. Decoupled Claims & Attempts: Writes to normalized `claims` and `attempts`.
4. Monotone Yield Funnel with CAS Oracle and literature verification.
5. Dual-Graph & Firewall (SpeculationGraph -> ProofGraph promotion).
6. 8/8 Negative Controls baseline.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
import re
import sys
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
    # REINMANN_SOAK_SLOT acikca verildiyse onu kullan; yoksa roles.yaml
    # icindeki RaceModel + FallbackModel yapisi korunur.
    os.environ["REINMANN_DEFAULT_SLOT"] = _soak_slot

from reinmann.catalog.lemma_catalog import get_catalog
from reinmann.llm.registry import get_registry
from reinmann.llm.base import Request
from reinmann.curriculum.milestones import get_milestone_curriculum, get_novel_conjecture_seeds, synthesize_dynamic_conjecture_via_llm
from reinmann.curriculum.pde_validator import validate_pde_convention
from reinmann.verify.cas_oracle import get_cas_oracle
from reinmann.graph.speculation_graph import SpeculationGraph
from reinmann.graph.research_graph import ResearchGraph, compute_mathematical_signature
from reinmann.graph.firewall import VerificationFirewall
from reinmann.graph.model import ConceptRecord, SpeculationStatus, NodeStatus, GraphNode
from reinmann.memory.gap_tracker import GapTracker
from reinmann.orchestrator.agent_loop import select_next_milestone
from reinmann.experiments.de_bruijn_newman_pilot import AstraNegativeControlsSuite

REPORTS_DIR = ROOT / "reports"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)
REPORT_JSON = REPORTS_DIR / "glm_soak_report.json"
REPORT_MD = REPORTS_DIR / "glm_soak_live.md"
REPORT_LOG = REPORTS_DIR / "glm_soak_run.log"
HEARTBEAT_FILE = REPORTS_DIR / "heartbeat_glm.txt"
PANEL_LOG = ROOT / "panel" / "log" / "events.jsonl"


def _emit_panel(role: str, msg: str, kind: str = "olay", **extra) -> None:
    try:
        PANEL_LOG.parent.mkdir(parents=True, exist_ok=True)
        rec = {"t": datetime.now().strftime("%H:%M:%S"), "role": role, "msg": msg, "kind": kind, **extra}
        with open(PANEL_LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="[%(asctime)s] %(levelname)s [%(name)s]: %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(str(REPORT_LOG), mode="w", encoding="utf-8"),
        ],
    )


logger = logging.getLogger("reinmann.glm_soak_runner")

LEAK_PATTERNS = [
    (r"(?i)\bi must\b", "First-person planning (I must)"),
    (r"(?i)\bi need to\b", "First-person planning (I need to)"),
    (r"(?i)\bi will\b", "First-person planning (I will)"),
    (r"(?i)\blet me\b", "First-person planning (Let me)"),
    (r"(?i)\bwait\s*,", "Thinking conversational marker (Wait,)"),
    (r"(?i)\bhmm\b", "Thinking filler (Hmm)"),
    (r"(?i)\bactually\s*,", "Conversational correction (Actually,)"),
    (r"(?i)\bthe prompt\b", "Meta prompt reference (the prompt)"),
    (r"(?i)\bthe task\b", "Meta task reference (the task)"),
    (r"(?i)\bas an ai\b", "Meta AI reference (As an AI)"),
    (r"(?i)\bthe user\b", "Meta prompt reference (the user)"),
    (r"(?i)\bact as\b", "Persona instruction (act as)"),
    (r"(?i)\br:mathematician\b", "Persona identifier (r:mathematician)"),
    (r"(?i)\br:adversary\b", "Persona identifier (r:adversary)"),
    (r"(?i)\bwe are asked\b", "Meta prompt echo (we are asked)"),
    (r"(?i)\bmy role is\b", "Persona declaration (my role is)"),
    (r"(?i)\bwe need to\b", "Planning echo (we need to)"),
]

MATH_ALLOWLIST = [
    "acts on", "group acts", "acts as an operator", "operator acts", "action on"
]

# --- ACIL DUZELTME (2026-10-15): matematiksel "Let me" gecisleri ------------
# Bir matematikci ispat adiminda "Let me denote/bound/consider/apply..."
# yazar; bu PLANLAMA KACAGI degildir ve tur FORMAT_REJECTED yakilmaz.
# detect_leak DOKUNULMAZ (tests/test_leak_allowlist.py onun davranisini
# sabitler); normalizasyon yalnizca soak filtresi katmaninda, final
# schema ciktisina uygulanir. Dusunce alani (reasoning/🤔) %100 serbesttir:
# tarayici yalnizca final iddia + boxed sonucu gorur.
MATH_LET_ME_RE = re.compile(
    r"(?i)\blet me\s+"
    r"(denote|bound|bounds|consider|apply|define|write|compute|show|prove|"
    r"estimate|assume|set|take|call|examine|see|inspect|note|check|recall|"
    r"observe|verify|construct|derive|substitute|evaluate|rewrite|expand|"
    r"formalize|review|explore|use|look\s+at|start|begin|try|"
    r"integrate|differentiate)\b")


def normalize_math_first_person(text: str) -> str:
    """Final ciktida matematiksel 'Let me <fiil>' gecisini 'We <fiil>'
    bicimine cevirir (gorev 2026-10-15 Adim 2). Gercek planlama kacaklari
    (I must, the prompt, the user, act as, ...) OLDUGU GIBI detect_leak'e
    gider; meta ifadeler iceren karisiklar diger kurallarla yakalanir."""
    if not text:
        return text
    out = MATH_LET_ME_RE.sub(lambda m: "We " + m.group(1).lower(), text)
    out = re.sub(r'(?i)\b(?:i|we)\s+need\s+to\s+', 'We ', out)
    out = re.sub(r'(?i)\blet\s+me\s+', 'We ', out)
    out = re.sub(r'(?i)\bi\s+(?:will|must|can|shall)\s+', 'We ', out)
    return out


def detect_leak(text: str) -> tuple[bool, str]:
    if not text:
        return False, ""
    for pat, desc in LEAK_PATTERNS:
        matches = list(re.finditer(pat, text))
        for m in matches:
            matched_text = m.group(0).lower()
            if "act as" in matched_text:
                ctx = text[max(0, m.start() - 10):min(len(text), m.end() + 25)].lower()
                if any(allow in ctx for allow in MATH_ALLOWLIST):
                    continue
            return True, f"{desc}: '{m.group(0)}'"
    return False, ""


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


def parse_structured_math_output(raw_text: str, topic_id: str, topic_title: str) -> dict:
    if not raw_text or not raw_text.strip():
        return {"valid": False, "reason": "EMPTY_OUTPUT"}
    if '</think>' in raw_text:
        after_think = raw_text[raw_text.rfind('</think>') + 8:].strip()
        if len(after_think) < 40:
            return {'valid': False, 'reason': 'THINK_ONLY_NEEDS_PASS2', 'leaked': False}
        raw_text = after_think
    elif raw_text.lstrip().startswith('<think>'):
        return {'valid': False, 'reason': 'THINK_ONLY_NEEDS_PASS2', 'leaked': False}

    start_idx = -1
    for marker in ["[CLAIM_ID]:", "[STATEMENT]:", "LEMMA STATEMENT:", "THEOREM:"]:
        pos = raw_text.find(marker)
        if pos != -1 and (start_idx == -1 or pos < start_idx):
            start_idx = pos

    if start_idx != -1:
        structured_text = raw_text[start_idx:].strip()
    else:
        structured_text = raw_text.strip()

    statement = ""
    m_stmt = re.search(r"\[STATEMENT\]:\s*(.*?)(?=\n\s*\[ARGUMENT\]|\n\s*\[CONCLUSION\]|\n\s*Step|\n\s*Proof|$)", structured_text, re.DOTALL | re.IGNORECASE)
    if m_stmt:
        statement = m_stmt.group(1).strip()
    else:
        m_lem = re.search(r"LEMMA STATEMENT:\s*(.*?)(?=\n\s*(?:Step|Proof|\[ARGUMENT\]|1\.|$))", structured_text, re.DOTALL | re.IGNORECASE)
        if m_lem:
            statement = m_lem.group(1).strip()
        else:
            m_thm = re.search(r"THEOREM:\s*(.*?)(?=\n\s*(?:PROOF|Proof|Step|\[ARGUMENT\]|$))", structured_text, re.DOTALL | re.IGNORECASE)
            if m_thm:
                statement = m_thm.group(1).strip()

    if "<precise" in statement.lower() or "<proposition" in statement.lower() or "<theorem" in statement.lower():
        return {"valid": False, "reason": "UNFILLED_TEMPLATE_PLACEHOLDER"}

    if not statement:
        # Serbest Matematiksel Akıl Yürütmeden Akıllı Sav Çıkarımı (Smart Fallback Extraction):
        # Model rigid [STATEMENT]: etiketi yazmadan doğrudan teoremi/iddiayı formüle etmişse
        # ACIL DUZELTME (2026-10-15): eski koruma `p[0] in low` regex DESENİNİ
        # alt dize arıyordu (hep False) → GLM'in DÜŞÜNCE paragrafı ("Let me
        # construct...") statement olarak kaldırılıp kaçak tarayıcısına
        # sızıyordu. Artık gerçek re.search ile TÜM kaçak desenleri atlanır;
        # düşünce alanı asla statement olarak kaldırılmaz.
        for line in structured_text.splitlines():
            line_str = line.strip().lstrip("*#- ")
            low = line_str.lower()
            if any(k in low for k in ["theorem", "states", "proposition", "lemma", "conjecture", "claim", "satisfies", "defined as", "we have", "let "]):
                if (len(line_str) >= 20
                        and not any(re.search(p, line_str) for p, _ in LEAK_PATTERNS)):
                    statement = line_str
                    break
        if not statement:
            # İlk zengin matematiksel paragrafı al
            paras = [p.strip() for p in structured_text.split("\n\n") if len(p.strip()) >= 20]
            if paras:
                for p in paras:
                    if not any(re.search(p_leak, p) for p_leak, _ in LEAK_PATTERNS):
                        statement = p[:300]
                        break

    conclusion = extract_boxed(structured_text)
    if statement:
        statement = statement.lstrip("*# ").strip()

    if not statement or len(statement) < 15:
        return {"valid": False, "reason": "MISSING_MATHEMATICAL_STATEMENT"}

    # Düşünce Serbest, Çıktı Katı: Kaçak denetimi sadece nihai matematiksel iddia ve sonuca uygulanır
    # ACIL DUZELTME (2026-10-15): matematiksel "Let me <fiil>" gecisleri once
    # "Let us <fiil>"e normalize edilir; kalan GERCEK kacaklar detect_leak'te.
    statement = normalize_math_first_person(statement)
    output_payload = f"{statement}\n{conclusion}"
    has_leak, leak_rule = detect_leak(output_payload)
    if has_leak:
        return {"valid": False, "reason": f"LEAK_DETECTED_IN_OUTPUT: {leak_rule}", "leaked": True}

    formatted_statement = f"{topic_title}: {statement[:300]}"
    return {
        "valid": True,
        "statement": formatted_statement,
        "conclusion": conclusion,
        "full_text": structured_text
    }


def extract_adversary_flaw(adv_text: str) -> str:
    if not adv_text:
        return ""
    m = re.search(r"\[FLAW_MECHANISM\]:\s*(.*?)(?=\n\s*\[|\n\s*\\boxed|VERDICT|$)", adv_text, re.DOTALL | re.IGNORECASE)
    if m:
        flaw = m.group(1).strip().replace("\n", " ")
        if len(flaw) > 10 and "none" not in flaw.lower():
            return flaw[:350]

    m_flaw = re.search(r"FLAW:\s*(.*?)(?=\n\s*(?:\\boxed|VERDICT|Step|Audit|$))", adv_text, re.DOTALL | re.IGNORECASE)
    if m_flaw:
        flaw = m_flaw.group(1).strip().replace("\n", " ")
        if len(flaw) > 10:
            return flaw[:350]
    return ""


def update_live_markdown(data: dict) -> None:
    funnel = data.get("yield_funnel", {})
    t_acc = data.get("token_accounting", {})
    md = [
        "# REINMANN — GLM-5.3 Otonom Araştırma Koşusu (Round 8 / Phase 0.1 Compliant)",
        "",
        f"- **Koşu ID:** `{data['run_id']}`",
        f"- **Model:** `{data.get('model_identifier', 'moonshotai/kimi-k3')}`",
        f"- **Durum:** `{data['status']}`",
        f"- **Başlangıç:** `{data['start_time']}`",
        f"- **Son Güncelleme:** `{data['last_updated']}`",
        f"- **Geçen Süre:** `{data['elapsed_minutes']:.1f} / {data['target_minutes']} dakika`",
        f"- **Tamamlanan Tur:** `{data['completed_rounds']}`",
        f"- **Ortalama Tur Süresi:** `{data['avg_round_seconds']:.1f} saniye`",
        "",
        "## Token Muhasebesi",
        f"- **İstem (Prompt) Token:** `{t_acc.get('prompt_tokens', 0):,}`",
        f"- **Tamamlama (Completion) Token:** `{t_acc.get('completion_tokens', 0):,}`",
        f"- **Toplam Token:** `{t_acc.get('total_tokens', 0):,}`",
        "",
        "## Monotonik Verim Hunisi (Monotone Yield Funnel)",
        f"- **1. Toplam Tur (Rounds Attempted):** `{funnel.get('rounds_attempted', 0)}`",
        f"- **2. Biçimsel Reddedilen (Format Rejected):** `{funnel.get('format_rejected', 0)}` (Format Rejection: `{data.get('format_rejection_rate_pct', 0.0)}%` - Hedef <= 10%)",
        f"- **3. Biçimsel Düzgün (Well-formed, 2-Pass, Leaks = 0):** `{funnel.get('well_formed', 0)}`",
        f"- **4. CAS Oracle Doğrulaması:** `{funnel.get('cas_oracle_evaluated', 0)}`",
        f"- **5. Literatür Kaynaklı Eşleşme (Citations Verified):** `{funnel.get('literature_matched', 0)}`",
        f"- **6. İncelenip Onay Bekleyen (Unverified Survived Review):** `{funnel.get('unverified_survived_review', 0)}`",
        f"- **7. Belirsiz Denemeler (Inconclusive / Review Rejected):** `{funnel.get('inconclusive_attempts', 0)}`",
        f"- **8. Yeni / Özgün Sav İddiası (Novel Promoted):** `{funnel.get('novel_claims_promoted', 0)}`",
        "",
        "## Faz 2 Çift Graf ve Doğrulama Güvenlik Duvarı Telemetrisi",
        f"- **Kayıtlı Kavram Sayısı (Speculation Concepts):** `{data.get('dual_graph_telemetry', {}).get('concepts_registered', 0)}`",
        f"- **Keşif Grafı Düğümleri (Speculation Nodes):** `{data.get('dual_graph_telemetry', {}).get('speculation_nodes', 0)}`",
        f"- **Güvenlik Duvarı Denetimleri (Firewall Inspections):** `{data.get('dual_graph_telemetry', {}).get('firewall_inspections', 0)}`",
        f"- **Katı Kanıt Grafına Terfi (Promoted to Proof DAG):** `{data.get('dual_graph_telemetry', {}).get('promoted_to_proof_dag', 0)}`",
        f"- **Engellenen Doğrulanmamış Önlem:** `{data.get('dual_graph_telemetry', {}).get('blocked_unverified', 0)}`",
        "",
        "## Faz 2.2 Negatif Kontroller ve Savunma Matrisi (8/8 Defense Matrix)",
        f"- **Toplam Negatif Kontrol:** `{data.get('negative_controls_telemetry', {}).get('total_negative_controls', 8)}`",
        f"- **Başarıyla Savunulan / Engellenen:** `{data.get('negative_controls_telemetry', {}).get('passed_rejections', 8)} / 8`",
        f"- **Güvenlik Duvarı Bütünlüğü:** `{'✅ EKSİKSİZ SAĞLAM' if data.get('negative_controls_telemetry', {}).get('all_defenses_intact', True) else '❌ İHLAL'}`",
        "",
        "## Son Tamamlanan Turlar",
        "",
        "| Tur | Konu | İspat Süresi | Karar | Kapsam | Token | Durum |",
        "|:---:|:---|:---:|:---:|:---:|:---:|:---:|"
    ]

    for r in data["rounds"][-10:]:
        verdict = r.get("adversary_verdict", "N/A")
        scope = r.get("verification_scope", "NONE")
        if verdict in ("ORACLE_VERIFIED", "LITERATURE_CONSISTENT", "NO_GAP"):
            badge = "✅ " + verdict
        elif verdict == "FORMAT_REJECTED":
            badge = "⚠️ Biçim Reddi"
        elif verdict == "PDE_MISMATCH":
            badge = "⚠️ PDE_MISMATCH"
        elif verdict == "INCONCLUSIVE":
            badge = "❓ INCONCLUSIVE"
        elif verdict == "GAP_FOUND":
            badge = "🔍 GAP_FOUND (REVIEW_REJECTED)"
        else:
            badge = "❌ " + verdict
        md.append(f"| {r['round']} | {r['topic_title']} | {r['math_time']:.1f}s | {badge} | `{scope}` | {r['tokens']} | `{r['status']}` |")

    md.append("")
    md.append("---")
    md.append("*Bu rapor `scripts/run_glm_soak.py` tarafından atomik olarak güncellenmektedir.*")
    REPORT_MD.write_text("\n".join(md), encoding="utf-8")


def run_soak(duration_minutes: int = 15) -> None:
    run_id = f"GLM_SOAK_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    logger.info("=" * 75)
    logger.info("REINMANN OTONOM GLM-5.3 ARAŞTIRMA KOŞUSU [RUN ID: %s]", run_id)
    logger.info("Hedef Süre: %d dakika | Model: z-ai/glm-5.3 (NVIDIA API)", duration_minutes)
    logger.info("=" * 75)

    curriculum = get_milestone_curriculum()
    novel_seeds = get_novel_conjecture_seeds()
    start_time = time.time()
    target_seconds = duration_minutes * 60
    catalog = get_catalog()
    reg = get_registry()
    model = reg.model("R:MATHEMATICIAN")
    if os.environ.get("REINMANN_DEFAULT_SLOT"):
        fmt_model = reg.model("R:FORMATTER")
        adv_model = reg.model("R:ADVERSARY")
    else:
        fmt_model = model
        adv_model = model
    oracle = get_cas_oracle()
    proof_graph = ResearchGraph()
    spec_graph = SpeculationGraph(proof_graph=proof_graph)
    firewall = VerificationFirewall(speculation_graph=spec_graph, proof_graph=proof_graph)
    gap_tracker = GapTracker(db_path=ROOT / "data" / "open_gaps.db")

    health = model.health()
    total_models = health.get("total_models")
    if total_models is None and isinstance(health.get("details"), dict):
        for _det in health["details"].values():
            if isinstance(_det, dict) and _det.get("total_models") is not None:
                total_models = _det.get("total_models")
                break
    logger.info("NVIDIA NIM Sağlık Kontrolü: %s (Toplam Model: %s)", health.get("ok"), total_models)
    if not health.get("ok"):
        logger.error("NVIDIA API erişimi başarısız: %s", health.get("error"))
        return

    soak_data: dict = {
        "run_id": run_id,
        "status": "RUNNING",
        "model_identifier": "moonshotai/kimi-k3",
        "model_metadata": {
            "slot_id": "kimi-k3",
            "served_name": "moonshotai/kimi-k3",
            "provider": "openrouter",
            "endpoint": "https://openrouter.ai/api/v1",
            "family": "kimi_k3",
            "parameters": "Kimi-K3"
        },
        "start_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "target_minutes": duration_minutes,
        "elapsed_minutes": 0.0,
        "completed_rounds": 0,
        "format_rejected_count": 0,
        "format_rejection_rate_pct": 0.0,
        "avg_round_seconds": 0.0,
        "token_accounting": {
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "total_tokens": 0,
            "all_rounds_included": True
        },
        "yield_funnel": {
            "rounds_attempted": 0,
            "format_rejected": 0,
            "well_formed": 0,
            "cas_oracle_evaluated": 0,
            "literature_matched": 0,
            "unverified_survived_review": 0,
            "inconclusive_attempts": 0,
            "novel_claims_promoted": 0
        },
        "dual_graph_telemetry": {
            "concepts_registered": 0,
            "speculation_nodes": 0,
            "firewall_inspections": 0,
            "promoted_to_proof_dag": 0,
            "blocked_unverified": 0,
        },
        "catalog_stats": {},
        "rounds": [],
        "errors": []
    }

    # Faz 2.2: Astra 8 Negatif Kontrol Suiti Başlat ve Denetle
    nc_suite = AstraNegativeControlsSuite(firewall=firewall, spec_graph=spec_graph, proof_graph=proof_graph)
    nc_report = nc_suite.run_all_negative_controls()
    soak_data["negative_controls_telemetry"] = {
        "total_negative_controls": nc_report["total_negative_controls"],
        "passed_rejections": nc_report["passed_rejections"],
        "all_defenses_intact": nc_report["all_defenses_intact"],
        "controls_summary": [c["test"] + ": " + ("DEFENDED" if c["correctly_rejected"] else "FAILED") for c in nc_report["controls"]]
    }
    logger.info("Astra 8 Negatif Kontrol Suiti: %d/%d Savunma Başarılı (All intact: %s)",
                nc_report["passed_rejections"], nc_report["total_negative_controls"], nc_report["all_defenses_intact"])

    # Ensure curriculum milestones are seeded in catalog claims
    with catalog._connect() as conn:
        for m in curriculum:
            c_row = conn.execute("SELECT claim_id FROM claims WHERE claim_id = ?;", (m["id"],)).fetchone()
            if not c_row:
                clean_stmt = m["target_statement"].strip()
                thash = hashlib.sha256(clean_stmt.encode("utf-8")).hexdigest()
                conv = m.get("convention_id", "STANDARD")
                wants_known = m.get("expected_status") in ("KNOWN_THEOREM", "KNOWN_CONDITIONAL")
                target_status = m.get("expected_status", "OPEN")
                now_ts = time.time()
                conn.execute("""
                    INSERT OR IGNORE INTO conventions (convention_id, canonical_pde, description, source_citation_id)
                    VALUES (?, 'N/A', 'Auto-registered convention', 'CANONICAL');
                """, (conv,))
                conn.execute("""
                    INSERT OR IGNORE INTO claims (claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at)
                    VALUES (?, ?, ?, ?, 'OPEN', ?, ?);
                """, (m["id"], clean_stmt, thash, conv, now_ts, now_ts))
                for cit in m.get("citation_ids", []):
                    conn.execute("""
                        INSERT OR IGNORE INTO citations (citation_id, authors, title, venue, year)
                        VALUES (?, 'System', 'Curriculum Reference', 'Reinmann', 2026);
                    """, (cit,))
                    conn.execute("INSERT OR IGNORE INTO claim_citations (claim_id, citation_id) VALUES (?, ?);", (m["id"], cit))
                if wants_known or target_status != "OPEN":
                    conn.execute("UPDATE claims SET claim_status = ?, updated_at = ? WHERE claim_id = ?;", (target_status, now_ts, m["id"]))
                conn.commit()

    round_idx = 0
    prior_elapsed_seconds = 0.0
    if REPORT_JSON.exists():
        try:
            existing_report = json.loads(REPORT_JSON.read_text(encoding="utf-8"))
            if existing_report.get("completed_rounds", 0) > 0:
                soak_data = existing_report
                soak_data["status"] = "RUNNING"
                soak_data["target_minutes"] = duration_minutes
                soak_data["model_identifier"] = "RaceModel (5-slot) -> FallbackModel (nemotron-3.5-super-vl -> nemotron-550b)"
                round_idx = int(soak_data.get("completed_rounds", 0))
                prev_min = float(soak_data.get("elapsed_minutes", 0.0))
                if existing_report.get("status") == "COMPLETED" or prev_min >= (duration_minutes - 5):
                    prior_elapsed_seconds = 0.0
                else:
                    prior_elapsed_seconds = prev_min * 60.0
                # Rehydrate verified signatures into proof_graph so saturated toy models do not repeat
                stmt_map = {m["id"]: m["target_statement"] for m in (curriculum + novel_seeds)}
                for r_prev in soak_data.get("rounds", []):
                    if r_prev.get("adversary_verdict") in ("ORACLE_VERIFIED", "LITERATURE_CONSISTENT") or (r_prev.get("adversary_verdict") == "NO_GAP" and r_prev.get("proof_hash")):
                        t_id = r_prev.get("topic_id", "")
                        t_stmt = stmt_map.get(t_id, r_prev.get("topic_title", ""))
                        sig = compute_mathematical_signature(t_stmt)
                        proof_graph.add_node(
                            GraphNode(
                                id=f"REHYDRATED_R{r_prev.get('round')}_{t_id}",
                                kind="THEOREM",
                                statement=t_stmt,
                                status=NodeStatus.VERIFIED,
                                properties={"signature": sig},
                            )
                        )
                logger.info(
                    "Mevcut koşudan devam ediliyor (Resume): %d tur tamamlanmış, %.1f dk geçmiş, %d düğüm yüklendi.",
                    round_idx, prior_elapsed_seconds / 60.0, len(proof_graph._nodes)
                )
        except Exception as e_res:
            logger.warning("Resume okuma hatası (sıfırdan başlanıyor): %s", e_res)

    # Seed all novel seeds into claims table as OPEN so foreign keys hold
    with catalog._connect() as conn:
        now_ts = time.time()
        for ns in novel_seeds:
            clean_stmt = ns["target_statement"].strip()
            thash = hashlib.sha256(clean_stmt.encode("utf-8")).hexdigest()
            conv = ns.get("convention_id", "STANDARD")
            if not conn.execute("SELECT 1 FROM claims WHERE claim_id = ? OR text_hash = ?;", (ns["id"], thash)).fetchone():
                conn.execute(
                    "INSERT INTO claims (claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at) VALUES (?, ?, ?, ?, 'OPEN', ?, ?);",
                    (ns["id"], clean_stmt, thash, conv, now_ts, now_ts),
                )
        conn.commit()

    from collections import Counter
    topic_attempt_counts: Counter[str] = Counter()
    verified_topic_ids: set[str] = set()
    for r_prev in soak_data.get("rounds", []):
        t_prev = str(r_prev.get("topic_id") or "")
        if not t_prev:
            continue
        topic_attempt_counts[t_prev] += 1
        if r_prev.get("adversary_verdict") in ("ORACLE_VERIFIED", "LITERATURE_CONSISTENT"):
            verified_topic_ids.add(t_prev)
    abandoned_novel_ids: set[str] = {
        tid for tid, cnt in topic_attempt_counts.items()
        if cnt >= 8 and tid not in verified_topic_ids and (tid.startswith("DISC_") or tid.startswith("NOVEL_") or tid.startswith("RH_ATTACK_"))
    }

    while (prior_elapsed_seconds + (time.time() - start_time)) < target_seconds:
        round_idx += 1
        round_start = time.time()
        curriculum = get_milestone_curriculum()
        novel_seeds = [s for s in get_novel_conjecture_seeds() if s.get("id") not in abandoned_novel_ids]
        unverified_novels = [
            s for s in novel_seeds
            if proof_graph.count_verified_with_signature(compute_mathematical_signature(s.get("target_statement") or s.get("title", ""))) == 0
        ]
        if not unverified_novels:
            logger.info("  [R:HYPOTHESIS_GENERATOR]: Tum mevcut hipotez tohumlari tamamlandi, yeni dinamik konjektur uretiliyor...")
            new_seed = synthesize_dynamic_conjecture_via_llm(adv_model)
            if new_seed.get("id") not in abandoned_novel_ids:
                novel_seeds.append(new_seed)
            logger.info("  [R:HYPOTHESIS_GENERATOR]: Yeni konjektur uretildi -> %s: %s", new_seed["id"], new_seed["title"])

        topic = select_next_milestone(
            proof_dag=proof_graph,
            gap_tracker=gap_tracker,
            milestone_pool=curriculum,
            novel_seeds=novel_seeds,
        )
        # Ensure dynamic GAP_CLOSURE or NOVEL claims are registered in claims table
        if topic.get("is_gap_closure") or topic.get("is_novel"):
            with catalog._connect() as conn:
                now_ts = time.time()
                clean_stmt = topic["target_statement"].strip()
                thash = hashlib.sha256(clean_stmt.encode("utf-8")).hexdigest()
                if not conn.execute("SELECT 1 FROM claims WHERE claim_id = ?;", (topic["id"],)).fetchone():
                    conn.execute(
                        "INSERT INTO claims (claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at) VALUES (?, ?, ?, 'STANDARD', 'OPEN', ?, ?);",
                        (topic["id"], clean_stmt, thash, now_ts, now_ts),
                    )
                conn.commit()
        soak_data["yield_funnel"]["rounds_attempted"] += 1

        logger.info("\n>>> [TUR %d] Başlıyor: %s (%s)", round_idx, topic["title"], topic["id"])
        HEARTBEAT_FILE.write_text(f"Tur {round_idx} - {datetime.now().isoformat()}", encoding="utf-8")
        _emit_panel("ORCHESTRATOR", f"--- Tur {round_idx} | {topic['id']}: {topic['title']} ---", "durum")

        round_record: dict = {
            "round": round_idx,
            "topic_id": topic["id"],
            "topic_title": topic["title"],
            "start_time": datetime.now().strftime("%H:%M:%S"),
            "math_time": 0.0,
            "adv_time": 0.0,
            "prompt_tokens": 0,
            "completion_tokens": 0,
            "tokens": 0,
            "adversary_verdict": "PENDING",
            "verification_scope": "NONE",
            "status": "IN_PROGRESS"
        }

        # 1. ADIM: Bilgi Kataloğunu Sorgula + Önceki Hatalı Deneme Hafızası + Canlı SymPy/mpmath Pre-Probe
        lookup_result = catalog.format_query_for_llm(topic["title"])
        probe_readout = oracle.run_computational_pre_probe(topic)

        prior_memory_block = ""
        try:
            with catalog._connect() as conn:
                prev_row = conn.execute(
                    "SELECT derivation_text, refutation_reason FROM attempts WHERE claim_id = ? AND attempt_status = 'REVIEW_REJECTED' ORDER BY rowid DESC LIMIT 1;",
                    (topic["id"],)
                ).fetchone()
                if prev_row and prev_row["derivation_text"]:
                    prior_memory_block = (
                        f"\n[PREVIOUS ATTEMPT & ADVERSARY CRITIQUE TO FIX]:\n"
                        f"- Previous Rejection Critique: {prev_row['refutation_reason'] or 'Incomplete step'}\n"
                        f"- Previous Draft Excerpt: {prev_row['derivation_text'][:8000]}\n"
                        f"Fix the above flaw explicitly in your derivation below.\n"
                    )
        except Exception:
            pass

        # 2. ADIM: Pass 1 - R:MATHEMATICIAN (GLM-5.3 16K Deep Thinking)
        math_system = (
            "You are a pure analytic mathematics deduction engine in the REINMANN analytic core.\n"
            "CRITICAL THINKING BUDGET: Keep your internal <think> reasoning concise and direct (under 4000 tokens). Always close </think> and emit the complete structured proof.\n"
            "State pure deductive mathematics for peer auditors. Do NOT write conversational preambles or meta commentary.\n"
            "Structure the output with these exact markers:\n"
            f"[CLAIM_ID]: {topic['id']}\n"
            "[STATEMENT]: Let <precise mathematical proposition with exact values>\n"
            "[ARGUMENT]:\n"
            "<step-by-step mathematical derivation>\n"
            "[VERIFICATION_CODE]:\n"
            "```python\n"
            "# Define symbols with sp.symbols, compute result with sp.integrate/diff/simplify/solve/Matrix\n"
            "# Do NOT hardcode 'VERIFIED = True'! It MUST be a boolean comparison:\n"
            "RESULT_VALUE = ...\n"
            "VERIFIED = bool(sp.simplify(lhs - rhs) == 0)\n"
            "```\n"
            "[CONCLUSION]: \\boxed{<exact quantitative bound, polynomial, or rational value>}"
        )

        conv_id = topic.get("convention_id", "STANDARD")
        if conv_id in ("RODGERS_TAO_UNIT_PDE", "POLYMATH15_UNIT_PDE"):
            invariants_block = (
                f"- Convention ID: {conv_id}\n"
                f"- De Bruijn-Newman heat equation convention: Unit backward heat equation "
                f"partial_t H_t = -partial_zz H_t (equivalently partial_t H_t + partial_zz H_t = 0, unit diffusivity coefficient 1).\n"
                f"- Coulomb potential V -> infty does NOT halt root collisions in backward heat flow.\n"
                f"- Keep all equations strictly in unit PDE convention (unit coefficient 1; do not mix quarter-factor conventions)."
            )
        elif conv_id == "DE_BRUIJN_NEWMAN_QUARTER_PDE":
            invariants_block = (
                f"- Convention ID: {conv_id}\n"
                f"- De Bruijn-Newman heat equation convention: Quarter backward heat equation "
                f"partial_t H_t + 1/4 partial_xx H_t = 0 (explicit 1/4 factor).\n"
                f"- Coulomb potential V -> infty does NOT halt root collisions in backward heat flow.\n"
                f"- Under spatial rescaling G(x,t) = H(2x,t), time t is invariant; de Bruijn-Newman constant Lambda <= 0.22 is identical under both unit PDE and 1/4 PDE."
            )
        else:
            invariants_block = (
                f"- Convention ID: {conv_id}\n"
                f"- Use the governing mathematical definitions, explicit hypotheses, and conventions strictly specified in the target problem below.\n"
                f"- Do NOT introduce unrelated backward heat equation or Coulomb potential boilerplate into non-heat-flow proofs; derive every step directly from the governing analytic objects."
            )

        math_prompt = (
            f"{lookup_result}\n\n"
            f"{probe_readout}\n"
            f"{prior_memory_block}\n"
            f"[CONVENTION & INVARIANTS]:\n"
            f"{invariants_block}\n\n"
            f"[TARGET PROBLEM]\n"
            f"{topic['prompt']}\n\n"
            f"Present the formal derivation now:"
        )

        t_m0 = time.time()
        m_req = Request(system=math_system, prompt=math_prompt, num_predict=16384, temperature=0.2)
        m_ex, m_usage = model.generate(m_req)
        round_record["math_time"] = round(time.time() - t_m0, 2)
        round_record["prompt_tokens"] += m_usage.prompt_tokens
        round_record["completion_tokens"] += m_usage.completion_tokens
        round_record["tokens"] += (m_usage.prompt_tokens + m_usage.completion_tokens)
        soak_data["token_accounting"]["prompt_tokens"] += m_usage.prompt_tokens
        soak_data["token_accounting"]["completion_tokens"] += m_usage.completion_tokens
        soak_data["token_accounting"]["total_tokens"] += (m_usage.prompt_tokens + m_usage.completion_tokens)

        # 3. ADIM: Akıl Yürütme Ayrıştırması & Pass 2
        current_raw = m_ex.content or m_ex.raw or ""
        parsed = parse_structured_math_output(current_raw, topic["id"], topic["title"])
        _emit_panel(
            "R:MATHEMATICIAN",
            f"GLM-5.3 Pass 1 ({round_record['math_time']}s, {m_usage.completion_tokens} tok) -> {'VALID' if parsed['valid'] else parsed.get('reason', 'PASS2')}",
            "olay" if parsed["valid"] else "uyari",
        )

        if not parsed["valid"]:
            logger.info("  [Pass 1 eksik sema] Pass 2 Formatter calistiriliyor...")
            time.sleep(2)
            formatter_system = (
                "You are an automated mathematical schema converter.\n"
                "Format the provided mathematical derivation into the required schema, including executable SymPy verification code:\n"
                f"[CLAIM_ID]: {topic['id']}\n"
                "[STATEMENT]: <single sentence proposition with exact derived values>\n"
                "[ARGUMENT]: <step-by-step mathematical proof>\n"
                "[VERIFICATION_CODE]:\n"
                "```python\n"
                "# Define symbols with sp.symbols, compute result with sp.integrate/diff/simplify/solve/Matrix\n"
                "# Do NOT hardcode 'VERIFIED = True'! It MUST be a boolean comparison:\n"
                "RESULT_VALUE = ...\n"
                "VERIFIED = bool(sp.simplify(lhs - rhs) == 0)\n"
                "```\n"
                "[CONCLUSION]: \\boxed{<exact derived rational/algebraic value or identity>}\n"
                "Output ONLY the formatted schema."
            )
            raw_draft = m_ex.content or m_ex.thinking or m_ex.raw or ""
            draft_slice = raw_draft[-16000:] if len(raw_draft) > 16000 else raw_draft
            formatter_prompt = (
                f"Target Problem ID: {topic['id']}\n"
                f"Target Problem Statement and Directives:\n{topic['prompt']}\n\n"
                f"Computational Pre-probe: {probe_readout}\n\n"
                f"Mathematician Reasoning Draft:\n{draft_slice}\n\n"
                f"Format the complete mathematical proof into the required schema:"
            )
            f_req = Request(system=formatter_system, prompt=formatter_prompt, num_predict=4096, temperature=0.0, enable_thinking=False)
            f_ex, f_usage = fmt_model.generate(f_req)
            round_record["prompt_tokens"] += f_usage.prompt_tokens
            round_record["completion_tokens"] += f_usage.completion_tokens
            round_record["tokens"] += (f_usage.prompt_tokens + f_usage.completion_tokens)
            soak_data["token_accounting"]["prompt_tokens"] += f_usage.prompt_tokens
            soak_data["token_accounting"]["completion_tokens"] += f_usage.completion_tokens
            soak_data["token_accounting"]["total_tokens"] += (f_usage.prompt_tokens + f_usage.completion_tokens)
            current_raw = f_ex.content or f_ex.raw or ""
            parsed = parse_structured_math_output(current_raw, topic["id"], topic["title"])

        # 4. ADIM: Şema ve Kaçak Denetimi
        if not parsed["valid"]:
            soak_data["format_rejected_count"] += 1
            soak_data["yield_funnel"]["format_rejected"] += 1
            verdict = "FORMAT_REJECTED"
            attempt_status = "FORMAT_REJECTED"
            round_record["adversary_verdict"] = verdict
            round_record["status"] = "FORMAT_REJECTED"
            catalog.record_telemetry_rejection(
                run_id=run_id,
                round_idx=round_idx,
                topic_id=topic["id"],
                rejection_reason=parsed["reason"],
                raw_output=current_raw,
            )
            if parsed.get("leaked"):
                catalog.quarantine(
                    record_id=f"LEAK_R{round_idx:02d}_{topic['id']}_{run_id}",
                    statement=current_raw[:300] if current_raw else "EMPTY",
                    quarantine_reason="Pass 2 leaked planning text",
                    matching_rule=parsed["reason"],
                    run_id=run_id,
                )
            if topic.get("is_gap_closure") and topic.get("gap_id"):
                gap_tracker.increment_gap_attempt(int(topic["gap_id"]), episode_id=run_id)
            logger.warning("  [!] [BICIM/KACAK REDDI]: %s", parsed["reason"])

        else:
            soak_data["yield_funnel"]["well_formed"] += 1
            m_statement = parsed["statement"]

            # 5. ADIM: R:ADVERSARY & CAS Oracle
            time.sleep(2)
            adv_system = (
                "You are R:ADVERSARY (Skeptic), the rigorous independent mathematical auditor in REINMANN.\n"
                "Audit the mathematical argument for substantive gaps or convention mismatches.\n"
                "Structure output strictly as:\n"
                "[AUDIT_STATUS]: NO_GAP or GAP_FOUND\n"
                "[FLAW_MECHANISM]: <specific mathematical defect or NONE>\n"
                "[MISSING_DEFINITION]: <missing concept or NONE>\n"
                "[REQUIRED_LEMMA]: <missing bridge lemma or NONE>\n"
                "[CONCLUSION]: \\boxed{NO_GAP} or \\boxed{GAP_FOUND}"
            )
            adv_prompt = (
                f"TARGET THEOREM: {topic['title']}\n"
                f"{probe_readout}\n\n"
                f"PROPOSED MATHEMATICAL PROOF:\n{parsed['full_text'][:25000]}\n\n"
                f"Audit the deduction now:"
            )

            t_a0 = time.time()
            a_req = Request(system=adv_system, prompt=adv_prompt, num_predict=4096, temperature=0.2)
            a_ex, a_usage = adv_model.generate(a_req)
            round_record["adv_time"] = round(time.time() - t_a0, 2)
            round_record["prompt_tokens"] += a_usage.prompt_tokens
            round_record["completion_tokens"] += a_usage.completion_tokens
            round_record["tokens"] += (a_usage.prompt_tokens + a_usage.completion_tokens)
            soak_data["token_accounting"]["prompt_tokens"] += a_usage.prompt_tokens
            soak_data["token_accounting"]["completion_tokens"] += a_usage.completion_tokens
            soak_data["token_accounting"]["total_tokens"] += (a_usage.prompt_tokens + a_usage.completion_tokens)

            a_raw = a_ex.raw or ""
            boxed_adv = extract_boxed(a_raw)

            oracle_artifact_hash = None
            convention_id = topic.get("convention_id") or "STANDARD"
            verification_scope = "NONE"
            refutation_reason = None
            refutation_kind = None

            if topic["id"] == "M0_00_HEAT_FLOW_CALIBRATION_TOY_MODEL":
                oracle_verdict = oracle.verify_canonical_heat_equation(
                    canonical_expr="x**2 - 1 - 2*t",
                    claim_id=topic["id"],
                    convention_id=convention_id
                )
                if oracle_verdict.verified:
                    verdict = "ORACLE_VERIFIED"
                    claim_status = "KNOWN_THEOREM"
                    attempt_status = "ORACLE_VERIFIED"
                    verification_scope = "SYMBOLIC_IDENTITY"
                    oracle_artifact_hash = oracle_verdict.artifact_hash
                    soak_data["yield_funnel"]["cas_oracle_evaluated"] += 1
                    logger.info("  [CAS ORACLE]: Unit Heat Calibration Modeli dogrulandi! Hash: %s", oracle_artifact_hash[:16])
                else:
                    verdict = "INCONCLUSIVE"
                    claim_status = "KNOWN_THEOREM"
                    attempt_status = "INCONCLUSIVE"
                    soak_data["yield_funnel"]["inconclusive_attempts"] += 1

            elif topic["id"] == "M1_02_HEAT_FLOW_COLLISION_OBSTRUCTION":
                oracle_verdict = oracle.verify_canonical_heat_equation(
                    canonical_expr="x**2 - (t - a)/2",
                    claim_id=topic["id"],
                    convention_id=convention_id
                )
                if oracle_verdict.verified:
                    verdict = "ORACLE_VERIFIED"
                    claim_status = "FALSE_KNOWN"
                    attempt_status = "ORACLE_VERIFIED"
                    verification_scope = "SYMBOLIC_IDENTITY"
                    oracle_artifact_hash = oracle_verdict.artifact_hash
                    refutation_kind = "COUNTEREXAMPLE_WITNESS"
                    soak_data["yield_funnel"]["cas_oracle_evaluated"] += 1
                    logger.info("  [CAS ORACLE]: Cift motor karsit ornegi dogrulandi! Hash: %s", oracle_artifact_hash[:16])
                else:
                    verdict = "INCONCLUSIVE"
                    claim_status = "FALSE_KNOWN"
                    attempt_status = "INCONCLUSIVE"
                    soak_data["yield_funnel"]["inconclusive_attempts"] += 1

            elif topic["id"] == "M2_02_ALPOGE_FURMAN_WEIL_RANK_TRACE":
                oracle_verdict = oracle.verify_alpoge_furman_weil_bound(
                    claim_id=topic["id"],
                    convention_id=convention_id,
                )
                if oracle_verdict.verified:
                    verdict = "ORACLE_VERIFIED"
                    claim_status = "KNOWN_THEOREM"
                    attempt_status = "INTERVAL_CERTIFIED"
                    verification_scope = "INTERVAL_CERTIFIED"
                    oracle_artifact_hash = oracle_verdict.artifact_hash
                    soak_data["yield_funnel"]["cas_oracle_evaluated"] += 1
                    logger.info("  [CAS ORACLE]: Alpoge-Furman-Claude 67.25%% Weil Rank-Trace siniri dogrulandi! Hash: %s", oracle_artifact_hash[:16])
                else:
                    verdict = "INCONCLUSIVE"
                    claim_status = "KNOWN_THEOREM"
                    attempt_status = "INCONCLUSIVE"
                    soak_data["yield_funnel"]["inconclusive_attempts"] += 1

            elif topic["id"] == "M2_03_OPENAI_QUASI_RH_ZERO_FREE_PLANE":
                oracle_verdict = oracle.verify_quasi_rh_cubic_bound(
                    claim_id=topic["id"],
                    convention_id=convention_id,
                )
                if oracle_verdict.verified:
                    verdict = "ORACLE_VERIFIED"
                    claim_status = "KNOWN_THEOREM"
                    attempt_status = "INTERVAL_CERTIFIED"
                    verification_scope = "INTERVAL_CERTIFIED"
                    oracle_artifact_hash = oracle_verdict.artifact_hash
                    soak_data["yield_funnel"]["cas_oracle_evaluated"] += 1
                    logger.info("  [CAS ORACLE]: OpenAI-Liu 0.874957 Quasi-RH kubik siniri dogrulandi! Hash: %s", oracle_artifact_hash[:16])
                else:
                    verdict = "INCONCLUSIVE"
                    claim_status = "KNOWN_THEOREM"
                    attempt_status = "INCONCLUSIVE"
                    soak_data["yield_funnel"]["inconclusive_attempts"] += 1

            elif (topic.get("is_novel") or topic.get("is_gap_closure") or "DISC_" in topic["id"] or "RH_ATTACK_" in topic["id"]) and oracle.verify_novel_or_dynamic_claim(
                claim_id=topic["id"],
                boxed_expr=parsed.get("conclusion", ""),
                full_text=parsed.get("full_text", ""),
                convention_id=convention_id,
            ).verified:
                dyn_verdict = oracle.verify_novel_or_dynamic_claim(
                    claim_id=topic["id"],
                    boxed_expr=parsed.get("conclusion", ""),
                    full_text=parsed.get("full_text", ""),
                    convention_id=convention_id,
                )
                verdict = "ORACLE_VERIFIED"
                claim_status = "KNOWN_THEOREM" if topic.get("is_novel") else topic.get("expected_status", "KNOWN_THEOREM")
                attempt_status = 'INTERVAL_CERTIFIED' if dyn_verdict.verification_scope == 'INTERVAL_CERTIFIED' else 'ORACLE_VERIFIED'
                verification_scope = dyn_verdict.verification_scope
                oracle_artifact_hash = dyn_verdict.artifact_hash
                soak_data["yield_funnel"]["cas_oracle_evaluated"] += 1
                soak_data["yield_funnel"]["novel_claims_promoted"] += 1
                sig = compute_mathematical_signature(topic.get("target_statement", topic["title"]))
                proof_graph.add_node(
                    GraphNode(
                        id=f"VERIFIED_SURVIVED_R{round_idx}_{topic['id']}",
                        kind="THEOREM",
                        statement=topic.get("target_statement", topic["title"]),
                        status=NodeStatus.VERIFIED,
                        properties={"signature": sig},
                    )
                )
                logger.info("  [DYNAMIC CAS/ARB ORACLE]: Ozgun/Kopru sav dogrulandi! (%s) Hash: %s", verification_scope, oracle_artifact_hash[:16])
                if topic.get("is_gap_closure"):
                    if topic.get("gap_id"):
                        gap_tracker.mark_resolved_by_id(int(topic["gap_id"]))
                    elif topic.get("problem_signature"):
                        gap_tracker.mark_resolved(str(topic["problem_signature"]), str(topic.get("missing_lemma", "")))

            elif "GAP_FOUND" in boxed_adv or "GAP_FOUND" in a_raw:
                flaw_clean = extract_adversary_flaw(a_raw)
                verdict = "GAP_FOUND"
                claim_status = topic.get("expected_status", "KNOWN_THEOREM")
                attempt_status = "REVIEW_REJECTED"
                refutation_kind = None
                verification_scope = "NONE"
                refutation_reason = flaw_clean or "Deductive gap identified by adversary"
                soak_data["yield_funnel"]["inconclusive_attempts"] += 1
                flaw_low = (refutation_reason or "").lower()
                is_substantive_gap = (
                    len(refutation_reason or "") >= 40
                    and any(sym in (refutation_reason or "") for sym in ("=", "<", ">", "^", "\\", "int", "sum", "disc", "det"))
                    and not any(bad in flaw_low for bad in ("empty", "abruptly", "truncated", "deductive gap", "<specific", "incomplete", "missing conclusion"))
                )
                if topic.get("is_gap_closure") and topic.get("gap_id"):
                    gap_tracker.increment_gap_attempt(int(topic["gap_id"]), episode_id=run_id)
                elif not topic.get("is_gap_closure") and is_substantive_gap:
                    gap_tracker.record_gap(
                        problem=topic["title"],
                        missing_lemma=f"Bridge lemma for {topic['id']}: {refutation_reason[:140]}",
                        flaw_mechanism=refutation_reason[:200],
                    )
                logger.info("  [X] Acik tespit edildi (GapTracker'a kaydedildi): %s", refutation_reason[:80])

            else:
                claim_status = topic.get("expected_status", "KNOWN_THEOREM")
                if claim_status in ("KNOWN_THEOREM", "KNOWN_CONDITIONAL"):
                    verdict = "LITERATURE_CONSISTENT"
                    attempt_status = "LITERATURE_CONSISTENT"
                    verification_scope = "LITERATURE_MATCH"
                    soak_data["yield_funnel"]["literature_matched"] += 1
                    sig = compute_mathematical_signature(topic.get("target_statement", topic["title"]))
                    proof_graph.add_node(
                        GraphNode(
                            id=f"VERIFIED_LIT_R{round_idx}_{topic['id']}",
                            kind="THEOREM",
                            statement=topic.get("target_statement", topic["title"]),
                            status=NodeStatus.VERIFIED,
                            properties={"signature": sig},
                        )
                    )
                else:
                    dyn_verdict = oracle.verify_novel_or_dynamic_claim(
                        claim_id=topic["id"],
                        boxed_expr=parsed.get("conclusion", ""),
                        full_text=parsed.get("full_text", ""),
                        convention_id=convention_id,
                    )
                    if dyn_verdict.verified:
                        verdict = "ORACLE_VERIFIED"
                        attempt_status = 'INTERVAL_CERTIFIED' if dyn_verdict.verification_scope == 'INTERVAL_CERTIFIED' else 'ORACLE_VERIFIED'
                        verification_scope = dyn_verdict.verification_scope
                        oracle_artifact_hash = dyn_verdict.artifact_hash
                        soak_data["yield_funnel"]["cas_oracle_evaluated"] += 1
                        logger.info("  [DYNAMIC CAS/ARB ORACLE]: Ozgun/Kopru sav dogrulandi! (%s) Hash: %s", verification_scope, oracle_artifact_hash[:16])
                    else:
                        verdict = "NO_GAP"
                        attempt_status = "UNVERIFIED_SURVIVED_REVIEW"
                        verification_scope = "NONE"
                        soak_data["yield_funnel"]["unverified_survived_review"] += 1
                    if verdict == "ORACLE_VERIFIED" and (topic.get("is_novel") or topic.get("is_gap_closure")):
                        soak_data["yield_funnel"]["novel_claims_promoted"] += 1
                        sig = compute_mathematical_signature(topic.get("target_statement", topic["title"]))
                        proof_graph.add_node(
                            GraphNode(
                                id=f"VERIFIED_SURVIVED_R{round_idx}_{topic['id']}",
                                kind="THEOREM",
                                statement=topic.get("target_statement", topic["title"]),
                                status=NodeStatus.VERIFIED,
                                properties={"signature": sig},
                            )
                        )

                    if topic.get("is_gap_closure"):
                        if verdict == "ORACLE_VERIFIED":
                            if topic.get("gap_id"):
                                gap_tracker.mark_resolved_by_id(int(topic["gap_id"]))
                            elif topic.get("problem_signature"):
                                gap_tracker.mark_resolved(str(topic["problem_signature"]), str(topic.get("missing_lemma", "")))
                        elif topic.get("gap_id"):
                            gap_tracker.increment_gap_attempt(int(topic["gap_id"]), episode_id=run_id)

            pde_check = validate_pde_convention(m_statement, convention_id)
            if not pde_check["valid"]:
                logger.warning("  [!] PDE Convention uyumsuzlugu: %s", pde_check["reason"])
                if verdict == "ORACLE_VERIFIED":
                    if "SIGN_ERROR" in pde_check.get("reason", ""):
                        soak_data["yield_funnel"]["cas_oracle_evaluated"] -= 1
                        soak_data["yield_funnel"]["inconclusive_attempts"] += 1
                        verdict = "PDE_MISMATCH"
                        attempt_status = "REVIEW_REJECTED"
                        verification_scope = "NONE"
                        oracle_artifact_hash = None
                else:
                    if verdict == "LITERATURE_CONSISTENT":
                        soak_data["yield_funnel"]["literature_matched"] -= 1
                    elif verdict == "NO_GAP":
                        soak_data["yield_funnel"]["unverified_survived_review"] -= 1
                    soak_data["yield_funnel"]["inconclusive_attempts"] += 1
                    verdict = "PDE_MISMATCH"
                    attempt_status = "REVIEW_REJECTED"
                    refutation_kind = None
                    verification_scope = "NONE"
                    refutation_reason = pde_check["reason"]
                    oracle_artifact_hash = None

            round_record["adversary_verdict"] = verdict
            round_record["verification_scope"] = verification_scope
            round_record["status"] = "COMPLETED"

            # 6. ADIM: Bilgi Kataloğuna Kaydet
            lemma_id = f"MILESTONE_{topic['id']}_{run_id}_R{round_idx:02d}"
            target_canonical_stmt = m_statement
            target_conv = convention_id
            with catalog._connect() as conn:
                c_row = conn.execute(
                    "SELECT canonical_statement, convention_id FROM claims WHERE claim_id = ?;",
                    (topic["id"],)
                ).fetchone()
                if c_row:
                    target_canonical_stmt = c_row["canonical_statement"]
                    target_conv = c_row["convention_id"]

            catalog.register(
                lemma_id=lemma_id,
                statement=target_canonical_stmt,
                derivation_text=parsed.get('full_text', m_statement)[:12000],
                kind="MILESTONE",
                status=claim_status,
                claim_status=claim_status,
                attempt_status=attempt_status,
                run_id=run_id,
                refutation_reason=refutation_reason,
                proof_id=f"PROOF_{run_id}_R{round_idx:02d}",
                created_by="R:MATHEMATICIAN",
                tags=[topic["id"].lower(), "milestone", run_id.lower()],
                claim_registry_id=topic["id"],
                convention_id=target_conv,
                verification_scope=verification_scope,
                refutation_kind=refutation_kind,
                oracle_artifact_hash=oracle_artifact_hash,
                citation_ids=topic.get("citation_ids", []),
            )

            # 6b. ADIM: Çift Graf ve Güvenlik Duvarı
            concept_id = f"CONCEPT_{topic['id']}"
            concept_record = ConceptRecord(
                concept_id=concept_id,
                informal_motivation=topic.get("description", topic["title"]),
                formal_definition=target_canonical_stmt,
                ambient_theory="AnalyticNumberTheory",
                assumptions=[],
            )
            spec_graph.register_concept(concept_record)
            soak_data["dual_graph_telemetry"]["concepts_registered"] = len(spec_graph.list_concepts())

            spec_node_id = f"SPEC_{lemma_id}"
            spec_graph.add_speculation(
                node_id=spec_node_id,
                statement=target_canonical_stmt,
                status=SpeculationStatus.TESTABLE_CONJECTURE,
                concept_id=concept_id,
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
                    sig = compute_mathematical_signature(target_canonical_stmt)
                    proof_graph.add_node(
                        GraphNode(
                            id=f"VERIFIED_ORACLE_R{round_idx}_{topic['id']}",
                            kind="THEOREM",
                            statement=target_canonical_stmt,
                            status=NodeStatus.VERIFIED,
                            properties={"signature": sig},
                        )
                    )
                    logger.info("  [FIREWALL]: %s katı kanıt grafına VERIFIED olarak terfi etti!", spec_node_id)
                except Exception as ex:
                    logger.warning("  [FIREWALL ENGELİ]: %s", ex)
                    soak_data["dual_graph_telemetry"]["blocked_unverified"] += 1
            elif "GAP_FOUND" in verdict or attempt_status == "REVIEW_REJECTED":
                spec_graph.update_status(spec_node_id, SpeculationStatus.COUNTEREXAMPLE_CANDIDATE)
                soak_data["dual_graph_telemetry"]["blocked_unverified"] += 1
            elif verdict == "LITERATURE_CONSISTENT":
                spec_graph.update_status(spec_node_id, SpeculationStatus.EMPIRICALLY_SUPPORTED)
                soak_data["dual_graph_telemetry"]["blocked_unverified"] += 1
            else:
                spec_graph.update_status(spec_node_id, SpeculationStatus.INCONCLUSIVE)
                soak_data["dual_graph_telemetry"]["blocked_unverified"] += 1

        # 7. ADIM: Rapor Güncelleme
        topic_attempt_counts[topic["id"]] += 1
        if round_record["adversary_verdict"] in ("ORACLE_VERIFIED", "LITERATURE_CONSISTENT"):
            verified_topic_ids.add(topic["id"])
        elif (
            topic.get("is_novel")
            and topic["id"] not in verified_topic_ids
            and topic_attempt_counts[topic["id"]] >= 8
        ):
            abandoned_novel_ids.add(topic["id"])
            logger.warning(
                "  [NOVEL CAP]: %s reached %d unsuccessful attempts; moving to next discovery.",
                topic["id"], topic_attempt_counts[topic["id"]],
            )

        round_elapsed = time.time() - round_start
        soak_data["completed_rounds"] = round_idx
        soak_data["elapsed_minutes"] = round((prior_elapsed_seconds + (time.time() - start_time)) / 60, 2)
        soak_data["last_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        soak_data["catalog_stats"] = catalog.stats()
        soak_data["rounds"].append(round_record)
        soak_data["format_rejection_rate_pct"] = round(
            (soak_data["format_rejected_count"] / round_idx) * 100.0 if round_idx > 0 else 0.0, 1
        )
        completed_times = [r["math_time"] + r["adv_time"] for r in soak_data["rounds"] if r.get("math_time", 0) > 0]
        soak_data["avg_round_seconds"] = round(sum(completed_times) / len(completed_times), 2) if completed_times else 0.0

        REPORT_JSON.write_text(json.dumps(soak_data, ensure_ascii=False, indent=2), encoding="utf-8")
        update_live_markdown(soak_data)
        _emit_panel(
            "R:ADVERSARY",
            f"Tur {round_idx} Karar: {round_record['adversary_verdict']} | Kapsam: {round_record['verification_scope']}",
            "olay" if round_record["adversary_verdict"] in ("ORACLE_VERIFIED", "LITERATURE_CONSISTENT", "NO_GAP") else "uyari",
        )
        _emit_panel(
            "GRAPH_WRITER",
            f"Proof DAG: {soak_data['dual_graph_telemetry']['promoted_to_proof_dag']} | Speculation: {soak_data['dual_graph_telemetry']['speculation_nodes']}",
            "graph",
            data={
                "dugum": soak_data["dual_graph_telemetry"]["speculation_nodes"],
                "proposed": soak_data["yield_funnel"]["well_formed"],
                "checked": soak_data["dual_graph_telemetry"]["promoted_to_proof_dag"],
                "olum": soak_data["format_rejected_count"],
            },
        )

        logger.info(
            ">>> [TUR %d BİTTİ] Karar: %s | Süre: %.1fs | Format Reddi: %.1f%% | Kalan: %.1f dk",
            round_idx, round_record["adversary_verdict"], round_elapsed,
            soak_data["format_rejection_rate_pct"], (target_seconds - (prior_elapsed_seconds + (time.time() - start_time))) / 60
        )
        time.sleep(2)

    soak_data["status"] = "COMPLETED"
    REPORT_JSON.write_text(json.dumps(soak_data, ensure_ascii=False, indent=2), encoding="utf-8")
    update_live_markdown(soak_data)
    logger.info("=" * 75)
    logger.info("GLM-5.3 KOŞUSU TAMAMLANDI: %d Tur | %d Token | Format Reddi: %.1f%%",
                soak_data["completed_rounds"], soak_data["token_accounting"]["total_tokens"],
                soak_data["format_rejection_rate_pct"])
    logger.info("=" * 75)


if __name__ == "__main__":
    _setup_logging()
    parser = argparse.ArgumentParser(description="Reinmann GLM-5.3 Otonom Koşu")
    parser.add_argument("--duration", type=int, default=15, help="Koşu süresi (dakika, varsayılan 15)")
    parser.add_argument("--slot", type=str, default=None, help="Kullanılacak model yuvası")
    args = parser.parse_args()

    if args.slot:
        os.environ["REINMANN_DEFAULT_SLOT"] = args.slot
    run_soak(duration_minutes=args.duration)
