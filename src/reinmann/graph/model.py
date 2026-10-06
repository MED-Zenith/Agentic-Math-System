"""
src/reinmann/graph/model.py — Research Graph Veri Modelleri

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §1):
  - Directed Labeled Multi-Graph.
  - Durumlar: VERIFIED, STRONGLY_SUPPORTED, UNVERIFIED, QUESTIONABLE,
    FAILED, DISPROVED, PARTIAL_RESULT, ACCEPTED, REVISION_REQUIRED.
  - İspat Alt Çizgeleri: Katı DAG (Strict DAG). Döngü durumunda
    CIRCULAR_REASONING_ERROR fırlatılır.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class NodeStatus(str, Enum):
    """Anayasal Durum Modeli (SYSTEM_BLUEPRINT.md §2.2)"""
    UNVERIFIED = "UNVERIFIED"
    QUESTIONABLE = "QUESTIONABLE"
    STRONGLY_SUPPORTED = "STRONGLY_SUPPORTED"
    VERIFIED = "VERIFIED"
    FAILED = "FAILED"
    DISPROVED = "DISPROVED"
    PARTIAL_RESULT = "PARTIAL_RESULT"
    ACCEPTED = "ACCEPTED"
    REVISION_REQUIRED = "REVISION_REQUIRED"
    REFUTED = "REFUTED"


class NodeKind(str, Enum):
    """Araştırma Çizgesi Düğüm Tipleri (SYSTEM_BLUEPRINT.md §1)"""
    PROBLEM = "PROBLEM"
    CLAIM = "CLAIM"
    LEMMA = "LEMMA"
    THEOREM = "THEOREM"
    PROOF_STEP = "PROOF_STEP"
    COUNTEREXAMPLE = "COUNTEREXAMPLE"
    ATTACK = "ATTACK"
    EXPERIMENT = "EXPERIMENT"
    SOURCE = "SOURCE"
    FAILURE = "FAILURE"
    RESEARCH_DIRECTION = "RESEARCH_DIRECTION"


class EdgeRelation(str, Enum):
    """Genel Çizge ve İspat Alt Çizgesi İlişkileri (SYSTEM_BLUEPRINT.md §1)"""
    # Genel grafik ilişkileri (çift yönlü veya döngüsel olabilir)
    EQUIVALENT_TO = "EQUIVALENT_TO"
    CONTRADICTS = "CONTRADICTS"
    REVISES = "REVISES"
    ATTACKS = "ATTACKS"
    RELATED_TO = "RELATED_TO"

    # İspat DAG ilişkileri (kesinlikle çevrimsiz olmak zorundadır)
    REQUIRES = "REQUIRES"
    ASSUMES = "ASSUMES"
    APPLIES = "APPLIES"
    DERIVES_FROM = "DERIVES_FROM"
    RESPONDS_TO = "RESPONDS_TO"


class CircularReasoningError(Exception):
    """İspat zincirinde L_n -> ... -> L_n döngüsü oluştuğunda fırlatılır."""
    pass


@dataclass
class GraphNode:
    id: str
    kind: NodeKind | str
    statement: str
    status: NodeStatus | str = NodeStatus.UNVERIFIED
    created_by: str = ""
    created_at: float = field(default_factory=time.time)
    provenance: dict[str, Any] = field(default_factory=dict)
    properties: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind.value if isinstance(self.kind, Enum) else str(self.kind),
            "statement": self.statement,
            "status": self.status.value if isinstance(self.status, Enum) else str(self.status),
            "created_by": self.created_by,
            "created_at": self.created_at,
            "provenance": self.provenance,
            "properties": self.properties,
        }


@dataclass
class GraphEdge:
    source_id: str
    target_id: str
    relation: EdgeRelation | str
    created_by: str = ""
    created_at: float = field(default_factory=time.time)
    properties: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "target_id": self.target_id,
            "relation": self.relation.value if isinstance(self.relation, Enum) else str(self.relation),
            "created_by": self.created_by,
            "created_at": self.created_at,
            "properties": self.properties,
        }
