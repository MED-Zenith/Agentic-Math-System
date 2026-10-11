"""
src/reinmann/graph/speculation_graph.py — Phase 2 Speculation Graph (Keşif Grafı)

Kullanıcının ve GPT-6 Astra Round 19 Raporunun Anayasası:
  - Fikir üretme izni geniş; doğruluk statüsü verme yetkisi dar olmalıdır.
  - Keşif dünyasında serbest hipotez, analoji, kavram (concept) ve karşı örnek üretimi yapılır.
  - Sandbox bir 'gevşek doğrulama modu' DEĞİLDİR:
    * Sandbox içinde doğrudan VERIFIED statüsü verilemez (SandboxPromotionError).
    * Keşif grafı katı kanıt grafını (Proof DAG) serbestçe okuyabilir (Read-Only).
    * İçerik değiştikçe kavram sürümü (definition_version) artar.
"""
from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict
from typing import Any, Optional

from .model import (
    ConceptRecord,
    GraphEdge,
    GraphNode,
    NodeKind,
    NodeStatus,
    SandboxPromotionError,
    SpeculationStatus,
)
from .research_graph import ResearchGraph

logger = logging.getLogger("reinmann.graph.speculation")


class SpeculationGraph:
    """Keşif Dünyası / Speculation Graph Sandbox Motoru.

    Matematikçinin sezgisel, analojik ve deneysel fikirlerini kaydeder.
    Kesin doğrulama statüsü veremez; tüm terfiler VerificationFirewall üzerinden geçer.
    """

    def __init__(self, proof_graph: Optional[ResearchGraph] = None) -> None:
        self._lock = threading.RLock()
        self._nodes: dict[str, GraphNode] = {}
        self._concepts: dict[str, ConceptRecord] = {}
        self._out_edges: dict[str, list[GraphEdge]] = defaultdict(list)
        self._in_edges: dict[str, list[GraphEdge]] = defaultdict(list)
        self._proof_graph: Optional[ResearchGraph] = proof_graph

    # -----------------------------------------------------------------------
    # Kanıt Grafı Entegrasyonu (Tek Yönlü Okuma)
    # -----------------------------------------------------------------------

    def attach_proof_graph(self, proof_graph: ResearchGraph) -> None:
        """Katı kanıt grafını okuma amaçlı bağlar."""
        with self._lock:
            self._proof_graph = proof_graph

    def get_verified_theorems(self) -> list[GraphNode]:
        """Katı kanıt grafındaki doğrulanmış teoremleri sorgular (Read-Only)."""
        with self._lock:
            if not self._proof_graph:
                return []
            return self._proof_graph.list_nodes(status=NodeStatus.VERIFIED, active_only=True)

    # -----------------------------------------------------------------------
    # Kavram (Concept) Yönetimi (P2.1)
    # -----------------------------------------------------------------------

    def register_concept(self, record: ConceptRecord) -> ConceptRecord:
        """Yeni bir matematiksel kavramı veya sürümünü kaydeder.

        İçerik değiştiğinde sürüm (definition_version) artar; eski eleştiriler
        eski sürüme bağlı kalır.
        """
        with self._lock:
            existing = self._concepts.get(record.concept_id)
            if existing:
                # Tanım veya varsayımlar değiştiyse sürüm artır
                if (
                    existing.formal_definition != record.formal_definition
                    or existing.assumptions != record.assumptions
                    or existing.ambient_theory != record.ambient_theory
                ):
                    record.definition_version = existing.definition_version + 1
                    logger.info(
                        "Kavram %s güncellendi -> Yeni Sürüm v%d",
                        record.concept_id,
                        record.definition_version,
                    )
                else:
                    record.definition_version = existing.definition_version
            self._concepts[record.concept_id] = record
            return record

    def get_concept(self, concept_id: str) -> Optional[ConceptRecord]:
        with self._lock:
            return self._concepts.get(concept_id)

    def list_concepts(self) -> list[ConceptRecord]:
        with self._lock:
            return list(self._concepts.values())

    # -----------------------------------------------------------------------
    # Keşif Düğümleri (Speculation Nodes)
    # -----------------------------------------------------------------------

    def add_node(self, node: GraphNode) -> GraphNode:
        """Keşif grafına bir düğüm ekler. Doğrudan VERIFIED eklenemez."""
        with self._lock:
            status_val = node.status.value if hasattr(node.status, "value") else str(node.status)
            if status_val == NodeStatus.VERIFIED.value or status_val == "VERIFIED":
                raise SandboxPromotionError(
                    f"Sandbox içinde doğrudan VERIFIED statüsü verilemez! "
                    f"'{node.id}' düğümü VerificationFirewall üzerinden terfi ettirilmelidir."
                )
            self._nodes[node.id] = node
            return node

    def add_speculation(
        self,
        node_id: str,
        statement: str,
        status: SpeculationStatus | str = SpeculationStatus.TESTABLE_CONJECTURE,
        concept_id: Optional[str] = None,
        kind: NodeKind | str = NodeKind.CLAIM,
        properties: Optional[dict[str, Any]] = None,
        created_by: str = "R:CONCEPT_INVENTOR",
    ) -> GraphNode:
        """Yeni bir spekülatif iddia veya hipotez ekler."""
        props = properties or {}
        if concept_id:
            props["concept_id"] = concept_id

        s_val = status.value if hasattr(status, "value") else str(status)
        if s_val in (NodeStatus.VERIFIED.value, "VERIFIED"):
            raise SandboxPromotionError(
                f"Sandbox içinde doğrudan VERIFIED statüsü verilemez! '{node_id}'"
            )

        node = GraphNode(
            id=node_id,
            kind=kind,
            statement=statement,
            status=s_val,
            created_by=created_by,
            properties=props,
        )
        return self.add_node(node)

    def update_status(self, node_id: str, new_status: SpeculationStatus | str) -> GraphNode:
        """Spekülasyon durumunu günceller. VERIFIED statüsü verilemez."""
        with self._lock:
            node = self._nodes.get(node_id)
            if not node:
                raise KeyError(f"Düğüm bulunamadı: {node_id}")

            s_val = new_status.value if hasattr(new_status, "value") else str(new_status)
            if s_val in (NodeStatus.VERIFIED.value, "VERIFIED"):
                raise SandboxPromotionError(
                    f"Sandbox doğrudan VERIFIED statüsü veremez! '{node_id}' terfisi için "
                    f"VerificationFirewall.promote_to_proof() çağrılmalıdır."
                )

            node.status = s_val
            return node

    def get_node(self, node_id: str) -> Optional[GraphNode]:
        with self._lock:
            return self._nodes.get(node_id)

    def list_nodes(
        self,
        status: Optional[SpeculationStatus | str] = None,
        concept_id: Optional[str] = None,
    ) -> list[GraphNode]:
        with self._lock:
            res: list[GraphNode] = []
            for n in self._nodes.values():
                if status is not None:
                    s_target = status.value if isinstance(status, SpeculationStatus) else str(status)
                    s_node = n.status.value if hasattr(n.status, "value") else str(n.status)
                    if s_target != s_node:
                        continue
                if concept_id is not None:
                    if n.properties.get("concept_id") != concept_id:
                        continue
                res.append(n)
            return res

    # -----------------------------------------------------------------------
    # Kenar İşlemleri
    # -----------------------------------------------------------------------

    def add_edge(self, edge: GraphEdge) -> GraphEdge:
        with self._lock:
            if edge.source_id not in self._nodes:
                raise KeyError(f"Kaynak düğüm bulunamadı: {edge.source_id}")
            if edge.target_id not in self._nodes:
                raise KeyError(f"Hedef düğüm bulunamadı: {edge.target_id}")

            self._out_edges[edge.source_id].append(edge)
            self._in_edges[edge.target_id].append(edge)
            return edge

    def get_out_edges(self, node_id: str) -> list[GraphEdge]:
        with self._lock:
            return list(self._out_edges.get(node_id, []))

    def clear(self) -> None:
        with self._lock:
            self._nodes.clear()
            self._concepts.clear()
            self._out_edges.clear()
            self._in_edges.clear()
