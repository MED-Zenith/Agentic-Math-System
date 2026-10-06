"""
tests/unit/test_research_graph.py — Research Graph ve Katı DAG Testleri (unittest)
"""
import unittest

from reinmann.graph.model import (CircularReasoningError, EdgeRelation,
                                  GraphEdge, GraphNode, NodeKind, NodeStatus)
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.writer import GraphWriter


class TestResearchGraph(unittest.TestCase):

    def test_research_graph_basic_and_multigraph(self):
        graph = ResearchGraph()
        n1 = GraphNode(id="CLAIM:1", kind=NodeKind.CLAIM, statement="x > 0", status=NodeStatus.UNVERIFIED)
        n2 = GraphNode(id="CLAIM:2", kind=NodeKind.CLAIM, statement="x >= 1", status=NodeStatus.UNVERIFIED)
        graph.add_node(n1)
        graph.add_node(n2)

        # İki düğüm arasında birden fazla genel ilişki (Multi-Graph)
        e1 = GraphEdge(source_id="CLAIM:1", target_id="CLAIM:2", relation=EdgeRelation.EQUIVALENT_TO)
        e2 = GraphEdge(source_id="CLAIM:1", target_id="CLAIM:2", relation=EdgeRelation.RELATED_TO)
        graph.add_edge(e1)
        graph.add_edge(e2)

        out_edges = graph.get_out_edges("CLAIM:1")
        self.assertEqual(len(out_edges), 2)
        self.assertEqual({e.relation for e in out_edges}, {EdgeRelation.EQUIVALENT_TO, EdgeRelation.RELATED_TO})

    def test_proof_subgraph_strict_dag_catches_cycle(self):
        graph = ResearchGraph()
        l1 = GraphNode(id="L1", kind=NodeKind.LEMMA, statement="Lemma 1")
        l2 = GraphNode(id="L2", kind=NodeKind.LEMMA, statement="Lemma 2")
        l3 = GraphNode(id="L3", kind=NodeKind.LEMMA, statement="Lemma 3")
        graph.add_node(l1)
        graph.add_node(l2)
        graph.add_node(l3)

        # L1 -> L2 -> L3 (REQUIRES)
        graph.add_edge(GraphEdge(source_id="L1", target_id="L2", relation=EdgeRelation.REQUIRES))
        graph.add_edge(GraphEdge(source_id="L2", target_id="L3", relation=EdgeRelation.REQUIRES))

        # L3 -> L1 döngüsü oluşturulmaya çalışıldığında CIRCULAR_REASONING_ERROR fırlatılmalı
        with self.assertRaises(CircularReasoningError) as ctx:
            graph.add_edge(GraphEdge(source_id="L3", target_id="L1", relation=EdgeRelation.REQUIRES))

        self.assertIn("CIRCULAR_REASONING_ERROR", str(ctx.exception))
        # Döngü kenarı geri alınmış olmalı
        self.assertEqual(len(graph.get_out_edges("L3")), 0)

    def test_smart_rollback_and_pruning(self):
        """
        Şartname §5.1:
        L1 -> L2 -> L3 -> L4 -> L5 zincirinde L3->L4 çökerse:
          - L1 ve L2 sağlam kalır.
          - Sistem L2'ye rollback yapar.
          - L3, L4, L5 REFUTED olarak etiketlenir ve budanır.
        """
        graph = ResearchGraph()
        nodes = [GraphNode(id=f"L{i}", kind=NodeKind.LEMMA, statement=f"Lemma {i}") for i in range(1, 6)]
        for n in nodes:
            graph.add_node(n)

        graph.add_edge(GraphEdge(source_id="L1", target_id="L2", relation=EdgeRelation.REQUIRES))
        graph.add_edge(GraphEdge(source_id="L2", target_id="L3", relation=EdgeRelation.REQUIRES))
        graph.add_edge(GraphEdge(source_id="L3", target_id="L4", relation=EdgeRelation.REQUIRES))
        graph.add_edge(GraphEdge(source_id="L4", target_id="L5", relation=EdgeRelation.REQUIRES))

        # L3'te hata bulundu, L2'ye rollback
        result = graph.smart_rollback(failed_node_id="L3", rollback_to_id="L2", reason="Adım 3'te mantık hatası")

        self.assertEqual(result["rollback_to"], "L2")
        self.assertEqual(set(result["pruned_nodes"]), {"L3", "L4", "L5"})

        # L1 ve L2 aktif kalmalı
        active_nodes = graph.list_nodes(active_only=True)
        self.assertEqual({n.id for n in active_nodes}, {"L1", "L2"})

        # L3, L4, L5 durumu REFUTED olmalı
        self.assertEqual(graph.get_node("L3").status, NodeStatus.REFUTED)
        self.assertEqual(graph.get_node("L4").status, NodeStatus.REFUTED)
        self.assertEqual(graph.get_node("L5").status, NodeStatus.REFUTED)

    def test_graph_writer_atomic_event_processing(self):
        graph = ResearchGraph()
        writer = GraphWriter(graph)

        # 1. CLAIM_POSTED
        res1 = writer.process_event({
            "event_type": "CLAIM_POSTED",
            "emitter": "R:MATHEMATICIAN",
            "payload": {
                "id": "T1",
                "statement": "Theorem 1",
                "kind": NodeKind.THEOREM,
            }
        })
        self.assertEqual(res1["status"], "ok")
        self.assertIsNotNone(graph.get_node("T1"))

        # 2. STEP_ATTACKED
        res2 = writer.process_event({
            "event_type": "STEP_ATTACKED",
            "emitter": "R:ADVERSARY",
            "payload": {
                "target_id": "T1",
                "attack_id": "ATK1",
                "attack_description": "Boundary condition test at x=0",
            }
        })
        self.assertEqual(res2["status"], "ok")
        self.assertIsNotNone(graph.get_node("ATK1"))
        self.assertEqual(len(graph.get_out_edges("ATK1", EdgeRelation.ATTACKS)), 1)

        # 3. GAP_FOUND
        res3 = writer.process_event({
            "event_type": "GAP_FOUND",
            "emitter": "R:ADVERSARY",
            "payload": {
                "target_id": "T1",
                "reason": "x=0 için tanımsız",
            }
        })
        self.assertEqual(res3["status"], "ok")
        self.assertEqual(graph.get_node("T1").status, NodeStatus.QUESTIONABLE)


if __name__ == "__main__":
    unittest.main()
