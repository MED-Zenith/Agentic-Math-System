"""
src/reinmann/flywheel/dataset_curator.py — Sentetik Eğitim Verisi Kurasyonu (DPO / SFT)

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §6):
  - Negatif İzler (Rejected): Mantık atlamaları (Gaps), çürütülmüş hipotezler, yanlış teoremler.
  - Pozitif İzler (Chosen): Kabul görmüş adımlar, doğrulanmış lemmalar, başarılı indirgemeler.
  - Multi-Turn Hata Düzeltme Formatı:
      (Problem -> Hatalı Adım -> Karşıtçı Saldırısı -> Düzeltilmiş İspat)
  - DPO / KTO / SFT eğitimi için veri seti hazırlar.
"""
from __future__ import annotations

import logging
from typing import Any

from ..graph.model import NodeKind, NodeStatus
from ..graph.research_graph import ResearchGraph

logger = logging.getLogger("reinmann.flywheel.dataset_curator")


class FlywheelDatasetCurator:
    """Research Graph üzerindeki başarılı ve başarısız izleri eğitim verisine dönüştürür."""

    def __init__(self, graph: ResearchGraph) -> None:
        self.graph = graph

    def extract_training_pairs(self) -> list[dict[str, Any]]:
        """
        Research Graph'ı tarayarak DPO formatında veri çiftleri çıkarır:
          - chosen: Doğrulanmış veya kabul edilmiş adımlar
          - rejected: Karşıtçı tarafından çürütülmüş adımlar
        """
        all_nodes = self.graph.list_nodes(active_only=False)

        positive_nodes = [
            n for n in all_nodes
            if n.status in (NodeStatus.VERIFIED, NodeStatus.ACCEPTED, NodeStatus.PARTIAL_RESULT, NodeStatus.STRONGLY_SUPPORTED)
        ]
        negative_nodes = [
            n for n in all_nodes
            if n.status in (NodeStatus.FAILED, NodeStatus.REFUTED, NodeStatus.DISPROVED, NodeStatus.QUESTIONABLE)
        ]

        logger.info("Flywheel veri taraması: %d Pozitif iz, %d Negatif iz bulundu.", len(positive_nodes), len(negative_nodes))

        pairs: list[dict[str, Any]] = []

        # Multi-turn hata düzeltme formatı oluştur
        for neg in negative_nodes:
            # İlgili karşıtçı saldırısını bul
            attacks = self.graph.get_in_edges(neg.id)
            critique = "Mantık hatası veya sınır koşulu ihlali tespit edildi."
            for att_edge in attacks:
                att_node = self.graph.get_node(att_edge.source_id)
                if att_node and att_node.kind == NodeKind.ATTACK:
                    critique = att_node.statement
                    break

            # Pozitif alternatif
            chosen_sample = positive_nodes[0].statement if positive_nodes else "Geçerli ve denetlenmiş adım."

            multi_turn_dpo_sample = {
                "id": f"DPO:{neg.id}",
                "prompt": f"Matematiksel İddia: {neg.statement}",
                "rejected": neg.statement,
                "critique_turn": critique,
                "chosen": chosen_sample,
                "format": "MULTI_TURN_ERROR_CORRECTION",
            }
            pairs.append(multi_turn_dpo_sample)

        return pairs
