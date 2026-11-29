"""
providers/race.py — paralel yaris (hedged) model saricisi.

Ayni istegi birden fazla modele eszamanli gonderir; ilk kabul edilebilir
yaniti vereni alir, diger bekleyen istekleri cancel_event ile aninda
iptal eder.

INV-13 (PROVENANCE)
  RaceModel.family ve RaceModel.model_id FIILEN kazanan modelin
  degerlerini dondurur; yanitin `notes` alanina `RACE winner=...` eklenir.
"""
from __future__ import annotations

import queue
import threading
import time
from dataclasses import replace
from typing import Any

from ...core.response import Extracted, ParseStatus
from ..base import Request, Usage

__all__ = ["RaceModel"]


def _is_acceptable(req: Request, ex: Extracted) -> bool:
    """Sema yoksa bos olmayan ve kirpilmamis metin yanitini da gecerli sayar."""
    if ex.ok:
        return True
    if req.schema is None and ex.status in (ParseStatus.PARSE_ERROR, ParseStatus.TRUNCATED):
        body = (ex.content or "").strip()
        if body and (ex.finish_reason != "length" or "\\boxed{" in body):
            return True
    return False


class RaceModel:
    """N modeli ayni anda yaristirir; ilk gecen yaniti alir, digerlerini iptal eder."""

    def __init__(self, candidates: list[tuple[str, Any]], race_timeout: float = 65.0):
        if not candidates:
            raise ValueError("RaceModel en az bir aday gerektirir")
        self.candidates = list(candidates)
        self.race_timeout = float(race_timeout)
        self._winner_lock = threading.Lock()
        self._last_winner: tuple[str, Any] = self.candidates[0]
        self.last_race_notes: str = ""

    @property
    def family(self) -> str:
        with self._winner_lock:
            return getattr(self._last_winner[1], "family", "unknown")

    @property
    def model_id(self) -> str:
        with self._winner_lock:
            return getattr(self._last_winner[1], "model_id", "unknown")

    def health(self) -> dict[str, Any]:
        details = {}
        any_ok = False
        for slot, m in self.candidates:
            h = m.health()
            details[slot] = h
            if h.get("ok"):
                any_ok = True
        return {
            "ok": any_ok,
            "mode": "race",
            "candidates": [s for s, _ in self.candidates],
            "details": details,
        }

    def generate(self, req: Request) -> tuple[Extracted, Usage]:
        cancel_event = threading.Event()
        sub_req = replace(req, cancel_event=cancel_event)
        out_q: queue.Queue[tuple[str, Any, Extracted, Usage, float]] = queue.Queue()
        t0 = time.perf_counter()

        def _worker(slot: str, model: Any) -> None:
            wt0 = time.perf_counter()
            try:
                ex, usage = model.generate(sub_req)
            except Exception as exc:  # noqa: BLE001
                ex = Extracted(ParseStatus.REFUSED, error=f"{type(exc).__name__}: {exc}")
                usage = Usage(eval_s=round(time.perf_counter() - wt0, 3))
            out_q.put((slot, model, ex, usage, time.perf_counter() - wt0))

        try:
            for slot, model in self.candidates:
                threading.Thread(
                    target=_worker,
                    args=(slot, model),
                    name=f"race-{slot}",
                    daemon=True,
                ).start()

            best_non_refused: tuple[str, Any, Extracted, Usage, float] | None = None
            last_failure: tuple[str, Any, Extracted, Usage, float] | None = None
            deadline = t0 + self.race_timeout

            for _ in range(len(self.candidates)):
                remaining = deadline - time.perf_counter()
                if remaining <= 0:
                    break
                try:
                    slot, model, ex, usage, dt = out_q.get(timeout=max(0.05, remaining))
                except queue.Empty:
                    break
                if _is_acceptable(req, ex):
                    cancel_event.set()
                    with self._winner_lock:
                        self._last_winner = (slot, model)
                    note = f"RACE winner={slot} latency={dt:.2f}s cancelled={len(self.candidates) - 1}"
                    ex.notes.append(note)
                    self.last_race_notes = note
                    return ex, usage
                if ex.status != ParseStatus.REFUSED and best_non_refused is None:
                    best_non_refused = (slot, model, ex, usage, dt)
                else:
                    last_failure = (slot, model, ex, usage, dt)

            chosen = best_non_refused or last_failure
            if chosen is None:
                cancel_event.set()
                err_ex = Extracted(
                    ParseStatus.REFUSED,
                    error=f"RaceModel timeout after {self.race_timeout:.1f}s",
                )
                note = f"RACE timeout latency={time.perf_counter() - t0:.2f}s"
                err_ex.notes.append(note)
                self.last_race_notes = note
                return err_ex, Usage(eval_s=round(time.perf_counter() - t0, 3))
            slot, model, ex, usage, dt = chosen
            cancel_event.set()
            with self._winner_lock:
                self._last_winner = (slot, model)
            note = f"RACE fallback_winner={slot} status={ex.status.value} latency={time.perf_counter() - t0:.2f}s"
            ex.notes.append(note)
            self.last_race_notes = note
            return ex, usage
        finally:
            cancel_event.set()
