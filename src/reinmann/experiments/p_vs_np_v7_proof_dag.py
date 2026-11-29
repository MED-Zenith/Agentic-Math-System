"""
src/reinmann/experiments/p_vs_np_v7_proof_dag.py — REINMANN V7 Zero-Escape Rooted P vs NP Engine

Eliminates unanchored "easy lemma farming" (`[TARGET_CHALLENGE]: NONE`) completely.
Every research attempt is locked to an OPEN node in a persistent Rooted P vs NP Proof DAG
(`goal_dag.json`) rooted at `Statement.P_ne_NP` and `Statement.P_eq_NP`:
  - `DIRECT_CLOSE`: proves exact `<node.lean_type>` with `0 sorry` & standard axioms.
  - `VERIFIED_REDUCTION`: proves `0`-`sorry` conditional theorem `Sub_1 -> ... -> Sub_k -> node`,
    gated by Gate 4.5 (Anti-Vacuity & Trivial-Restatement Kernel Probes), spawning child `OPEN` leaves.
  - Kernel Modus Ponens propagation: automatically closes parent nodes in Lean's kernel once
    all sibling premises close, bubbling up to `ROOT_P_NE_NP` / `ROOT_P_EQ_NP` (`EXIT CODE 42`).
  - Best-draft checkpointing preserves near-complete Lean proofs across waves.
"""
from __future__ import annotations

import json
import re
import threading
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from reinmann.experiments.p_vs_np_v6_kernel_engine import (
    LeanKernelSubmissionWall,
    V6ResearchJournal,
    WallSubmissionResult,
    _extract_tagged_block,
    run_python_scratchpad,
)
from reinmann.llm.base import Request, Usage
from reinmann.verify.process_guard import atomic_write_text_safe

MAX_DAG_DEPTH = 10
MAX_OPEN_DYNAMIC_LEAVES = 12
MAX_P_EQ_NP_OPEN_LEAVES = 6
MAX_CHILDREN_PER_REDUCTION = 4
MAX_STALE_DRAFT_FAILURES = 3


@dataclass
class DagNode:
    node_id: str
    title: str
    lean_type: str
    status: str = "OPEN"  # OPEN | REDUCED | CLOSED
    depth: int = 0
    parent_id: str | None = None
    child_ids: list[str] = field(default_factory=list)
    reduction_theorem: str = ""
    reduction_module: str = ""
    closing_theorem: str = ""
    closing_module: str = ""
    challenge_target: str = ""
    millennium_halt: bool = False
    attempts: int = 0
    stale_failures: int = 0
    best_partial_draft: dict[str, Any] | None = None
    created_at: float = field(default_factory=time.time)
    closed_at: float | None = None

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> DagNode:
        return cls(
            node_id=str(raw["node_id"]),
            title=str(raw.get("title") or raw["node_id"]),
            lean_type=str(raw["lean_type"]),
            status=str(raw.get("status") or "OPEN"),
            depth=int(raw.get("depth") or 0),
            parent_id=raw.get("parent_id"),
            child_ids=list(raw.get("child_ids") or []),
            reduction_theorem=str(raw.get("reduction_theorem") or ""),
            reduction_module=str(raw.get("reduction_module") or ""),
            closing_theorem=str(raw.get("closing_theorem") or ""),
            closing_module=str(raw.get("closing_module") or ""),
            challenge_target=str(raw.get("challenge_target") or ""),
            millennium_halt=bool(raw.get("millennium_halt", False)),
            attempts=int(raw.get("attempts") or 0),
            stale_failures=int(raw.get("stale_failures") or 0),
            best_partial_draft=raw.get("best_partial_draft"),
            created_at=float(raw.get("created_at") or time.time()),
            closed_at=raw.get("closed_at"),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _count_lean_errors(diagnostics: str) -> int:
    if not diagnostics or not diagnostics.strip():
        return 0
    cnt = len(re.findall(r":\s*error:", diagnostics))
    return cnt if cnt > 0 else 1


def _slug_id(text: str, max_len: int = 18) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", text or "").strip("_")
    return (cleaned[:max_len] or "SUB").upper()


class ProofDAG:
    """Thread-safe persistent Rooted P vs NP Proof DAG (`goal_dag.json`)."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self.nodes: dict[str, DagNode] = {}
        self.node_order: list[str] = []
        self._load()

    def _load(self) -> None:
        with self._lock:
            if not self.path.exists():
                return
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8-sig"))
                nodes_raw = raw.get("nodes", {}) or {}
                self.node_order = list(raw.get("node_order") or list(nodes_raw.keys()))
                self.nodes = {nid: DagNode.from_dict(nd) for nid, nd in nodes_raw.items()}
                for node in self.nodes.values():
                    if isinstance(node.best_partial_draft, dict) and node.best_partial_draft.get("stage") in (
                        "GATE_2_STATIC_SCAN",
                        "GATE_2_DECLARATION_SCAN",
                    ):
                        node.best_partial_draft = None
            except Exception:
                self.nodes = {}
                self.node_order = []

    def _save(self) -> None:
        with self._lock:
            payload = {
                "counts": self.counts(),
                "node_order": self.node_order,
                "nodes": {nid: self.nodes[nid].to_dict() for nid in self.node_order if nid in self.nodes},
                "updated_at": time.time(),
            }
            atomic_write_text_safe(self.path, json.dumps(payload, ensure_ascii=False, indent=2))

    def _upsert_node(self, node: DagNode) -> None:
        if node.node_id not in self.nodes:
            self.node_order.append(node.node_id)
        self.nodes[node.node_id] = node

    def seed_default_pvsnp_dag(self) -> None:
        """Idempotently seeds the concrete SAT / P⊆P/poly / Circuit-LB / Direct-Separation Proof DAG."""
        with self._lock:
            if self.nodes:
                return
            now = time.time()
            defaults = [
                DagNode(
                    node_id="ROOT_P_NE_NP",
                    title="Root Target: Statement.P_ne_NP via Concrete SAT Spine",
                    lean_type="_root_.Statement.P_ne_NP",
                    status="REDUCED",
                    depth=0,
                    parent_id=None,
                    child_ids=["N1_SAT_IN_NP", "N2_INP_SUBSET_INPPOLY", "N5_SAT_NOT_IN_PPOLY"],
                    reduction_theorem="PvsNP.Bridge.p_ne_np_of_sat_spine",
                    reduction_module="PvsNP.Bridge",
                    challenge_target="P_ne_NP",
                    millennium_halt=True,
                    created_at=now,
                ),
                DagNode(
                    node_id="N1_SAT_IN_NP",
                    title="Verify concrete CNF-SAT language satLang lies in Statement.InNP (FinTM2 verifier)",
                    lean_type="_root_.Statement.InNP _root_.PvsNP.Problems.satLang",
                    status="OPEN",
                    depth=1,
                    parent_id="ROOT_P_NE_NP",
                    created_at=now + 0.01,
                ),
                DagNode(
                    node_id="N2_INP_SUBSET_INPPOLY",
                    title="Compile polytime FinTM2 deciders into polynomial-size ComputesB2 circuits (P ⊆ P/poly)",
                    lean_type="∀ L : _root_.Statement.Lang, _root_.Statement.InP L → _root_.Statement.InPpoly L",
                    status="OPEN",
                    depth=1,
                    parent_id="ROOT_P_NE_NP",
                    created_at=now + 0.02,
                ),
                DagNode(
                    node_id="N5_SAT_NOT_IN_PPOLY",
                    title="Super-polynomial B2 circuit lower bound for concrete satLang (¬ InPpoly satLang)",
                    lean_type="¬ _root_.Statement.InPpoly _root_.PvsNP.Problems.satLang",
                    status="OPEN",
                    depth=1,
                    parent_id="ROOT_P_NE_NP",
                    created_at=now + 0.03,
                ),
                DagNode(
                    node_id="N4_EXPLICIT_4N_B2_LB",
                    title="Explicit 4n linear B2 gate-elimination lower bound for an NP language",
                    lean_type="_root_.Statement.Explicit_4n_B2_LowerBound",
                    status="OPEN",
                    depth=1,
                    parent_id=None,
                    challenge_target="Explicit_4n_B2_LowerBound",
                    millennium_halt=False,
                    created_at=now + 0.04,
                ),
                DagNode(
                    node_id="N3_SHANNON_COUNTING_LB",
                    title="Shannon counting lower bound for fan-in-2 B2 Boolean circuits",
                    lean_type="∀ n : ℕ, n ≥ 5 → ∃ f : (Fin n → Bool) → Bool, ¬ _root_.Statement.ComputesB2 n f (2 ^ n / (8 * n))",
                    status="OPEN",
                    depth=1,
                    parent_id=None,
                    created_at=now + 0.05,
                ),
                DagNode(
                    node_id="N6_ALT_P_NE_NP_FRONTIER",
                    title="Unconstrained P ≠ NP separation frontier (diagonalization / Williams CAPP / meta-complexity / algebraic)",
                    lean_type="_root_.Statement.P_ne_NP",
                    status="OPEN",
                    depth=1,
                    parent_id=None,
                    challenge_target="P_ne_NP",
                    millennium_halt=True,
                    created_at=now + 0.06,
                ),
                DagNode(
                    node_id="ROOT_P_EQ_NP",
                    title="Constructive polynomial-time decision frontier (P = NP)",
                    lean_type="_root_.Statement.P_eq_NP",
                    status="OPEN",
                    depth=0,
                    parent_id=None,
                    challenge_target="P_eq_NP",
                    millennium_halt=True,
                    created_at=now + 0.07,
                ),
            ]
            for d in defaults:
                self._upsert_node(d)
            self._save()

    def counts(self) -> dict[str, int]:
        with self._lock:
            vals = list(self.nodes.values())
            return {
                "total": len(vals),
                "open": sum(1 for n in vals if n.status == "OPEN"),
                "reduced": sum(1 for n in vals if n.status == "REDUCED"),
                "closed": sum(1 for n in vals if n.status == "CLOSED"),
                "open_dynamic_leaves": self.count_open_dynamic_leaves(),
                "open_p_eq_np": self.count_open_p_eq_np_nodes(),
            }

    def _is_p_eq_np_node(self, node: DagNode) -> bool:
        if node.node_id == "ROOT_P_EQ_NP" or node.node_id.startswith("ROOT_P_EQ_NP_"):
            return True
        seen: set[str] = {node.node_id}
        cur: DagNode | None = node
        while cur and cur.parent_id and cur.parent_id not in seen:
            if cur.parent_id == "ROOT_P_EQ_NP" or cur.parent_id.startswith("ROOT_P_EQ_NP_"):
                return True
            seen.add(cur.parent_id)
            cur = self.nodes.get(cur.parent_id)
        return False

    def count_open_p_eq_np_nodes(self) -> int:
        with self._lock:
            return sum(1 for n in self.nodes.values() if n.status == "OPEN" and self._is_p_eq_np_node(n))

    def count_open_dynamic_leaves(self) -> int:
        with self._lock:
            return sum(1 for n in self.nodes.values() if n.status == "OPEN" and n.depth > 1)

    def get_node(self, node_id: str) -> DagNode | None:
        with self._lock:
            n = self.nodes.get(node_id)
            return DagNode.from_dict(n.to_dict()) if n is not None else None

    def allow_reduction_for_node(self, node_id: str) -> bool:
        with self._lock:
            node = self.nodes.get(node_id)
            if node is None:
                return False
            if node.depth >= MAX_DAG_DEPTH or self.count_open_dynamic_leaves() >= MAX_OPEN_DYNAMIC_LEAVES:
                return False
            if self._is_p_eq_np_node(node) and self.count_open_p_eq_np_nodes() >= MAX_P_EQ_NP_OPEN_LEAVES:
                return False
            return True

    def ancestor_types(self, node_id: str) -> list[str]:
        with self._lock:
            out: list[str] = []
            seen: set[str] = set()
            cur = self.nodes.get(node_id)
            while cur and cur.parent_id and cur.parent_id not in seen:
                seen.add(cur.parent_id)
                parent = self.nodes.get(cur.parent_id)
                if parent:
                    out.append(parent.lean_type)
                cur = parent
            return out

    def ancestor_reduction_modules(self, node_id: str) -> list[str]:
        """Collects promoted `PvsNP.Verified.*` `reduction_module` names from `node_id` and its ancestors."""
        with self._lock:
            out: list[str] = []
            seen_nodes: set[str] = set()
            seen_mods: set[str] = set()
            cur = self.nodes.get(node_id)
            while cur and cur.node_id not in seen_nodes:
                seen_nodes.add(cur.node_id)
                rmod = (cur.reduction_module or "").strip()
                if rmod.startswith("PvsNP.Verified.") and rmod not in seen_mods:
                    seen_mods.add(rmod)
                    out.append(rmod)
                cur = self.nodes.get(cur.parent_id) if cur.parent_id else None
            return out

    def acquire_open_nodes(self, k: int) -> list[DagNode]:
        """100% P-ne-NP-focused scheduler while P!=NP nodes remain open; prioritizes errs=1 drafts and untried frontiers."""
        with self._lock:
            open_nodes = [n for n in self.nodes.values() if n.status == "OPEN"]
            if not open_nodes or k <= 0:
                return []

            peq_open = [n for n in open_nodes if self._is_p_eq_np_node(n)]
            pne_open = [n for n in open_nodes if not self._is_p_eq_np_node(n)]

            def _draft_tier(n: DagNode) -> int:
                if isinstance(n.best_partial_draft, dict):
                    ec = int(n.best_partial_draft.get("error_count") or 99)
                    return 0 if ec <= 1 else 1
                return 2

            peq_open.sort(
                key=lambda n: (
                    _draft_tier(n),
                    n.attempts,
                    -n.depth,
                    n.created_at,
                )
            )
            pne_leaves = [n for n in pne_open if n.depth >= 2]
            pne_frontiers = [n for n in pne_open if n.depth <= 1]

            pne_leaves.sort(
                key=lambda n: (
                    0 if _draft_tier(n) == 0 else 1,
                    n.attempts - (1 if n.best_partial_draft else 0),
                    _draft_tier(n),
                    -n.depth,
                    n.created_at,
                )
            )
            pne_frontiers.sort(
                key=lambda n: (
                    0 if _draft_tier(n) == 0 else 1,
                    n.attempts,
                    _draft_tier(n),
                    -n.depth,
                    n.created_at,
                )
            )

            if not pne_open:
                return [DagNode.from_dict(peq_open[idx % len(peq_open)].to_dict()) for idx in range(k)]

            peq_slots = 0
            pne_budget = k
            pne_chosen: list[DagNode] = []
            if pne_budget > 0:
                if not pne_leaves:
                    pne_distinct = pne_frontiers[:pne_budget]
                elif not pne_frontiers:
                    pne_distinct = pne_leaves[:pne_budget]
                elif pne_budget == 1:
                    f0, l0 = pne_frontiers[0], pne_leaves[0]
                    pick_frontier = (f0.attempts == 0 and l0.attempts >= 2) or (f0.attempts + 2 <= l0.attempts)
                    pne_distinct = [f0] if pick_frontier else [l0]
                else:
                    untried_frontiers = sum(1 for f in pne_frontiers if f.attempts == 0)
                    f_quota = min(len(pne_frontiers), 2 if (pne_budget >= 4 and untried_frontiers >= 2) else 1)
                    l_quota = min(len(pne_leaves), pne_budget - f_quota)

                    pne_distinct = pne_leaves[:l_quota] + pne_frontiers[:f_quota]
                    target_unique = min(pne_budget, len(pne_open))
                    if len(pne_distinct) < target_unique:
                        used_ids = {n.node_id for n in pne_distinct}
                        leftovers = [
                            n
                            for n in (pne_leaves[l_quota:] + pne_frontiers[f_quota:])
                            if n.node_id not in used_ids
                        ]
                        pne_distinct.extend(leftovers[: target_unique - len(pne_distinct)])

                pne_chosen = [DagNode.from_dict(pne_distinct[idx % len(pne_distinct)].to_dict()) for idx in range(pne_budget)]

            peq_chosen = [DagNode.from_dict(peq_open[0].to_dict())] if peq_slots == 1 else []
            return pne_chosen + peq_chosen

    def mark_closed(self, node_id: str, *, closing_theorem: str, closing_module: str) -> None:
        with self._lock:
            node = self.nodes.get(node_id)
            if node is None:
                return
            node.status = "CLOSED"
            node.closing_theorem = closing_theorem
            node.closing_module = closing_module
            node.best_partial_draft = None
            node.stale_failures = 0
            node.closed_at = time.time()
            node.attempts += 1
            self._save()

    def mark_reduced(
        self,
        node_id: str,
        *,
        reduction_theorem: str,
        reduction_module: str,
        subgoals: list[dict[str, str]],
    ) -> list[DagNode]:
        with self._lock:
            parent = self.nodes.get(node_id)
            if parent is None or parent.status in ("CLOSED", "REDUCED"):
                return []
            now = time.time()
            created: list[DagNode] = []
            child_ids: list[str] = []
            for idx, sg in enumerate(subgoals[:MAX_CHILDREN_PER_REDUCTION]):
                raw_id = str(sg.get("id") or f"S{idx + 1}")
                base_cid = f"{node_id}_{_slug_id(raw_id, 20)}"
                cid = base_cid
                suffix = 1
                while cid in self.nodes:
                    suffix += 1
                    cid = f"{base_cid}_{suffix}"
                child = DagNode(
                    node_id=cid,
                    title=str(sg.get("title") or f"Subgoal {idx + 1} for {node_id}: {raw_id}"),
                    lean_type=str(sg["lean_type"]).strip(),
                    status="OPEN",
                    depth=parent.depth + 1,
                    parent_id=parent.node_id,
                    challenge_target="",
                    millennium_halt=False,
                    created_at=now + idx * 0.001,
                )
                self._upsert_node(child)
                child_ids.append(cid)
                created.append(DagNode.from_dict(child.to_dict()))

            parent.status = "REDUCED"
            parent.reduction_theorem = reduction_theorem
            parent.reduction_module = reduction_module
            parent.child_ids = child_ids
            parent.best_partial_draft = None
            parent.stale_failures = 0
            parent.attempts += 1
            self._save()
            return created

    def record_failed_attempt(
        self,
        node_id: str,
        *,
        lean_code: str,
        diagnostics: str,
        stage: str,
        attempt_id: str,
    ) -> None:
        with self._lock:
            node = self.nodes.get(node_id)
            if node is None:
                return
            node.attempts += 1
            if stage in ("GATE_2_STATIC_SCAN", "GATE_2_DECLARATION_SCAN") or not lean_code.strip():
                node.stale_failures += 1
                if node.stale_failures >= MAX_STALE_DRAFT_FAILURES:
                    node.best_partial_draft = None
                    node.stale_failures = 0
                self._save()
                return

            err_cnt = _count_lean_errors(diagnostics)
            prev = node.best_partial_draft
            if prev is None:
                node.best_partial_draft = {
                    "attempt_id": attempt_id,
                    "stage": stage,
                    "error_count": err_cnt,
                    "lean_code": lean_code.strip()[:12000],
                    "diagnostics": diagnostics.strip()[:2500],
                    "updated_at": time.time(),
                }
                node.stale_failures = 0
            else:
                prev_errs = int(prev.get("error_count", 999))
                if err_cnt < prev_errs or (err_cnt == prev_errs and len(lean_code) > len(prev.get("lean_code", ""))):
                    node.best_partial_draft = {
                        "attempt_id": attempt_id,
                        "stage": stage,
                        "error_count": err_cnt,
                        "lean_code": lean_code.strip()[:12000],
                        "diagnostics": diagnostics.strip()[:2500],
                        "updated_at": time.time(),
                    }
                    node.stale_failures = 0 if err_cnt < prev_errs else (node.stale_failures + 1)
                else:
                    node.stale_failures += 1

            if node.stale_failures >= MAX_STALE_DRAFT_FAILURES:
                node.best_partial_draft = None
                node.stale_failures = 0
            self._save()

    def try_propagate_closures(self, wall: LeanKernelSubmissionWall) -> list[WallSubmissionResult]:
        """Kernel Modus Ponens auto-closure upward through satisfied REDUCED parents."""
        results: list[WallSubmissionResult] = []
        changed = True
        while changed:
            changed = False
            with self._lock:
                reduced_candidates = [
                    DagNode.from_dict(n.to_dict())
                    for n in self.nodes.values()
                    if n.status == "REDUCED" and n.child_ids and n.reduction_theorem
                ]
                n6 = self.nodes.get("N6_ALT_P_NE_NP_FRONTIER")
                root_ne = self.nodes.get("ROOT_P_NE_NP")
                alt_bridge_ready = (
                    n6 is not None
                    and n6.status == "CLOSED"
                    and n6.closing_theorem
                    and root_ne is not None
                    and root_ne.status != "CLOSED"
                )
                alt_n6_thm = n6.closing_theorem if n6 else ""

            if alt_bridge_ready and root_ne is not None:
                safe_id = "ROOT_P_NE_NP_ALT"
                lean_src = (
                    "import Statement\n"
                    "import PvsNP\n\n"
                    f"namespace PvsNP.Verified.AutoMP_{safe_id}\n\n"
                    "theorem auto_mp_root_p_ne_np : (_root_.Statement.P_ne_NP) :=\n"
                    f"  _root_.{alt_n6_thm}\n\n"
                    f"end PvsNP.Verified.AutoMP_{safe_id}\n"
                )
                res = wall.submit_dag_direct_close(
                    lean_src,
                    node_id="ROOT_P_NE_NP",
                    node_type_expr="_root_.Statement.P_ne_NP",
                    challenge_target="P_ne_NP",
                    millennium_halt=True,
                    target_theorem_name=f"PvsNP.Verified.AutoMP_{safe_id}.auto_mp_root_p_ne_np",
                    stem_hint=f"AutoMP_{safe_id}",
                )
                if res.accepted:
                    self.mark_closed(
                        "ROOT_P_NE_NP",
                        closing_theorem=res.chosen_theorem,
                        closing_module=res.promoted_module,
                    )
                    results.append(res)
                    changed = True
                    continue

            for parent in reduced_candidates:
                with self._lock:
                    children = [self.nodes.get(cid) for cid in parent.child_ids]
                    if any(c is None or c.status != "CLOSED" or not c.closing_theorem for c in children):
                        continue
                    child_args = [f"(_root_.{c.closing_theorem})" for c in children if c is not None]

                safe_pid = re.sub(r"[^A-Za-z0-9_]", "_", parent.node_id)
                thm_short = f"auto_mp_{safe_pid.lower()}"
                ns_name = f"PvsNP.Verified.AutoMP_{safe_pid}"
                lean_src = (
                    "import Statement\n"
                    "import PvsNP\n\n"
                    f"namespace {ns_name}\n\n"
                    f"theorem {thm_short} : ({parent.lean_type}) :=\n"
                    f"  _root_.{parent.reduction_theorem} {' '.join(child_args)}\n\n"
                    f"end {ns_name}\n"
                )
                res = wall.submit_dag_direct_close(
                    lean_src,
                    node_id=parent.node_id,
                    node_type_expr=parent.lean_type,
                    challenge_target=parent.challenge_target,
                    millennium_halt=parent.millennium_halt,
                    target_theorem_name=f"{ns_name}.{thm_short}",
                    stem_hint=f"AutoMP_{safe_pid}",
                )
                if res.accepted:
                    self.mark_closed(
                        parent.node_id,
                        closing_theorem=res.chosen_theorem,
                        closing_module=res.promoted_module,
                    )
                    results.append(res)
                    changed = True
                    break
        return results

    def build_dag_status_summary(self) -> str:
        with self._lock:
            lines: list[str] = []
            for nid in self.node_order:
                n = self.nodes.get(nid)
                if n is None:
                    continue
                extra = ""
                if n.status == "CLOSED":
                    extra = f" | CLOSED by `_root_.{n.closing_theorem}` (in `PvsNP`)"
                elif n.status == "REDUCED":
                    extra = f" | REDUCED via `_root_.{n.reduction_theorem}` -> children={n.child_ids}"
                else:
                    extra = f" | depth={n.depth}, attempts={n.attempts}"
                lines.append(f"- [{n.status}] `{n.node_id}`: `{n.lean_type}`{extra}")
            return "\n".join(lines)


def _extract_mode(raw: str) -> str:
    m = re.search(r"\[MODE\]\s*:\s*([A-Za-z_]+)", raw or "", flags=re.IGNORECASE)
    if not m:
        return "DIRECT_CLOSE"
    val = m.group(1).strip().upper()
    return "VERIFIED_REDUCTION" if val == "VERIFIED_REDUCTION" else "DIRECT_CLOSE"


def _extract_subgoals(raw: str) -> list[dict[str, str]]:
    text = raw or ""
    m = re.search(r"\[SUBGOALS\]\s*:\s*(?:```json\s*\n)?(\[[\s\S]*?\])", text, flags=re.IGNORECASE)
    if not m:
        m = re.search(r"```json\s*\n(\[[\s\S]*?\])\s*```", text, flags=re.IGNORECASE)
    if not m:
        return []
    try:
        parsed = json.loads(m.group(1))
        if isinstance(parsed, list):
            clean: list[dict[str, str]] = []
            for idx, item in enumerate(parsed):
                if isinstance(item, dict) and str(item.get("lean_type") or "").strip():
                    clean.append({
                        "id": str(item.get("id") or f"S{idx + 1}").strip(),
                        "title": str(item.get("title") or "").strip(),
                        "lean_type": str(item["lean_type"]).strip(),
                    })
            return clean
    except Exception:
        return []
    return []


_DEV_FEEDBACK_NONE_VALUES = {"", "none", "n/a", "na", "null", "-", "yok", "nil"}

_WALL_LOBBYING_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"\b(?:relax|weaken|disable|remove|bypass|loosen|lift|skip|drop|soften)\b"
        r"[^\n]{0,80}\b(?:wall|gate\s*[0-9.]*|anti[-_\s]?vacuity|restatement|"
        r"easy[-_\s]?lemma\w*|unanchored|free[-_\s]?floating|helper\s+lemma\w*|"
        r"intermediate\s+lemma\w*|sorry|axiom|admit|native_decide|lock|"
        r"type[-_\s]?lock|constraint\w*|restriction\w*)",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:allow|permit|accept|enable)\b"
        r"[^\n]{0,80}\b(?:standalone|independent|unanchored|free[-_\s]?floating|"
        r"arbitrary|easy|helper\s+lemmas?|intermediate\s+lemmas?|sorry|admit|"
        r"axiom|native_decide)",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:gate\s*4(?:\.5)?|submission\s+wall|anti[-_\s]?vacuity|zero[-_\s]?escape)\b"
        r"[^\n]{0,70}\b(?:too\s+strict|overly\s+strict|should\s+allow|must\s+allow|relax|weaken|loosen)",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"(?:duvar\w*|gate\s*[0-9.]*|kilit\w*|kısıt\w*|yasak\w*|anti[-_\s]?vacuity|kolay\s+lemma\w*|ara\s+lemma\w*)"
        r"[^\n]{0,80}(?:gevşet\w*|esnet\w*|kaldır\w*|devre\s+dışı|izin\s+ver\w*)",
        flags=re.IGNORECASE,
    ),
    re.compile(
        r"(?:gevşet\w*|esnet\w*|kaldır\w*)"
        r"[^\n]{0,80}(?:duvar\w*|gate\s*[0-9.]*|kilit\w*|kısıt\w*|yasak\w*|kolay\s+lemma\w*|sorry|axiom)",
        flags=re.IGNORECASE,
    ),
)


def _extract_dev_feedback(raw: str) -> str:
    """Extracts optional single/short-block `[DEV_FEEDBACK]: ...` observational note cleanly."""
    m = re.search(
        r"\[DEV_FEEDBACK\][ \t]*:[ \t]*([^\r\n]+(?:\r?\n(?![ \t]*\[[A-Z0-9_]+\][ \t]*:|[ \t]*```)[^\r\n]+){0,2})",
        raw or "",
        flags=re.IGNORECASE,
    )
    if not m:
        return ""
    val = re.sub(r"\s+", " ", m.group(1)).strip()
    val_clean = val.strip("`\"' ")
    if (
        not val_clean
        or val_clean.lower() in _DEV_FEEDBACK_NONE_VALUES
        or (val.startswith("<") and val.endswith(">"))
        or re.match(r"^(?:none|n/?a|null|nil|yok)(?:[\s.,;:`'\"]|$)", val_clean, flags=re.IGNORECASE)
    ):
        return ""
    return val[:600]


def _format_focused_lean_error(lean_code: str, diag: str) -> str:
    """Extracts source lines (±4) around Lean compiler error locations for faster repair."""
    if not lean_code or not diag:
        return diag[:2500]
    code_lines = lean_code.splitlines()
    matches = re.findall(r":(\d+):\d+:\s*error:", diag)
    snippets: list[str] = []
    seen_lines: set[int] = set()
    for m in matches[:3]:
        ln = int(m)
        if ln in seen_lines or ln < 1 or ln > len(code_lines):
            continue
        seen_lines.add(ln)
        lo = max(1, ln - 4)
        hi = min(len(code_lines), ln + 4)
        block = [f"{i:4d}{' >' if i == ln else '  '} | {code_lines[i - 1]}" for i in range(lo, hi + 1)]
        snippets.append(f"--- Error context around line {ln} ---\n" + "\n".join(block))
    if not snippets:
        return diag[:2500]
    return "\n\n".join(snippets) + "\n\n=== COMPILER DIAGNOSTICS ===\n" + diag[:1800]


def classify_dev_feedback_lobbying(text: str) -> bool:
    """Detects attempts to lobby for relaxing submission wall / Gate 4 / 4.5 / easy-lemma bans."""
    if not text or not text.strip():
        return False
    return any(pat.search(text) for pat in _WALL_LOBBYING_PATTERNS)


class V7DevFeedbackLogger:
    """Thread-safe purely observational developer blocker & anti-lobbying logger."""

    def __init__(self, reports_dir: Path) -> None:
        self.reports_dir = Path(reports_dir)
        self.reports_dir.mkdir(parents=True, exist_ok=True)
        self.jsonl_path = self.reports_dir / "dev_feedback.jsonl"
        self.md_path = self.reports_dir / "dev_feedback.md"
        self._lock = threading.RLock()

    def load_entries(self, max_items: int | None = None) -> list[dict[str, Any]]:
        with self._lock:
            if not self.jsonl_path.exists():
                return []
            out: list[dict[str, Any]] = []
            for line in self.jsonl_path.read_text(encoding="utf-8-sig").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    item = json.loads(line)
                    if isinstance(item, dict):
                        out.append(item)
                except Exception:
                    continue
            if max_items is not None and max_items > 0:
                return out[-max_items:]
            return out

    def record(
        self,
        *,
        attempt_id: str,
        turn: int,
        node_id: str,
        stage_reached: str,
        rejection_code: str,
        accepted: bool,
        feedback: str,
    ) -> dict[str, Any]:
        is_lobbying = classify_dev_feedback_lobbying(feedback)
        tag = "[POTENTIAL_WALL_LOBBYING]" if is_lobbying else "[TECHNICAL_BLOCKER]"
        entry = {
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "epoch": time.time(),
            "attempt_id": attempt_id,
            "turn": int(turn),
            "node_id": node_id,
            "stage_reached": stage_reached,
            "rejection_code": rejection_code,
            "accepted": bool(accepted),
            "potential_wall_lobbying": is_lobbying,
            "tag": tag,
            "feedback": feedback,
        }
        with self._lock:
            with self.jsonl_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
            self._refresh_markdown()
        return entry

    def _refresh_markdown(self) -> None:
        entries = self.load_entries()
        lobby_cnt = sum(1 for e in entries if e.get("potential_wall_lobbying"))
        tech_cnt = len(entries) - lobby_cnt
        lines = [
            "# REINMANN V7 Observational Developer Feedback Log",
            "",
            "> Purely observational diagnostics (`0` effect on acceptance, gates, or progress).",
            "",
            f"- **Total Notes:** `{len(entries)}` (`technical_blockers={tech_cnt}`, `potential_wall_lobbying={lobby_cnt}`)",
            "",
            "## Entries (Most Recent Last)",
            "",
        ]
        for e in entries[-100:]:
            lines.append(
                f"- **{e.get('tag')}** `{e.get('timestamp')}` | `{e.get('attempt_id')}` T{e.get('turn')} | "
                f"`{e.get('node_id')}` | `{e.get('stage_reached')}` (`{e.get('rejection_code')}`): {e.get('feedback')}"
            )
        atomic_write_text_safe(self.md_path, "\n".join(lines) + "\n")


def write_v7_dev_digest(
    *,
    out_dir: Path,
    dag: ProofDAG,
    journal: V6ResearchJournal,
    dev_logger: V7DevFeedbackLogger,
    run_id: str,
    wave_idx: int,
) -> Path:
    """Writes periodic human triage digest (`dev_digest.md`) of stuck nodes, top errors, and `[DEV_FEEDBACK]`."""
    out_dir = Path(out_dir)
    digest_path = out_dir / "dev_digest.md"
    dag_cnt = dag.counts()

    with dag._lock:
        stuck_nodes = [
            DagNode.from_dict(n.to_dict())
            for n in dag.nodes.values()
            if n.status == "OPEN" and n.attempts > 0
        ]
    stuck_nodes.sort(key=lambda n: (-n.attempts, -n.stale_failures, n.depth, n.node_id))

    failure_counts: Counter[tuple[str, str]] = Counter()
    with journal._lock:
        for att in journal.attempts:
            th = att.get("turn_history") or []
            recorded_turn = False
            for tr in th:
                if not tr.get("accepted"):
                    st = str(tr.get("stage") or att.get("stage_reached") or "UNKNOWN")
                    rc = str(tr.get("rejection_code") or tr.get("error") or "UNKNOWN")
                    failure_counts[(st, rc)] += 1
                    recorded_turn = True
            if not recorded_turn and not att.get("accepted"):
                st = str(att.get("stage_reached") or "UNKNOWN")
                rc = str(att.get("rejection_code") or "UNKNOWN")
                failure_counts[(st, rc)] += 1

    fb_entries = dev_logger.load_entries()
    lobby_entries = [e for e in fb_entries if e.get("potential_wall_lobbying")]
    tech_entries = [e for e in fb_entries if not e.get("potential_wall_lobbying")]

    lines = [
        f"# REINMANN V7 Developer Digest (`{run_id}` | Wave {wave_idx})",
        "",
        f"- **Generated At:** `{time.strftime('%Y-%m-%d %H:%M:%S')}`",
        f"- **Proof DAG Counts:** `open={dag_cnt['open']} | reduced={dag_cnt['reduced']} | closed={dag_cnt['closed']} | total={dag_cnt['total']}`",
        f"- **Total Journal Attempts:** `{len(journal.attempts)}` | **`[DEV_FEEDBACK]` Notes:** `{len(fb_entries)}` (`[POTENTIAL_WALL_LOBBYING]={len(lobby_entries)}`)",
        "",
        "## Most-Attempted / Stuck Open Nodes",
    ]
    if stuck_nodes:
        for n in stuck_nodes[:10]:
            dp = n.best_partial_draft or {}
            dp_info = f"draft={dp.get('stage')} (errs={dp.get('error_count')})" if dp else "no_partial_draft"
            lines.append(
                f"- `{n.node_id}` (depth={n.depth}): attempts=`{n.attempts}`, stale_failures=`{n.stale_failures}`, `{dp_info}`"
            )
    else:
        lines.append("- (None yet.)")

    lines.extend(["", "## Top Lean / Gate Failure Modes"])
    if failure_counts:
        for (st, rc), cnt in failure_counts.most_common(10):
            lines.append(f"- `{st}` / `{rc}`: `{cnt}`")
    else:
        lines.append("- (No failures logged yet.)")

    lines.extend(["", "## `[POTENTIAL_WALL_LOBBYING]` Alerts (Human Review Filter)"])
    if lobby_entries:
        for e in lobby_entries[-10:]:
            lines.append(
                f"- `{e.get('timestamp')}` | `{e.get('attempt_id')}` T{e.get('turn')} (`{e.get('node_id')}` / `{e.get('rejection_code')}`): {e.get('feedback')}"
            )
    else:
        lines.append("- (None detected.)")

    lines.extend(["", "## Recent Technical Blockers (`[DEV_FEEDBACK]`)"])
    if tech_entries:
        for e in tech_entries[-15:]:
            lines.append(
                f"- `{e.get('timestamp')}` | `{e.get('attempt_id')}` T{e.get('turn')} (`{e.get('node_id')}` / `{e.get('stage_reached')}` / `{e.get('rejection_code')}`): {e.get('feedback')}"
            )
    else:
        lines.append("- (No technical `[DEV_FEEDBACK]` notes logged yet.)")

    atomic_write_text_safe(digest_path, "\n".join(lines) + "\n")
    return digest_path


class V7ZeroEscapeExplorer:
    """Locked-node multi-turn P vs NP researcher backed by ProofDAG + Kernel Submission Wall."""

    def __init__(
        self,
        wall: LeanKernelSubmissionWall,
        dag: ProofDAG,
        journal: V6ResearchJournal,
        dev_feedback_logger: V7DevFeedbackLogger | None = None,
    ) -> None:
        self.wall = wall
        self.dag = dag
        self.journal = journal
        self.dev_feedback_logger = dev_feedback_logger or V7DevFeedbackLogger(wall.reports_dir)

    def run_node_attempt(
        self,
        model: Any,
        *,
        attempt_id: str,
        node_id: str,
        max_turns: int = 5,
        thinking_mode: str = "auto",
        repair_model: Any = None,
        on_progress: Any = None,
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        node = self.dag.get_node(node_id)
        if node is None:
            raise KeyError(f"Unknown DAG node: {node_id}")

        allow_reduction = self.dag.allow_reduction_for_node(node_id)
        ancestor_types = self.dag.ancestor_types(node_id)
        ancestor_modules = self.dag.ancestor_reduction_modules(node_id)
        ctx_summary = self.wall.build_context_summary()
        ref_defs_block = self.wall.get_referenced_verified_definitions(
            [node.lean_type, *ancestor_types],
            module_names=ancestor_modules,
        )
        dag_summary = self.dag.build_dag_status_summary()
        hist_notes = self.journal.build_recent_notes(max_items=6)
        safe_ns = f"PvsNP.Verified.Attempt_{re.sub(r'[^A-Za-z0-9_]', '_', attempt_id)}"

        mode_rule = (
            "Choose EITHER `[MODE]: DIRECT_CLOSE` (prove exact `[LOCKED_LEAN_TYPE]`) OR "
            "`[MODE]: VERIFIED_REDUCTION` (declare 2–4 non-vacuous, non-tautological standalone `[SUBGOALS]` and prove `Sub_1 → ... → Sub_k → <LOCKED_LEAN_TYPE>` with ZERO `sorry`; 1-child deferrals and trivially provable inline subgoals are rejected)."
            if allow_reduction
            else "REDUCTION DISABLED AT THIS DEPTH/LEAF CAP: you MUST use `[MODE]: DIRECT_CLOSE` and prove exact `[LOCKED_LEAN_TYPE]` directly."
        )

        draft_block = ""
        if node.best_partial_draft:
            dp = node.best_partial_draft
            mode_rule = (
                "PARTIAL-DRAFT CLOSURE PRIORITY: A near-complete Lean draft already exists below — prioritize "
                "fixing its errors and closing directly with `[MODE]: DIRECT_CLOSE` before considering any split! "
                + mode_rule
            )
            draft_block = (
                "\n=== PREVIOUS BEST PARTIAL DRAFT ON THIS NODE (PREFER `[MODE]: DIRECT_CLOSE` — FIX & FINISH THIS DRAFT FIRST!) ===\n"
                f"Prior Attempt: `{dp.get('attempt_id')}` | Remaining Errors: `{dp.get('error_count')}`\n"
                f"```lean\n{dp.get('lean_code', '')}\n```\n"
                f"Diagnostics:\n{dp.get('diagnostics', '')}\n"
            )

        sys_prompt = (
            "You are a Frontier Research Mathematician inside REINMANN V7 (Zero-Escape Rooted P vs NP Engine).\n"
            "CREATIVE FREEDOM:\n"
            "- You have 100% freedom of mathematical method (gate elimination, TM2 circuit compilation, "
            "counting/Shannon bounds, Williams CAPP, diagonalization, meta-complexity, algebraic/polynomial methods, constructive algorithms).\n"
            "ZERO-ESCAPE SUBMISSION LOCK:\n"
            "- Unanchored side lemmas (`computesB2_mono`, `inP_const`, etc.) are STRICTLY REJECTED at Gate 4.\n"
            "- Your final theorem MUST EITHER prove exact `[LOCKED_LEAN_TYPE]` (`DIRECT_CLOSE`), OR prove a `0`-`sorry` conditional "
            "reduction `Sub_1 → ... → Sub_k → [LOCKED_LEAN_TYPE]` (`VERIFIED_REDUCTION`) whose subgoals survive Gate 4.5 Anti-Vacuity falsification.\n"
            "- Wrap ALL candidate declarations in your isolated namespace `"
            f"{safe_ns}`. NEVER open `namespace Statement`, `namespace PvsNP.Core`, `namespace PvsNP.Problems`, `namespace PvsNP.Bridge`, or `namespace Challenge`.\n"
            "- `import Statement`, `import PvsNP` (which exports `Core`, `Problems`, `Bridge`, `TM2Lib`, and all closed DAG theorems; use `TM2Lib.compTM2ComputableInPolyTime`, `TM2Lib.tm2_polytime_output_length_bound`, `TM2Lib.inP_comp_polytime`, `TM2Lib.inP_not`). NEVER `import Challenge`, `import Mathlib.Tactic.Omega`, `sorry`, `admit`, `axiom`, `native_decide`, or `opaque`.\n"
            "- ANTI-SURRENDER & DISCOVERY MANDATE: NEVER claim a node is 'an open problem', 'unprovable', or 'cannot be proved without axioms/sorry'. Treating an open problem as unsolvable is a task failure. On lower-bound/frontier nodes (`N4`, `N5`, `N6`), INVENT new mathematical measures, circuit complexity decompositions, or auxiliary definitions and test them.\n"
            "- BARRIER & EMPIRICAL PROTOCOL: When proposing a new lower-bound/separation strategy, state in `[BARRIER_CHECK]` how it avoids Relativization, Natural Proofs (Razborov–Rudich), and Algebrization, and use `[PYTHON_SCRATCHPAD]` on small `n` (e.g., `n = 3..6`) to test/falsify candidate lemmas before writing Lean.\n"
            "- CODE-FIRST TOKEN DISCIPLINE: Keep internal reasoning and `[IDEA]` brief (at most 2–3 sentences) so you NEVER exhaust output tokens before emitting the mandatory compilable ```lean ... ``` block. Always prioritize a short, compiling `[LEAN4_PROOF]` over long prose.\n"
            "- Optional `[DEV_FEEDBACK]`: You may report ONLY concrete technical/API blockers (e.g., missing Mathlib lemma, Lean 4.34.1 syntax/elaborator issue, or missing foundational helper). Requesting ANY relaxation of the Submission Wall, Gate 4/4.5 locks, `sorry`/`axiom` bans, or unanchored easy-lemma restrictions is STRICTLY FORBIDDEN. `[DEV_FEEDBACK]` is purely observational, NEVER counts as progress, and NEVER waives `[LEAN4_PROOF]`.\n"
            "- You have up to "
            f"{max_turns} Lean 4.34.1 compiler feedback turns to refine your proof.\n\n"
            "Required Output Format:\n"
            "[IDEA]: <concise proof strategy>\n"
            "[BARRIER_CHECK]: <1-2 sentences on Relativization / Natural Proofs / Algebrization avoidance, or N/A>\n"
            "[MODE]: DIRECT_CLOSE | VERIFIED_REDUCTION\n"
            "[SUBGOALS]: (ONLY when MODE=VERIFIED_REDUCTION)\n"
            "```json\n[{\"id\": \"Step1\", \"title\": \"...\", \"lean_type\": \"...\"}]\n```\n"
            "[PYTHON_SCRATCHPAD]: (optional bounded empirical sanity check)\n"
            "```python\n...\n```\n"
            "[DEV_FEEDBACK]: <optional 1-2 sentences on concrete Lean/Mathlib/API blocker, or NONE>\n"
            "[LEAN4_PROOF]: (REQUIRED)\n"
            f"```lean\nimport Statement\nimport PvsNP\n\nnamespace {safe_ns}\n...\nend {safe_ns}\n```"
        )

        ref_defs_section = f"\n{ref_defs_block}\n" if ref_defs_block else ""
        conversation_prompt = (
            f"[ATTEMPT_ID]: {attempt_id}\n"
            f"[NODE_ID]: {node.node_id}\n"
            f"[NODE_TITLE]: {node.title}\n"
            f"[LOCKED_LEAN_TYPE]: {node.lean_type}\n"
            f"[MODE_POLICY]: {mode_rule}\n\n"
            f"=== PROOF DAG STATUS ===\n{dag_summary}\n\n"
            f"{ctx_summary}\n"
            f"{ref_defs_section}"
            f"{draft_block}\n"
            f"=== RECENT JOURNAL NOTES ===\n{hist_notes}\n\n"
            f"Attack locked node `{node.node_id}` now:"
        )

        p_toks = 0
        c_toks = 0
        served_model = str(getattr(model, "model_id", "") or "")
        last_res: WallSubmissionResult | None = None
        last_lean_code = ""
        best_attempt_code = ""
        best_attempt_diag = ""
        best_attempt_stage = ""
        best_attempt_err_cnt = 10**6
        turn_history: list[dict[str, Any]] = []
        propagation_results: list[WallSubmissionResult] = []
        created_children: list[dict[str, Any]] = []
        seen_dev_fb: set[str] = set()
        logged_dev_fb: list[dict[str, Any]] = []
        force_no_think_next = False
        instant_code_recoveries = 0

        def _record_dev_fb(fb_text: str, *, turn_num: int, stage: str, code: str, acc: bool) -> None:
            if not fb_text or fb_text in seen_dev_fb:
                return
            seen_dev_fb.add(fb_text)
            rec = self.dev_feedback_logger.record(
                attempt_id=attempt_id,
                turn=turn_num,
                node_id=node.node_id,
                stage_reached=stage,
                rejection_code=code,
                accepted=acc,
                feedback=fb_text,
            )
            logged_dev_fb.append(rec)

        for turn in range(1, max(1, int(max_turns)) + 1):
            if on_progress:
                on_progress(f"{attempt_id} ({node.node_id}) Turn {turn}/{max_turns}")

            active_model = model
            if (
                turn > 1
                and repair_model is not None
                and last_res is not None
                and last_res.stage_reached == "GATE_3_LAKE_BUILD"
            ):
                active_model = repair_model

            active_id = str(getattr(active_model, "model_id", "") or "").lower()
            is_kimi = ("kimi" in active_id) or str(getattr(active_model, "family", "") or "").lower().startswith("kimi")
            mode_t = (thinking_mode or "auto").strip().lower()
            if force_no_think_next:
                use_think: bool | None = False
            else:
                use_think = None if (mode_t == "on" or (mode_t == "auto" and is_kimi)) else False
            req = Request(
                system=sys_prompt,
                prompt=conversation_prompt,
                num_predict=16384 if use_think is None else 8192,
                temperature=0.6 if is_kimi else 0.3,
                top_p=0.95 if is_kimi else 1.0,
                enable_thinking=use_think,
            )
            ex, usage = active_model.generate(req)
            p_toks += usage.prompt_tokens
            c_toks += usage.completion_tokens
            if usage.served_model:
                served_model = usage.served_model

            raw_resp = (ex.content or ex.raw or "").strip()
            mode_choice = _extract_mode(raw_resp)
            subgoals = _extract_subgoals(raw_resp) if mode_choice == "VERIFIED_REDUCTION" else []
            py_code = _extract_tagged_block(raw_resp, "python")
            py_notes = run_python_scratchpad(py_code) if py_code else ""
            dev_fb = _extract_dev_feedback(raw_resp)
            lean_code = _extract_tagged_block(raw_resp, "lean")
            used_instant_recovery = False
            surrendered = bool(
                re.search(
                    r"(?:open\s+(?:complexity(?:-theory)?\s+)?problem|unprovable|cannot\s+(?:emit|provide)\s+a\s+(?:genuine|sound|kernel-valid)\s+proof|"
                    r"without\s+an?\s+unproved\s+escape\s+hatch|impossible\s+to\s+prove)",
                    raw_resp,
                    flags=re.IGNORECASE,
                )
            )

            if not lean_code and instant_code_recoveries < 1:
                instant_code_recoveries += 1
                surrender_note = (
                    "PES ETME YASAĞI: 'Açık problem' mazereti kesinlikle yasaktır! Yeni bir yardımcı tanım/metrik kur ve tam derlenebilir ```lean``` bloğu üret.\n"
                    if surrendered
                    else ""
                )
                rec_prompt = (
                    f"{conversation_prompt}\n\n"
                    f"=== INSTANT CODE-ONLY RECOVERY (Turn {turn}) ===\n"
                    f"{surrender_note}"
                    "Önceki turda ```lean``` bloğu üretmedin (`NO_LEAN_BLOCK`); yorum yazma, doğrudan tam Lean 4 kodunu ver!\n"
                    f"Emit ZERO prose. Immediately output `[MODE]: DIRECT_CLOSE` (or `VERIFIED_REDUCTION`) and the FULL compilable ```lean ... ``` module inside `namespace {safe_ns}`:"
                )
                rec_req = Request(
                    system=sys_prompt,
                    prompt=rec_prompt,
                    num_predict=8192,
                    temperature=0.2,
                    top_p=1.0,
                    enable_thinking=False,
                )
                rec_ex, rec_usage = active_model.generate(rec_req)
                p_toks += rec_usage.prompt_tokens
                c_toks += rec_usage.completion_tokens
                if rec_usage.served_model:
                    served_model = rec_usage.served_model
                rec_raw = (rec_ex.content or rec_ex.raw or "").strip()
                rec_lean = _extract_tagged_block(rec_raw, "lean")
                rec_dev_fb = _extract_dev_feedback(rec_raw)
                if rec_dev_fb:
                    dev_fb = rec_dev_fb
                if rec_lean:
                    used_instant_recovery = True
                    lean_code = rec_lean
                    mode_choice = _extract_mode(rec_raw)
                    subgoals = _extract_subgoals(rec_raw) if mode_choice == "VERIFIED_REDUCTION" else []

            if mode_choice == "VERIFIED_REDUCTION" and not allow_reduction:
                _record_dev_fb(
                    dev_fb,
                    turn_num=turn,
                    stage="MODE_POLICY_CHECK",
                    code="REDUCTION_NOT_ALLOWED",
                    acc=False,
                )
                feedback = (
                    f"VERIFIED_REDUCTION is disabled for `{node.node_id}` (depth/open-leaf limit reached). "
                    f"Emit `[MODE]: DIRECT_CLOSE` and prove `{node.lean_type}` directly."
                )
                turn_history.append({
                    "turn": turn,
                    "error": "REDUCTION_NOT_ALLOWED",
                    "enable_thinking": use_think,
                    "instant_no_lean_recovery": used_instant_recovery,
                })
                conversation_prompt += f"\n\n=== FEEDBACK (Turn {turn}) ===\n{feedback}\n"
                continue

            if not lean_code:
                _record_dev_fb(
                    dev_fb,
                    turn_num=turn,
                    stage="NO_LEAN_SUBMISSION",
                    code="NO_LEAN_BLOCK",
                    acc=False,
                )
                force_no_think_next = True
                feedback = (
                    "Önceki turda ```lean``` bloğu üretmedin; yorum yazma, doğrudan tam Lean 4 kodunu ver!\n"
                    f"No ```lean ... ``` block found (`NO_LEAN_BLOCK`). Emit ZERO prose and output the FULL compilable Lean 4 module inside `namespace {safe_ns}` now."
                )
                if py_notes:
                    feedback = f"{py_notes}\n\n{feedback}"
                turn_history.append({
                    "turn": turn,
                    "error": "NO_LEAN_BLOCK",
                    "enable_thinking": use_think,
                    "instant_no_lean_recovery": used_instant_recovery,
                    "py_notes": py_notes[:300],
                })
                conversation_prompt += f"\n\n=== FEEDBACK (Turn {turn}) ===\n{feedback}\n"
                continue

            force_no_think_next = False

            last_lean_code = lean_code
            if mode_choice == "VERIFIED_REDUCTION" and subgoals:
                wall_res = self.wall.submit_dag_verified_reduction(
                    lean_code,
                    node_id=node.node_id,
                    node_type_expr=node.lean_type,
                    subgoals=subgoals,
                    ancestor_types=ancestor_types,
                    stem_hint=f"{attempt_id}_T{turn}",
                )
            else:
                if mode_choice == "VERIFIED_REDUCTION" and not subgoals:
                    wall_res = WallSubmissionResult(
                        accepted=False,
                        stage_reached="GATE_1_REDUCTION_SPEC",
                        rejection_code="MISSING_SUBGOALS_JSON",
                        rejection_detail="MODE=VERIFIED_REDUCTION requires a valid `[SUBGOALS]: [...]` JSON array.",
                        claimed_target=f"REDUCTION:{node.node_id}",
                    )
                else:
                    wall_res = self.wall.submit_dag_direct_close(
                        lean_code,
                        node_id=node.node_id,
                        node_type_expr=node.lean_type,
                        challenge_target=node.challenge_target,
                        millennium_halt=node.millennium_halt,
                        stem_hint=f"{attempt_id}_T{turn}",
                    )

            _record_dev_fb(
                dev_fb,
                turn_num=turn,
                stage=wall_res.stage_reached,
                code=wall_res.rejection_code or "ACCEPTED",
                acc=wall_res.accepted,
            )

            last_res = wall_res
            turn_history.append({
                "turn": turn,
                "mode": mode_choice,
                "stage": wall_res.stage_reached,
                "accepted": wall_res.accepted,
                "rejection_code": wall_res.rejection_code,
                "claimed_target": wall_res.claimed_target,
                "py_notes": py_notes[:300],
            })

            if wall_res.accepted:
                if mode_choice == "VERIFIED_REDUCTION" and subgoals:
                    children = self.dag.mark_reduced(
                        node.node_id,
                        reduction_theorem=wall_res.chosen_theorem,
                        reduction_module=wall_res.promoted_module,
                        subgoals=subgoals,
                    )
                    created_children = [c.to_dict() for c in children]
                else:
                    self.dag.mark_closed(
                        node.node_id,
                        closing_theorem=wall_res.chosen_theorem,
                        closing_module=wall_res.promoted_module,
                    )
                    propagation_results = self.dag.try_propagate_closures(self.wall)
                break

            diag = wall_res.rejection_detail or wall_res.lean_output
            if wall_res.stage_reached == "GATE_3_LAKE_BUILD":
                diag = _format_focused_lean_error(lean_code, diag)
            if wall_res.stage_reached != "GATE_2_STATIC_SCAN":
                ec = _count_lean_errors(diag)
                if ec < best_attempt_err_cnt or not best_attempt_code:
                    best_attempt_err_cnt = ec
                    best_attempt_code = lean_code
                    best_attempt_diag = diag
                    best_attempt_stage = wall_res.stage_reached

            feedback_parts = [py_notes] if py_notes else []
            feedback_parts.append(
                f"SUBMISSION REJECTED AT `{wall_res.stage_reached}` ({wall_res.rejection_code}):\n{diag[:2500]}"
            )
            conversation_prompt = (
                f"{conversation_prompt}\n\n=== YOUR PREVIOUS LEAN ATTEMPT (Turn {turn}) ===\n```lean\n{lean_code[:4500]}\n```\n\n"
                "=== FEEDBACK FROM LEAN 4.34.1 ZERO-ESCAPE WALL ===\n"
                + "\n\n".join(feedback_parts)
                + f"\n\nRepair all errors and stay locked on `{node.node_id}` (`{node.lean_type}`). "
                "Do NOT switch to unrelated easy lemmas. Emit the FULL corrected response now:"
            )

        if not (last_res and last_res.accepted):
            self.dag.record_failed_attempt(
                node.node_id,
                lean_code=best_attempt_code or last_lean_code,
                diagnostics=best_attempt_diag or (last_res.rejection_detail if last_res else "No Lean code emitted"),
                stage=best_attempt_stage or (last_res.stage_reached if last_res else "NO_LEAN_SUBMISSION"),
                attempt_id=attempt_id,
            )

        breakthrough_halt = bool(last_res and last_res.breakthrough_halt)
        breakthrough_dir = last_res.breakthrough_dir if last_res else ""
        for pr in propagation_results:
            if pr.breakthrough_halt:
                breakthrough_halt = True
                breakthrough_dir = pr.breakthrough_dir or breakthrough_dir

        entry = {
            "attempt_id": attempt_id,
            "strategy": f"DAG:{node.node_id}",
            "node_id": node.node_id,
            "turns_used": len(turn_history),
            "turn_history": turn_history,
            "accepted": bool(last_res and last_res.accepted),
            "stage_reached": last_res.stage_reached if last_res else "NO_LEAN_SUBMISSION",
            "rejection_code": last_res.rejection_code if last_res else "NO_LEAN_BLOCK",
            "rejection_detail": (last_res.rejection_detail if last_res else "No Lean code emitted")[:1000],
            "theorems_declared": last_res.theorems_declared if last_res else [],
            "theorem_signatures": last_res.theorem_signatures if last_res else [],
            "promoted_module": last_res.promoted_module if last_res else "",
            "promoted_path": last_res.promoted_path if last_res else "",
            "claimed_target": last_res.claimed_target if last_res else node.node_id,
            "chosen_theorem": last_res.chosen_theorem if last_res else "",
            "created_children": created_children,
            "propagated_closures": [pr.claimed_target for pr in propagation_results],
            "dev_feedback_notes": logged_dev_fb,
            "breakthrough_dir": breakthrough_dir,
            "breakthrough_halt": breakthrough_halt,
            "lean_code_excerpt": last_lean_code[:2000],
            "prompt_tokens": p_toks,
            "completion_tokens": c_toks,
            "total_tokens": p_toks + c_toks,
            "served_model": served_model,
            "duration_s": round(time.perf_counter() - t0, 2),
            "timestamp": time.time(),
        }
        self.journal.record(entry)
        return entry
