"""
scripts/run_p_vs_np_v7_focused.py — REINMANN V7 Zero-Escape Focused P vs NP Runner

100% of worker compute is locked onto OPEN nodes of the Rooted P vs NP Proof DAG
(`reports/pvsnp_v7_focused/goal_dag.json`). Zero unanchored easy-lemma farming.
Exits with code 42 (`BREAKTHROUGH_EXIT_CODE`) if `ROOT_P_NE_NP` or `ROOT_P_EQ_NP` closes.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import logging
import os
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

from reinmann.experiments.p_vs_np_v6_kernel_engine import (
    LeanKernelSubmissionWall,
    PINNED_LAKEFILE_SHA256,
    PINNED_STATEMENT_SHA256,
    V6ResearchJournal,
)
from reinmann.experiments.p_vs_np_v7_proof_dag import (
    ProofDAG,
    V7DevFeedbackLogger,
    V7ZeroEscapeExplorer,
    write_v7_dev_digest,
)
from reinmann.llm.registry import get_registry
from reinmann.verify.process_guard import atomic_write_text_safe
from scripts.run_p_vs_np_soak import _build_free_openrouter_model

logger = logging.getLogger("reinmann.p_vs_np_v7")

BREAKTHROUGH_EXIT_CODE = 42


def _setup_logging(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "v7_research_run.log"
    logging.basicConfig(
        level=logging.INFO,
        format="[%(asctime)s] %(levelname)s [%(name)s]: %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(log_path, encoding="utf-8"),
        ],
        force=True,
    )


def _resolve_models(model_override: Any, repair_model_override: Any) -> tuple[Any, Any]:
    if model_override is not None:
        return model_override, repair_model_override

    reg = get_registry()
    req_slot = os.environ.get("REINMANN_DEFAULT_SLOT", "")
    if req_slot.startswith("or-"):
        primary = _build_free_openrouter_model(reg, primary_slot=req_slot or None)
    else:
        primary = reg.model("R:MATHEMATICIAN")

    repair: Any = repair_model_override
    if repair is None:
        try:
            cand_rep = reg.model("R:PROOF_ENGINEER")
            if cand_rep.health().get("ok"):
                repair = cand_rep
        except Exception:
            repair = None
    return primary, repair


def run_v7_focused_research(
    *,
    duration_minutes: int = 0,
    max_waves: int = 0,
    workers: int = 4,
    stagger_s: float = 2.0,
    max_lean_turns: int = 5,
    thinking_mode: str = "auto",
    lean_dir: Path | None = None,
    reports_dir: Path | None = None,
    expected_statement_sha256: str | None = PINNED_STATEMENT_SHA256,
    expected_lakefile_sha256: str | None = PINNED_LAKEFILE_SHA256,
    model_override: Any = None,
    repair_model_override: Any = None,
    seed_default_dag: bool = True,
    digest_every_n_waves: int = 3,
    digest_interval_minutes: int = 60,
) -> dict[str, Any]:
    out_dir = Path(reports_dir) if reports_dir is not None else (ROOT / "reports" / "pvsnp_v7_focused")
    v6_lean_dir = Path(lean_dir) if lean_dir is not None else (ROOT / "proofs" / "pvsnp_v6_lean")
    out_dir.mkdir(parents=True, exist_ok=True)
    _setup_logging(out_dir)

    heartbeat_path = out_dir / "heartbeat_v7.txt"
    state_path = out_dir / "runner_state.json"
    dag_path = out_dir / "goal_dag.json"
    journal_path = out_dir / "research_journal.json"
    report_path = out_dir / "v7_report.json"
    live_md_path = out_dir / "v7_live_summary.md"

    hb_lock = threading.Lock()

    def _touch_heartbeat(msg: str) -> None:
        with hb_lock:
            atomic_write_text_safe(
                heartbeat_path,
                f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | {msg}\n",
            )

    run_id = f"PVSNP_V7_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    workers = max(1, int(workers))
    dur_label = "unlimited" if int(duration_minutes) <= 0 else f"{int(duration_minutes)}m"
    logger.info("=" * 75)
    logger.info("REINMANN V7 ZERO-ESCAPE ROOTED P vs NP ENGINE [%s]", run_id)
    logger.info("Workers=%d | MaxTurns=%d | Duration=%s | MaxWaves=%s", workers, max_lean_turns, dur_label, max_waves or "unlimited")
    logger.info("=" * 75)

    model, repair_model = _resolve_models(model_override, repair_model_override)
    health = model.health()
    if not health.get("ok"):
        logger.error("Primary model health check failed: %s", health.get("error"))
        return {"status": "HEALTH_FAILED", "error": health.get("error"), "exit_code": 1}

    wall = LeanKernelSubmissionWall(
        v6_lean_dir,
        reports_dir=out_dir,
        expected_statement_sha256=expected_statement_sha256,
        expected_lakefile_sha256=expected_lakefile_sha256,
    )
    wall.ensure_initialized()

    dag = ProofDAG(dag_path)
    if seed_default_dag:
        dag.seed_default_pvsnp_dag()
    journal = V6ResearchJournal(journal_path)
    dev_logger = V7DevFeedbackLogger(out_dir)
    explorer = V7ZeroEscapeExplorer(wall, dag, journal, dev_feedback_logger=dev_logger)

    start_wave = 0
    start_attempt = 0
    if state_path.exists():
        try:
            st = json.loads(state_path.read_text(encoding="utf-8-sig"))
            start_wave = max(0, int(st.get("wave_idx", 0) or 0))
            start_attempt = max(0, int(st.get("global_attempt_idx", 0) or 0))
        except Exception:
            pass

    start_time = time.time()
    last_digest_time = start_time
    target_seconds = int(duration_minutes) * 60
    wave_idx = start_wave
    global_attempt = start_attempt
    waves_done_this_run = 0
    breakthrough_entry: dict[str, Any] | None = None

    _touch_heartbeat(f"Init V7 DAG counts={dag.counts()} verified={len(wall.verified_modules())}")

    while True:
        # Check pending Modus Ponens propagation first
        for prop in dag.try_propagate_closures(wall):
            if prop.breakthrough_halt:
                breakthrough_entry = {
                    "attempt_id": "AUTO_MP",
                    "claimed_target": prop.claimed_target,
                    "breakthrough_dir": prop.breakthrough_dir,
                    "breakthrough_halt": True,
                }
                break

        if max_waves > 0 and waves_done_this_run >= max_waves:
            break
        if target_seconds > 0 and (time.time() - start_time) >= target_seconds:
            break
        if breakthrough_entry is not None:
            break

        assigned_nodes = dag.acquire_open_nodes(workers)
        if not assigned_nodes:
            logger.info("No remaining OPEN DAG nodes; stopping runner cleanly.")
            break

        wave_idx += 1
        waves_done_this_run += 1
        _touch_heartbeat(f"Wave {wave_idx} Start | open={dag.counts()['open']}")
        logger.info("Starting V7 Wave %02d | nodes=%s", wave_idx, [n.node_id for n in assigned_nodes])

        jobs: list[tuple[str, str]] = []
        for node in assigned_nodes:
            global_attempt += 1
            aid = f"V7_W{wave_idx:03d}_A{global_attempt:04d}"
            jobs.append((aid, node.node_id))

        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            futs = []
            for idx, (aid, nid) in enumerate(jobs):
                if idx > 0 and stagger_s > 0:
                    time.sleep(stagger_s)
                futs.append(
                    pool.submit(
                        explorer.run_node_attempt,
                        model,
                        attempt_id=aid,
                        node_id=nid,
                        max_turns=max_lean_turns,
                        thinking_mode=thinking_mode,
                        repair_model=repair_model,
                        on_progress=_touch_heartbeat,
                    )
                )
            for fut in concurrent.futures.as_completed(futs):
                try:
                    res = fut.result()
                    logger.info(
                        "  [%s] %s | accepted=%s | stage=%s | code=%s | %.1fs",
                        res["attempt_id"],
                        res["node_id"],
                        res["accepted"],
                        res["stage_reached"],
                        res.get("rejection_code") or "OK",
                        res["duration_s"],
                    )
                    if res.get("breakthrough_halt"):
                        breakthrough_entry = res
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Wave %02d worker error: %s", wave_idx, exc)

        dag_cnt = dag.counts()
        atomic_write_text_safe(
            state_path,
            json.dumps(
                {
                    "run_id": run_id,
                    "wave_idx": wave_idx,
                    "global_attempt_idx": global_attempt,
                    "dag_counts": dag_cnt,
                    "verified_modules": len(wall.verified_modules()),
                    "breakthrough_halt": bool(breakthrough_entry),
                    "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                },
                ensure_ascii=False,
                indent=2,
            ),
        )
        _touch_heartbeat(f"Wave {wave_idx} Done | dag={dag_cnt}")

        status_str = "BREAKTHROUGH_READY_FOR_HUMAN_AUDIT" if breakthrough_entry else "RUNNING"
        summary_md = (
            f"# REINMANN V7 Zero-Escape P vs NP Monitor (`{run_id}`)\n\n"
            f"- **Status:** `{status_str}`\n"
            f"- **Completed Waves:** `{wave_idx}`\n"
            f"- **Proof DAG Counts:** `open={dag_cnt['open']} | reduced={dag_cnt['reduced']} | closed={dag_cnt['closed']} | total={dag_cnt['total']}`\n"
            f"- **Total Attempts (Journal):** `{len(journal.attempts)}`\n"
            f"- **Verified Promoted Lean Modules:** `{len(wall.verified_modules())}`\n\n"
            f"## Proof DAG Nodes\n{dag.build_dag_status_summary()}\n"
        )
        if breakthrough_entry:
            summary_md += (
                f"\n- **BREAKTHROUGH TARGET:** `{breakthrough_entry.get('claimed_target')}`\n"
                f"- **Audit Bundle:** `{breakthrough_entry.get('breakthrough_dir')}`\n"
            )
        atomic_write_text_safe(live_md_path, summary_md)

        if (
            (digest_every_n_waves > 0 and (waves_done_this_run % digest_every_n_waves == 0 or wave_idx % digest_every_n_waves == 0))
            or (digest_interval_minutes > 0 and (time.time() - last_digest_time) >= digest_interval_minutes * 60)
        ):
            write_v7_dev_digest(
                out_dir=out_dir,
                dag=dag,
                journal=journal,
                dev_logger=dev_logger,
                run_id=run_id,
                wave_idx=wave_idx,
            )
            last_digest_time = time.time()

    if waves_done_this_run > 0:
        write_v7_dev_digest(
            out_dir=out_dir,
            dag=dag,
            journal=journal,
            dev_logger=dev_logger,
            run_id=run_id,
            wave_idx=wave_idx,
        )

    final_status = "BREAKTHROUGH_READY_FOR_HUMAN_AUDIT" if breakthrough_entry else "COMPLETED"
    report = {
        "run_id": run_id,
        "status": final_status,
        "exit_code": BREAKTHROUGH_EXIT_CODE if breakthrough_entry else 0,
        "waves_completed_this_run": waves_done_this_run,
        "wave_idx": wave_idx,
        "dag_counts": dag.counts(),
        "verified_modules_count": len(wall.verified_modules()),
        "journal_counts": {
            "attempts": len(journal.attempts),
            "verified_lemmas": len(journal.verified_lemmas),
        },
        "breakthrough": breakthrough_entry,
        "elapsed_s": round(time.time() - start_time, 2),
    }
    atomic_write_text_safe(report_path, json.dumps(report, ensure_ascii=False, indent=2))
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="REINMANN V7 Zero-Escape Focused P vs NP Runner")
    parser.add_argument("--duration", type=int, default=0, help="Duration in minutes (0 = continuous)")
    parser.add_argument("--max-waves", type=int, default=0, help="Max waves (0 = unlimited)")
    parser.add_argument("--workers", type=int, default=4, help="Parallel exploration workers")
    parser.add_argument("--stagger-s", type=float, default=2.0, help="Worker launch stagger seconds")
    parser.add_argument("--max-lean-turns", type=int, default=5, help="Interactive Lean compiler repair turns")
    parser.add_argument("--thinking", type=str, default="auto", choices=["auto", "on", "off"])
    parser.add_argument("--lean-dir", type=Path, default=None)
    parser.add_argument("--reports-dir", type=Path, default=None)
    args = parser.parse_args(argv)

    out = run_v7_focused_research(
        duration_minutes=args.duration,
        max_waves=args.max_waves,
        workers=args.workers,
        stagger_s=args.stagger_s,
        max_lean_turns=args.max_lean_turns,
        thinking_mode=args.thinking,
        lean_dir=args.lean_dir,
        reports_dir=args.reports_dir,
    )
    return int(out.get("exit_code", 0))


if __name__ == "__main__":
    sys.exit(main())
