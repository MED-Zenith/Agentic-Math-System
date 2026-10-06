"""
tests/unit/test_nine_agents.py — 9 Temel Ajan Rolü ve İletişim Protokolü Testleri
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
from reinmann.bus.events import EventType
from reinmann.bus.task_queue import TaskPriority, TaskQueue
from reinmann.graph.model import NodeKind, NodeStatus
from reinmann.graph.research_graph import ResearchGraph


class TestNineConstitutionalAgents(unittest.TestCase):

    def setUp(self):
        self.graph = ResearchGraph()
        self.queue = TaskQueue()
        self.bus = EventBus()

        self.orchestrator = Orchestrator(self.queue, self.graph)
        self.reporter = Reporter(self.graph)
        self.researcher = Researcher()
        self.hypothesis_gen = HypothesisGenerator()
        self.skeptic = Skeptic()
        self.mathematician = Mathematician()
        self.adversary = Adversary()
        self.experimentalist = Experimentalist()
        self.verifier = Verifier(self.graph)

    def test_researcher_and_gate_access(self):
        # 1. Onaysız kapı ile tarama yapılamaz
        with self.assertRaises(PermissionError):
            self.researcher.discover_lead("Zeta Zeros", gate_access="REDDEDİLDİ")

        # 2. Onaylı kapı ile keşif üretilir
        lead = self.researcher.discover_lead("Zeta Zeros", gate_access="ONAYLI")
        self.assertIn("Zeta Zeros", lead["statement"])

        # 3. İletişim sınırı: Çıktı doğrudan Hipotez Üreticiye yönlendirilir
        ev = self.researcher.emit_to_hypothesis_generator(lead)
        self.assertEqual(ev.payload["target_role"], "R:HYPOTHESIS_GENERATOR")

    def test_hypothesis_generator_and_skeptic_gate(self):
        raw_lead = {"id": "LEAD:1", "statement": "All non-trivial zeros have Re(s)=1/2"}

        # 1. Ham hipotez üret
        hyp = self.hypothesis_gen.formulate_hypothesis(
            raw_lead,
            conditions=[],  # Koşulsuz (eksik)
            justifications=["Açıkça görülür ki simetri vardır."],  # Heuristic tuzak
        )

        # 2. Şüpheci kapısına gir
        audit_event = self.skeptic.audit_hypothesis(hyp)
        self.assertEqual(audit_event.event_type, EventType.REVISION_REQUIRED)
        self.assertEqual(audit_event.payload["verdict"], "REVISION_REQUIRED")

        # 3. Şüpheci ACCEPTED vermeden Matematikçiye iletilemez!
        with self.assertRaises(PermissionError):
            self.hypothesis_gen.promote_to_mathematician(hyp, skeptic_verdict="REVISION_REQUIRED")

        # 4. Revizyon uygula
        revised_hyp = self.hypothesis_gen.apply_revision(hyp, audit_event.payload)
        revised_hyp["justifications"] = ["Fonksiyonel denklem ve Hadamard çarpım teoremi dayanağı."]

        audit_passed = self.skeptic.audit_hypothesis(revised_hyp)
        self.assertEqual(audit_passed.event_type, EventType.ACCEPTED)

        # 5. Artık Matematikçiye iletilebilir
        claim_event = self.hypothesis_gen.promote_to_mathematician(revised_hyp, skeptic_verdict="ACCEPTED")
        self.assertEqual(claim_event.event_type, EventType.CLAIM_POSTED)

    def test_mathematician_and_adversary_flow(self):
        # 1. Problem ayrıştırma (T -> L1, L2, L3)
        lemmas = self.mathematician.decompose_problem("T:RIEMANN", "Riemann Hipotezi", ["Re(s) in (0,1)", "Xi(s) reel eksen simetrisi"])
        self.assertEqual(len(lemmas), 2)

        # 2. Zorunlu katman ayrımı (KANITLANAN, KANITLANMAYAN, ARAŞTIRMA FİKRİ)
        proof_ev = self.mathematician.build_proof_draft(
            target_claim={"id": "T:RIEMANN:L1", "statement": "Re(s) in (0,1)"},
            proved_steps=["Adım 1: Fonksiyonel denklem kuruldu"],
            unproved_steps=["Adım 2: Kritik şerit dışındaki sıfırların yokluğu"],
            research_ideas=["Fikir: Operatör spektral analizi"],
        )
        self.assertIn("proved", proof_ev.payload)
        self.assertIn("unproved", proof_ev.payload)
        self.assertIn("research_ideas", proof_ev.payload)

        # 3. Karşıtçı çıkarım adımına saldırır (açık bulunamadığında VERIFIED demez)
        clean_attack = self.adversary.attack_inference_step(proof_ev.payload, step_index=0)
        self.assertEqual(clean_attack.event_type, EventType.STEP_ATTACKED)
        self.assertEqual(clean_attack.payload["verdict"], "Mevcut saldırı kapsamında açık tespit edilemedi")
        self.assertFalse(clean_attack.payload["can_verify"])

        # 4. Karşıtçı açık bulursa GAP_FOUND üretir
        flaw_attack = self.adversary.attack_inference_step(
            proof_ev.payload,
            step_index=1,
            flaw_detected={"reason": "Kutup noktasında tanımsız", "violated_condition": "s != 1"}
        )
        self.assertEqual(flaw_attack.event_type, EventType.GAP_FOUND)

    def test_experimentalist_permissions_and_execution(self):
        # 1. İzinli arayan (Matematikçi) çağırabilir
        exp_ev = self.experimentalist.execute_experiment(
            caller="R:MATHEMATICIAN",
            task_type="counterexample_search",
            expression="x^2 - x + 41",
            params={"lower": 1, "upper": 10, "counterexample_target": 41},
        )
        self.assertEqual(exp_ev.event_type, EventType.EXPERIMENT_COMPLETED)
        self.assertFalse(exp_ev.payload["certified_proof"])

        # 2. İzinsiz arayan çağıramaz
        with self.assertRaises(PermissionError):
            self.experimentalist.execute_experiment(
                caller="R:UNKNOWN",
                task_type="counterexample_search",
                expression="x > 0",
                params={},
            )

    def test_orchestrator_resource_and_trigger_score(self):
        # 1. VRAM kritik seviyede dondurma
        self.queue.push_task("R:MATHEMATICIAN", "task1", {})
        self.orchestrator.update_vram_usage(93.0)  # 93/96 = %96.8
        self.assertIsNone(self.queue.pop_task("R:MATHEMATICIAN"))

        # Yük düşüşü -> çözülme
        self.orchestrator.update_vram_usage(20.0)
        self.assertIsNotNone(self.queue.pop_task("R:MATHEMATICIAN"))

        # 2. Dinamik Verifier Tetikleme Skoru Formülü (§4)
        score = self.orchestrator.compute_trigger_score(
            coverage=0.95,
            diversity=0.90,
            criticality=0.85,
            stagnation=0.80,
            open_assumptions_count=0,
        )
        self.assertGreaterEqual(score, 0.70)

        # Tetikleme olayı oluşur
        trigger_ev = self.orchestrator.evaluate_verifier_trigger(
            coverage=0.95,
            diversity=0.90,
            criticality=0.85,
            stagnation=0.80,
            open_assumptions_count=0,
            target_proof_chain=["L1", "L2", "L3"],
        )
        self.assertIsNotNone(trigger_ev)
        self.assertEqual(trigger_ev.payload["assigned_role"], "R:VERIFIER")

    def test_verifier_outputs_and_lean4_gate_trigger(self):
        # 1. Hata durumunda rollback olayı
        # Önce grafiğe iki düğüm ekleyelim
        from reinmann.graph.model import GraphNode
        self.graph.add_node(GraphNode(id="L1", kind=NodeKind.LEMMA, statement="Lemma 1"))
        self.graph.add_node(GraphNode(id="L2", kind=NodeKind.LEMMA, statement="Lemma 2"))

        rb_ev = self.verifier.run_deep_audit(["L1", "L2"], discovered_flaw_at="L2", rollback_target="L1")
        self.assertEqual(rb_ev.event_type, EventType.ROLLBACK_TRIGGERED)

        # 2. Kısmi sonuç kurtarma
        partial_ev = self.verifier.run_deep_audit(["L1"], partial_lemma={"id": "L1", "statement": "Kurtarılan lemma"})
        self.assertEqual(partial_ev.event_type, EventType.PARTIAL_RESULT)

        # 3. Tam çözüm adayı -> YALNIZCA BURADA Lean 4 formal katmanını tetikler!
        full_ev = self.verifier.run_deep_audit(["L1", "L2"])
        self.assertEqual(full_ev.event_type, EventType.FULL_SOLUTION_CANDIDATE)
        self.assertTrue(full_ev.payload["ready_for_formal_verification"])


if __name__ == "__main__":
    unittest.main()
