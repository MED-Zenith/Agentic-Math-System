"""
src/reinmann/experiments/p_vs_np_strategist.py — Anti-Loop Strategic Director for REINMANN V4

Replaces blind `_SUB_1/_SUB_2` infinite lemma splitting with deterministic failure-cause diagnosis,
wave-cooldown `PARKED` state management, Phase 1 -> Phase 2 automatic handoff (Zero Idle Waves),
and LP dual-bottleneck tracking for continuous B2 gate-elimination frontier improvement.
"""
from __future__ import annotations

import json
import threading
from dataclasses import asdict, dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Any

from ..verify.process_guard import atomic_write_text_safe

STRATEGY_MODES: tuple[str, ...] = (
    "BOTTLENECK_CASE_REFINEMENT",
    "NEW_POTENTIAL_FEATURE_SEARCH",
    "LEAN_CASE_SOUNDNESS_FORMALIZATION",
)

_PARK_TRIGGER_CAUSES: frozenset[str] = frozenset({
    "LEAN_SYNTAX_OR_TACTIC",
    "CONTRACT_OR_VACUOUS",
    "ADVERSARY_SEMANTIC_GAP",
})


@dataclass
class StrategistWavePlan:
    """Per-wave resource allocation and strategic guidance emitted by `FrontierStrategist`."""

    wave: int
    phase: str  # "PHASE_1_SEMANTIC_FOUNDATION" | "PHASE_1_2_HYBRID" | "PHASE_2_LP_FRONTIER_ATTACK"
    goal_leaf_slots: int
    lp_frontier_lower_slots: int
    lp_frontier_upper_slots: int
    unparked_nodes: list[str] = field(default_factory=list)
    strategy_directive: str = ""
    focus_bottleneck_cases: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def classify_failure_cause(verdict: str, reason: str = "") -> str:
    """Deterministic failure root-cause classifier separating syntax, contract, gap, and solver issues."""
    v = str(verdict or "").strip().upper()
    r = str(reason or "").lower()
    if v in ("FORMAT_REJECTED", "PROVIDER_REFUSED"):
        return "FORMAT_OR_PROVIDER"
    if v in ("ADVERSARY_REJECTED_GAP", "ADVERSARY_UNAVAILABLE"):
        return "ADVERSARY_SEMANTIC_GAP"
    if v in ("HYPOTHESIS_REFUTED", "SOLVER_CONFIRMED_PROOF_OPEN"):
        return "SOLVER_REFUTED"
    if any(
        tok in r
        for tok in (
            "reject_vacuous_goal_theorem",
            "reject_locked_theorem_name",
            "reject_missing_dependency_import",
            "reject_unused_dependency_module",
            "__reinmanncontractcheck",
            "__reinmann_contract_",
        )
    ):
        return "CONTRACT_OR_VACUOUS"
    return "LEAN_SYNTAX_OR_TACTIC"


class FrontierStrategist:
    """Thread-safe persistent strategic director managing Phase 1 <-> Phase 2 execution."""

    def __init__(
        self,
        state_path: Path,
        cooldown_waves: int = 4,
        *,
        seed_literature_baseline: bool = False,
    ) -> None:
        self.state_path = Path(state_path)
        self.cooldown_waves = max(2, int(cooldown_waves))
        self.seed_literature_baseline = bool(seed_literature_baseline)
        self._lock = threading.RLock()
        self.node_error_history: dict[str, list[str]] = {}
        self.node_attempts_since_park: dict[str, int] = {}
        self.best_certified_rate_exact: str = "0/1"
        self.best_certified_rate_float: float = 0.0
        self.best_case_system: dict[str, Any] | None = None
        self.active_bottleneck_cases: list[dict[str, Any]] = []
        self.waves_without_lp_improvement: int = 0
        self.strategy_mode: str = STRATEGY_MODES[0]
        self.parked_history: list[dict[str, Any]] = []
        self._last_lp_wave: int = 0
        self._lp_improved_since_plan: bool = False
        self._load()
        if self.seed_literature_baseline:
            self.ensure_literature_baseline()

    def ensure_literature_baseline(self) -> bool:
        """Seeds peer-reviewed Li-Yang (STOC 2022) 31/10 floor & tight bottlenecks when current rate < 31/10."""
        with self._lock:
            try:
                cur_rate = Fraction(self.best_certified_rate_exact)
            except Exception:
                cur_rate = Fraction(0, 1)
            if cur_rate >= Fraction(31, 10):
                return False
            from .p_vs_np_gate_elim_lp import canonical_reference_case_systems, solve_gate_elim_potential_lp

            li_yang = canonical_reference_case_systems()["li_yang_31_10_baseline"]
            lp_res = solve_gate_elim_potential_lp(li_yang["potentials"], li_yang["cases"])
            if not (lp_res.sound and lp_res.certified_exact_rational):
                return False
            self.best_certified_rate_exact = lp_res.optimal_rate_exact
            self.best_certified_rate_float = float(lp_res.optimal_rate_float)
            self.best_case_system = {
                "hypothesis_id": "LITERATURE_BASELINE_LI_YANG_2022",
                "title": "Li & Yang (STOC 2022, TR21-023) Calibrated 3.1n B2 Gate-Elimination Frontier",
                "rate_exact": lp_res.optimal_rate_exact,
                "alpha_exact": lp_res.alpha_exact,
                "weights_exact": lp_res.weights_exact,
                "potentials": li_yang["potentials"],
                "cases": li_yang["cases"],
            }
            self.active_bottleneck_cases = list(lp_res.tight_bottleneck_cases or [])[:6]
            self._save()
            return True

    def _load(self) -> None:
        with self._lock:
            if not self.state_path.exists():
                return
            try:
                raw = json.loads(self.state_path.read_text(encoding="utf-8"))
                self.node_error_history = {
                    str(k): [str(x) for x in (v or [])][-8:]
                    for k, v in (raw.get("node_error_history") or {}).items()
                }
                self.node_attempts_since_park = {
                    str(k): int(v)
                    for k, v in (raw.get("node_attempts_since_park") or {}).items()
                }
                self.best_certified_rate_exact = str(raw.get("best_certified_rate_exact") or "0/1")
                self.best_certified_rate_float = float(raw.get("best_certified_rate_float") or 0.0)
                self.best_case_system = raw.get("best_case_system")
                self.active_bottleneck_cases = list(raw.get("active_bottleneck_cases") or [])
                self.waves_without_lp_improvement = int(raw.get("waves_without_lp_improvement") or 0)
                mode = str(raw.get("strategy_mode") or STRATEGY_MODES[0])
                self.strategy_mode = mode if mode in STRATEGY_MODES else STRATEGY_MODES[0]
                self.parked_history = list(raw.get("parked_history") or [])[-40:]
                self._last_lp_wave = int(raw.get("_last_lp_wave") or 0)
                self._lp_improved_since_plan = bool(raw.get("_lp_improved_since_plan", False))
            except Exception:
                pass

    def _save(self) -> None:
        with self._lock:
            payload = {
                "best_certified_rate_exact": self.best_certified_rate_exact,
                "best_certified_rate_float": self.best_certified_rate_float,
                "best_case_system": self.best_case_system,
                "active_bottleneck_cases": self.active_bottleneck_cases,
                "waves_without_lp_improvement": self.waves_without_lp_improvement,
                "strategy_mode": self.strategy_mode,
                "node_error_history": self.node_error_history,
                "node_attempts_since_park": self.node_attempts_since_park,
                "parked_history": self.parked_history[-40:],
                "_last_lp_wave": self._last_lp_wave,
                "_lp_improved_since_plan": self._lp_improved_since_plan,
            }
            atomic_write_text_safe(self.state_path, json.dumps(payload, ensure_ascii=False, indent=2))

    @staticmethod
    def _rotate_mode(current: str) -> str:
        try:
            idx = STRATEGY_MODES.index(current)
            return STRATEGY_MODES[(idx + 1) % len(STRATEGY_MODES)]
        except ValueError:
            return STRATEGY_MODES[0]

    def record_attempt_outcome(
        self,
        wave: int,
        hyp: Any,
        verdict: str,
        wb_res: Any,
        goal_tree: Any = None,
        reason: str = "",
    ) -> dict[str, Any]:
        """Updates stagnation, LP frontier records, and parks repeatedly looping goal leaves."""
        actions: dict[str, Any] = {"parked_node": None, "lp_improved": False, "new_rate_exact": None}
        with self._lock:
            gid = str(getattr(hyp, "goal_node_id", "") or "").strip()
            if gid:
                if verdict == "HYPOTHESIS_CONFIRMED":
                    self.node_error_history[gid] = []
                    self.node_attempts_since_park[gid] = 0
                else:
                    detail_text = reason or str(getattr(wb_res, "lean_output", "") or "") or str(
                        getattr(wb_res, "counterexample", "") or ""
                    )
                    cause = classify_failure_cause(verdict, detail_text)
                    hist = self.node_error_history.setdefault(gid, [])
                    hist.append(cause)
                    if len(hist) > 8:
                        self.node_error_history[gid] = hist[-8:]
                    streak_attempts = self.node_attempts_since_park.get(gid, 0) + 1
                    self.node_attempts_since_park[gid] = streak_attempts

                    three_same = (
                        len(self.node_error_history[gid]) >= 3
                        and len(set(self.node_error_history[gid][-3:])) == 1
                        and self.node_error_history[gid][-1] in _PARK_TRIGGER_CAUSES
                    )
                    if goal_tree is not None and hasattr(goal_tree, "park_node") and (streak_attempts >= 4 or three_same):
                        until_w = int(wave) + self.cooldown_waves
                        why = f"{cause} x{len(self.node_error_history[gid])}: {detail_text[:120]}"
                        if goal_tree.park_node(gid, until_wave=until_w, reason=why):
                            self.node_attempts_since_park[gid] = 0
                            self.parked_history.append({
                                "wave": int(wave),
                                "node_id": gid,
                                "until_wave": until_w,
                                "cause": cause,
                            })
                            actions["parked_node"] = gid

            # Check certified exact rational LP improvement
            wb_status = str(getattr(wb_res, "status", "") or "").upper()
            payload = getattr(wb_res, "artifact_payload", None) or {}
            wb_test = getattr(hyp, "workbench_test", None) or {}
            if (
                verdict == "HYPOTHESIS_CONFIRMED"
                and wb_status == "CONFIRMED"
                and str(wb_test.get("tool") or "").strip().lower() == "gate_elim_lp"
                and isinstance(payload, dict)
                and payload.get("certified_exact_rational")
                and payload.get("optimal_rate_exact")
            ):
                try:
                    new_rate = Fraction(str(payload["optimal_rate_exact"]))
                    cur_rate = Fraction(self.best_certified_rate_exact)
                    if new_rate > cur_rate:
                        self.best_certified_rate_exact = f"{new_rate.numerator}/{new_rate.denominator}"
                        self.best_certified_rate_float = float(new_rate)
                        self.best_case_system = {
                            "hypothesis_id": getattr(hyp, "hypothesis_id", ""),
                            "title": getattr(hyp, "title", ""),
                            "rate_exact": self.best_certified_rate_exact,
                            "alpha_exact": payload.get("alpha_exact"),
                            "weights_exact": payload.get("weights_exact"),
                            "potentials": wb_test.get("potentials") or [],
                            "cases": wb_test.get("cases") or [],
                        }
                        self.active_bottleneck_cases = list(payload.get("tight_bottleneck_cases") or [])[:6]
                        self.waves_without_lp_improvement = 0
                        self._lp_improved_since_plan = True
                        actions["lp_improved"] = True
                        actions["new_rate_exact"] = self.best_certified_rate_exact
                    elif not self.active_bottleneck_cases and payload.get("tight_bottleneck_cases"):
                        self.active_bottleneck_cases = list(payload.get("tight_bottleneck_cases") or [])[:6]
                except Exception:
                    pass

            self._save()
        return actions

    def plan_wave(
        self,
        wave_idx: int,
        workers: int,
        goal_tree: Any = None,
    ) -> StrategistWavePlan:
        """Plans Phase 1 semantic leaves and Phase 2 LP/Lean frontier attack slots with zero idle waves."""
        workers = max(1, int(workers))
        with self._lock:
            unparked: list[str] = []
            ready_leaves = 0
            if goal_tree is not None:
                if hasattr(goal_tree, "unpark_ready_nodes"):
                    unparked = goal_tree.unpark_ready_nodes(wave_idx)
                ready_leaves = sum(
                    1
                    for n in goal_tree.nodes.values()
                    if n.status in ("OPEN", "IN_PROGRESS") and goal_tree._deps_satisfied(n)
                )

            goal_slots = min(ready_leaves, workers)
            rem = max(0, workers - goal_slots)

            if goal_slots == 0:
                phase = "PHASE_2_LP_FRONTIER_ATTACK"
            elif rem > 0:
                phase = "PHASE_1_2_HYBRID"
            else:
                phase = "PHASE_1_SEMANTIC_FOUNDATION"

            lp_lower = (rem + 1) // 2 if rem > 0 else 0
            lp_upper = rem // 2 if rem > 0 else 0
            if rem == 1:
                if wave_idx % 2 == 1:
                    lp_lower, lp_upper = 1, 0
                else:
                    lp_lower, lp_upper = 0, 1

            # Update stagnation counter across active LP waves & rotate strategy on plateau
            if self._last_lp_wave > 0 and not self._lp_improved_since_plan:
                self.waves_without_lp_improvement += 1
                if self.waves_without_lp_improvement >= 3:
                    self.strategy_mode = self._rotate_mode(self.strategy_mode)
                    self.waves_without_lp_improvement = 0
            elif self._lp_improved_since_plan:
                self.waves_without_lp_improvement = 0

            self._lp_improved_since_plan = False
            if lp_lower + lp_upper > 0 or phase != "PHASE_1_SEMANTIC_FOUNDATION":
                self._last_lp_wave = int(wave_idx)

            directive = self._build_strategy_directive(phase, self.strategy_mode)
            plan = StrategistWavePlan(
                wave=int(wave_idx),
                phase=phase,
                goal_leaf_slots=goal_slots,
                lp_frontier_lower_slots=lp_lower,
                lp_frontier_upper_slots=lp_upper,
                unparked_nodes=unparked,
                strategy_directive=directive,
                focus_bottleneck_cases=list(self.active_bottleneck_cases),
            )
            self._save()
            return plan

    def _build_strategy_directive(self, phase: str, mode: str) -> str:
        if mode == "BOTTLENECK_CASE_REFINEMENT":
            base = (
                "BOTTLENECK_CASE_REFINEMENT: Split active tight bottleneck cases (dual > 0) into deeper local "
                "fanout / quadratic-substitution subcases so minimum amortized DeltaPhi / DeltaVars increases strictly."
            )
        elif mode == "NEW_POTENTIAL_FEATURE_SEARCH":
            base = (
                "NEW_POTENTIAL_FEATURE_SEARCH: Stagnation detected — introduce a NEW structurally bounded "
                "potential (`gate_bounded` with init_per_gate > 0 or balanced `zero_at_start` credit stored & spent across subcases) "
                "to amortize troubled bottleneck gates."
            )
        else:
            base = (
                "LEAN_CASE_SOUNDNESS_FORMALIZATION: Prove genuine Lean 4 semantic preservation / gate-elimination lemmas "
                "over `FrontierLean.V4Semantics` or synthesize adversarial counter-gadgets capping over-optimistic drop claims."
            )
        return f"[{phase}] {base}"

    def build_frontier_brief(self) -> str:
        with self._lock:
            lines = [
                f"[FRONTIER STRATEGIST BRIEF]: mode={self.strategy_mode} | "
                f"best_certified_rate={self.best_certified_rate_exact} ({self.best_certified_rate_float:.5f}) | "
                f"stagnation_waves={self.waves_without_lp_improvement}",
                (
                    "  Literature Calibration & Foundations: Li-Yang (STOC 2022) floor = 31/10 (3.1n), "
                    "FGHK16 = 259/86 (3.0116n). Target rates strictly > 31/10 using balanced quadratic/deferred "
                    "potentials (cf. Mishra-Santhanam ECCC TR26-260 independent-parameter reparameterisation), "
                    "heed Carmosino-Dang-Jackman (arXiv:2602.17942) that B2/U2 rewriting is non-confluent, "
                    "and import pre-verified `FrontierLean.V4Foundations` (18 core Lean 4.34.1 theorems)."
                ),
            ]
            if self.active_bottleneck_cases:
                lines.append("  Active Tight Bottleneck Cases (Dual > 0 — Attack THESE first):")
                for c in self.active_bottleneck_cases[:5]:
                    lines.append(
                        f"    * {c.get('case_id')}: dg={c.get('delta_gates')}, dv={c.get('delta_vars')}, "
                        f"slack={c.get('slack_exact')}, dual={c.get('dual_weight')} — {str(c.get('description') or '')[:120]}"
                    )
            else:
                lines.append("  No active bottleneck system locked yet — surpass 3/1 (`31/10` target) with a sound Charnes-Cooper transition system.")
            if self.best_case_system:
                lines.append(
                    f"  Best System Weights: alpha={self.best_case_system.get('alpha_exact')}, "
                    f"weights={self.best_case_system.get('weights_exact')}"
                )
            return "\n".join(lines)

    def summary_dict(self) -> dict[str, Any]:
        with self._lock:
            return {
                "strategy_mode": self.strategy_mode,
                "best_certified_rate_exact": self.best_certified_rate_exact,
                "best_certified_rate_float": self.best_certified_rate_float,
                "active_bottleneck_ids": [c.get("case_id") for c in self.active_bottleneck_cases[:5]],
                "waves_without_lp_improvement": self.waves_without_lp_improvement,
                "parked_events": len(self.parked_history),
            }


V5_FRONTS: tuple[str, ...] = (
    "WILLIAMS_CAPP",
    "MCSP_MAGNIFICATION",
    "ALGEBRAIC_VP_VNP",
)


@dataclass
class V5WavePlan:
    """Per-wave 3-front slot allocation for V5 super-polynomial attacks."""

    wave: int
    phase: str
    goal_leaf_slots: int
    front_slots: dict[str, int] = field(default_factory=dict)
    adversary_front: str = "WILLIAMS_CAPP"
    unparked_nodes: list[str] = field(default_factory=list)
    strategy_directive: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class V5TripleFrontStrategist:
    """Thread-safe persistent director balancing Williams CAPP, MCSP Magnification, and Algebraic VP/VNP."""

    def __init__(self, state_path: Path) -> None:
        self.state_path = Path(state_path)
        self._lock = threading.RLock()
        self.best_metrics: dict[str, float] = {
            "WILLIAMS_CAPP": 0.0,
            "MCSP_MAGNIFICATION": 0.0,
            "ALGEBRAIC_VP_VNP": 0.0,
        }
        self.confirmed_counts: dict[str, int] = {f: 0 for f in V5_FRONTS}
        self.waves_since_confirm: dict[str, int] = {f: 0 for f in V5_FRONTS}
        self.active_focus_front: str = V5_FRONTS[0]
        self._load()

    def _load(self) -> None:
        with self._lock:
            if not self.state_path.exists():
                return
            try:
                raw = json.loads(self.state_path.read_text(encoding="utf-8"))
                self.best_metrics.update({str(k): float(v) for k, v in (raw.get("best_metrics") or {}).items()})
                self.confirmed_counts.update({str(k): int(v) for k, v in (raw.get("confirmed_counts") or {}).items()})
                self.waves_since_confirm.update({str(k): int(v) for k, v in (raw.get("waves_since_confirm") or {}).items()})
                focus = str(raw.get("active_focus_front") or V5_FRONTS[0])
                if focus in V5_FRONTS:
                    self.active_focus_front = focus
            except Exception:
                pass

    def _save(self) -> None:
        with self._lock:
            payload = {
                "best_metrics": self.best_metrics,
                "confirmed_counts": self.confirmed_counts,
                "waves_since_confirm": self.waves_since_confirm,
                "active_focus_front": self.active_focus_front,
            }
            atomic_write_text_safe(self.state_path, json.dumps(payload, ensure_ascii=False, indent=2))

    def plan_wave(self, wave_idx: int, workers: int, goal_tree: Any = None) -> V5WavePlan:
        workers = max(1, int(workers))
        with self._lock:
            unparked: list[str] = []
            ready_leaves = 0
            if goal_tree is not None:
                if hasattr(goal_tree, "unpark_ready_nodes"):
                    unparked = goal_tree.unpark_ready_nodes(wave_idx)
                ready_leaves = sum(
                    1
                    for n in goal_tree.nodes.values()
                    if n.status in ("OPEN", "IN_PROGRESS") and goal_tree._deps_satisfied(n)
                )
            goal_slots = min(ready_leaves, max(1, workers // 2)) if ready_leaves > 0 else 0
            rem = max(0, workers - goal_slots)

            front_slots: dict[str, int] = {f: 0 for f in V5_FRONTS}
            for idx in range(rem):
                f_name = V5_FRONTS[(wave_idx - 1 + idx) % len(V5_FRONTS)]
                front_slots[f_name] += 1

            # Rotate focus front if current focus has stagnated >= 3 waves
            if self.waves_since_confirm.get(self.active_focus_front, 0) >= 3:
                nxt = V5_FRONTS[(V5_FRONTS.index(self.active_focus_front) + 1) % len(V5_FRONTS)]
                self.active_focus_front = nxt
            for f in V5_FRONTS:
                if front_slots[f] > 0:
                    self.waves_since_confirm[f] = self.waves_since_confirm.get(f, 0) + 1

            adv_front = V5_FRONTS[(wave_idx - 1) % len(V5_FRONTS)]
            phase = (
                "PHASE_1_2_V5_HYBRID"
                if goal_slots > 0
                else "PHASE_2_V5_TRIPLE_FRONT_ATTACK"
            )
            directive = (
                f"[{phase}] Balanced 3-front attack: Williams CAPP/#SAT={front_slots['WILLIAMS_CAPP']}, "
                f"MCSP/Magnification={front_slots['MCSP_MAGNIFICATION']}, "
                f"Algebraic VP/Z-PIT={front_slots['ALGEBRAIC_VP_VNP']} (focus={self.active_focus_front})."
            )
            self._save()
            return V5WavePlan(
                wave=int(wave_idx),
                phase=phase,
                goal_leaf_slots=goal_slots,
                front_slots=front_slots,
                adversary_front=adv_front,
                unparked_nodes=unparked,
                strategy_directive=directive,
            )

    def record_attempt_outcome(
        self,
        wave: int,
        hyp: Any,
        verdict: str,
        wb_res: Any,
        goal_tree: Any = None,
        reason: str = "",
    ) -> dict[str, Any]:
        with self._lock:
            track = str(getattr(hyp, "track", "") or "").upper()
            if "WILLIAMS" in track or "CAPP" in track:
                front = "WILLIAMS_CAPP"
            elif "MCSP" in track:
                front = "MCSP_MAGNIFICATION"
            elif "ALGEBRAIC" in track or "VP" in track:
                front = "ALGEBRAIC_VP_VNP"
            else:
                conv = str(getattr(hyp, "convention_id", "") or "").upper()
                gid = str(getattr(hyp, "goal_node_id", "") or "").upper()
                if "WILLIAMS" in conv or gid.startswith("V5_F1"):
                    front = "WILLIAMS_CAPP"
                elif "RAZBOROV_RUDICH" in conv or gid.startswith("V5_F2"):
                    front = "MCSP_MAGNIFICATION"
                elif "VALIANT_VP_VS_VNP" in conv or gid.startswith("V5_F3"):
                    front = "ALGEBRAIC_VP_VNP"
                else:
                    front = self.active_focus_front

            improved = False
            if verdict == "HYPOTHESIS_CONFIRMED":
                self.confirmed_counts[front] = self.confirmed_counts.get(front, 0) + 1
                self.waves_since_confirm[front] = 0
                mv = getattr(wb_res, "measured_value", None)
                if isinstance(mv, (int, float)) and float(mv) > self.best_metrics.get(front, 0.0):
                    self.best_metrics[front] = float(mv)
                    improved = True
            self._save()
            return {"front": front, "improved": improved, "parked_node": None}

    def build_frontier_brief(self) -> str:
        with self._lock:
            return (
                f"[V5 TRIPLE-FRONT STRATEGIST BRIEF]: focus={self.active_focus_front}\n"
                f"  Front 1 (Williams CAPP/#SAT/Time-Space): confirmed={self.confirmed_counts['WILLIAMS_CAPP']}, best={self.best_metrics['WILLIAMS_CAPP']:.3f}\n"
                f"  Front 2 (MCSP/K^t Magnification): confirmed={self.confirmed_counts['MCSP_MAGNIFICATION']}, best={self.best_metrics['MCSP_MAGNIFICATION']:.3f}\n"
                f"  Front 3 (Algebraic VP vs VNP & Z-PIT): confirmed={self.confirmed_counts['ALGEBRAIC_VP_VNP']}, best={self.best_metrics['ALGEBRAIC_VP_VNP']:.3f}"
            )

    def summary_dict(self) -> dict[str, Any]:
        with self._lock:
            return {
                "active_focus_front": self.active_focus_front,
                "confirmed_counts": dict(self.confirmed_counts),
                "best_metrics": dict(self.best_metrics),
            }
