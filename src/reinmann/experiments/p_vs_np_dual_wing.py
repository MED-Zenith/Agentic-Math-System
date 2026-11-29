"""
src/reinmann/experiments/p_vs_np_dual_wing.py — Dual-Wing P vs NP Research Bus

Coordinates two adversarial yet collaborative research wings:
  - LOWER_WING (P != NP): Circuit, formula, algebraic (GCT/Hessian), and proof complexity lower bounds
    under the Three Great Barriers (NC-17..NC-22).
  - UPPER_WING (P = NP): Constructive algorithmics, Z3 minimum-circuit synthesis, PySAT/CDCL DRAT
    compression, SciPy LP approximation, and algebraic compression (Ryser) — bounded by NC-21.

Both wings exchange structured messages, workbench witnesses, and tightness challenges via
DualWingBus, while a single shared deterministic referee (CASOracle + VerificationFirewall)
arbitrates every claim.
"""
from __future__ import annotations

import json
import os
import re
import threading
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from reinmann.verify.process_guard import atomic_write_text_safe

LOWER_WING = "LOWER_WING"
UPPER_WING = "UPPER_WING"

WING_LABELS: dict[str, str] = {
    LOWER_WING: "Kanat A (P != NP — Alt Sınır & Engel)",
    UPPER_WING: "Kanat B (P = NP — Üst Sınır & Yapısal Sıkıştırma)",
}


def _atomic_write_text(path: Path, text: str) -> None:
    atomic_write_text_safe(path, text)


@dataclass
class WingMessage:
    round_idx: int
    wing: str
    topic_id: str
    topic_title: str
    verdict: str
    verified: bool
    conclusion: str
    workbench_witness: str = ""
    challenge_to_peer: str = ""
    cross_wing_status: str = "POSTED"


def run_upper_wing_workbench_probe(topic: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Runs fast deterministic constructive/upper-bound probes for UPPER_WING."""
    from reinmann.experiments.p_vs_np_workbench import (
        analyze_gf_polynomial_rank,
        benchmark_sat_drat_pysat,
        compute_approximate_degree_lp,
        synthesize_min_circuit_z3,
    )

    blob = f"{topic.get('id', '')} {topic.get('title', '')} {topic.get('target_statement', '')} {topic.get('prompt', '')}".upper()
    try:
        m_or = re.search(r"\bOR_(\d+)\b", blob)
        if m_or or "APPROX" in blob or "DEGREE-1" in blob:
            n_v = max(2, min(int(m_or.group(1)), 5)) if m_or else 3
            res = compute_approximate_degree_lp("OR", n_v, epsilon=1.0 / 3.0)
            deg1_err = float(res.min_error_by_degree.get(1, 0.0))
            msg = (
                f"SciPy-HiGHS LP upper/minimax witness for OR_{n_v} (deg<=1): "
                f"minimax_err={deg1_err:.6f}, approx_deg_1/3={res.approx_degree}"
            )
            return msg, {"tool": "scipy_lp", "func": f"OR_{n_v}", "minimax_error": deg1_err}

        m_par = re.search(r"\bPARITY_(\d+)\b", blob)
        if m_par or "PARITY" in blob:
            n_v = max(2, min(int(m_par.group(1)), 4)) if m_par else 3
            res = synthesize_min_circuit_z3("PARITY", n_v, basis="B2", max_gates=5, timeout_ms=4000)
            msg = (
                f"Z3-MCSP constructive circuit witness for PARITY_{n_v} (basis B2): "
                f"min_gates={res.min_gates}, exact={res.exact_minimum_proved}"
            )
            return msg, {"tool": "z3_mcsp", "func": f"PARITY_{n_v}", "min_gates": res.min_gates}

        m_maj = re.search(r"\b(?:MAJ|MOD3)_?(\d+)\b", blob)
        if m_maj or "MAJ" in blob or "MOD3" in blob:
            n_v = max(2, min(int(m_maj.group(1)), 4)) if m_maj else 3
            res = synthesize_min_circuit_z3("MAJ", n_v, basis="B2", max_gates=6, timeout_ms=4000)
            msg = (
                f"Z3-MCSP constructive circuit witness for MAJ_{n_v} (basis B2): "
                f"min_gates={res.min_gates}, exact={res.exact_minimum_proved}"
            )
            return msg, {"tool": "z3_mcsp", "func": f"MAJ_{n_v}", "min_gates": res.min_gates}

        m_php = re.search(r"\bPHP_(\d+)[\^_](\d+)\b", blob)
        if m_php or "PHP" in blob or "RESOLUTION" in blob or "3SAT" in blob or "COOK_LEVIN" in blob:
            h_val = max(2, min(int(m_php.group(1)), 4)) if m_php else 3
            p_val = h_val + 1
            inst_id = f"PHP_{h_val}_{p_val}"
            res = benchmark_sat_drat_pysat(inst_id)
            unsat = not res.is_satisfiable
            msg = (
                f"PySAT-CaDiCaL195 DRAT upper-bound witness for PHP_{h_val}^{p_val}: "
                f"unsat={unsat}, drat_lemmas={res.drat_proof_lines}"
            )
            return msg, {"tool": "pysat_drat", "instance": inst_id, "drat_lemmas": res.drat_proof_lines}

        m_disj = re.search(r"\bDISJ_(\d+)\b", blob)
        if m_disj or "PERMANENT" in blob or "HESSIAN" in blob or "RYSER" in blob:
            m_bits = max(2, min(int(m_disj.group(1)), 4)) if m_disj else 3
            disj_name = f"DISJ_{m_bits}"
            r2 = analyze_gf_polynomial_rank(disj_name, m_bits, prime=2, include_permanent_hessian_dim=3)
            r3 = analyze_gf_polynomial_rank(disj_name, m_bits, prime=3, include_permanent_hessian_dim=3)
            gf2_rk = int(r2.hessian_rank_gf_p or 0)
            gf3_rk = int(r3.hessian_rank_gf_p or 0)
            msg = (
                f"Galois finite-field witness ({disj_name} rank={r3.rank_gf_p}, Hessian n=3): "
                f"GF(2)={gf2_rk}, GF(3)={gf3_rk} (upper cap 9)"
            )
            return msg, {"tool": "galois_rank", "func": disj_name, "gf2_rank": gf2_rk, "gf3_rank": gf3_rk}
    except Exception as exc:  # noqa: BLE001
        return f"Workbench probe note: {exc}", {}

    return (
        "Constructive Upper-Bound directive: seek explicit small-n circuit, LP minimax polynomial, "
        "or algebraic subset compression without claiming asymptotic P = NP (NC-21).",
        {},
    )


def _extract_wing_challenge(full_text: str, active_wing: str, verdict: str, conclusion: str, witness: str) -> str:
    tag = r"\[CHALLENGE_TO_UPPER_WING\]:" if active_wing == LOWER_WING else r"\[CHALLENGE_TO_LOWER_WING\]:"
    m = re.search(rf"{tag}\s*(.+?)(?=\n\s*\[|\Z)", full_text or "", re.DOTALL | re.IGNORECASE)
    if m and len(m.group(1).strip()) >= 10:
        return m.group(1).strip()[:320]
    if active_wing == LOWER_WING:
        return f"Lower-bound post ({verdict}): conclusion={conclusion[:120]}. Can UPPER_WING compress or match this?"
    base = witness or f"Upper-bound constructive check ({verdict}): {conclusion[:120]}"
    return f"{base[:260]}. Does LOWER_WING's bound stay tight?"


@dataclass
class DualWingBus:
    """Shared cross-wing communication board for alternating P != NP and P = NP rounds."""

    exchange_path: Path | None = None
    messages: list[dict[str, Any]] = field(default_factory=list)
    exchanges: list[dict[str, Any]] = field(default_factory=list)
    wing_stats: dict[str, dict[str, int]] = field(
        default_factory=lambda: {
            LOWER_WING: {"rounds": 0, "oracle_verified": 0, "format_rejected": 0, "blocked": 0, "challenges_sent": 0},
            UPPER_WING: {"rounds": 0, "oracle_verified": 0, "format_rejected": 0, "blocked": 0, "challenges_sent": 0},
        }
    )
    _lock: threading.RLock = field(default_factory=threading.RLock, init=False, repr=False)

    def __post_init__(self) -> None:
        self._load()

    def _load(self) -> None:
        with self._lock:
            if self.exchange_path is None or not Path(self.exchange_path).exists():
                return
            try:
                raw = json.loads(Path(self.exchange_path).read_text(encoding="utf-8"))
                if isinstance(raw.get("wing_stats"), dict):
                    for k, v in raw["wing_stats"].items():
                        if k in self.wing_stats and isinstance(v, dict):
                            self.wing_stats[k].update({sk: int(sv) for sk, sv in v.items() if isinstance(sv, (int, float))})
                self.messages = [m for m in (raw.get("messages") or []) if isinstance(m, dict)]
                self.exchanges = [x for x in (raw.get("exchanges") or []) if isinstance(x, dict)]
            except Exception:
                pass

    @staticmethod
    def select_wing(round_idx: int) -> str:
        """Odd rounds run LOWER_WING (P != NP); even rounds run UPPER_WING (P = NP)."""
        return LOWER_WING if (round_idx % 2 == 1) else UPPER_WING

    def latest_from(self, wing: str) -> dict[str, Any] | None:
        with self._lock:
            for msg in reversed(self.messages):
                if msg.get("wing") == wing and (
                    msg.get("verified") or msg.get("verdict") == "HYPOTHESIS_REFUTED"
                ):
                    return dict(msg)
            for msg in reversed(self.messages):
                if msg.get("wing") == wing:
                    return dict(msg)
            return None

    def build_cross_wing_briefing(
        self,
        active_wing: str,
        topic: dict[str, Any],
        upper_probe_summary: str = "",
    ) -> str:
        peer_wing = UPPER_WING if active_wing == LOWER_WING else LOWER_WING
        peer_msg = self.latest_from(peer_wing)

        lines = [
            f"[DUAL-WING RESEARCH PROTOCOL — ACTIVE: {WING_LABELS[active_wing]}]",
        ]
        if peer_msg:
            lines.append(
                f"[LATEST MESSAGE FROM {peer_wing} (R{peer_msg['round_idx']:02d}, {peer_msg['topic_id']}, {peer_msg['verdict']})]: "
                f"{peer_msg['challenge_to_peer']}"
            )
        else:
            lines.append(f"[LATEST MESSAGE FROM {peer_wing}]: None yet — you are opening the cross-wing exchange.")

        if active_wing == LOWER_WING:
            lines.append(
                "[LOWER_WING OBJECTIVE (P != NP)]: Derive a rigorous lower bound or barrier-aware separation invariant. "
                "Respect any constructive upper bound posted by UPPER_WING and obey NC-17..NC-22. "
                "Include a brief 1-line `[CHALLENGE_TO_UPPER_WING]: ...` note inside [ARGUMENT]."
            )
        else:
            if upper_probe_summary:
                lines.append(f"[UPPER_WING DETERMINISTIC WORKBENCH WITNESS]: {upper_probe_summary}")
            lines.append(
                "[UPPER_WING OBJECTIVE (P = NP / Algorithmic Upper Bounds)]: Construct the tightest explicit circuit, "
                "polynomial approximation, DRAT refutation compression, or algebraic compression matching/challenging LOWER_WING's bound. "
                "NEVER claim finite-n witnesses imply asymptotic P = NP (NC-21). "
                "Include a brief 1-line `[CHALLENGE_TO_LOWER_WING]: ...` note inside [ARGUMENT]."
            )
        return "\n".join(lines)

    def record_round_outcome(
        self,
        round_idx: int,
        active_wing: str,
        topic: dict[str, Any],
        verdict: str,
        conclusion: str,
        full_text: str,
        workbench_witness: str = "",
    ) -> dict[str, Any]:
        with self._lock:
            st = self.wing_stats[active_wing]
            st["rounds"] += 1
            verified = verdict == "ORACLE_VERIFIED"
            if verified:
                st["oracle_verified"] += 1
            elif verdict == "FORMAT_REJECTED":
                st["format_rejected"] += 1
            else:
                st["blocked"] += 1

            peer_wing = UPPER_WING if active_wing == LOWER_WING else LOWER_WING
            peer_prev = self.latest_from(peer_wing)
            challenge = _extract_wing_challenge(full_text, active_wing, verdict, conclusion, workbench_witness)
            st["challenges_sent"] += 1

            if peer_prev is not None:
                if verified and peer_prev.get("verified"):
                    cross_status = "MUTUAL_VERIFIED_ALIGNMENT"
                elif verified and not peer_prev.get("verified"):
                    cross_status = "CHALLENGE_UPHELD_BY_ORACLE"
                else:
                    cross_status = "EXCHANGED_UNVERIFIED"
                self.exchanges.append(
                    {
                        "from_wing": active_wing,
                        "to_wing": peer_wing,
                        "round_idx": round_idx,
                        "peer_round_idx": peer_prev["round_idx"],
                        "topic_id": topic["id"],
                        "status": cross_status,
                        "message": challenge,
                    }
                )
            else:
                cross_status = "OPENING_POST"

            msg_obj = asdict(
                WingMessage(
                    round_idx=round_idx,
                    wing=active_wing,
                    topic_id=topic["id"],
                    topic_title=topic["title"],
                    verdict=verdict,
                    verified=verified,
                    conclusion=conclusion[:240],
                    workbench_witness=workbench_witness[:260],
                    challenge_to_peer=challenge,
                    cross_wing_status=cross_status,
                )
            )
            self.messages.append(msg_obj)
            self._save()
            return msg_obj

    def state_summary(self) -> dict[str, Any]:
        with self._lock:
            return {
                "enabled": True,
                "wing_stats": {k: dict(v) for k, v in self.wing_stats.items()},
                "total_messages": len(self.messages),
                "total_exchanges": len(self.exchanges),
                "recent_exchanges": [dict(x) for x in self.exchanges[-6:]],
            }

    def _save(self) -> None:
        with self._lock:
            if self.exchange_path is None:
                return
            payload = {
                "wing_stats": self.wing_stats,
                "messages": self.messages[-80:],
                "exchanges": self.exchanges[-80:],
            }
            _atomic_write_text(self.exchange_path, json.dumps(payload, ensure_ascii=False, indent=2))
