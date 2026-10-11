"""
src/reinmann/telemetry/metrics.py — Real-time Telemetry, Observability & Structured Auditing

Provides deterministic counters, turn-by-turn structured JSON logging, and
human/auditor-readable progress report generation for REINMANN research episodes.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("reinmann.telemetry")


@dataclass
class EpisodeMetrics:
    """Aggregated quantitative indicators for an episode."""
    episode_id: str
    verified_nodes_count: int = 0
    firewall_rejections_count: int = 0
    schema_violations_count: int = 0
    tool_executions_count: int = 0
    tool_failures_count: int = 0
    total_tokens: int = 0
    total_duration_ms: float = 0.0
    turns_completed: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @property
    def firewall_rejection_rate(self) -> float:
        total = self.verified_nodes_count + self.firewall_rejections_count
        return (self.firewall_rejections_count / total) if total > 0 else 0.0

    @property
    def tool_success_rate(self) -> float:
        return ((self.tool_executions_count - self.tool_failures_count) / self.tool_executions_count) if self.tool_executions_count > 0 else 1.0


@dataclass
class TelemetryEvent:
    """Single structured telemetry event entry."""
    timestamp: str
    episode_id: str
    turn_index: int
    role: str
    event_type: str
    status: str
    tokens: int = 0
    duration_ms: float = 0.0
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class TelemetryCollector:
    """In-memory and file-backed telemetry recorder for REINMANN episodes."""

    def __init__(self, log_dir: Optional[Path] = None) -> None:
        self.log_dir = log_dir or (Path(__file__).resolve().parents[3] / "reports" / "telemetry")
        self.log_dir.mkdir(parents=True, exist_ok=True)
        self._metrics: dict[str, EpisodeMetrics] = {}
        self._events: dict[str, list[TelemetryEvent]] = {}
        self._verified_nodes: dict[str, list[dict[str, Any]]] = {}
        self._rejections: dict[str, list[dict[str, Any]]] = {}

    def _get_or_create_metrics(self, episode_id: str) -> EpisodeMetrics:
        if episode_id not in self._metrics:
            self._metrics[episode_id] = EpisodeMetrics(episode_id=episode_id)
            self._events[episode_id] = []
            self._verified_nodes[episode_id] = []
            self._rejections[episode_id] = []
        return self._metrics[episode_id]

    def record_turn_event(
        self,
        episode_id: str,
        turn_index: int,
        role: str,
        event_type: str,
        status: str,
        tokens: int = 0,
        duration_ms: float = 0.0,
        details: Optional[dict[str, Any]] = None,
    ) -> TelemetryEvent:
        """Records a generic turn event and updates cumulative metrics."""
        m = self._get_or_create_metrics(episode_id)
        m.total_tokens += tokens
        m.total_duration_ms += duration_ms
        if turn_index > m.turns_completed:
            m.turns_completed = turn_index

        event = TelemetryEvent(
            timestamp=datetime.now(timezone.utc).isoformat(),
            episode_id=episode_id,
            turn_index=turn_index,
            role=role,
            event_type=event_type,
            status=status,
            tokens=tokens,
            duration_ms=duration_ms,
            details=details or {},
        )
        self._events[episode_id].append(event)
        return event

    def record_verified_node(
        self,
        episode_id: str,
        node_id: str,
        statement: str,
        scope: str,
        verifier: str,
        certificate_hash: str = "",
    ) -> None:
        """Increments verified node counter and stores certificate binding record."""
        m = self._get_or_create_metrics(episode_id)
        m.verified_nodes_count += 1
        record = {
            "node_id": node_id,
            "statement": statement,
            "scope": scope,
            "verifier": verifier,
            "certificate_hash": certificate_hash,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        self._verified_nodes[episode_id].append(record)

    def record_firewall_rejection(
        self,
        episode_id: str,
        claim_id: str,
        violation_type: str,
        statement: str,
        reason: str = "",
    ) -> None:
        """Increments firewall rejections counter and logs violation context."""
        m = self._get_or_create_metrics(episode_id)
        m.firewall_rejections_count += 1
        self._rejections[episode_id].append({
            "claim_id": claim_id,
            "kind": "FIREWALL",
            "violation_type": violation_type,
            "statement": statement,
            "reason": reason,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

    def record_schema_violation(
        self,
        episode_id: str,
        error_message: str,
        raw_snippet: str = "",
    ) -> None:
        """Increments schema violations counter and records error snippet."""
        m = self._get_or_create_metrics(episode_id)
        m.schema_violations_count += 1
        self._rejections[episode_id].append({
            "kind": "SCHEMA",
            "error": error_message,
            "raw_snippet": raw_snippet[:300],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        })

    def record_tool_execution(
        self,
        episode_id: str,
        engine: str,
        task: str,
        success: bool,
        duration_ms: float = 0.0,
        error_message: Optional[str] = None,
    ) -> None:
        """Tracks tool executions and failure counts."""
        m = self._get_or_create_metrics(episode_id)
        m.tool_executions_count += 1
        if not success:
            m.tool_failures_count += 1
            self._rejections[episode_id].append({
                "kind": "TOOL",
                "engine": engine,
                "task": task,
                "error": error_message or "Tool execution failed",
                "timestamp": datetime.now(timezone.utc).isoformat(),
            })

    def get_metrics(self, episode_id: str) -> EpisodeMetrics:
        """Returns metrics for a given episode."""
        return self._get_or_create_metrics(episode_id)

    def get_global_summary(self) -> dict[str, Any]:
        """Returns aggregated telemetry metrics across all observed episodes."""
        total_episodes = len(self._metrics)
        total_verified = sum(m.verified_nodes_count for m in self._metrics.values())
        total_fw_rejections = sum(m.firewall_rejections_count for m in self._metrics.values())
        total_schema_violations = sum(m.schema_violations_count for m in self._metrics.values())
        total_tool_runs = sum(m.tool_executions_count for m in self._metrics.values())
        total_tokens = sum(m.total_tokens for m in self._metrics.values())

        return {
            "total_episodes": total_episodes,
            "total_verified_nodes": total_verified,
            "total_firewall_rejections": total_fw_rejections,
            "total_schema_violations": total_schema_violations,
            "total_tool_executions": total_tool_runs,
            "total_tokens_consumed": total_tokens,
        }

    def export_events_jsonl(self, episode_id: str, output_path: Optional[Path] = None) -> Path:
        """Exports all recorded telemetry events for an episode to a JSON Lines file."""
        events = self._events.get(episode_id, [])
        path = output_path or (self.log_dir / f"telemetry_{episode_id}.jsonl")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8") as f:
            for ev in events:
                f.write(json.dumps(ev.to_dict(), ensure_ascii=False) + "\n")
        return path

    def generate_markdown_report(
        self,
        episode_id: str,
        target_hypothesis: str,
        outcome: str = "COMPLETED",
    ) -> str:
        """Generates a comprehensive markdown observability and audit report."""
        m = self.get_metrics(episode_id)
        verified_nodes = self._verified_nodes.get(episode_id, [])
        rejections = self._rejections.get(episode_id, [])

        lines: list[str] = []
        from reinmann.utils.number_formatter import fmt_duration, fmt_int, fmt_pct
        lines.append(f"# REINMANN Research Episode Report — `{episode_id}`\n")
        lines.append(f"- **Target Hypothesis**: {target_hypothesis}")
        lines.append(f"- **Outcome**: `{outcome}`")
        lines.append(f"- **Turns Completed**: {m.turns_completed}")
        lines.append(f"- **Total Tokens Consumed**: {fmt_int(m.total_tokens)}")
        lines.append(f"- **Total Duration**: {fmt_duration(m.total_duration_ms / 1000.0)}\n")

        lines.append("## 1. Quantitative Telemetry Metrics\n")
        lines.append("| Metric | Count | Rate |")
        lines.append("|---|---|---|")
        # GLM audit R16: '100% Sound' SABİT iddiası kaldırıldı — yalnız sayı.
        lines.append(f"| **Verified Proof DAG Nodes** | {fmt_int(m.verified_nodes_count)} | — |")
        lines.append(f"| **Firewall Interceptions** | {fmt_int(m.firewall_rejections_count)} | {fmt_pct(m.firewall_rejection_rate, 1)}% |")
        lines.append(f"| **Schema Violations** | {fmt_int(m.schema_violations_count)} | — |")
        lines.append(f"| **Tool / CAS Executions** | {fmt_int(m.tool_executions_count)} | {fmt_pct(m.tool_success_rate, 1)}% success |")
        lines.append(f"| **Tool / CAS Failures** | {fmt_int(m.tool_failures_count)} | — |\n")

        lines.append("## 2. Promoted Proof DAG Theorems\n")
        if verified_nodes:
            lines.append("| Node ID | Scope | Verifier | Statement |")
            lines.append("|---|---|---|---|")
            for node in verified_nodes:
                stmt_short = node['statement'][:70] + ("..." if len(node['statement']) > 70 else "")
                lines.append(f"| `{node['node_id']}` | `{node['scope']}` | `{node['verifier']}` | {stmt_short} |")
        else:
            lines.append("_No claims promoted to Proof DAG during this episode._")
        lines.append("")

        lines.append("## 3. Negative Epistemic Events & Obstacles\n")
        if rejections:
            lines.append("| Kind | Detail / Error | Statement Excerpt |")
            lines.append("|---|---|---|")
            for rej in rejections:
                k = rej.get("kind", "UNKNOWN")
                detail = rej.get("violation_type", rej.get("error", rej.get("reason", "N/A")))
                stmt = rej.get("statement", rej.get("raw_snippet", ""))[:60]
                lines.append(f"| `{k}` | `{detail}` | {stmt} |")
        else:
            lines.append("_No firewall or schema rejections recorded._")
        lines.append("")

        lines.append("## 4. Epistemic Soundness Audit\n")
        # GLM audit R16: sabit '[x]' onay kutuları VERİYE BAĞLİ hale getirildi —
        # doğrulanmamış özellikler doğrulanmış gibi sunulamaz.
        rh_hits = sum(
            1 for rej in rejections
            if "ImplicitRH" in str(rej.get("violation_type", ""))
            or "ImplicitRH" in str(rej.get("kind", ""))
        )
        rh_ok = rh_hits == 0
        lines.append(
            f"- [{'x' if rh_ok else ' '}] **No Unconditional RH Infiltration**: "
            f"{'no NC-9 rejections recorded' if rh_ok else f'{rh_hits} ImplicitRH rejection(s) recorded'} (NC-9..NC-16)."
        )
        if verified_nodes:
            unbound = [n["node_id"] for n in verified_nodes if not n.get("certificate_hash")]
            bound_ok = not unbound
            lines.append(
                f"- [{'x' if bound_ok else ' '}] **Promoted nodes cryptographically bound**: "
                f"{len(verified_nodes) - len(unbound)}/{len(verified_nodes)} carry a certificate hash"
                + ("" if bound_ok else f"; UNBOUND: {unbound}")
            )
        else:
            lines.append("- [x] **Promoted nodes cryptographically bound**: no promoted nodes this episode.")
        sorry_hits = sum(
            1 for rej in rejections if "sorry" in str(rej.get("violation_type", "")).lower()
        )
        lines.append(
            f"- [{'x' if sorry_hits == 0 else ' '}] **Zero `sorry` Tolerance**: "
            f"{'no sorry-related rejections' if sorry_hits == 0 else f'{sorry_hits} sorry rejection(s)'}"
            " (gate + schema filters)."
        )
        lines.append("")

        return "\n".join(lines)
