"""
src/reinmann/graph/writer.py — Bağımsız Graph Writer / StateProcessor Mikroservisi

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §1):
  - Event Bus üzerinden akan ham olayları dinler.
  - Doğruluğunu şema üzerinden teyit eder.
  - Research Graph'a atomik yazma işlemi gerçekleştirir.
  - Raporcu'dan tamamen ayrıdır; Raporcu çökse bile grafiğe yazma kesintisiz sürer.
"""
from __future__ import annotations

import logging
from typing import Any

from .model import (CircularReasoningError, EdgeRelation, GraphEdge, GraphNode,
                    NodeKind, NodeStatus)
from .research_graph import ResearchGraph

logger = logging.getLogger("reinmann.graph.writer")


class GraphWriter:
    """Research Graph'a atomik yazma işlemi gerçekleştiren StateProcessor."""

    def __init__(self, graph: ResearchGraph) -> None:
        self.graph = graph

    def process_event(self, event: dict[str, Any]) -> dict[str, Any]:
        """
        Event Bus'tan gelen ham olayı tüketip Research Graph'a atomik işler.
        Event formatı:
          - event_type: str (CLAIM_POSTED, STEP_ATTACKED, GAP_FOUND, vb.)
          - payload: dict
          - emitter: str (R:MATHEMATICIAN vb.)
          - timestamp: float
        """
        event_type = event.get("event_type", "")
        payload = event.get("payload", {})
        emitter = event.get("emitter", "")

        try:
            handler = getattr(self, f"_handle_{event_type.lower()}", self._handle_generic)
            return handler(payload, emitter)
        except CircularReasoningError as e:
            logger.error("Döngüsel mantık hatası yakalandı: %s", e)
            return {"status": "error", "error": str(e), "code": "CIRCULAR_REASONING_ERROR"}
        except Exception as e:
            logger.error("Olay işlenirken hata oluştu: %s", e)
            return {"status": "error", "error": str(e)}

    # -----------------------------------------------------------------------
    # Olay İşleyicileri (Event Handlers)
    # -----------------------------------------------------------------------

    def _handle_claim_posted(self, payload: dict[str, Any], emitter: str) -> dict[str, Any]:
        node_id = payload.get("id") or payload.get("proof_id") or payload.get("claim_id") or "UNKNOWN_CLAIM"
        node = GraphNode(
            id=node_id,
            kind=payload.get("kind", NodeKind.CLAIM),
            statement=payload.get("statement", payload.get("target_statement", "")),
            status=payload.get("status", NodeStatus.UNVERIFIED),
            created_by=emitter,
            provenance=payload.get("provenance", {}),
            properties=payload.get("properties", {}),
        )
        self.graph.add_node(node)

        # Bağımlılık kenarları varsa ekle
        for req_id in payload.get("requires", []):
            edge = GraphEdge(
                source_id=node_id,
                target_id=req_id,
                relation=EdgeRelation.REQUIRES,
                created_by=emitter,
            )
            self.graph.add_edge(edge, check_dag=True)

        return {"status": "ok", "action": "node_created", "node_id": node_id}

    def _handle_step_attacked(self, payload: dict[str, Any], emitter: str) -> dict[str, Any]:
        attack_id = payload.get("attack_id", f"ATTACK:{payload.get('target_id')}:{emitter}")
        node = GraphNode(
            id=attack_id,
            kind=NodeKind.ATTACK,
            statement=payload.get("attack_description", ""),
            status=NodeStatus.UNVERIFIED,
            created_by=emitter,
            properties=payload.get("details", {}),
        )
        self.graph.add_node(node)

        # Saldırı kenarı ekle (ATTACKS genel ilişkidir, DAG kontrolü gerekmez)
        edge = GraphEdge(
            source_id=attack_id,
            target_id=payload["target_id"],
            relation=EdgeRelation.ATTACKS,
            created_by=emitter,
        )
        self.graph.add_edge(edge, check_dag=False)

        return {"status": "ok", "action": "attack_recorded", "attack_id": attack_id}

    def _handle_gap_found(self, payload: dict[str, Any], emitter: str) -> dict[str, Any]:
        target_id = payload["target_id"]
        self.graph.update_node_status(target_id, NodeStatus.QUESTIONABLE)

        failure_id = f"FAIL:{target_id}"
        fail_node = GraphNode(
            id=failure_id,
            kind=NodeKind.FAILURE,
            statement=payload.get("reason", "Açık bulundu"),
            status=NodeStatus.FAILED,
            created_by=emitter,
            properties=payload.get("details", {}),
        )
        self.graph.add_node(fail_node)

        # Çelişki ilişkisi
        edge = GraphEdge(
            source_id=failure_id,
            target_id=target_id,
            relation=EdgeRelation.CONTRADICTS,
            created_by=emitter,
        )
        self.graph.add_edge(edge, check_dag=False)

        return {"status": "ok", "action": "gap_registered", "target_id": target_id}

    def _handle_status_updated(self, payload: dict[str, Any], emitter: str) -> dict[str, Any]:
        target_id = payload["target_id"]
        new_status = payload["status"]
        self.graph.update_node_status(target_id, new_status)
        return {"status": "ok", "action": "status_updated", "target_id": target_id, "new_status": new_status}

    def _handle_partial_result(self, payload: dict[str, Any], emitter: str) -> dict[str, Any]:
        lemma_id = payload["lemma_id"]
        node = GraphNode(
            id=lemma_id,
            kind=NodeKind.LEMMA,
            statement=payload.get("statement", ""),
            status=NodeStatus.PARTIAL_RESULT,
            created_by=emitter,
            properties=payload.get("properties", {}),
        )
        self.graph.add_node(node)
        return {"status": "ok", "action": "partial_result_registered", "lemma_id": lemma_id}

    def _handle_rollback_triggered(self, payload: dict[str, Any], emitter: str) -> dict[str, Any]:
        failed_id = payload["failed_node_id"]
        rollback_to = payload["rollback_to_id"]
        reason = payload.get("reason", "")
        res = self.graph.smart_rollback(failed_id, rollback_to, reason)
        return {"status": "ok", "action": "rollback_completed", "details": res}

    def _handle_generic(self, payload: dict[str, Any], emitter: str) -> dict[str, Any]:
        # Genel amaçlı düğüm veya kenar ekleme
        if "node" in payload:
            n_data = payload["node"]
            node = GraphNode(**n_data)
            self.graph.add_node(node)
        if "edge" in payload:
            e_data = payload["edge"]
            edge = GraphEdge(**e_data)
            self.graph.add_edge(edge)
        return {"status": "ok", "action": "generic_processed"}
