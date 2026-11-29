"""
scripts/audit_pvsnp_soak.py — Forensic Auditor for P vs NP Autonomous Soak Runs

Inspects soak report JSON, SQLite catalog DB, run log, and KB JSON to detect:
  - Non-free model usage (zero-cost violation check)
  - False-positive ORACLE_VERIFIED attempts (short/garbage/meta-CoT leaks)
  - Breakdown of FORMAT_REJECTED, UNVERIFIED_SURVIVED_REVIEW, and BARRIER_MISMATCH causes
  - Sandbox AST/execution/timeout failures and HTTP 400/429/503 retries in logs
  - KB discovery category classification accuracy
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
from collections import Counter
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT / "src") not in sys.path:
    sys.path.insert(0, str(ROOT / "src"))

from reinmann.llm.providers.openrouter import is_free_openrouter_model

_SUSPECT_PATTERNS = (
    "we need answer",
    "they want output",
    "they provided",
    "four labeled sections",
    "need output only",
    "user's request",
    "[statement]: [claim_id]",
    "state the mathematical proposition here",
    "put exact final result here",
    "</think",
)


def audit_pvsnp_soak(
    reports_dir: Path,
    db_path: Path,
    kb_path: Path | None = None,
) -> dict[str, Any]:
    reports_dir = Path(reports_dir)
    db_path = Path(db_path)

    report_json_path = reports_dir / "p_vs_np_soak_report.json"
    run_log_path = reports_dir / "p_vs_np_soak_run.log"
    if not report_json_path.exists():
        raise FileNotFoundError(f"Soak report not found: {report_json_path}")

    soak = json.loads(report_json_path.read_text(encoding="utf-8"))
    rounds = soak.get("rounds", [])

    # 1. Round verdict & zero-cost served_model audit
    verdict_counts = Counter(r.get("adversary_verdict", "UNKNOWN") for r in rounds)
    status_counts = Counter(r.get("status", "UNKNOWN") for r in rounds)
    served_models = Counter(str(r.get("served_model") or "unknown") for r in rounds)
    paid_models = [
        m for m in served_models
        if m not in ("unknown", "mock-pvsnp-model") and not is_free_openrouter_model(m)
    ]

    # 2. SQLite forensic inspection
    attempt_status_counts: dict[str, int] = {}
    scope_counts: dict[str, int] = {}
    rejection_counts: dict[str, int] = {}
    refutation_reason_counts: dict[str, int] = {}
    suspect_verified: list[dict[str, Any]] = []
    unverified_samples: list[dict[str, Any]] = []
    format_rejected_samples: list[dict[str, Any]] = []

    if db_path.exists():
        conn = sqlite3.connect(db_path)
        try:
            cur = conn.cursor()
            run_id_str = str(soak.get("run_id") or "").strip()
            has_run_rows = False
            if run_id_str:
                has_run_rows = bool(
                    cur.execute("SELECT 1 FROM attempts WHERE run_id = ? LIMIT 1", (run_id_str,)).fetchone()
                    or cur.execute("SELECT 1 FROM telemetry_rejections WHERE run_id = ? LIMIT 1", (run_id_str,)).fetchone()
                    or int(soak.get("completed_rounds") or 0) > 0
                )
            att_where = "WHERE run_id = ?" if (run_id_str and has_run_rows) else ""
            att_params: tuple[Any, ...] = (run_id_str,) if att_where else ()

            for st, cnt in cur.execute(
                f"SELECT attempt_status, COUNT(*) FROM attempts {att_where} GROUP BY attempt_status",
                att_params,
            ).fetchall():
                attempt_status_counts[str(st)] = int(cnt)
            for sc, cnt in cur.execute(
                f"SELECT verification_scope, COUNT(*) FROM attempts {att_where} GROUP BY verification_scope",
                att_params,
            ).fetchall():
                scope_counts[str(sc)] = int(cnt)
            for rr, cnt in cur.execute(
                f"SELECT rejection_reason, COUNT(*) FROM telemetry_rejections {att_where} GROUP BY rejection_reason ORDER BY COUNT(*) DESC",
                att_params,
            ).fetchall():
                rejection_counts[str(rr)] = int(cnt)

            ov_where = "WHERE run_id = ? AND attempt_status = 'ORACLE_VERIFIED'" if att_where else "WHERE attempt_status = 'ORACLE_VERIFIED'"
            for aid, cid, r_idx, drv in cur.execute(
                f"SELECT attempt_id, claim_id, round_idx, derivation_text FROM attempts {ov_where}",
                att_params,
            ).fetchall():
                txt = str(drv or "")
                low = txt.lower()
                reasons = []
                if len(txt.strip()) < 100:
                    reasons.append(f"TOO_SHORT(len={len(txt.strip())})")
                for pat in _SUSPECT_PATTERNS:
                    if pat in low:
                        reasons.append(f"META_COT({pat})")
                if reasons:
                    suspect_verified.append({
                        "attempt_id": aid,
                        "claim_id": cid,
                        "round_idx": r_idx,
                        "reasons": reasons,
                        "snippet": txt[:180],
                    })

            unv_where = "WHERE run_id = ? AND attempt_status != 'ORACLE_VERIFIED'" if att_where else "WHERE attempt_status != 'ORACLE_VERIFIED'"
            unver_rows = cur.execute(
                f"SELECT claim_id, round_idx, attempt_status, refutation_reason, derivation_text "
                f"FROM attempts {unv_where} ORDER BY round_idx ASC",
                att_params,
            ).fetchall()
            reason_bucket: Counter[str] = Counter()
            for cid, r_idx, ast, r_reason, drv in unver_rows:
                rr_s = str(r_reason or ast or "UNSPECIFIED")
                bucket = rr_s.split(":")[0][:80]
                reason_bucket[bucket] += 1
                if len(unverified_samples) < 15:
                    unverified_samples.append({
                        "claim_id": cid,
                        "round_idx": r_idx,
                        "status": ast,
                        "refutation_reason": rr_s[:200],
                        "snippet": str(drv or "")[:160],
                    })
            refutation_reason_counts = dict(reason_bucket.most_common(20))

            for tid, r_idx, rr, raw in cur.execute(
                f"SELECT topic_id, round_idx, rejection_reason, raw_output FROM telemetry_rejections {att_where} ORDER BY id DESC LIMIT 10",
                att_params,
            ).fetchall():
                format_rejected_samples.append({
                    "topic_id": tid,
                    "round_idx": r_idx,
                    "rejection_reason": rr,
                    "snippet": str(raw or "")[:180],
                })
        finally:
            conn.close()

    # 3. Log inspection
    log_metrics = {
        "log_exists": run_log_path.exists(),
        "http_400_count": 0,
        "http_429_count": 0,
        "http_503_count": 0,
        "reasoning_downgrades": 0,
        "fallback_switches": 0,
        "milestone_mismatches": 0,
        "formatter_errors": 0,
        "llm_errors": 0,
    }
    if run_log_path.exists():
        log_txt = run_log_path.read_text(encoding="utf-8", errors="ignore")
        log_metrics["http_400_count"] = len(re.findall(r"\b400\b", log_txt))
        log_metrics["http_429_count"] = len(re.findall(r"\b429\b", log_txt))
        log_metrics["http_503_count"] = len(re.findall(r"\b503\b", log_txt))
        log_metrics["reasoning_downgrades"] = log_txt.count("downgrading to")
        log_metrics["fallback_switches"] = log_txt.count("switching to next priority fallback")
        log_metrics["milestone_mismatches"] = log_txt.count("milestone cikti uyumsuzlugu")
        log_metrics["formatter_errors"] = log_txt.count("formatter hatasi")
        log_metrics["llm_errors"] = log_txt.count("LLM uretim hatasi")

    # 4. KB discovery categories
    kb_discovery_categories: dict[str, int] = {}
    if kb_path is not None and Path(kb_path).exists():
        kb_data = json.loads(Path(kb_path).read_text(encoding="utf-8"))
        entries = kb_data.get("entries", [])
        kb_discovery_categories = dict(
            Counter(e.get("category", "UNKNOWN") for e in entries if e.get("source") == "SOAK_ORACLE_DISCOVERY")
        )

    total_rounds = len(rounds)
    verified_count = verdict_counts.get("ORACLE_VERIFIED", 0)
    fmt_rejected_count = verdict_counts.get("FORMAT_REJECTED", 0)
    verified_rate_pct = round(100.0 * verified_count / max(1, total_rounds), 1)
    fmt_reject_rate_pct = round(100.0 * fmt_rejected_count / max(1, total_rounds), 1)

    audit = {
        "run_id": soak.get("run_id"),
        "status": soak.get("status"),
        "elapsed_minutes": soak.get("elapsed_minutes"),
        "completed_rounds": total_rounds,
        "verified_count": verified_count,
        "verified_rate_pct": verified_rate_pct,
        "format_rejected_count": fmt_rejected_count,
        "format_rejection_rate_pct": fmt_reject_rate_pct,
        "verdict_counts": dict(verdict_counts),
        "round_status_counts": dict(status_counts),
        "served_models": dict(served_models),
        "paid_models_found": paid_models,
        "zero_cost_intact": len(paid_models) == 0,
        "token_accounting": soak.get("token_accounting", {}),
        "dual_graph_telemetry": soak.get("dual_graph_telemetry", {}),
        "dual_wing_telemetry": soak.get("dual_wing_telemetry", {}),
        "negative_controls_intact": soak.get("negative_controls_telemetry", {}).get("all_defenses_intact", False),
        "db_attempt_status_counts": attempt_status_counts,
        "db_scope_counts": scope_counts,
        "telemetry_rejection_counts": rejection_counts,
        "unverified_reason_counts": refutation_reason_counts,
        "suspect_verified_count": len(suspect_verified),
        "suspect_verified_samples": suspect_verified,
        "unverified_samples": unverified_samples,
        "format_rejected_samples": format_rejected_samples,
        "log_metrics": log_metrics,
        "kb_discovery_categories": kb_discovery_categories,
    }

    out_audit_path = reports_dir / "soak_audit_summary.json"
    out_audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    return audit


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="REINMANN P vs NP Soak Adli Denetcisi")
    parser.add_argument("--reports-dir", type=Path, required=True)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--kb-path", type=Path, default=None)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)

    audit = audit_pvsnp_soak(args.reports_dir, args.db, kb_path=args.kb_path)
    if args.as_json:
        print(json.dumps(audit, ensure_ascii=False, indent=2))
    else:
        print(f"SOAK AUDIT [{audit['run_id']}] ({audit['elapsed_minutes']} min, {audit['completed_rounds']} rounds)")
        print("=" * 72)
        print(f"  ORACLE_VERIFIED  : {audit['verified_count']}/{audit['completed_rounds']} ({audit['verified_rate_pct']}%)")
        print(f"  FORMAT_REJECTED  : {audit['format_rejected_count']}/{audit['completed_rounds']} ({audit['format_rejection_rate_pct']}%)")
        print(f"  Verdict Breakdown: {audit['verdict_counts']}")
        print(f"  Served Models    : {audit['served_models']} | zero_cost_intact={audit['zero_cost_intact']}")
        print(f"  Suspect Verified : {audit['suspect_verified_count']}")
        print(f"  Telemetry Rejects: {audit['telemetry_rejection_counts']}")
        print(f"  Unverified Causes: {audit['unverified_reason_counts']}")
        print(f"  Log Metrics      : {audit['log_metrics']}")
        print(f"  KB Discovery Cats: {audit['kb_discovery_categories']}")
        dw = audit.get("dual_wing_telemetry") or {}
        if dw.get("enabled"):
            ws = dw.get("wing_stats", {})
            print(f"  Dual-Wing Stats  : LOWER={ws.get('LOWER_WING', {})} | UPPER={ws.get('UPPER_WING', {})} | exchanges={dw.get('total_exchanges', 0)}")
        print("=" * 72)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
