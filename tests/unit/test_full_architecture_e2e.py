"""
tests/unit/test_full_architecture_e2e.py — Reinmann Tam Mimari ve Uçtan Uca Doğrulama Testi
"""
import unittest

from reinmann.agents.adversary.agent import Adversary
from reinmann.agents.experimentalist.agent import Experimentalist
from reinmann.agents.hypothesis_generator.agent import HypothesisGenerator
from reinmann.agents.mathematician.agent import Mathematician
from reinmann.agents.orchestrator.agent import Orchestrator
from reinmann.agents.reporter.agent import Reporter
from reinmann.agents.researcher.agent import Researcher
from reinmann.agents.skeptic.agent import Skeptic
from reinmann.agents.verifier.agent import Verifier
from reinmann.bus.event_bus import EventBus
from reinmann.bus.events import Event, EventType
from reinmann.bus.task_queue import TaskPriority, TaskQueue
from reinmann.flywheel.dataset_curator import FlywheelDatasetCurator
from reinmann.flywheel.promotion_gate import BenchmarkPromotionGate
from reinmann.gate.formal_verification_gate import FormalVerificationGate
from reinmann.graph.model import (CircularReasoningError, EdgeRelation,
                                  GraphEdge, GraphNode, NodeKind, NodeStatus)
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.writer import GraphWriter


class TestReinmannEndToEndArchitecture(unittest.TestCase):

    def setUp(self):
        self.graph = ResearchGraph()
        self.writer = GraphWriter(self.graph)
        self.bus = EventBus()
        self.queue = TaskQueue()

        # GraphWriter tüm olayları dinler ve grafiğe atomik yazar (§1)
        self.bus.subscribe_all(lambda e: self.writer.process_event({
            "event_type": e.event_type.value if hasattr(e.event_type, "value") else str(e.event_type),
            "emitter": e.emitter,
            "payload": e.payload,
        }))

        # 9 Temel Ajan Rolü
        self.orchestrator = Orchestrator(self.queue, self.graph)
        self.reporter = Reporter(self.graph)
        self.researcher = Researcher()
        self.hypothesis_gen = HypothesisGenerator()
        self.skeptic = Skeptic()
        self.mathematician = Mathematician()
        self.adversary = Adversary()
        self.experimentalist = Experimentalist()
        self.verifier = Verifier(self.graph)

        # Nihai Lean 4 Kapısı (Yalnızca FULL_SOLUTION_CANDIDATE durumunda tetiklenir)
        self.formal_gate = FormalVerificationGate(self.bus)

        # Flywheel
        self.curator = FlywheelDatasetCurator(self.graph)
        self.promotion_gate = BenchmarkPromotionGate(self.graph)

    def test_full_pipeline_from_discovery_to_lean4_and_flywheel(self):
        # -------------------------------------------------------------------
        # 1. ARAŞTIRMACI (Researcher): Keşif ve Literatür Taraması (§2.3)
        # -------------------------------------------------------------------
        gate_status = self.orchestrator.evaluate_gate_access("R:RESEARCHER", "arxiv.org")
        self.assertEqual(gate_status, "ONAYLI")

        discovery = self.researcher.discover_lead("Riemann Xi Fonksiyonu Simetrisi", gate_access=gate_status)
        lead_event = self.researcher.emit_to_hypothesis_generator(discovery)
        self.bus.publish(lead_event)

        # -------------------------------------------------------------------
        # 2. HİPOTEZ ÜRETİCİ & ŞÜPHECİ KAPISI (§2.4 & §2.5)
        # -------------------------------------------------------------------
        raw_hyp = self.hypothesis_gen.formulate_hypothesis(
            discovery,
            conditions=[],
            justifications=["Açıkça görülür ki kritik çizgide kökler reeldir."],
        )

        # Şüpheci denetler: "Açıkça görülür" sezgisini yakalar -> REVISION_REQUIRED
        audit_1 = self.skeptic.audit_hypothesis(raw_hyp)
        self.assertEqual(audit_1.event_type, EventType.REVISION_REQUIRED)

        # Hipotez revize edilir, sınır koşulları eklenir
        revised_hyp = self.hypothesis_gen.apply_revision(raw_hyp, audit_1.payload)
        revised_hyp["justifications"] = ["Schwarz yansıma ilkesi ve fonksiyonel simetri."]

        audit_2 = self.skeptic.audit_hypothesis(revised_hyp)
        self.assertEqual(audit_2.event_type, EventType.ACCEPTED)

        # Şüpheci onayıyla iddia grafiğe yayınlanır
        claim_event = self.hypothesis_gen.promote_to_mathematician(revised_hyp, skeptic_verdict="ACCEPTED")
        self.bus.publish(claim_event)

        # -------------------------------------------------------------------
        # 3. MATEMATİKÇİ & KARŞITÇI ÇEKİŞMESİ (§2.6 & §2.7)
        # -------------------------------------------------------------------
        # İspat taslağı: KANITLANAN, KANITLANMAYAN, ARAŞTIRMA FİKRİ katmanları
        proof_event = self.mathematician.build_proof_draft(
            target_claim=claim_event.payload,
            proved_steps=["Lemma 1: s=1/2+it simetri eksenidir."],
            unproved_steps=["Lemma 2: Tüm sıfırlar bu doğru üzerindedir."],
            research_ideas=["Düşünce: Spektral operatör özdeğerleri."],
        )
        self.bus.publish(proof_event)

        # Karşıtçı çıkarım adımına saldırır
        attack_event = self.adversary.attack_inference_step(proof_event.payload, step_index=0)
        self.assertEqual(attack_event.payload["verdict"], "Mevcut saldırı kapsamında açık tespit edilemedi")
        self.assertFalse(attack_event.payload["can_verify"])
        self.bus.publish(attack_event)

        # Karşıtçı Deneyselci'ye karşı örnek aratır (§2.8)
        exp_event = self.experimentalist.execute_experiment(
            caller="R:ADVERSARY",
            task_type="counterexample_search",
            expression="xi(s)",
            params={"lower": 1, "upper": 50},
        )
        self.assertEqual(exp_event.event_type, EventType.EXPERIMENT_COMPLETED)
        self.bus.publish(exp_event)

        # -------------------------------------------------------------------
        # 4. ORKESTRATÖR & TETİKLEME SKORU (§2.1 & §4)
        # -------------------------------------------------------------------
        # Dinamik Verifier Tetikleme Skoru
        trigger_event = self.orchestrator.evaluate_verifier_trigger(
            coverage=0.92,
            diversity=0.88,
            criticality=0.85,
            stagnation=0.75,
            open_assumptions_count=0,
            target_proof_chain=[proof_event.payload["proof_id"]],
        )
        self.assertIsNotNone(trigger_event)
        self.bus.publish(trigger_event)

        # -------------------------------------------------------------------
        # 5. DOĞRULAYICI & NİHAİ LEAN 4 KAPISI (§2.9 & §5.3)
        # -------------------------------------------------------------------
        # Aday ispat derin çürütmeden başarıyla geçtiğinde FULL_SOLUTION_CANDIDATE üretilir
        full_candidate_event = self.verifier.run_deep_audit(
            target_proof_chain=[proof_event.payload["proof_id"]],
        )
        self.assertEqual(full_candidate_event.event_type, EventType.FULL_SOLUTION_CANDIDATE)

        # Event Bus'a yayınlanır -> FormalVerificationGate otomatik devreye girer
        self.bus.publish(full_candidate_event)

        # GLM audit F2.2 — FAIR-CLOSED sözleşme: Lean 4 çekirdeği ÇALIŞMADAN
        # KERNEL_CHECK_PASSED ÜRETİLEMEZ. Bu ortamda lean ikilisi yok/boş kod
        # verilmediğinden kapı INCONCLUSIVE ile FAIL yayınlar; PASSED kütükte
        # HİÇ görünmez (eski test simülasyon geçişini mühürleyordu).
        history = self.bus.get_history(EventType.KERNEL_CHECK_PASSED)
        self.assertEqual(len(history), 0, "kernel çalışmadan PASSED üretilmemeli")
        failed_history = self.bus.get_history(EventType.KERNEL_CHECK_FAILED)
        self.assertEqual(len(failed_history), 1)
        self.assertIn("INCONCLUSIVE", failed_history[0].payload["error"])
        self.assertFalse(failed_history[0].payload["ready_for_human_review"])

        # -------------------------------------------------------------------
        # 6. MODEL FLYWHEEL & TERFİ KAPISI (§6)
        # -------------------------------------------------------------------
        # Grafikte biriken pozitif ve negatif izleri DPO eğitim çiftlerine dönüştür
        dpo_pairs = self.curator.extract_training_pairs()
        self.assertIsInstance(dpo_pairs, list)

        # Model benchmark terfi kapısı
        promotion_result = self.promotion_gate.evaluate_candidate(
            candidate_model_id="Riemann-Math-Frontier-v2",
            benchmark_scores={"formal_math": 0.88, "reasoning": 0.90, "olympiad": 0.85},
        )
        self.assertTrue(promotion_result["promoted"])
        # ANASAYAL İLKE: Research Graph sıfırlanmaz, yeni model devralır!
        self.assertTrue(promotion_result["graph_preserved"])


if __name__ == "__main__":
    unittest.main()
