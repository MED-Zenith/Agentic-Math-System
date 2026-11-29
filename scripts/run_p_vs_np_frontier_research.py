"""
scripts/run_p_vs_np_frontier_research.py — Autonomous P vs NP Hypothesis-Generation & Multi-Solver Research Loop

Runs genuine open-ended P vs NP hypothesis discovery waves:
  Phase A (Dual-Wing Synthesis):
    LOWER_WING (P != NP) and UPPER_WING (P = NP) independently invent brand-new, falsifiable hypotheses
    using knowledge base entries, prior wave counterexamples/discoveries, and peer-wing messages.
  Phase B (Parallel Solving & Independent Falsification):
    Parallel workers attempt first-principles proofs/refutations (SymPy + Lean 4.34.1 + barriers NC-17..22),
    arbitrated strictly by non-LLM deterministic engines (Z3 SMT, SciPy HiGHS LP, Galois GF(p), PySAT DRAT, Lean 4).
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
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from reinmann.catalog.lemma_catalog import LemmaCatalog, get_catalog
from reinmann.curriculum.complexity_barrier_validator import validate_complexity_barrier_convention
from reinmann.core.response import ParseStatus
from reinmann.experiments.p_vs_np_barriers import PvsNPNegativeControlsSuite
from reinmann.experiments.p_vs_np_dual_wing import (
    LOWER_WING,
    UPPER_WING,
    WING_LABELS,
    DualWingBus,
)
from reinmann.experiments.p_vs_np_frontier_governance import (
    CompositionalLeanLibrary,
    FrontierGoalTree,
)
from reinmann.experiments.p_vs_np_hypothesis_engine import (
    FrontierHypothesis,
    HypothesisJournal,
    WorkbenchEvalResult,
    _is_kimi_model,
    evaluate_workbench_hypothesis,
    extract_lean4_block,
    generate_frontier_hypotheses,
    persist_hypothesis_oracle_artifact,
    persist_lean4_proof_record,
    repair_lean4_inductive_proof,
    synthesize_goal_tree_hypotheses,
    synthesize_inductive_bridge_hypotheses,
    synthesize_v4_frontier_hypotheses,
    synthesize_v5_frontier_hypotheses,
)
from reinmann.experiments.p_vs_np_strategist import FrontierStrategist, V5TripleFrontStrategist
from reinmann.gate.complexity_barrier_gate import ComplexityBarrierGate
from reinmann.graph.firewall import VerificationFirewall
from reinmann.graph.model import ConceptRecord, NodeStatus, SpeculationStatus
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.speculation_graph import SpeculationGraph
from reinmann.knowledge.p_vs_np_kb import get_p_vs_np_kb
from reinmann.llm.base import Request, Usage
from reinmann.llm.registry import get_registry
from reinmann.verify.cas_oracle import CASOracle, get_cas_oracle
from reinmann.verify.process_guard import atomic_write_text_safe
from scripts.run_nemotron_soak import parse_structured_math_output
from scripts.run_p_vs_np_soak import (
    _build_free_openrouter_model,
    _compress_draft_for_formatter,
    _infer_pvsnp_kb_category,
    _is_template_echo,
    _resolve_effective_claim_id,
    _resolve_pass1_thinking_and_budget,
    _salvage_structured_draft,
    _seed_pvsnp_claims,
)

logger = logging.getLogger("reinmann.p_vs_np_frontier")


def _atomic_write_text(path: Path, text: str) -> None:
    atomic_write_text_safe(path, text)


_UNCONDITIONAL_SEP_CLAUSE_RE = re.compile(
    r"\b(?:proves?|proven|establishes?|established|implies?|yields?|shows?|demonstrates?|separates?|resolves?|therefore|hence|thus|consequently)\b"
    r"[^.;\r\n]{0,90}\b(?:p\s*(?:!=|≠|\\neq)\s*np|p\s*=\s*np|vp\s*(?:!=|≠|\\neq)\s*vnp|vp\s*=\s*vnp|"
    r"np\s*(?:not\s+in|⊄|\\not\\subset(?:eq)?)\s*p/poly|vnp\s*(?:not\s+in|⊄|\\not\\subset(?:eq)?)\s*\\overline\{vp\})\b"
)
_UNCONDITIONAL_BOXED_SEP_RE = re.compile(
    r"\\boxed\s*\{[^}]*(?:p\s*(?:!=|≠|\\neq)\s*np|p\s*=\s*np|vp\s*(?:!=|≠|\\neq)\s*vnp|vp\s*=\s*vnp|np\s*(?:not\s+in|⊄|\\not\\subset(?:eq)?)\s*p/poly)[^}]*\}"
)
_SCOPING_OR_NEGATION_RE = re.compile(
    r"\b(?:not|neither|nor|never|cannot|can't|does\s+not|do\s+not|fails?\s+to|without\s+proving|insufficient|non-sufficient|"
    r"conditional|conditionally|if|unless|assuming|assume|whether|disjunction|disjunct|open\s+problem|conjecture|obstacle|barrier|no\s+such|rather\s+than)\b"
)


def _claims_unconditional_asymptotic_separation(stmt_text: str, full_text: str) -> bool:
    """Returns True only if prose affirmatively claims unconditional general P!=NP / P=NP / VP!=VNP."""
    raw = f"{stmt_text or ''}\n{full_text or ''}"
    low_raw = raw.lower()
    if _UNCONDITIONAL_BOXED_SEP_RE.search(low_raw):
        return True
    prose = re.sub(r"```[\s\S]*?```", " ", raw)
    for clause in re.split(r"[.;\r\n]+", prose):
        cl = clause.strip().lower()
        if not cl:
            continue
        m = _UNCONDITIONAL_SEP_CLAUSE_RE.search(cl)
        if not m:
            continue
        # Allow explicit disclaimers/conditionals ("does not prove VP != VNP", "asserts neither ... nor VP != VNP")
        prefix_and_span = cl[: m.end()]
        if _SCOPING_OR_NEGATION_RE.search(prefix_and_span):
            continue
        return True
    return False


def _setup_logging(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "frontier_research_run.log"
    logging.basicConfig(
        level=logging.INFO,
        format="[%(asctime)s] %(levelname)s [%(name)s]: %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(str(log_path), mode="a", encoding="utf-8"),
        ],
    )


_BUILTIN_LEAN_FILES: dict[str, str] = {
    "FrontierLean.B2Circuit": "B2Circuit.lean",
    "FrontierLean.V4Semantics": "V4Semantics.lean",
    "FrontierLean.V4Foundations": "V4Foundations.lean",
    "FrontierLeanV5.ComplexityClasses": "ComplexityClasses.lean",
    "FrontierLeanV5.AlgebraicVP": "AlgebraicVP.lean",
    "FrontierLeanV5.V5Foundations": "V5Foundations.lean",
}


def reconcile_frontier_state(
    goal_tree: FrontierGoalTree | None,
    lean_lib: CompositionalLeanLibrary | None,
    catalog: LemmaCatalog | None = None,
) -> dict[str, Any]:
    """Startup crash-recovery reconciliation between GoalTree, Lean Library, and SQLite."""
    summary: dict[str, Any] = {
        "reclaimed_leases": [],
        "promoted_synced": [],
        "orphaned_reset": [],
        "preverified_foundations": [],
    }
    if goal_tree is None:
        return summary

    summary["reclaimed_leases"] = goal_tree.reclaim_expired_leases(force_all=True)
    if lean_lib is None:
        if goal_tree.program_name == "B2_FRONTIER_V4_SEMANTIC" and getattr(goal_tree, "preverify_foundations", False):
            summary["preverified_foundations"] = goal_tree.ensure_v4_foundations_verified()
        return summary

    with goal_tree._lock, lean_lib._lock:
        mod_by_name = {
            str(m.get("module_name") or ""): dict(m)
            for m in lean_lib.modules
            if m.get("module_name")
        }
        changed = False
        # 1. If a verified Lean module on disk maps to a GoalNode not yet marked VERIFIED, sync it
        for mname, mod in mod_by_name.items():
            gid = str(mod.get("goal_node_id") or "").strip()
            fpath = Path(str(mod.get("file_path") or ""))
            if not gid or gid not in goal_tree.nodes or not fpath.exists():
                continue
            gn = goal_tree.nodes[gid]
            if gn.status != "VERIFIED":
                gn.status = "VERIFIED"
                gn.verified_lean_module = mname
                gn.verified_hypothesis_id = str(mod.get("claim_id") or gn.verified_hypothesis_id)
                gn.needs_decomposition = False
                gn.lease_expires_at = 0.0
                changed = True
                summary["promoted_synced"].append(gid)

        # 2. If a VERIFIED GoalNode points to a missing Lean module on disk, revert to OPEN
        for gid, gn in goal_tree.nodes.items():
            if gn.status == "VERIFIED" and gn.verified_lean_module:
                builtin_fname = _BUILTIN_LEAN_FILES.get(gn.verified_lean_module)
                if builtin_fname is not None:
                    fpath = lean_lib.src_pkg / builtin_fname
                    if not fpath.exists():
                        gn.status = "OPEN"
                        gn.verified_lean_module = ""
                        gn.lease_expires_at = 0.0
                        changed = True
                        summary["orphaned_reset"].append(gid)
                    continue
                mod = mod_by_name.get(gn.verified_lean_module)
                fpath = Path(str((mod or {}).get("file_path") or ""))
                if (mod is None) or (not fpath.exists()):
                    gn.status = "OPEN"
                    gn.verified_lean_module = ""
                    gn.lease_expires_at = 0.0
                    changed = True
                    summary["orphaned_reset"].append(gid)

        if changed:
            goal_tree._save()

    if goal_tree.program_name == "B2_FRONTIER_V4_SEMANTIC" and getattr(goal_tree, "preverify_foundations", False):
        summary["preverified_foundations"] = goal_tree.ensure_v4_foundations_verified()
    elif goal_tree.program_name == "B2_FRONTIER_V5_TRIPLE_FRONT" and getattr(goal_tree, "preverify_foundations", False):
        summary["preverified_foundations"] = goal_tree.ensure_v5_foundations_verified()
    return summary


def update_frontier_markdown(data: dict[str, Any], md_path: Path) -> None:
    acc = data.get("token_accounting", {})
    counts = data.get("outcome_counts", {})
    js = data.get("journal_stats", {})
    dw = data.get("dual_wing_telemetry") or {}
    target_mins = int(data.get("target_minutes", 0) or 0)
    target_label = "süresiz (sürekli)" if target_mins <= 0 else f"{target_mins} dk"
    md = [
        "# REINMANN — Otonom P vs NP Hipotez Üretimi & Çift Kanatlı Keşif Raporu",
        "",
        f"- **Koşu ID:** `{data['run_id']}` | **Durum:** `{data['status']}`",
        f"- **Model:** `{data.get('model_identifier', 'N/A')}` | **İşçi:** `{data.get('workers', 1)}` | **Düşünme:** `{data.get('thinking_mode', 'auto')}` | **Adversary:** `{data.get('enable_adversary_review', True)}`",
        f"- **Süre:** `{data['elapsed_minutes']:.1f} / {target_label}` | **Dalga:** `{data.get('completed_waves', 0)}` | **Hipotez Turu:** `{data.get('completed_hypotheses', 0)}`",
        f"- **Token:** `{acc.get('total_tokens', 0):,}` (Prompt: `{acc.get('prompt_tokens', 0):,}`, Completion: `{acc.get('completion_tokens', 0):,}`)",
        "",
        "## Hipotez Karar Özeti",
        f"- **Doğrulanan (`HYPOTHESIS_CONFIRMED`):** `{counts.get('HYPOTHESIS_CONFIRMED', 0)}`",
        f"- **Çürütülen (`HYPOTHESIS_REFUTED` — Karşı-Örnekli):** `{counts.get('HYPOTHESIS_REFUTED', 0)}`",
        f"- **Sadece Çözücü Onaylı / İspat Açık (`SOLVER_CONFIRMED_PROOF_OPEN`):** `{counts.get('SOLVER_CONFIRMED_PROOF_OPEN', 0)}`",
        f"- **Bağımsız Kontrol Bekleyen (`OPEN_NEEDS_INDEPENDENT_CHECK`):** `{counts.get('OPEN_NEEDS_INDEPENDENT_CHECK', 0)}`",
        f"- **Bariyer Reddi (`BARRIER_MISMATCH`):** `{counts.get('BARRIER_MISMATCH', 0)}`",
        f"- **Adversary Mantık Boşluğu Reddi (`ADVERSARY_REJECTED_GAP`):** `{counts.get('ADVERSARY_REJECTED_GAP', 0)}`",
        f"- **Açık / Format / Sağlayıcı (`UNVERIFIED_OPEN` / `FORMAT_REJECTED` / `PROVIDER_REFUSED`):** `{counts.get('UNVERIFIED_OPEN', 0)}` / `{counts.get('FORMAT_REJECTED', 0)}` / `{counts.get('PROVIDER_REFUSED', 0)}`",
        f"- **Hipotez Günlüğü:** `{json.dumps(js, ensure_ascii=False)}`",
        "",
    ]
    gt = data.get("goal_tree_telemetry")
    ll = data.get("lean_library_telemetry")
    st_tel = data.get("strategist_telemetry")
    if gt or ll or st_tel:
        md.append("## Hedef Ağacı (B2 > 3n), Stratejist & Kalıcı Lean 4 Kütüphanesi")
        if gt:
            md.append(
                f"- **Hedef Ağacı (`{gt.get('program_name', 'GoalTree')}`):** "
                f"`{gt.get('verified_nodes', 0)}/{gt.get('total_nodes', 0)}` doğrulandı "
                f"(Hazır: `{gt.get('ready_open_leaves', 0)}`, Park: `{gt.get('parked_nodes', 0)}`, Bağımlılık kilidi: `{gt.get('blocked_by_dependencies', 0)}`)"
            )
        if st_tel:
            md.append(
                f"- **Stratejist (V4 Anti-Loop):** Mod=`{st_tel.get('strategy_mode')}` | "
                f"En iyi sertifikalı oran `μ* = {st_tel.get('best_certified_rate_exact')}` (`{st_tel.get('best_certified_rate_float', 0.0):.4f}`) | "
                f"Aktif darboğazlar=`{st_tel.get('active_bottleneck_ids', [])}` | Park olayları=`{st_tel.get('parked_events', 0)}`"
            )
        if ll:
            md.append(
                f"- **Bileşimsel Lean 4 (`FrontierLean`):** `{ll.get('verified_modules_count', 0)}` modül derlendi (`lake build`) -> `{ll.get('modules', [])[-5:]}`"
            )
        md.append("")
    if dw.get("enabled"):
        ws = dw.get("wing_stats", {})
        md.extend([
            "## İki Kanat (`P != NP` <-> `P = NP`)",
            f"- **LOWER_WING:** `{ws.get('LOWER_WING', {})}`",
            f"- **UPPER_WING:** `{ws.get('UPPER_WING', {})}`",
            f"- **Kanatlar Arası Mesaj:** `{dw.get('total_exchanges', 0)}`",
            "",
        ])
    md.extend([
        "## Son Hipotezler",
        "",
        "| Tur | Dalga | Kanat | Hat | Karar | Lean4 | Süre(s) | Başlık |",
        "|:---:|:---:|:---:|:---|:---:|:---:|:---:|:---|",
    ])
    for r in data.get("attempts", [])[-15:]:
        md.append(
            f"| {r['round']} | W{r['wave']} | `{r['wing']}` | `{r['track']}` | `{r['verdict']}` | "
            f"`{r.get('lean_verified', False)}` | {r.get('duration_s', 0.0)} | {r['title']} |"
        )
    _atomic_write_text(md_path, "\n".join(md))


def run_frontier_research(
    duration_minutes: int = 60,
    max_waves: int | None = None,
    hypotheses_per_wing: int = 2,
    workers: int = 4,
    stagger_s: float = 3.0,
    thinking_mode: str = "auto",
    enable_adversary_review: bool = True,
    enable_literature_check: bool = True,
    online_literature_check: bool | None = None,
    literature_fetcher: Any = None,
    enable_inductive_bridge: bool = True,
    inductive_per_wave: int = 1,
    enable_trivial_filter: bool = False,
    enable_goal_tree: bool = False,
    goal_leaves_per_wave: int = 2,
    goal_program: str = "v2",
    lean_lib_dir: Path | None = None,
    db_path: Path | None = None,
    reports_dir: Path | None = None,
    kb_path: Path | None = None,
    preverify_v4_foundations: bool = True,
    seed_literature_baseline: bool = True,
    model_override=None,
) -> dict[str, Any]:
    workers = max(1, int(workers))
    hypotheses_per_wing = max(0 if enable_goal_tree else 1, int(hypotheses_per_wing))
    inductive_per_wave = max(0, int(inductive_per_wave))
    goal_leaves_per_wave = max(0, int(goal_leaves_per_wave))
    prog_raw = str(goal_program or "v2").strip().lower()
    if prog_raw in ("v5", "b2_frontier_v5_triple_front"):
        goal_program_name = "B2_FRONTIER_V5_TRIPLE_FRONT"
    elif prog_raw in ("v4", "b2_frontier_v4_semantic"):
        goal_program_name = "B2_FRONTIER_V4_SEMANTIC"
    elif prog_raw in ("v3", "b2_gate_elimination_v3_locked"):
        goal_program_name = "B2_GATE_ELIMINATION_V3_LOCKED"
    else:
        goal_program_name = "B2_GATE_ELIMINATION_3N_PLUS"
    use_online_lit = (
        bool(model_override is None)
        if online_literature_check is None
        else bool(online_literature_check)
    )
    out_dir = Path(reports_dir) if reports_dir is not None else (ROOT / "reports" / "frontier_research")
    out_dir.mkdir(parents=True, exist_ok=True)
    report_json = out_dir / "frontier_research_report.json"
    report_md = out_dir / "frontier_research_live.md"
    heartbeat_file = out_dir / "heartbeat_frontier.txt"
    runner_state_path = out_dir / "runner_state.json"

    if report_json.exists():
        try:
            raw_prev = report_json.read_text(encoding="utf-8")
            prev_data = json.loads(raw_prev)
            prev_id = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(prev_data.get("run_id") or "prev").strip())
            if prev_id:
                arch_path = out_dir / f"archive_{prev_id}.json"
                if not arch_path.exists():
                    _atomic_write_text(arch_path, raw_prev)
                    logger.info("Onceki kosu raporu arsivlendi: %s", arch_path.name)
        except Exception as exc:  # noqa: BLE001
            logger.warning("Onceki rapor arsivlenemedi: %s", exc)

    run_id = f"PVSNP_FRONTIER_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    dur_label = "süresiz (sürekli)" if int(duration_minutes) <= 0 else f"{int(duration_minutes)}dk"
    logger.info("=" * 75)
    logger.info("REINMANN OTONOM P vs NP HİPOTEZ ÜRETİMİ & KEŞİF MOTORU [%s]", run_id)
    logger.info(
        "Program=%s | Süre=%s | Dalga=%s | WingBasina=%d | InductiveBridge=%s(%d) | Workers=%d | Stagger=%.1fs | Thinking=%s | Adversary=%s",
        goal_program_name,
        dur_label,
        max_waves or "sinirsiz",
        hypotheses_per_wing,
        enable_inductive_bridge,
        inductive_per_wave,
        workers,
        stagger_s,
        thinking_mode,
        enable_adversary_review,
    )
    logger.info("=" * 75)

    catalog = LemmaCatalog(db_path=db_path) if db_path is not None else get_catalog()
    oracle = CASOracle(precision_dps=35, db_path=db_path) if db_path is not None else get_cas_oracle()
    proof_graph = ResearchGraph()
    spec_graph = SpeculationGraph(proof_graph=proof_graph)
    firewall = VerificationFirewall(speculation_graph=spec_graph, proof_graph=proof_graph)

    reg = get_registry()
    req_slot = os.environ.get("REINMANN_DEFAULT_SLOT", "")
    if model_override is not None:
        model = model_override
        gen_model = model_override
        formatter_model = model_override
        fast_repair_model = None
        adv_model = model_override if enable_adversary_review else None
    elif req_slot.startswith("or-"):
        model = _build_free_openrouter_model(reg, primary_slot=req_slot or None)
        gen_model = model
        formatter_model = model
        fast_repair_model = None
        adv_model = model if enable_adversary_review else None
    else:
        model = reg.model("R:MATHEMATICIAN")
        gen_model = reg.model("R:HYPOTHESIS_GENERATOR") or model
        formatter_model = reg.model("R:FORMATTER") or model
        fast_repair_model = reg.model("R:PROOF_ENGINEER") or None
        adv_model = (reg.model("R:ADVERSARY") or model) if enable_adversary_review else None

    health = model.health()
    if not health.get("ok"):
        logger.error("Model saglik kontrolu basarisiz: %s", health.get("error"))
        return {"status": "HEALTH_FAILED", "error": health.get("error")}

    nc_suite = PvsNPNegativeControlsSuite(firewall=firewall, spec_graph=spec_graph, proof_graph=proof_graph)
    nc_report = nc_suite.run_all_negative_controls()
    barrier_cert = ComplexityBarrierGate.generate_barrier_gate_certificate(n_vars=4)
    logger.info(
        "NC-17..22 Savunma Matrisi: %d/%d | BarrierCert=%s",
        nc_report["passed_rejections"],
        nc_report["total_negative_controls"],
        barrier_cert.certificate_hash[:12],
    )

    kb = get_p_vs_np_kb(kb_path=kb_path)
    journal = HypothesisJournal(journal_path=out_dir / "hypothesis_journal.json")
    wing_bus = DualWingBus(exchange_path=out_dir / "dual_wing_exchange.json")

    if goal_program_name == "B2_FRONTIER_V5_TRIPLE_FRONT":
        default_lean_sub = "frontier_lean_v5"
    elif goal_program_name == "B2_FRONTIER_V4_SEMANTIC":
        default_lean_sub = "frontier_lean_v4"
    elif goal_program_name == "B2_GATE_ELIMINATION_V3_LOCKED":
        default_lean_sub = "frontier_lean_v3"
    else:
        default_lean_sub = "frontier_lean"
    eff_lean_dir = lean_lib_dir if lean_lib_dir is not None else ((ROOT / "proofs" / default_lean_sub) if enable_goal_tree else None)
    lean_lib = (
        CompositionalLeanLibrary(
            eff_lean_dir,
            include_v4_semantics=(goal_program_name == "B2_FRONTIER_V4_SEMANTIC"),
            profile=("v5" if goal_program_name == "B2_FRONTIER_V5_TRIPLE_FRONT" else ("v4" if goal_program_name == "B2_FRONTIER_V4_SEMANTIC" else "b2")),
        )
        if eff_lean_dir is not None
        else None
    )
    if lean_lib is not None:
        lean_lib.ensure_initialized()
        logger.info("Bilesimsel Lean 4 Lake Kutuphanesi hazir: %s (moduller=%d)", lean_lib.lib_root, len(lean_lib.modules))
    goal_tree = (
        FrontierGoalTree(
            out_dir / "goal_tree.json",
            program_name=goal_program_name,
            preverify_foundations=(
                bool(preverify_v4_foundations)
                and goal_program_name in ("B2_FRONTIER_V4_SEMANTIC", "B2_FRONTIER_V5_TRIPLE_FRONT")
            ),
        )
        if enable_goal_tree
        else None
    )
    if goal_program_name == "B2_FRONTIER_V5_TRIPLE_FRONT":
        strategist = V5TripleFrontStrategist(out_dir / "strategist_state.json")
    elif goal_program_name == "B2_FRONTIER_V4_SEMANTIC":
        strategist = FrontierStrategist(
            out_dir / "strategist_state.json",
            seed_literature_baseline=bool(seed_literature_baseline),
        )
    else:
        strategist = None
    if goal_tree is not None:
        rec_sum = reconcile_frontier_state(goal_tree, lean_lib, catalog)
        logger.info("Hedef Agaci aktif: %s (reconcile=%s)", goal_tree.summary_dict(), rec_sum)

    resumed_wave = 0
    resumed_round = 0
    if runner_state_path.exists():
        try:
            rst = json.loads(runner_state_path.read_text(encoding="utf-8"))
            resumed_wave = max(0, int(rst.get("wave_idx", 0) or 0))
            resumed_round = max(0, int(rst.get("global_round_idx", 0) or 0))
        except Exception:
            pass

    start_time = time.time()
    target_seconds = int(duration_minutes) * 60
    state_lock = threading.RLock()
    oracle_lock = threading.Lock()

    report: dict[str, Any] = {
        "run_id": run_id,
        "domain": "p_vs_np_frontier",
        "model_identifier": getattr(model, "model_id", "unknown"),
        "workers": workers,
        "stagger_s": stagger_s,
        "thinking_mode": thinking_mode,
        "enable_adversary_review": enable_adversary_review,
        "enable_literature_check": enable_literature_check,
        "enable_inductive_bridge": enable_inductive_bridge,
        "enable_trivial_filter": enable_trivial_filter,
        "enable_goal_tree": enable_goal_tree,
        "status": "RUNNING",
        "start_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "last_updated": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "target_minutes": duration_minutes,
        "elapsed_minutes": 0.0,
        "completed_waves": 0,
        "completed_hypotheses": 0,
        "hypotheses_generated": 0,
        "outcome_counts": {},
        "token_accounting": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
        "dual_graph_telemetry": {
            "concepts_registered": 0,
            "speculation_nodes": 0,
            "firewall_inspections": 0,
            "promoted_to_proof_dag": 0,
            "blocked_unverified": 0,
        },
        "negative_controls_telemetry": nc_report,
        "barrier_gate_certificate_hash": barrier_cert.certificate_hash,
        "journal_stats": journal.stats(),
        "dual_wing_telemetry": wing_bus.state_summary(),
        "goal_tree_telemetry": goal_tree.summary_dict() if goal_tree is not None else None,
        "lean_library_telemetry": lean_lib.stats() if lean_lib is not None else None,
        "strategist_telemetry": strategist.summary_dict() if strategist is not None else None,
        "waves": [],
        "attempts": [],
    }

    def _flush_locked() -> None:
        report["elapsed_minutes"] = round((time.time() - start_time) / 60, 2)
        report["last_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        report["journal_stats"] = journal.stats()
        report["dual_wing_telemetry"] = wing_bus.state_summary()
        if goal_tree is not None:
            report["goal_tree_telemetry"] = goal_tree.summary_dict()
        if lean_lib is not None:
            report["lean_library_telemetry"] = lean_lib.stats()
        if strategist is not None:
            report["strategist_telemetry"] = strategist.summary_dict()
        report["catalog_stats"] = catalog.stats()
        _atomic_write_text(report_json, json.dumps(report, ensure_ascii=False, indent=2))
        update_frontier_markdown(report, report_md)

    hb_lock = threading.Lock()
    last_activity_ts = [time.time()]
    last_activity_stage = ["Startup"]
    stop_hb_event = threading.Event()
    active_round_ref = [resumed_round]

    def _touch_heartbeat(stage: str, *, mark_activity: bool = True) -> None:
        with hb_lock:
            if mark_activity:
                last_activity_ts[0] = time.time()
                last_activity_stage[0] = stage
            _atomic_write_text(heartbeat_file, f"{stage} - {datetime.now().isoformat()}")

    def _persist_runner_state(
        completed_wave_num: int,
        round_num: int,
        *,
        in_progress_wave: int | None = None,
    ) -> None:
        _atomic_write_text(
            runner_state_path,
            json.dumps(
                {
                    "wave_idx": max(0, int(completed_wave_num)),
                    "in_progress_wave": in_progress_wave,
                    "global_round_idx": max(0, int(round_num)),
                    "run_id": run_id,
                    "goal_program": goal_program_name,
                    "updated_at": datetime.now().isoformat(),
                },
                ensure_ascii=False,
                indent=2,
            ),
        )

    def _heartbeat_pulse_loop() -> None:
        while not stop_hb_event.wait(60.0):
            with hb_lock:
                idle_s = time.time() - last_activity_ts[0]
                stage_lbl = last_activity_stage[0]
            if idle_s < 45.0 * 60.0:
                _touch_heartbeat(f"{stage_lbl} (pulse idle={int(idle_s)}s)", mark_activity=False)

    _touch_heartbeat(f"Initialized frontier runner (resumed_wave={resumed_wave}, resumed_round={resumed_round})")
    if not runner_state_path.exists():
        _persist_runner_state(resumed_wave, resumed_round)
    hb_thread = threading.Thread(
        target=_heartbeat_pulse_loop,
        name="frontier_heartbeat_pulse",
        daemon=True,
    )
    hb_thread.start()

    def _solve_one_hypothesis(round_idx: int, hyp: FrontierHypothesis, initial_delay_s: float) -> dict[str, Any]:
        if initial_delay_s > 0:
            time.sleep(initial_delay_s)
        _touch_heartbeat(f"W{hyp.wave} R{round_idx} WorkerStart ({hyp.hypothesis_id})")
        t0 = time.perf_counter()
        topic = hyp.to_topic_dict()
        conv_id = hyp.convention_id
        is_kimi = _is_kimi_model(model)
        p1_think, p1_budget, p1_top_p = _resolve_pass1_thinking_and_budget(model, thinking_mode)
        p2_top_p = 0.95 if is_kimi else 1.0
        p2_temp = 0.6 if is_kimi else 0.0

        kb_context = kb.build_agent_context(f"{hyp.track} {hyp.title} {conv_id}", max_entries=3)
        wing_brief = wing_bus.build_cross_wing_briefing(hyp.wing, topic, upper_probe_summary="")
        wt_desc = json.dumps(hyp.workbench_test, ensure_ascii=False) if hyp.workbench_test else "None (SYMBOLIC_AND_LEAN4 track — emit a sorry-free Lean 4 theorem & proof in [LEAN4_PROOF])"

        is_v5_lib = bool(lean_lib is not None and getattr(lean_lib, "is_v5", False))
        lean_instruction = (
            "- Track includes formal Lean 4: include a self-contained Lean 4 module (Mathlib & `FrontierLeanV5` available) inside `[LEAN4_PROOF]:\\n```lean\\n...\\n```' using zero `sorry` and standard axioms only.\n"
            if (hyp.track == "SYMBOLIC_AND_LEAN4" and is_v5_lib)
            else (
                "- Track includes formal Lean 4: include a self-contained, Mathlib-free Lean 4 module inside `[LEAN4_PROOF]:\\n```lean\\n...\\n```' using zero `sorry` and standard axioms only.\n"
                if hyp.track == "SYMBOLIC_AND_LEAN4"
                else "- Optionally include `[LEAN4_PROOF]:\\n```lean\\n...\\n```' if you can kernel-certify a finite witness cleanly without `sorry`.\n"
            )
        )
        if lean_lib is not None and hyp.track == "SYMBOLIC_AND_LEAN4":
            default_imp = ["FrontierLeanV5.V5Foundations"] if is_v5_lib else ["FrontierLean.B2Circuit"]
            req_str = ", ".join(hyp.required_lean_imports or default_imp)
            if is_v5_lib:
                open_hint = " (`open FrontierLeanV5.V5Foundations`, `open FrontierLeanV5.ComplexityClasses`, or `open FrontierLeanV5.AlgebraicVP`)"
            elif getattr(lean_lib, "include_v4_semantics", False):
                open_hint = " (`open FrontierLean.B2Circuit`, `open FrontierLean.V4Semantics`, and `open FrontierLean.V4Foundations`)"
            else:
                open_hint = ""
            lean_instruction += (
                f"- COMPOSITIONAL LEAN 4 LIBRARY: Start your `[LEAN4_PROOF]` module with `import {req_str.replace(', ', chr(10) + 'import ')}`{open_hint} "
                "(compiled via real `lake build` against `.olean` modules; NEVER copy-paste core library definitions from scratch).\n"
            )
        if hyp.track == "GATE_ELIM_LP":
            lean_instruction += (
                "- GATE-ELIM LP VERIFICATION: Inside `[VERIFICATION_CODE]` use `sp.Rational` / `fractions.Fraction` alongside `sp` symbols "
                "to verify Charnes-Cooper normalization `alpha + sum(init_per_gate * w_j) == 1` and every case inequality `alpha * dg + sum(w_j * dP) >= mu * dv` explicitly, "
                "noting tight bottleneck cases in `[ARGUMENT]`.\n"
            )
        if hyp.is_inductive_bridge:
            bridge_hint = (
                "`induction`, `omega`, or `FrontierLeanV5.V5Foundations` lemmas"
                if is_v5_lib
                else "`induction`, `omega`, or `FrontierLean.B2Circuit.potential_induction_step`"
            )
            lean_instruction += (
                "- INDUCTIVE BRIDGE MANDATE: You MUST use parametric `k = sp.symbols('k', integer=True, positive=True)` in `[VERIFICATION_CODE]`, "
                f"AND in `[LEAN4_PROOF]` prove a universal theorem with explicit `(k : Nat)` or `(n : Nat)` parameter using {bridge_hint} (NO constant-only examples).\n"
            )
        challenge_tag = "[CHALLENGE_TO_UPPER_WING]" if hyp.wing == LOWER_WING else "[CHALLENGE_TO_LOWER_WING]"

        sys_prompt = (
            "You are R:MATHEMATICIAN in the REINMANN Autonomous P vs NP Frontier Discovery System.\n"
            "Obey the Three Great Barriers (NC-17..NC-22). Work strictly from first principles.\n"
            "CRITICAL HONESTY RULE: If upon solving the hypothesis you discover a counterexample or error, REFUTE the hypothesis explicitly and report the exact counterexample — NEVER fabricate agreement.\n"
            "Keep [ARGUMENT] crisp and concise (< 25 lines) so [VERIFICATION_CODE] and [LEAN4_PROOF] are NEVER truncated.\n"
            "Format strictly as:\n"
            f"[CLAIM_ID]: {hyp.hypothesis_id}\n"
            "[STATEMENT]: <precise proposition>\n"
            "[ARGUMENT]:\n<first-principles derivation or refutation>\n"
            "[VERIFICATION_CODE]:\n```python\n"
            "# REQUIRED: Use symbolic SymPy ops (`sp` pre-imported: sp.symbols, sp.simplify, sp.Matrix, sp.solve, sp.binomial, or sp.factorial — not plain int arithmetic); set RESULT_VALUE = ... and VERIFIED = bool(...)\n"
            "```\n"
            f"{lean_instruction}"
            f"{challenge_tag}: <1-line technical challenge for peer wing>\n"
            "[CONCLUSION]: \\boxed{<exact derived result or REFUTED>}"
        )
        prior_line = (
            f"{hyp.prior_art_status} — {hyp.prior_art_summary}"
            if hyp.prior_art_summary
            else hyp.prior_art_status
        )
        inductive_banner = (
            f"\n[INDUCTIVE BRIDGE TARGET]: {hyp.subproblem_target_id or hyp.goal_node_id or 'GENERAL_NAT_INDUCTION'} — Prove ∀ k : Nat via symbolic SymPy (k=sp.symbols('k', integer=True, positive=True)) AND Lean 4 induction/omega."
            if hyp.is_inductive_bridge
            else ""
        )
        sem_target_note = (
            "`FrontierLeanV5.ComplexityClasses` / `FrontierLeanV5.AlgebraicVP` / `FrontierLeanV5.V5Foundations` (or Mathlib `MvPolynomial`)"
            if is_v5_lib
            else (
                "`FrontierLean.B2Circuit` / `FrontierLean.V4Semantics` / `FrontierLean.V4Foundations`"
                if getattr(lean_lib, "include_v4_semantics", False)
                else "`FrontierLean.B2Circuit`"
            )
        )
        goal_banner = (
            f"\n[GOAL TREE LEAF]: {hyp.goal_node_id} (required Lean imports: {hyp.required_lean_imports})"
            + (
                f"\n  LOCKED THEOREM NAME (root scope, no wrapper namespace): {hyp.target_theorem_name}"
                f"\n  LOCKED LEAN 4 SIGNATURE (verbatim): {hyp.target_lean_signature}"
                if (hyp.target_lean_signature and hyp.target_theorem_name)
                else ""
            )
            + (
                f" — Your `[LEAN4_PROOF]` MUST formalize actual {sem_target_note} or promoted theorem semantics "
                "(bare `Nat` arithmetic identities like `(k+2)-2=k` are deterministically rejected with `REJECT_VACUOUS_GOAL_THEOREM`)."
                if hyp.track == "SYMBOLIC_AND_LEAN4"
                else " — Certify the concrete solver/LP witness faithfully without omitting cases."
            )
            if hyp.goal_node_id
            else ""
        )
        lib_ctx = (
            f"\n\n{lean_lib.build_import_catalog(max_modules=16, focus_modules=hyp.required_lean_imports)}"
            if (lean_lib is not None and hyp.track in ("SYMBOLIC_AND_LEAN4", "GATE_ELIM_LP"))
            else ""
        )
        user_prompt = (
            f"[HYPOTHESIS TRACK]: {hyp.track} ({WING_LABELS[hyp.wing]})\n"
            f"[CONVENTION]: {conv_id}\n"
            f"[PROPOSED TITLE]: {hyp.title}\n"
            f"[PROPOSED CLAIM]:\n{hyp.claim}\n\n"
            f"[WORKBENCH SOLVER SPEC]: {wt_desc}\n"
            f"[EXTERNAL LITERATURE & PRIOR-ART CHECK]: {prior_line}{inductive_banner}{goal_banner}\n\n"
            f"{wing_brief}\n\n"
            f"{kb_context}{lib_ctx}\n\n"
            "Prove or refute this hypothesis rigorously from first principles now:"
        )

        p_toks = 0
        c_toks = 0
        served = getattr(model, "model_id", "unknown")
        try:
            m_ex, m_usage = model.generate(
                Request(
                    system=sys_prompt,
                    prompt=user_prompt,
                    num_predict=p1_budget,
                    temperature=0.6 if is_kimi else 0.15,
                    top_p=p1_top_p,
                    enable_thinking=p1_think,
                )
            )
            p_toks += m_usage.prompt_tokens
            c_toks += m_usage.completion_tokens
            if m_usage.served_model:
                served = m_usage.served_model
            _touch_heartbeat(f"W{hyp.wave} R{round_idx} Pass1Done")
        except Exception as exc:
            logger.warning("Tur %d LLM uretim hatasi (%s): %s", round_idx, hyp.hypothesis_id, exc)
            return {
                "round": round_idx,
                "hyp": hyp,
                "verdict": "PROVIDER_REFUSED",
                "error": str(exc),
                "prompt_tokens": 0,
                "completion_tokens": 0,
                "served_model": served,
                "duration_s": round(time.perf_counter() - t0, 2),
                "parsed": {"valid": False},
                "current_raw": "",
                "wb_res": WorkbenchEvalResult(executed=False, status="NONE"),
                "sandbox_ok": False,
                "sandbox_msg": "PROVIDER_REFUSED",
                "adversary_critique": None,
                "barrier_rejected": False,
                "refutation_reason": str(exc),
            }

        current_raw = m_ex.content or m_ex.raw or ""
        parsed = parse_structured_math_output(current_raw, hyp.hypothesis_id, hyp.title)
        if parsed["valid"] and _is_template_echo(parsed, hyp.title):
            parsed = dict(parsed, valid=False, reason="TEMPLATE_ECHO_REJECTED")
        if (
            parsed.get("valid")
            and getattr(m_ex, "status", None) == ParseStatus.TRUNCATED
            and (not parsed.get("conclusion") or "[VERIFICATION_CODE]" not in current_raw.upper())
        ):
            parsed = dict(parsed, valid=False, reason="TRUNCATED_INCOMPLETE_PASS1")
        if not parsed["valid"] and not parsed.get("leaked") and parsed.get("reason") != "TRUNCATED_INCOMPLETE_PASS1":
            salv = _salvage_structured_draft(m_ex.content or "", "", topic)
            if salv is not None:
                parsed = salv

        f_content = ""
        if not parsed["valid"] and not parsed.get("leaked"):
            formatter_sys = (
                "You are R:FORMATTER. Output ONLY [CLAIM_ID], [STATEMENT], [ARGUMENT], [VERIFICATION_CODE] (if present), "
                "[LEAN4_PROOF] (if present), and [CONCLUSION]: \\boxed{...}. No <think>, no placeholders:\n"
                f"[CLAIM_ID]: {hyp.hypothesis_id}\n"
                "[STATEMENT]: <proposition>\n"
                "[ARGUMENT]: <proof>\n"
                "[CONCLUSION]: \\boxed{<result>}"
            )
            c_txt = (m_ex.content or "").strip()
            t_txt = (m_ex.thinking or "").strip()
            if t_txt and (len(c_txt) < 1000 or getattr(m_ex, "status", None) == ParseStatus.TRUNCATED):
                src_for_fmt = f"{t_txt}\n\n{c_txt}".strip()
            else:
                src_for_fmt = c_txt or t_txt or (m_ex.raw or "").strip()
            draft = _compress_draft_for_formatter(src_for_fmt, max_chars=4500)
            if draft:
                try:
                    fmt_is_kimi = _is_kimi_model(formatter_model)
                    f_ex, f_usage = formatter_model.generate(
                        Request(
                            system=formatter_sys,
                            prompt=f"Draft:\n{draft}\n\nFormatted:",
                            num_predict=12288 if fmt_is_kimi else 4096,
                            temperature=0.6 if fmt_is_kimi else 0.1,
                            top_p=0.95 if fmt_is_kimi else 1.0,
                            enable_thinking=False,
                        )
                    )
                    p_toks += f_usage.prompt_tokens
                    c_toks += f_usage.completion_tokens
                    if f_usage.served_model:
                        served = f_usage.served_model
                    f_content = f_ex.content or f_ex.raw or ""
                    current_raw = f_content
                    parsed = parse_structured_math_output(current_raw, hyp.hypothesis_id, hyp.title)
                    if parsed["valid"] and _is_template_echo(parsed, hyp.title):
                        parsed = dict(parsed, valid=False, reason="TEMPLATE_ECHO_REJECTED")
                except Exception as exc:
                    logger.warning("Tur %d formatter hatasi: %s", round_idx, exc)
                _touch_heartbeat(f"W{hyp.wave} R{round_idx} FormatterDone")

        if not parsed["valid"] and not parsed.get("leaked"):
            salv2 = _salvage_structured_draft(m_ex.content or "", m_ex.thinking or "", topic, extra_text=f_content)
            if salv2 is not None:
                parsed = salv2

        lean_code = ""
        for cand_src in (f_content, current_raw, m_ex.content or "", m_ex.raw or "", m_ex.thinking or ""):
            if cand_src:
                lean_code = extract_lean4_block(cand_src)
                if lean_code:
                    break
        wb_res = evaluate_workbench_hypothesis(hyp, lean_code=lean_code, work_dir=out_dir, lean_lib=lean_lib)
        _touch_heartbeat(f"W{hyp.wave} R{round_idx} WorkbenchDone ({wb_res.status})")

        if (
            (hyp.is_inductive_bridge or bool(lean_code) or bool(hyp.goal_node_id and hyp.track == "SYMBOLIC_AND_LEAN4"))
            and wb_res.status != "REFUTED"
            and not (wb_res.lean_verified and (wb_res.is_inductive_lean or not hyp.is_inductive_bridge))
        ):
            try:
                repaired_lean, wb_res_repaired, u_rep = repair_lean4_inductive_proof(
                    model=model,
                    hyp=hyp,
                    broken_lean_code=lean_code,
                    lean_error_output=wb_res.lean_output,
                    inductive_note=wb_res.inductive_check_note,
                    work_dir=out_dir,
                    lean_lib=lean_lib,
                    fast_model=fast_repair_model,
                    max_rounds=(1 if model_override is not None else (3 if hyp.goal_node_id else 2)),
                    skip_workbench_solvers=bool(hyp.workbench_test),
                )
                p_toks += u_rep.prompt_tokens
                c_toks += u_rep.completion_tokens
                if u_rep.served_model:
                    served = u_rep.served_model
                if repaired_lean and (
                    wb_res_repaired.is_inductive_lean
                    or wb_res_repaired.lean_verified
                    or not wb_res.lean_verified
                ):
                    lean_code = repaired_lean
                    if hyp.workbench_test:
                        wb_res.lean_verified = wb_res_repaired.lean_verified
                        wb_res.lean_output = wb_res_repaired.lean_output
                        wb_res.lean_hash = wb_res_repaired.lean_hash
                        wb_res.is_inductive_lean = wb_res_repaired.is_inductive_lean
                        wb_res.inductive_check_note = wb_res_repaired.inductive_check_note
                        if wb_res_repaired.artifact_payload and wb_res_repaired.artifact_payload.get("lean_imports"):
                            wb_res.artifact_payload = dict(
                                wb_res.artifact_payload or {},
                                lean_imports=wb_res_repaired.artifact_payload["lean_imports"],
                            )
                    else:
                        wb_res = wb_res_repaired
            except Exception as rep_exc:
                logger.warning("Tur %d Lean 4 onarim hatasi: %s", round_idx, rep_exc)
            _touch_heartbeat(f"W{hyp.wave} R{round_idx} LeanRepairDone")

        text_for_checks = parsed.get("full_text", "") if parsed.get("valid") else current_raw
        stmt_text = parsed.get("statement", hyp.claim) if parsed.get("valid") else hyp.claim
        full_claim_text = f"{stmt_text}\n{text_for_checks}"

        # SymPy sandbox execution (serialized under oracle_lock to protect SymPy global caches)
        sandbox_ok = False
        sandbox_msg = "NO_TEXT"
        if text_for_checks.strip():
            with oracle_lock:
                sandbox_ok, sandbox_msg = oracle._execute_verification_sandbox(text_for_checks)

        # Always run Barrier & NC-17..22 gate (never bypass when parsed["valid"] is False)
        barrier_rejected = False
        barrier_reasons: list[str] = []
        is_unconditional_sep_claim = _claims_unconditional_asymptotic_separation(stmt_text, full_claim_text)
        barrier_check = validate_complexity_barrier_convention(full_claim_text, conv_id)
        if not barrier_check["valid"]:
            barrier_rejected = True
            barrier_reasons.append(barrier_check["reason"])
        if is_unconditional_sep_claim:
            barrier_rejected = True
            barrier_reasons.append(
                "INV-01 / Barrier Gate: Unconditional asymptotic separation claim (P!=NP / VP!=VNP) is prohibited from finite or intermediate probes"
            )
        gate_audit = ComplexityBarrierGate.audit_proof_strategy(
            technique_name=f"{hyp.hypothesis_id} ({conv_id})",
            uses_black_box_simulation=False,
            inspects_circuit_or_transition_table=True,
            n_vars=4,
            circuit_class="B2" if hyp.track == "MCSP_CIRCUIT" else "AC0",
            property_fraction_log2=-8.0,
            is_polytime_constructive=False,
            uses_low_degree_extension_only=False,
            exploits_boolean_hypercube_bit_locality=True,
        )
        if not gate_audit.all_barriers_addressed:
            barrier_rejected = True
            barrier_reasons.extend(gate_audit.blocking_barriers)
        try:
            firewall.verify_negative_controls(
                full_claim_text,
                claim_type="OPEN",
                target_status=NodeStatus.VERIFIED,
            )
        except Exception as fw_exc:  # noqa: BLE001
            barrier_rejected = True
            barrier_reasons.append(f"{type(fw_exc).__name__}: {fw_exc}")

        # Fail-closed secondary Adversary critique
        adversary_critique = None
        if (
            enable_adversary_review
            and adv_model is not None
            and parsed.get("valid")
            and not barrier_rejected
            and wb_res.status != "REFUTED"
        ):
            adv_is_kimi = _is_kimi_model(adv_model)
            is_v5_domain = is_v5_lib or hyp.track in ("WILLIAMS_CAPP_LB", "MCSP_MAGNIFICATION", "ALGEBRAIC_VP_VNP")
            if is_v5_domain:
                lean_vacuity_rule = (
                    "If [LEAN4_EXCERPT] is present, verify that it genuinely formalizes [CLAIM] (using `FrontierLeanV5` or `Mathlib` types/theorems as appropriate) "
                    "rather than proving an unrelated trivial/vacuous identity (e.g., `(k+2)-2=k`); if vacuous or incomplete, reply VERDICT: REJECT_GAP.\n"
                )
            else:
                lean_vacuity_rule = (
                    "If [LEAN4_EXCERPT] is present, verify that it actually formalizes [CLAIM] rather than proving an unrelated trivial/vacuous identity "
                    "(e.g., (k+2)-2=k without B2Circuit/potential semantics); if vacuous, reply VERDICT: REJECT_GAP.\n"
                )
            adv_sys = (
                "You are R:ADVERSARY. Audit the proof for deductive gaps, quantifier drops, vacuous formalization, or NC-17..22 barrier flaws.\n"
                f"{lean_vacuity_rule}"
                "For scoped intermediate lemmas or fixed-parameter probes (e.g., finite CAPP savings, MCSP locality margins, constant-free Z-PIT, or perm_2 = det_2 sub-lemmas) "
                "that explicitly do NOT claim unconditional general P != NP or VP != VNP, judge strictly on deductive and Lean formalization soundness (VERDICT: PASS | REJECT_GAP) "
                "and report BARRIERS: RELATIVIZING=PASS; NATURAL_PROOFS=PASS; ALGEBRIZING=PASS.\n"
                "Reply strictly in 2 or 3 lines:\n"
                "VERDICT: PASS | REJECT_GAP\n"
                "CRITIQUE: <1 concise sentence>\n"
                "BARRIERS: RELATIVIZING=PASS|FAIL; NATURAL_PROOFS=PASS|FAIL; ALGEBRIZING=PASS|FAIL"
            )
            lean_excerpt = f"\n[LEAN4_EXCERPT]:\n{lean_code[:1200]}" if lean_code else ""
            adv_prompt = (
                f"[CLAIM_ID]: {hyp.hypothesis_id}\n[CONVENTION]: {conv_id}\n"
                f"[CLAIM]: {hyp.claim}\n[DERIVATION]: {text_for_checks[:3500]}{lean_excerpt}\n"
                f"[WORKBENCH]: {wb_res.witness_summary}"
            )
            try:
                a_ex, a_usage = adv_model.generate(
                    Request(
                        system=adv_sys,
                        prompt=adv_prompt,
                        num_predict=2048,
                        temperature=0.6 if adv_is_kimi else 0.2,
                        top_p=0.95 if adv_is_kimi else 1.0,
                        enable_thinking=False,
                    )
                )
                p_toks += a_usage.prompt_tokens
                c_toks += a_usage.completion_tokens
                a_raw = (a_ex.content or a_ex.raw or "").strip()
                m_v = re.search(r"VERDICT\s*:\s*(PASS|REJECT_GAP)", a_raw, re.IGNORECASE)
                m_c = re.search(r"CRITIQUE\s*:\s*([^\r\n]+)", a_raw, re.IGNORECASE)
                m_b = re.search(r"BARRIERS\s*:\s*([^\r\n]+)", a_raw, re.IGNORECASE)
                adv_ver = m_v.group(1).upper() if m_v else "PARSE_ERROR"
                b_raw = m_b.group(1).strip() if m_b else ""
                if m_b and is_unconditional_sep_claim:
                    b_line = m_b.group(1).upper()
                    rel_fail = bool(re.search(r"RELATIVIZING\s*=\s*FAIL", b_line))
                    nat_fail = bool(re.search(r"NATURAL_PROOFS\s*=\s*FAIL", b_line))
                    alg_fail = bool(re.search(r"ALGEBRIZING\s*=\s*FAIL", b_line))
                    if rel_fail or nat_fail or alg_fail:
                        adv_gate = ComplexityBarrierGate.audit_proof_strategy(
                            technique_name=f"{hyp.hypothesis_id} (Adversary Barriers)",
                            uses_black_box_simulation=rel_fail,
                            inspects_circuit_or_transition_table=True,
                            n_vars=4,
                            circuit_class="B2" if hyp.track == "MCSP_CIRCUIT" else "AC0",
                            property_fraction_log2=(-1.0 if nat_fail else -8.0),
                            is_polytime_constructive=nat_fail,
                            uses_low_degree_extension_only=alg_fail,
                            exploits_boolean_hypercube_bit_locality=(not alg_fail),
                        )
                        if not adv_gate.all_barriers_addressed:
                            barrier_rejected = True
                            barrier_reasons.extend(adv_gate.blocking_barriers)
                adversary_critique = {
                    "verdict": adv_ver,
                    "summary": (m_c.group(1).strip() if m_c else a_raw)[:300],
                    "barriers_raw": b_raw[:160],
                    "tokens": a_usage.prompt_tokens + a_usage.completion_tokens,
                }
            except Exception as exc:
                adversary_critique = {"verdict": "ERROR", "summary": str(exc)[:200], "tokens": 0}
            _touch_heartbeat(f"W{hyp.wave} R{round_idx} AdversaryDone")

        return {
            "round": round_idx,
            "hyp": hyp,
            "parsed": parsed,
            "current_raw": current_raw,
            "text_for_checks": text_for_checks,
            "stmt_text": stmt_text,
            "wb_res": wb_res,
            "lean_code": lean_code,
            "sandbox_ok": sandbox_ok,
            "sandbox_msg": sandbox_msg,
            "barrier_rejected": barrier_rejected,
            "barrier_reasons": barrier_reasons,
            "adversary_critique": adversary_critique,
            "prompt_tokens": p_toks,
            "completion_tokens": c_toks,
            "served_model": served,
            "duration_s": round(time.perf_counter() - t0, 2),
        }

    def _commit_hypothesis_attempt(res: dict[str, Any]) -> None:
        hyp: FrontierHypothesis = res["hyp"]
        r_idx: int = res["round"]
        wb_res: WorkbenchEvalResult = res["wb_res"]
        parsed: dict[str, Any] = res["parsed"]
        sandbox_ok: bool = bool(res["sandbox_ok"])
        sandbox_msg: str = str(res["sandbox_msg"])
        barrier_rejected: bool = bool(res["barrier_rejected"])
        adv_critique = res.get("adversary_critique")
        adv_verdict = (
            str(adv_critique.get("verdict") or "").strip().upper()
            if isinstance(adv_critique, dict)
            else ""
        )
        adv_rejected = bool(enable_adversary_review and adv_verdict == "REJECT_GAP")
        adv_unavailable = bool(
            enable_adversary_review
            and adv_model is not None
            and parsed.get("valid")
            and not barrier_rejected
            and wb_res.status != "REFUTED"
            and not adv_rejected
            and (adv_critique is None or adv_verdict != "PASS")
        )

        with state_lock:
            report["token_accounting"]["prompt_tokens"] += res["prompt_tokens"]
            report["token_accounting"]["completion_tokens"] += res["completion_tokens"]
            report["token_accounting"]["total_tokens"] += res["prompt_tokens"] + res["completion_tokens"]
            report["completed_hypotheses"] += 1

            effective_cid = _resolve_effective_claim_id(catalog, hyp.hypothesis_id, hyp.claim)
            art_hash = None
            sec_name = ""
            sec_fam = ""
            persist_refuted_art = False

            if res.get("verdict") == "PROVIDER_REFUSED":
                verdict = "PROVIDER_REFUSED"
                attempt_status = "INCONCLUSIVE"
                claim_status = "OPEN"
                scope = "NONE"
                refutation_reason = res.get("refutation_reason")
                refutation_kind = None
            elif barrier_rejected:
                verdict = "BARRIER_MISMATCH"
                attempt_status = "REVIEW_REJECTED"
                claim_status = "OPEN"
                scope = "NONE"
                refutation_reason = "; ".join(res.get("barrier_reasons") or ["Barrier rejection"])
                refutation_kind = "ANALYTIC_OBSTRUCTION"
            elif wb_res.executed and wb_res.status == "REFUTED":
                verdict = "HYPOTHESIS_REFUTED"
                attempt_status = "REFUTED"
                claim_status = "FALSE_KNOWN"
                scope = "EXACT_ARITHMETIC"
                refutation_kind = "COUNTEREXAMPLE_WITNESS"
                refutation_reason = wb_res.counterexample or wb_res.witness_summary
                persist_refuted_art = True
            elif not parsed.get("valid"):
                verdict = "FORMAT_REJECTED"
                attempt_status = "INCONCLUSIVE"
                claim_status = "OPEN"
                scope = "NONE"
                refutation_kind = None
                refutation_reason = str(parsed.get("reason") or "FORMAT_REJECTED")
                catalog.record_telemetry_rejection(run_id, r_idx, hyp.hypothesis_id, refutation_reason, res.get("current_raw", ""))
            elif adv_rejected:
                adv_summary = str((adv_critique or {}).get("summary") or "Deductive gap identified by R:ADVERSARY").strip()
                verdict = "ADVERSARY_REJECTED_GAP"
                attempt_status = "REVIEW_REJECTED"
                claim_status = "OPEN"
                scope = "NONE"
                refutation_kind = "DEDUCTIVE_GAP"
                refutation_reason = f"R:ADVERSARY REJECT_GAP: {adv_summary}"
            elif adv_unavailable:
                adv_summary = str((adv_critique or {}).get("summary") or f"verdict={adv_verdict or 'NONE'}").strip()
                verdict = "ADVERSARY_UNAVAILABLE"
                attempt_status = "INCONCLUSIVE"
                claim_status = "OPEN"
                scope = "NONE"
                refutation_kind = None
                refutation_reason = f"Fail-closed R:ADVERSARY ({adv_verdict or 'NONE'}): {adv_summary}"
            elif hyp.is_inductive_bridge and wb_res.executed and wb_res.status == "CONFIRMED":
                if wb_res.lean_verified and wb_res.is_inductive_lean:
                    verdict = "HYPOTHESIS_CONFIRMED"
                    attempt_status = "ORACLE_VERIFIED"
                    claim_status = "VERIFIED_COMPUTATION"
                    scope = "SYMBOLIC_IDENTITY"
                    refutation_kind = None
                    refutation_reason = None
                    sec_name, sec_fam = "Lean-4.34.1-Kernel", "LEAN4_TYPE_CHECKER"
                else:
                    verdict = "SOLVER_CONFIRMED_PROOF_OPEN"
                    attempt_status = "UNVERIFIED_SURVIVED_REVIEW"
                    claim_status = "OPEN"
                    scope = "NONE"
                    refutation_kind = None
                    refutation_reason = (
                        f"Inductive multi-k solver confirmed ({wb_res.witness_summary}), "
                        f"but parametric Lean 4 induction check incomplete ({wb_res.inductive_check_note}; {wb_res.lean_output})"
                    )
            elif (
                wb_res.executed
                and wb_res.status == "CONFIRMED"
                and hyp.workbench_test is not None
                and (sandbox_ok or wb_res.lean_verified)
            ):
                verdict = "HYPOTHESIS_CONFIRMED"
                attempt_status = "ORACLE_VERIFIED"
                claim_status = "VERIFIED_COMPUTATION"
                scope = "EXACT_ARITHMETIC"
                refutation_kind = None
                refutation_reason = None
                if wb_res.lean_verified:
                    sec_name, sec_fam = "Lean-4.34.1-Kernel", "LEAN4_TYPE_CHECKER"
                else:
                    sec_name, sec_fam = "SymPy-Sandbox-Verifier", "SYMPY_CAS"
            elif hyp.workbench_test is None and wb_res.lean_verified and wb_res.lean_hash:
                verdict = "HYPOTHESIS_CONFIRMED"
                attempt_status = "ORACLE_VERIFIED"
                claim_status = "VERIFIED_COMPUTATION"
                scope = "SYMBOLIC_IDENTITY"
                refutation_kind = None
                refutation_reason = None
                if sandbox_ok:
                    sec_name, sec_fam = "SymPy-Sandbox-Verifier", "SYMPY_CAS"
                else:
                    sec_name, sec_fam = "Lean4-Kernel-Axiom-Audit", "AXIOM_POLICY_AUDIT"
            elif wb_res.executed and wb_res.status == "CONFIRMED":
                verdict = "SOLVER_CONFIRMED_PROOF_OPEN"
                attempt_status = "UNVERIFIED_SURVIVED_REVIEW"
                claim_status = "OPEN"
                scope = "NONE"
                refutation_kind = None
                refutation_reason = (
                    f"Independent solver confirmed ({wb_res.witness_summary}), "
                    f"but formal SymPy/Lean proof certificate missing ({sandbox_msg})."
                )
            elif sandbox_ok:
                verdict = "OPEN_NEEDS_INDEPENDENT_CHECK"
                attempt_status = "UNVERIFIED_SURVIVED_REVIEW"
                claim_status = "OPEN"
                scope = "NONE"
                refutation_kind = None
                refutation_reason = (
                    "Self-written SymPy sandbox ran without independent workbench confirmation or Lean 4 kernel certificate (anti-rubber-stamp gate)."
                )
            else:
                verdict = "UNVERIFIED_OPEN"
                attempt_status = "UNVERIFIED_SURVIVED_REVIEW"
                claim_status = "OPEN"
                scope = "NONE"
                refutation_kind = None
                refutation_reason = f"{sandbox_msg}; {wb_res.witness_summary}".strip("; ")

            # Atomic Lean-before-DB promotion: promote module BEFORE persisting ORACLE_VERIFIED / VERIFIED records
            promoted_lean_module = ""
            if (
                verdict == "HYPOTHESIS_CONFIRMED"
                and lean_lib is not None
                and wb_res.lean_verified
                and (res.get("lean_code") or "").strip()
            ):
                try:
                    mod_info = lean_lib.promote_verified_module(
                        module_stem=hyp.hypothesis_id,
                        lean_code=res["lean_code"],
                        claim_id=effective_cid,
                        goal_node_id=hyp.goal_node_id,
                        title=hyp.title,
                    )
                    promoted_lean_module = str(mod_info.get("module_name") or "")
                    logger.info("  [LAKE LIB]: Promoted verified module %s", promoted_lean_module)
                except Exception as exc:  # noqa: BLE001
                    logger.warning("  [LAKE LIB]: Module promotion failed for %s: %s", hyp.hypothesis_id, exc)
                    verdict = "LEAN_PROMOTION_FAILED"
                    attempt_status = "INCONCLUSIVE"
                    claim_status = "OPEN"
                    scope = "NONE"
                    refutation_kind = None
                    refutation_reason = f"Lean promotion failed: {exc}"
                    art_hash = None

            if verdict == "HYPOTHESIS_CONFIRMED":
                art_hash = persist_hypothesis_oracle_artifact(
                    catalog=catalog,
                    claim_id=effective_cid,
                    convention_id=hyp.convention_id,
                    verdict_pass=True,
                    wb_res=wb_res,
                    secondary_engine_name=sec_name,
                    secondary_engine_family=sec_fam,
                    verification_scope=scope,
                )
                if wb_res.lean_verified and wb_res.lean_hash:
                    persist_lean4_proof_record(catalog, effective_cid, wb_res.lean_hash, hyp.hypothesis_id)
            elif persist_refuted_art:
                art_hash = persist_hypothesis_oracle_artifact(
                    catalog=catalog,
                    claim_id=effective_cid,
                    convention_id=hyp.convention_id,
                    verdict_pass=False,
                    wb_res=wb_res,
                    verification_scope=scope,
                )

            if verdict not in ("FORMAT_REJECTED", "PROVIDER_REFUSED"):
                lemma_id = f"PVSNP_{hyp.hypothesis_id}_{run_id}_R{r_idx:02d}"
                catalog.register(
                    lemma_id=lemma_id,
                    statement=hyp.claim.strip(),
                    derivation_text=res.get("text_for_checks", hyp.claim)[:12000],
                    kind="CONJECTURE",
                    status=claim_status,
                    claim_status=claim_status,
                    attempt_status=attempt_status,
                    run_id=run_id,
                    refutation_reason=refutation_reason,
                    proof_id=f"PROOF_{run_id}_R{r_idx:02d}",
                    created_by="R:MATHEMATICIAN",
                    tags=["p-vs-np", "frontier", hyp.track.lower(), hyp.wing.lower()],
                    claim_registry_id=effective_cid,
                    convention_id=hyp.convention_id,
                    verification_scope=scope,
                    refutation_kind=refutation_kind,
                    oracle_artifact_hash=art_hash,
                    citation_ids=[],
                    lean4_proof_hash=(
                        wb_res.lean_hash
                        if (verdict == "HYPOTHESIS_CONFIRMED" and wb_res.lean_verified and wb_res.lean_hash)
                        else None
                    ),
                )

                concept_id = f"CONCEPT_{hyp.hypothesis_id}"
                spec_graph.register_concept(ConceptRecord(
                    concept_id=concept_id,
                    informal_motivation=hyp.title,
                    formal_definition=hyp.claim.strip(),
                    ambient_theory="ComputationalComplexity",
                    assumptions=[],
                ))
                report["dual_graph_telemetry"]["concepts_registered"] = len(spec_graph.list_concepts())
                spec_node_id = f"SPEC_{lemma_id}"
                spec_graph.add_speculation(
                    node_id=spec_node_id,
                    statement=hyp.claim.strip(),
                    status=SpeculationStatus.TESTABLE_CONJECTURE,
                    concept_id=concept_id,
                    properties={"type": "OPEN", "track": hyp.track, "wing": hyp.wing},
                    created_by="R:MATHEMATICIAN",
                )
                report["dual_graph_telemetry"]["speculation_nodes"] += 1
                report["dual_graph_telemetry"]["firewall_inspections"] += 1

                if verdict == "HYPOTHESIS_CONFIRMED" and art_hash:
                    try:
                        firewall.promote_to_proof(
                            speculation_node_id=spec_node_id,
                            oracle_artifact_hash=art_hash,
                            verification_scope=scope,
                        )
                        report["dual_graph_telemetry"]["promoted_to_proof_dag"] += 1
                    except Exception as exc:
                        logger.warning("  [FIREWALL]: %s", exc)
                        report["dual_graph_telemetry"]["blocked_unverified"] += 1
                else:
                    report["dual_graph_telemetry"]["blocked_unverified"] += 1

                if verdict == "HYPOTHESIS_CONFIRMED":
                    kb_entry_id = f"KB_{hyp.hypothesis_id}"
                    if not kb.get_entry(kb_entry_id):
                        kb.add_entry(
                            entry_id=kb_entry_id,
                            title=hyp.title,
                            category=_infer_pvsnp_kb_category(hyp.hypothesis_id, hyp.title, hyp.convention_id),
                            formal_statement=hyp.claim.strip(),
                            authors="REINMANN Autonomous Hypothesis Engine",
                            venue_or_arxiv=f"Wave {hyp.wave} ({scope})",
                            key_mechanism=f"Solver+Proof verified ({art_hash[:16] if art_hash else ''}): {wb_res.witness_summary}",
                            verification_formula=str(parsed.get("conclusion", "")),
                            convention_id=hyp.convention_id,
                            tags=["autonomous_hypothesis", hyp.track.lower(), hyp.wing.lower()],
                            epistemic_status="UNVERIFIED_INTAKE_NOTE",
                            source="SOAK_ORACLE_DISCOVERY",
                        )

            if goal_tree is not None and hyp.goal_node_id:
                goal_tree.record_attempt(
                    hyp.goal_node_id,
                    hyp.hypothesis_id,
                    verdict,
                    lean_module=promoted_lean_module,
                    reason=(refutation_reason or wb_res.lean_output or wb_res.witness_summary or ""),
                )

            if strategist is not None:
                strat_actions = strategist.record_attempt_outcome(
                    wave=hyp.wave,
                    hyp=hyp,
                    verdict=verdict,
                    wb_res=wb_res,
                    goal_tree=goal_tree,
                    reason=(refutation_reason or wb_res.lean_output or wb_res.witness_summary or ""),
                )
                if strat_actions.get("parked_node"):
                    logger.info("  [STRATEGIST]: Parked stalled node %s after repeated failure streak.", strat_actions["parked_node"])
                if strat_actions.get("lp_improved"):
                    logger.info("  [STRATEGIST]: New best certified LP rate mu* = %s!", strat_actions["new_rate_exact"])

            journal.record_outcome(
                hyp,
                verdict,
                details={
                    "measured_value": wb_res.measured_value,
                    "predicted_value": wb_res.predicted_value,
                    "witness_summary": (
                        refutation_reason
                        if verdict in ("ADVERSARY_REJECTED_GAP", "ADVERSARY_UNAVAILABLE", "LEAN_PROMOTION_FAILED")
                        else wb_res.witness_summary
                    ),
                    "counterexample": wb_res.counterexample,
                    "lean_verified": wb_res.lean_verified,
                    "artifact_hash": art_hash,
                },
            )

            wing_bus.record_round_outcome(
                round_idx=r_idx,
                active_wing=hyp.wing,
                topic=hyp.to_topic_dict(),
                verdict=("ORACLE_VERIFIED" if verdict == "HYPOTHESIS_CONFIRMED" else verdict),
                conclusion=str(parsed.get("conclusion", "")) if parsed.get("valid") else str(wb_res.measured_value or ""),
                full_text=res.get("text_for_checks", ""),
                workbench_witness=(wb_res.counterexample or wb_res.witness_summary),
            )

            report["outcome_counts"][verdict] = report["outcome_counts"].get(verdict, 0) + 1
            rec = {
                "round": r_idx,
                "wave": hyp.wave,
                "hypothesis_id": hyp.hypothesis_id,
                "wing": hyp.wing,
                "track": hyp.track,
                "title": hyp.title,
                "claim": hyp.claim,
                "verdict": verdict,
                "verification_scope": scope,
                "workbench_status": wb_res.status,
                "workbench_engine": wb_res.engine_name,
                "measured_value": wb_res.measured_value,
                "predicted_value": wb_res.predicted_value,
                "witness_summary": wb_res.witness_summary,
                "counterexample": wb_res.counterexample,
                "sandbox_ok": sandbox_ok,
                "lean_verified": wb_res.lean_verified,
                "is_inductive_bridge": hyp.is_inductive_bridge,
                "subproblem_target_id": hyp.subproblem_target_id,
                "goal_node_id": hyp.goal_node_id,
                "promoted_lean_module": promoted_lean_module,
                "is_inductive_lean": wb_res.is_inductive_lean,
                "adversary_critique": res.get("adversary_critique"),
                "prior_art_status": hyp.prior_art_status,
                "prior_art_summary": hyp.prior_art_summary,
                "prior_art_hits": hyp.prior_art_hits,
                "artifact_hash": art_hash,
                "tokens": res["prompt_tokens"] + res["completion_tokens"],
                "served_model": res["served_model"],
                "duration_s": res["duration_s"],
            }
            report["attempts"].append(rec)
            report["attempts"].sort(key=lambda x: int(x.get("round", 0)))
            _flush_locked()
            _touch_heartbeat(f"Wave {hyp.wave} Committed R{r_idx} ({verdict})")
            active_round_ref[0] = max(active_round_ref[0], int(r_idx))
            _persist_runner_state(max(0, int(hyp.wave) - 1), active_round_ref[0], in_progress_wave=int(hyp.wave))
            logger.info(
                "[W%02d R%02d] %s | %s | verdict=%s | wb=%s | lean=%s | %.1fs",
                hyp.wave,
                r_idx,
                hyp.wing,
                hyp.track,
                verdict,
                wb_res.status,
                wb_res.lean_verified,
                res["duration_s"],
            )

    wave_idx = resumed_wave
    global_round_idx = resumed_round
    waves_executed_this_run = 0
    while (target_seconds <= 0) or ((time.time() - start_time) < target_seconds):
        if max_waves is not None and waves_executed_this_run >= max_waves:
            break
        wave_idx += 1
        waves_executed_this_run += 1
        _touch_heartbeat(f"Wave {wave_idx} Phase A (Synthesis)")

        # Phase A: Parallel Dual-Wing Hypothesis Synthesis + Goal-Tree Decomposition
        lower_hyps: list[FrontierHypothesis] = []
        upper_hyps: list[FrontierHypothesis] = []
        u_l = Usage()
        u_u = Usage()
        wave_hyps: list[FrontierHypothesis] = []
        goal_hyps: list[FrontierHypothesis] = []
        ind_hyps: list[FrontierHypothesis] = []

        if isinstance(strategist, V5TripleFrontStrategist):
            v5_plan = strategist.plan_wave(wave_idx, workers, goal_tree)
            logger.info(
                "Dalga %02d V5 Plan [%s]: goal_slots=%d | fronts=%s | focus=%s",
                wave_idx,
                v5_plan.phase,
                v5_plan.goal_leaf_slots,
                v5_plan.front_slots,
                strategist.active_focus_front,
            )
            if goal_tree is not None and v5_plan.goal_leaf_slots > 0:
                try:
                    goal_hyps, u_gt = synthesize_goal_tree_hypotheses(
                        model=gen_model,
                        goal_tree=goal_tree,
                        lean_lib=lean_lib,
                        wave=wave_idx,
                        count=v5_plan.goal_leaf_slots,
                        kb=kb,
                        journal=journal,
                        firewall=firewall,
                        thinking_mode=thinking_mode,
                        enable_literature_check=enable_literature_check,
                        online_literature_check=use_online_lit,
                        literature_fetcher=literature_fetcher,
                        enable_trivial_filter=enable_trivial_filter,
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Dalga %02d V5 GOAL_TREE uretim hatasi: %s", wave_idx, exc)
                    goal_hyps, u_gt = [], Usage()
                with state_lock:
                    report["token_accounting"]["prompt_tokens"] += u_gt.prompt_tokens
                    report["token_accounting"]["completion_tokens"] += u_gt.completion_tokens
                    report["token_accounting"]["total_tokens"] += u_gt.prompt_tokens + u_gt.completion_tokens
                wave_hyps.extend(goal_hyps)

            active_fronts = [(f, cnt) for f, cnt in v5_plan.front_slots.items() if cnt > 0]
            if active_fronts:
                with concurrent.futures.ThreadPoolExecutor(max_workers=len(active_fronts)) as v5_pool:
                    futs_v5 = []
                    for f_idx, (f_name, f_cnt) in enumerate(active_fronts):
                        if f_idx > 0 and stagger_s > 0:
                            time.sleep(stagger_s)
                        f_wing = UPPER_WING if (f_name == v5_plan.adversary_front and (wave_idx % 2 == 0)) else LOWER_WING
                        futs_v5.append((
                            f_name,
                            v5_pool.submit(
                                synthesize_v5_frontier_hypotheses,
                                gen_model,
                                f_name,
                                f_wing,
                                wave_idx,
                                f_cnt,
                                kb,
                                journal,
                                wing_bus,
                                firewall,
                                strategist,
                                lean_lib,
                                thinking_mode,
                                enable_literature_check,
                                use_online_lit,
                                literature_fetcher,
                            ),
                        ))
                    for f_name, fut in futs_v5:
                        try:
                            f_hyps, f_u = fut.result()
                            wave_hyps.extend(f_hyps)
                            with state_lock:
                                report["token_accounting"]["prompt_tokens"] += f_u.prompt_tokens
                                report["token_accounting"]["completion_tokens"] += f_u.completion_tokens
                                report["token_accounting"]["total_tokens"] += f_u.prompt_tokens + f_u.completion_tokens
                        except Exception as exc:  # noqa: BLE001
                            logger.warning("Dalga %02d V5 %s uretim hatasi: %s", wave_idx, f_name, exc)
        elif strategist is not None:
            wave_plan = strategist.plan_wave(wave_idx, workers, goal_tree)
            logger.info(
                "Dalga %02d V4 Plan [%s]: goal_slots=%d | LP_LOWER=%d | LP_UPPER=%d | unparked=%s | mode=%s",
                wave_idx,
                wave_plan.phase,
                wave_plan.goal_leaf_slots,
                wave_plan.lp_frontier_lower_slots,
                wave_plan.lp_frontier_upper_slots,
                wave_plan.unparked_nodes,
                strategist.strategy_mode,
            )
            if goal_tree is not None and wave_plan.goal_leaf_slots > 0:
                try:
                    goal_hyps, u_gt = synthesize_goal_tree_hypotheses(
                        model=gen_model,
                        goal_tree=goal_tree,
                        lean_lib=lean_lib,
                        wave=wave_idx,
                        count=wave_plan.goal_leaf_slots,
                        kb=kb,
                        journal=journal,
                        firewall=firewall,
                        thinking_mode=thinking_mode,
                        enable_literature_check=enable_literature_check,
                        online_literature_check=use_online_lit,
                        literature_fetcher=literature_fetcher,
                        enable_trivial_filter=enable_trivial_filter,
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Dalga %02d V4 GOAL_TREE uretim hatasi: %s", wave_idx, exc)
                    goal_hyps, u_gt = [], Usage()
                with state_lock:
                    report["token_accounting"]["prompt_tokens"] += u_gt.prompt_tokens
                    report["token_accounting"]["completion_tokens"] += u_gt.completion_tokens
                    report["token_accounting"]["total_tokens"] += u_gt.prompt_tokens + u_gt.completion_tokens
                wave_hyps.extend(goal_hyps)

            if wave_plan.lp_frontier_lower_slots > 0 or wave_plan.lp_frontier_upper_slots > 0:
                with concurrent.futures.ThreadPoolExecutor(max_workers=2) as v4_pool:
                    fut_v4l = (
                        v4_pool.submit(
                            synthesize_v4_frontier_hypotheses,
                            gen_model,
                            LOWER_WING,
                            wave_idx,
                            wave_plan.lp_frontier_lower_slots,
                            kb,
                            journal,
                            wing_bus,
                            firewall,
                            strategist,
                            lean_lib,
                            thinking_mode,
                            enable_literature_check,
                            use_online_lit,
                            literature_fetcher,
                        )
                        if wave_plan.lp_frontier_lower_slots > 0
                        else None
                    )
                    if fut_v4l is not None and wave_plan.lp_frontier_upper_slots > 0 and stagger_s > 0:
                        time.sleep(stagger_s)
                    fut_v4u = (
                        v4_pool.submit(
                            synthesize_v4_frontier_hypotheses,
                            gen_model,
                            UPPER_WING,
                            wave_idx,
                            wave_plan.lp_frontier_upper_slots,
                            kb,
                            journal,
                            wing_bus,
                            firewall,
                            strategist,
                            lean_lib,
                            thinking_mode,
                            enable_literature_check,
                            use_online_lit,
                            literature_fetcher,
                        )
                        if wave_plan.lp_frontier_upper_slots > 0
                        else None
                    )
                    if fut_v4l is not None:
                        try:
                            lower_hyps, u_l = fut_v4l.result()
                        except Exception as exc:  # noqa: BLE001
                            logger.warning("Dalga %02d V4 LOWER uretim hatasi: %s", wave_idx, exc)
                    if fut_v4u is not None:
                        try:
                            upper_hyps, u_u = fut_v4u.result()
                        except Exception as exc:  # noqa: BLE001
                            logger.warning("Dalga %02d V4 UPPER uretim hatasi: %s", wave_idx, exc)
                with state_lock:
                    report["token_accounting"]["prompt_tokens"] += u_l.prompt_tokens + u_u.prompt_tokens
                    report["token_accounting"]["completion_tokens"] += u_l.completion_tokens + u_u.completion_tokens
                    report["token_accounting"]["total_tokens"] += (
                        u_l.prompt_tokens + u_l.completion_tokens + u_u.prompt_tokens + u_u.completion_tokens
                    )
                for idx in range(max(len(lower_hyps), len(upper_hyps))):
                    if idx < len(lower_hyps):
                        wave_hyps.append(lower_hyps[idx])
                    if idx < len(upper_hyps):
                        wave_hyps.append(upper_hyps[idx])
        else:
            if hypotheses_per_wing > 0:
                with concurrent.futures.ThreadPoolExecutor(max_workers=2) as gen_pool:
                    fut_l = gen_pool.submit(
                        generate_frontier_hypotheses,
                        gen_model,
                        LOWER_WING,
                        wave_idx,
                        hypotheses_per_wing,
                        kb,
                        journal,
                        wing_bus,
                        firewall,
                        thinking_mode,
                        enable_literature_check,
                        use_online_lit,
                        literature_fetcher,
                        enable_trivial_filter,
                        bool(goal_tree is not None),
                        lean_lib,
                    )
                    if stagger_s > 0:
                        time.sleep(stagger_s)
                    fut_u = gen_pool.submit(
                        generate_frontier_hypotheses,
                        gen_model,
                        UPPER_WING,
                        wave_idx,
                        hypotheses_per_wing,
                        kb,
                        journal,
                        wing_bus,
                        firewall,
                        thinking_mode,
                        enable_literature_check,
                        use_online_lit,
                        literature_fetcher,
                        enable_trivial_filter,
                        bool(goal_tree is not None),
                        lean_lib,
                    )
                    try:
                        lower_hyps, u_l = fut_l.result()
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("Dalga %02d LOWER uretim hatasi: %s", wave_idx, exc)
                    try:
                        upper_hyps, u_u = fut_u.result()
                    except Exception as exc:  # noqa: BLE001
                        logger.warning("Dalga %02d UPPER uretim hatasi: %s", wave_idx, exc)

            with state_lock:
                report["token_accounting"]["prompt_tokens"] += u_l.prompt_tokens + u_u.prompt_tokens
                report["token_accounting"]["completion_tokens"] += u_l.completion_tokens + u_u.completion_tokens
                report["token_accounting"]["total_tokens"] += (
                    u_l.prompt_tokens + u_l.completion_tokens + u_u.prompt_tokens + u_u.completion_tokens
                )

            for idx in range(max(len(lower_hyps), len(upper_hyps))):
                if idx < len(lower_hyps):
                    wave_hyps.append(lower_hyps[idx])
                if idx < len(upper_hyps):
                    wave_hyps.append(upper_hyps[idx])

            if goal_tree is not None and goal_leaves_per_wave > 0:
                try:
                    goal_hyps, u_gt = synthesize_goal_tree_hypotheses(
                        model=gen_model,
                        goal_tree=goal_tree,
                        lean_lib=lean_lib,
                        wave=wave_idx,
                        count=goal_leaves_per_wave,
                        kb=kb,
                        journal=journal,
                        firewall=firewall,
                        thinking_mode=thinking_mode,
                        enable_literature_check=enable_literature_check,
                        online_literature_check=use_online_lit,
                        literature_fetcher=literature_fetcher,
                        enable_trivial_filter=enable_trivial_filter,
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Dalga %02d GOAL_TREE uretim hatasi: %s", wave_idx, exc)
                    goal_hyps, u_gt = [], Usage()
                with state_lock:
                    report["token_accounting"]["prompt_tokens"] += u_gt.prompt_tokens
                    report["token_accounting"]["completion_tokens"] += u_gt.completion_tokens
                    report["token_accounting"]["total_tokens"] += u_gt.prompt_tokens + u_gt.completion_tokens
                wave_hyps.extend(goal_hyps)

            if enable_inductive_bridge and inductive_per_wave > 0:
                bridge_wing = UPPER_WING if (wave_idx % 2 == 1) else LOWER_WING
                try:
                    ind_hyps, u_ind = synthesize_inductive_bridge_hypotheses(
                        model=gen_model,
                        wing=bridge_wing,
                        wave=wave_idx,
                        count=inductive_per_wave,
                        kb=kb,
                        journal=journal,
                        wing_bus=wing_bus,
                        firewall=firewall,
                        thinking_mode=thinking_mode,
                        enable_literature_check=enable_literature_check,
                        online_literature_check=use_online_lit,
                        literature_fetcher=literature_fetcher,
                        enable_trivial_filter=enable_trivial_filter,
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Dalga %02d INDUCTIVE uretim hatasi: %s", wave_idx, exc)
                    ind_hyps, u_ind = [], Usage()
                with state_lock:
                    report["token_accounting"]["prompt_tokens"] += u_ind.prompt_tokens
                    report["token_accounting"]["completion_tokens"] += u_ind.completion_tokens
                    report["token_accounting"]["total_tokens"] += u_ind.prompt_tokens + u_ind.completion_tokens
                wave_hyps.extend(ind_hyps)

        logger.info(
            "Dalga %02d uretimi tamam: LOWER=%d, UPPER=%d, GOAL=%d, INDUCTIVE=%d (toplam %d hipotez)",
            wave_idx, len(lower_hyps), len(upper_hyps), len(goal_hyps), len(ind_hyps), len(wave_hyps),
        )

        if not wave_hyps:
            with state_lock:
                report["waves"].append({"wave": wave_idx, "generated": 0, "round_ids": []})
                report["completed_waves"] = wave_idx
                _flush_locked()
            if model_override is None:
                time.sleep(15.0)
            continue

        _seed_pvsnp_claims(catalog, [h.to_topic_dict() for h in wave_hyps])
        with state_lock:
            report["hypotheses_generated"] += len(wave_hyps)

        # Phase B: Parallel Solving + Independent Multi-Solver Falsification
        wave_round_ids: list[int] = []
        _touch_heartbeat(f"Wave {wave_idx} Phase B (Solving {len(wave_hyps)} hyps)")

        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as solve_pool:
            solve_futs: list[concurrent.futures.Future] = []
            for idx, hyp in enumerate(wave_hyps):
                global_round_idx += 1
                wave_round_ids.append(global_round_idx)
                delay = (idx * stagger_s) if (idx < workers and stagger_s > 0) else 0.0
                solve_futs.append(solve_pool.submit(_solve_one_hypothesis, global_round_idx, hyp, delay))
            for fut in concurrent.futures.as_completed(solve_futs):
                try:
                    _commit_hypothesis_attempt(fut.result())
                except Exception as exc:  # noqa: BLE001
                    logger.exception("Dalga %02d cozum/kayit hatasi: %s", wave_idx, exc)

        with state_lock:
            report["waves"].append({
                "wave": wave_idx,
                "generated": len(wave_hyps),
                "round_ids": wave_round_ids,
            })
            report["completed_waves"] = waves_executed_this_run
            _flush_locked()
            active_round_ref[0] = max(active_round_ref[0], int(global_round_idx))
            _persist_runner_state(wave_idx, active_round_ref[0])
            _touch_heartbeat(f"Wave {wave_idx} Complete")

    stop_hb_event.set()
    hb_thread.join(timeout=2.0)
    report["status"] = "COMPLETED"
    report["elapsed_minutes"] = round((time.time() - start_time) / 60, 2)
    report["last_updated"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    _atomic_write_text(report_json, json.dumps(report, ensure_ascii=False, indent=2))
    update_frontier_markdown(report, report_md)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Reinmann Otonom P vs NP Hipotez Üretimi & Keşif Motoru")
    parser.add_argument("--slot", type=str, default=None, help="Kullanılacak model yuvası (ör. kimi-k3.1-pro)")
    parser.add_argument("--duration", type=int, default=60, help="Hedef süre (dakika)")
    parser.add_argument("--waves", type=int, default=None, help="Maksimum dalga sayısı")
    parser.add_argument("--hypotheses-per-wing", type=int, default=2, help="Dalga başına her kanattan üretilecek hipotez sayısı")
    parser.add_argument("--workers", type=int, default=4, help="Eşzamanlı çözüm işçisi sayısı")
    parser.add_argument("--stagger-s", type=float, default=3.0, help="Başlangıç patlamasını yayma aralığı (saniye)")
    parser.add_argument("--thinking", choices=["auto", "on", "off"], default="auto", help="Düşünme modu")
    parser.add_argument(
        "--adversary-review",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="İkincil R:ADVERSARY mantık/engel denetimini aç/kapat",
    )
    parser.add_argument(
        "--literature-check",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="OpenAlex/arXiv + yerel KB üzerinden literatürde bilinen/çürütülen problem ön kontrolünü aç/kapat",
    )
    parser.add_argument(
        "--inductive-bridge",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Sonlu n=1..4 ölçümlerini evrensel ∀ k : Nat Lean 4 tümevarım teoremine çıkaran köprüyü aç/kapat",
    )
    parser.add_argument(
        "--inductive-per-wave",
        type=int,
        default=1,
        help="Dalga başına üretilecek tümevarımsal köprü hipotezi sayısı",
    )
    parser.add_argument(
        "--trivial-filter",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Sığ n-1 destek sınırları ve doymuş 3-4 bit GF(p) derece tekrarlarını ele",
    )
    parser.add_argument(
        "--goal-tree",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="B2 > 3n Kapı-Eleme Potansiyel Analizi Hedef Ağacı (Goal Tree) modunu aç/kapat",
    )
    parser.add_argument(
        "--goal-leaves-per-wave",
        type=int,
        default=2,
        help="Dalga başına Hedef Ağacı'ndan saldırılacak açık yaprak sayısı",
    )
    parser.add_argument(
        "--goal-program",
        choices=["v2", "v3", "v4", "v5"],
        default="v2",
        help="Hedef agaci programi: v2 (standart), v3, v4 (B2_FRONTIER_V4_SEMANTIC), veya v5 (B2_FRONTIER_V5_TRIPLE_FRONT)",
    )
    parser.add_argument(
        "--v5-preset",
        action="store_true",
        default=False,
        help="7/24 V5 P vs NP modu: Williams CAPP/#SAT + MCSP/Magnification + Algebraic VP/VNP & Z-PIT (Mathlib), frontier_v5_pvsnp",
    )
    parser.add_argument(
        "--v3-preset",
        action="store_true",
        default=False,
        help="7/24 V3 P vs NP modu: kilitli V3 DAG, serbest kanat kapali, cok-modelli NIM yonlendirme, frontier_v3_pvsnp",
    )
    parser.add_argument(
        "--v4-preset",
        action="store_true",
        default=False,
        help="7/24 V4 P vs NP modu: gercek semantik V4Semantics Lean 4 + Charnes-Cooper LP + Strategist, frontier_v4_pvsnp",
    )
    parser.add_argument(
        "--preverify-v4-foundations",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="V4 temel semantik/LP dugumlerini hazir V4Foundations .olean tabaniyla onceden VERIFIED isaretle",
    )
    parser.add_argument(
        "--seed-literature-baseline",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="V4 Strategist baslangic tabanini Li-Yang 31/10 (3.1n) literatur kalibrasyonuyla baslat",
    )
    parser.add_argument("--lean-lib-dir", type=Path, default=None, help="Kalıcı bileşimsel Lake Lean 4 kütüphane yolu")
    parser.add_argument("--reports-dir", type=Path, default=None, help="İzole rapor ve log klasörü")
    parser.add_argument("--db", type=Path, default=None, help="İzole SQLite katalog yolu")
    parser.add_argument("--kb-path", type=Path, default=None, help="İzole P vs NP KB JSON yolu")
    args = parser.parse_args()

    if args.v5_preset:
        os.environ["REINMANN_MULTI_MODEL"] = "1"
        args.goal_program = "v5"
        args.hypotheses_per_wing = 0
        args.inductive_per_wave = 0
        if "--goal-leaves-per-wave" not in sys.argv:
            args.goal_leaves_per_wave = 3
        args.goal_tree = True
        args.trivial_filter = True
        args.adversary_review = True
        if args.lean_lib_dir is None:
            args.lean_lib_dir = ROOT / "proofs" / "frontier_lean_v5"
        if args.reports_dir is None:
            args.reports_dir = ROOT / "reports" / "frontier_v5_pvsnp"
        if args.db is None:
            args.db = Path(args.reports_dir) / "frontier.db"
        if args.kb_path is None:
            args.kb_path = Path(args.reports_dir) / "p_vs_np_kb.json"
    elif args.v4_preset:
        os.environ["REINMANN_MULTI_MODEL"] = "1"
        args.goal_program = "v4"
        args.hypotheses_per_wing = 0
        args.inductive_per_wave = 0
        if "--goal-leaves-per-wave" not in sys.argv:
            args.goal_leaves_per_wave = 4
        args.goal_tree = True
        args.trivial_filter = True
        args.adversary_review = True
        if args.lean_lib_dir is None:
            args.lean_lib_dir = ROOT / "proofs" / "frontier_lean_v4"
        if args.reports_dir is None:
            args.reports_dir = ROOT / "reports" / "frontier_v4_pvsnp"
        if args.db is None:
            args.db = Path(args.reports_dir) / "frontier.db"
        if args.kb_path is None:
            args.kb_path = Path(args.reports_dir) / "p_vs_np_kb.json"
    elif args.v3_preset:
        os.environ["REINMANN_MULTI_MODEL"] = "1"
        args.goal_program = "v3"
        args.hypotheses_per_wing = 0
        args.inductive_per_wave = 0
        if "--goal-leaves-per-wave" not in sys.argv:
            args.goal_leaves_per_wave = 4
        args.goal_tree = True
        args.trivial_filter = True
        args.adversary_review = True
        if args.lean_lib_dir is None:
            args.lean_lib_dir = ROOT / "proofs" / "frontier_lean_v3"
        if args.reports_dir is None:
            args.reports_dir = ROOT / "reports" / "frontier_v3_pvsnp"
        if args.db is None:
            args.db = Path(args.reports_dir) / "frontier.db"
        if args.kb_path is None:
            args.kb_path = Path(args.reports_dir) / "p_vs_np_kb.json"

    out_dir = Path(args.reports_dir) if args.reports_dir is not None else (ROOT / "reports" / "frontier_research")
    _setup_logging(out_dir)
    if args.slot:
        os.environ["REINMANN_DEFAULT_SLOT"] = args.slot

    run_frontier_research(
        duration_minutes=args.duration,
        max_waves=args.waves,
        hypotheses_per_wing=args.hypotheses_per_wing,
        workers=args.workers,
        stagger_s=args.stagger_s,
        thinking_mode=args.thinking,
        enable_adversary_review=args.adversary_review,
        enable_literature_check=args.literature_check,
        enable_inductive_bridge=args.inductive_bridge,
        inductive_per_wave=args.inductive_per_wave,
        enable_trivial_filter=args.trivial_filter,
        enable_goal_tree=args.goal_tree,
        goal_leaves_per_wave=args.goal_leaves_per_wave,
        goal_program=args.goal_program,
        lean_lib_dir=args.lean_lib_dir,
        db_path=args.db,
        reports_dir=out_dir,
        kb_path=args.kb_path,
        preverify_v4_foundations=args.preverify_v4_foundations,
        seed_literature_baseline=args.seed_literature_baseline,
    )
