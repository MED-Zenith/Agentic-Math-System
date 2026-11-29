"""
scripts/run_p_vs_np_v6_kernel.py — REINMANN V6 Autonomous Kernel-First P vs NP Runner

No regex censorship on ideas; zero LLM-on-LLM verdict gates.
Acceptance is governed solely by the 7-Gate Lean 4.34.1 + Mathlib Kernel Submission Wall.
Exits with code 42 immediately if a Millennium target passes Gates 1–7 (`BREAKTHROUGH`).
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
    EXPLORATION_STRATEGIES,
    LeanKernelSubmissionWall,
    PINNED_LAKEFILE_SHA256,
    PINNED_STATEMENT_SHA256,
    V6ResearchJournal,
    V6UnshackledExplorer,
)
from reinmann.llm.registry import get_registry
from reinmann.verify.process_guard import atomic_write_text_safe
from scripts.run_p_vs_np_soak import _build_free_openrouter_model

logger = logging.getLogger("reinmann.p_vs_np_v6")

BREAKTHROUGH_EXIT_CODE = 42


def _setup_logging(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    log_path = out_dir / "v6_research_run.log"
    logging.basicConfig(
        level=logging.INFO,
        format="[%(asctime)s] %(levelname)s [%(name)s]: %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(log_path, encoding="utf-8"),
        ],
        force=True,
    )


def run_v6_kernel_research(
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
) -> dict[str, Any]:
    out_dir = Path(reports_dir) if reports_dir is not None else (ROOT / "reports" / "pvsnp_v6_kernel")
    v6_lean_dir = Path(lean_dir) if lean_dir is not None else (ROOT / "proofs" / "pvsnp_v6_lean")
    out_dir.mkdir(parents=True, exist_ok=True)
    _setup_logging(out_dir)

    heartbeat_path = out_dir / "heartbeat_v6.txt"
    state_path = out_dir / "runner_state.json"
    journal_path = out_dir / "research_journal.json"
    report_path = out_dir / "v6_report.json"
    live_md_path = out_dir / "v6_live_summary.md"

    hb_lock = threading.Lock()

    def _touch_heartbeat(msg: str) -> None:
        with hb_lock:
            atomic_write_text_safe(
                heartbeat_path,
                f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | {msg}\n",
            )

    run_id = f"PVSNP_V6_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    workers = max(1, int(workers))
    dur_label = "unlimited" if int(duration_minutes) <= 0 else f"{int(duration_minutes)}m"
    logger.info("=" * 75)
    logger.info("REINMANN V6 KERNEL-FIRST P vs NP ENGINE [%s]", run_id)
    logger.info("Workers=%d | MaxTurns=%d | Duration=%s | MaxWaves=%s", workers, max_lean_turns, dur_label, max_waves or "unlimited")
    logger.info("=" * 75)

    if model_override is not None:
        model = model_override
    else:
        reg = get_registry()
        req_slot = os.environ.get("REINMANN_DEFAULT_SLOT", "")
        if req_slot.startswith("or-"):
            model = _build_free_openrouter_model(reg, primary_slot=req_slot or None)
        else:
            model = reg.model("R:MATHEMATICIAN")

    health = model.health()
    if not health.get("ok"):
        logger.error("Model health check failed: %s", health.get("error"))
        return {"status": "HEALTH_FAILED", "error": health.get("error"), "exit_code": 1}

    wall = LeanKernelSubmissionWall(
        v6_lean_dir,
        reports_dir=out_dir,
        expected_statement_sha256=expected_statement_sha256,
        expected_lakefile_sha256=expected_lakefile_sha256,
    )
    wall.ensure_initialized()
    journal = V6ResearchJournal(journal_path)
    explorer = V6UnshackledExplorer(wall, journal)

    start_wave = 0
    start_attempt = 0
    if state_path.exists():
        try:
            st = json.loads(state_path.read_text(encoding="utf-8"))
            start_wave = max(0, int(st.get("wave_idx", 0) or 0))
            start_attempt = max(0, int(st.get("global_attempt_idx", 0) or 0))
        except Exception:
            pass

    start_time = time.time()
    target_seconds = int(duration_minutes) * 60
    wave_idx = start_wave
    global_attempt = start_attempt
    waves_done_this_run = 0
    breakthrough_entry: dict[str, Any] | None = None

    _touch_heartbeat(f"Init V6 verified_modules={len(wall.verified_modules())}")

    while True:
        if max_waves > 0 and waves_done_this_run >= max_waves:
            break
        if target_seconds > 0 and (time.time() - start_time) >= target_seconds:
            break
        if breakthrough_entry is not None:
            break

        wave_idx += 1
        waves_done_this_run += 1
        _touch_heartbeat(f"Wave {wave_idx} Start")
        logger.info("Starting V6 Wave %02d (workers=%d, max_turns=%d)...", wave_idx, workers, max_lean_turns)

        jobs: list[tuple[str, int]] = []
        for slot in range(workers):
            global_attempt += 1
            aid = f"V6_W{wave_idx:03d}_A{global_attempt:04d}"
            strat_idx = (global_attempt - 1) % len(EXPLORATION_STRATEGIES)
            jobs.append((aid, strat_idx))

        wave_results: list[dict[str, Any]] = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            futs = []
            for idx, (aid, strat_idx) in enumerate(jobs):
                if idx > 0 and stagger_s > 0:
                    time.sleep(stagger_s)
                futs.append(
                    pool.submit(
                        explorer.run_attempt,
                        model,
                        attempt_id=aid,
                        strategy_idx=strat_idx,
                        max_turns=max_lean_turns,
                        thinking_mode=thinking_mode,
                        on_progress=_touch_heartbeat,
                    )
                )
            for fut in concurrent.futures.as_completed(futs):
                try:
                    res = fut.result()
                    wave_results.append(res)
                    logger.info(
                        "  [%s] %s | accepted=%s | stage=%s | thms=%s | %.1fs",
                        res["attempt_id"],
                        res["strategy"],
                        res["accepted"],
                        res["stage_reached"],
                        res["theorems_declared"],
                        res["duration_s"],
                    )
                    if res.get("breakthrough_halt"):
                        breakthrough_entry = res
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Wave %02d worker error: %s", wave_idx, exc)

        atomic_write_text_safe(
            state_path,
            json.dumps(
                {
                    "run_id": run_id,
                    "wave_idx": wave_idx,
                    "global_attempt_idx": global_attempt,
                    "verified_modules": len(wall.verified_modules()),
                    "breakthrough_halt": bool(breakthrough_entry),
                    "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                },
                ensure_ascii=False,
                indent=2,
            ),
        )
        _touch_heartbeat(f"Wave {wave_idx} Done | verified={len(wall.verified_modules())}")

        status_str = "BREAKTHROUGH_READY_FOR_HUMAN_AUDIT" if breakthrough_entry else "RUNNING"
        summary_md = (
            f"# REINMANN V6 Kernel-First P vs NP Monitor (`{run_id}`)\n\n"
            f"- **Status:** `{status_str}`\n"
            f"- **Completed Waves:** `{wave_idx}`\n"
            f"- **Total Attempts (Journal):** `{len(journal.attempts)}`\n"
            f"- **Verified Promoted Lean Modules:** `{len(wall.verified_modules())}`\n"
        )
        if breakthrough_entry:
            summary_md += (
                f"- **BREAKTHROUGH TARGET:** `{breakthrough_entry.get('claimed_target')}`\n"
                f"- **Audit Bundle:** `{breakthrough_entry.get('breakthrough_dir')}`\n"
            )
        atomic_write_text_safe(live_md_path, summary_md)

    final_status = "BREAKTHROUGH_READY_FOR_HUMAN_AUDIT" if breakthrough_entry else "COMPLETED"
    report = {
        "run_id": run_id,
        "status": final_status,
        "exit_code": BREAKTHROUGH_EXIT_CODE if breakthrough_entry else 0,
        "waves_completed_this_run": waves_done_this_run,
        "wave_idx": wave_idx,
        "verified_modules_count": len(wall.verified_modules()),
        "verified_modules": wall.verified_modules(),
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
    parser = argparse.ArgumentParser(description="REINMANN V6 Kernel-First P vs NP Runner")
    parser.add_argument("--duration", type=int, default=0, help="Duration in minutes (0 = continuous)")
    parser.add_argument("--max-waves", type=int, default=0, help="Max waves (0 = unlimited)")
    parser.add_argument("--workers", type=int, default=4, help="Parallel exploration workers")
    parser.add_argument("--stagger-s", type=float, default=2.0, help="Worker launch stagger seconds")
    parser.add_argument("--max-lean-turns", type=int, default=5, help="Interactive Lean compiler repair turns")
    parser.add_argument("--thinking", type=str, default="auto", choices=["auto", "on", "off"])
    parser.add_argument("--lean-dir", type=Path, default=None)
    parser.add_argument("--reports-dir", type=Path, default=None)
    args = parser.parse_args(argv)

    out = run_v6_kernel_research(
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
