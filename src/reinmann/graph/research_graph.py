"""
src/reinmann/graph/research_graph.py — Directed Labeled Multi-Graph ve Katı DAG Motoru

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §1 & §5.1):
  - Directed Labeled Multi-Graph (genel hafıza).
  - İspat Alt Çizgeleri (Proof Subgraphs): Katı DAG (Strict DAG).
    Döngü tespit edildiğinde CIRCULAR_REASONING_ERROR fırlatılır.
  - Akıllı Rollback: Hatalı adımdan türeyen dal REFUTED işaretlenir ve budanır,
    sağlam kök düğüme geri çekilinir.
"""
from __future__ import annotations

import hashlib
import threading
from collections import defaultdict, deque
from typing import Any, Iterator

from .model import (CircularReasoningError, EdgeRelation, GraphEdge, GraphNode,
                    NodeKind, NodeStatus)


def compute_mathematical_signature(statement: str, definition_hash: str = "") -> str:
    """Computes deterministic SHA-256 signature for mathematical proposition and definition context."""
    normalized_stmt = " ".join(statement.strip().split())
    raw = f"{normalized_stmt}::{definition_hash}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class ResearchGraph:
    """Directed Labeled Multi-Graph hafıza motoru."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._nodes: dict[str, GraphNode] = {}
        # Multi-graph: source_id -> list of GraphEdge
        self._out_edges: dict[str, list[GraphEdge]] = defaultdict(list)
        # target_id -> list of GraphEdge
        self._in_edges: dict[str, list[GraphEdge]] = defaultdict(list)

    # -----------------------------------------------------------------------
    # Düğüm İşlemleri
    # -----------------------------------------------------------------------

    def add_node(self, node: GraphNode) -> GraphNode:
        with self._lock:
            # Otomatik imza hesapla (properties içinde yoksa)
            if "signature" not in node.properties:
                node.properties["signature"] = self.compute_signature(
                    node.statement, node.properties.get("definition_hash", "")
                )
            self._nodes[node.id] = node
            return node

    def compute_signature(self, statement: str, definition_hash: str = "") -> str:
        return compute_mathematical_signature(statement, definition_hash)

    def count_verified_with_signature(self, signature: str) -> int:
        """Returns the count of verified nodes in the proof DAG matching this signature."""
        with self._lock:
            count = 0
            for node in self._nodes.values():
                status_val = node.status.value if isinstance(node.status, NodeStatus) else str(node.status)
                if status_val in ("VERIFIED", "KNOWN_THEOREM"):
                    sig = node.properties.get("signature") or self.compute_signature(
                        node.statement, node.properties.get("definition_hash", "")
                    )
                    if sig == signature:
                        count += 1
            return count

    def get_recent_verified_signatures(self, n: int = 3) -> list[str]:
        """Returns mathematical signatures of recently verified nodes in descending chronological order."""
        with self._lock:
            verified_nodes = [
                node for node in self._nodes.values()
                if (node.status.value if isinstance(node.status, NodeStatus) else str(node.status)) in ("VERIFIED", "KNOWN_THEOREM")
            ]
            verified_nodes.sort(key=lambda x: getattr(x, "created_at", 0.0), reverse=True)
            sigs: list[str] = []
            for node in verified_nodes:
                sig = node.properties.get("signature") or self.compute_signature(
                    node.statement, node.properties.get("definition_hash", "")
                )
                if sig and sig not in sigs:
                    sigs.append(sig)
                if len(sigs) >= n:
                    break
            return sigs

    def get_node(self, node_id: str) -> GraphNode | None:
        with self._lock:
            return self._nodes.get(node_id)

    def update_node_status(self, node_id: str, status: NodeStatus | str) -> GraphNode:
        with self._lock:
            node = self._nodes.get(node_id)
            if not node:
                raise KeyError(f"Düğüm bulunamadı: {node_id}")
            node.status = status if isinstance(status, NodeStatus) else NodeStatus(status)
            return node

    def list_nodes(
        self,
        kind: NodeKind | str | None = None,
        status: NodeStatus | str | None = None,
        active_only: bool = False,
    ) -> list[GraphNode]:
        with self._lock:
            res: list[GraphNode] = []
            for n in self._nodes.values():
                if active_only and n.properties.get("is_pruned", False):
                    continue
                if kind is not None:
                    k_val = kind.value if isinstance(kind, NodeKind) else str(kind)
                    n_val = n.kind.value if isinstance(n.kind, NodeKind) else str(n.kind)
                    if k_val != n_val:
                        continue
                if status is not None:
                    s_val = status.value if isinstance(status, NodeStatus) else str(status)
                    n_s_val = n.status.value if isinstance(n.status, NodeStatus) else str(n.status)
                    if s_val != n_s_val:
                        continue
                res.append(n)
            return res

    # -----------------------------------------------------------------------
    # Kenar İşlemleri
    # -----------------------------------------------------------------------

    def add_edge(self, edge: GraphEdge, check_dag: bool = True) -> GraphEdge:
        with self._lock:
            # Düğümlerin varlığını güvenceye al
            if edge.source_id not in self._nodes:
                raise KeyError(f"Kaynak düğüm bulunamadı: {edge.source_id}")
            if edge.target_id not in self._nodes:
                raise KeyError(f"Hedef düğüm bulunamadı: {edge.target_id}")

            # İspat DAG ilişkisi ise döngü kontrolü yap
            dag_relations = {
                EdgeRelation.REQUIRES.value,
                EdgeRelation.DERIVES_FROM.value,
                EdgeRelation.APPLIES.value,
            }
            rel_str = edge.relation.value if isinstance(edge.relation, EdgeRelation) else str(edge.relation)

            if check_dag and rel_str in dag_relations:
                # Geçici olarak ekle ve döngü ara
                self._out_edges[edge.source_id].append(edge)
                self._in_edges[edge.target_id].append(edge)
                try:
                    self._check_cycle(edge.source_id, dag_relations)
                except CircularReasoningError:
                    # Geri al
                    self._out_edges[edge.source_id].remove(edge)
                    self._in_edges[edge.target_id].remove(edge)
                    raise
            else:
                self._out_edges[edge.source_id].append(edge)
                self._in_edges[edge.target_id].append(edge)

            return edge

    def get_out_edges(self, node_id: str, relation: EdgeRelation | str | None = None) -> list[GraphEdge]:
        with self._lock:
            edges = self._out_edges.get(node_id, [])
            if relation is None:
                return list(edges)
            r_val = relation.value if isinstance(relation, EdgeRelation) else str(relation)
            return [e for e in edges if (e.relation.value if isinstance(e.relation, EdgeRelation) else str(e.relation)) == r_val]

    def get_in_edges(self, node_id: str, relation: EdgeRelation | str | None = None) -> list[GraphEdge]:
        with self._lock:
            edges = self._in_edges.get(node_id, [])
            if relation is None:
                return list(edges)
            r_val = relation.value if isinstance(relation, EdgeRelation) else str(relation)
            return [e for e in edges if (e.relation.value if isinstance(e.relation, EdgeRelation) else str(e.relation)) == r_val]

    # -----------------------------------------------------------------------
    # Katı DAG ve Döngü Denetleyicisi (SYSTEM_BLUEPRINT.md §1)
    # -----------------------------------------------------------------------

    def _check_cycle(self, start_node_id: str, allowed_relations: set[str]) -> None:
        """İspat zincirinde L_n -> ... -> L_n döngüsünü tespit eder."""
        visited: set[str] = set()
        recursion_stack: list[str] = []

        def dfs(curr: str) -> None:
            visited.add(curr)
            recursion_stack.append(curr)

            for edge in self._out_edges.get(curr, []):
                rel = edge.relation.value if isinstance(edge.relation, EdgeRelation) else str(edge.relation)
                if rel in allowed_relations:
                    nxt = edge.target_id
                    if nxt in recursion_stack:
                        cycle_path = " -> ".join(recursion_stack[recursion_stack.index(nxt):] + [nxt])
                        raise CircularReasoningError(
                            f"CIRCULAR_REASONING_ERROR: İspat zincirinde döngüsel mantık tespit edildi: {cycle_path}"
                        )
                    if nxt not in visited:
                        dfs(nxt)

            recursion_stack.pop()

        dfs(start_node_id)

    # -----------------------------------------------------------------------
    # Akıllı Rollback ve Budama Mekanizması (SYSTEM_BLUEPRINT.md §5.1)
    # -----------------------------------------------------------------------

    def smart_rollback(
        self,
        failed_node_id: str,
        rollback_to_id: str,
        reason: str = "",
    ) -> dict[str, Any]:
        """
        L1 -> L2 -> L3 -> L4 -> L5 zincirinde L3->L4 çökerse:
          - L1 ve L2 sağlam kalır.
          - Sistem L2'ye rollback yapar.
          - L3, L4, L5 REFUTED olarak işaretlenir ve aktif araştırmadan budanır (is_pruned=True).
        """
        with self._lock:
            failed_node = self._nodes.get(failed_node_id)
            if not failed_node:
                raise KeyError(f"Hata düğümü bulunamadı: {failed_node_id}")
            rollback_target = self._nodes.get(rollback_to_id)
            if not rollback_target:
                raise KeyError(f"Rollback hedefi bulunamadı: {rollback_to_id}")

            # Hata düğümünü ve ondan türeyen tüm alt dalları topla (BFS/DFS)
            pruned_nodes: list[str] = []
            queue = deque([failed_node_id])
            seen = {failed_node_id}

            dag_relations = {
                EdgeRelation.REQUIRES.value,
                EdgeRelation.DERIVES_FROM.value,
                EdgeRelation.APPLIES.value,
            }

            while queue:
                curr_id = queue.popleft()
                node = self._nodes.get(curr_id)
                if node:
                    node.status = NodeStatus.REFUTED
                    node.properties["is_pruned"] = True
                    node.properties["pruned_reason"] = reason
                    node.properties["rollback_source"] = failed_node_id
                    pruned_nodes.append(curr_id)

                # Dışa giden ispat ilişkilerini takip et (bu adıma dayanan adımlar)
                for edge in self._out_edges.get(curr_id, []):
                    rel = edge.relation.value if isinstance(edge.relation, EdgeRelation) else str(edge.relation)
                    if rel in dag_relations and edge.target_id not in seen:
                        seen.add(edge.target_id)
                        queue.append(edge.target_id)

            return {
                "rollback_to": rollback_to_id,
                "failed_node": failed_node_id,
                "pruned_nodes": pruned_nodes,
                "reason": reason,
            }

    def clear(self) -> None:
        with self._lock:
            self._nodes.clear()
            self._out_edges.clear()
            self._in_edges.clear()
