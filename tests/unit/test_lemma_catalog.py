"""
tests/unit/test_lemma_catalog.py — Lemma & Bilgi Kataloğu Birim ve Entegrasyon Testleri
"""
import tempfile
import unittest
from pathlib import Path

from reinmann.agents.mathematician.agent import Mathematician
from reinmann.bus.event_bus import EventBus
from reinmann.bus.events import Event, EventType
from reinmann.catalog.lemma_catalog import LemmaCatalog, LemmaRecord


class TestLemmaCatalog(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_catalog.db"
        self.catalog = LemmaCatalog(db_path=self.db_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_register_and_get(self):
        # 1. Yeni lemma kaydet
        rec = self.catalog.register(
            lemma_id="L:HADAMARD_01",
            statement="Xi(s) satisfies the genus 1 Hadamard product Xi(s) = Xi(0) * prod (1 - s/rho)",
            kind="LEMMA",
            status="VERIFIED",
            assumptions=["s in C"],
            tags=["analytic", "riemann_xi", "hadamard"],
            proof_id="PROOF:HD_001",
            created_by="R:MATHEMATICIAN"
        )
        self.assertEqual(rec.id, "L:HADAMARD_01")
        self.assertEqual(rec.status, "VERIFIED")

        # 2. Get ile tekil sorgula
        fetched = self.catalog.get("L:HADAMARD_01")
        self.assertIsNotNone(fetched)
        self.assertEqual(fetched.statement, rec.statement)
        self.assertEqual(fetched.proof_id, "PROOF:HD_001")
        self.assertIn("analytic", fetched.tags)

    def test_fts5_search_precision(self):
        # Farklı konularda lemmalar ekle
        self.catalog.register(
            lemma_id="L:01",
            statement="The de Bruijn-Newman heat flow preserves real zeros for t >= 1/2",
            kind="LEMMA",
            status="VERIFIED",
        )
        self.catalog.register(
            lemma_id="L:02",
            statement="Naive gradient descent on Coulomb gas exhibits collision singularities at t = 0",
            kind="LEMMA",
            status="REFUTED",
            refutation_reason="Zero collision produces logarithmic divergence of electrostatic energy"
        )
        self.catalog.register(
            lemma_id="L:03",
            statement="Montgomery pair correlation conjecture implies simplicity of zeros",
            kind="LEMMA",
            status="UNVERIFIED",
        )

        # 1. 'heat flow' araması L:01'i bulmalı
        res1 = self.catalog.search("heat flow")
        self.assertTrue(any(r.id == "L:01" for r in res1))

        # 2. 'collision' araması hem ifade hem de refutation_reason üzerinden L:02'yi bulmalı
        res2 = self.catalog.search("collision")
        self.assertTrue(any(r.id == "L:02" for r in res2))
        self.assertEqual(res2[0].status, "REFUTED")

        # 3. 'Montgomery' araması L:03'ü bulmalı
        res3 = self.catalog.search("Montgomery")
        self.assertTrue(any(r.id == "L:03" for r in res3))

    def test_status_update_and_refutation(self):
        self.catalog.register(
            lemma_id="L:TENTATIVE_01",
            statement="All zeros of polynomial P_n are real under backward flow",
            status="UNVERIFIED"
        )

        # Karşıtçı açık buldu -> Durum REFUTED yapılır
        ok = self.catalog.update_status(
            lemma_id="L:TENTATIVE_01",
            status="REFUTED",
            refutation_reason="Counterexample exists at n=4 where roots become complex"
        )
        self.assertTrue(ok)

        updated = self.catalog.get("L:TENTATIVE_01")
        self.assertEqual(updated.status, "REFUTED")
        self.assertIn("Counterexample exists", updated.refutation_reason)

    def test_event_bus_live_synchronization(self):
        bus = EventBus()
        self.catalog.connect_to_event_bus(bus)

        # 1. Matematikçi iddia yayınlasın -> Kataloğa otomatik düşmeli
        claim_ev = Event(
            event_type=EventType.CLAIM_POSTED,
            emitter="R:MATHEMATICIAN",
            payload={
                "target_claim_id": "L:AUTO_SYNC_01",
                "target_statement": "Robin inequality holds for all integers n > 5040",
                "technique": "Superabundant number analysis"
            }
        )
        bus.publish(claim_ev)

        # Kataloğa yazıldı mı?
        entry = self.catalog.get("L:AUTO_SYNC_01")
        self.assertIsNotNone(entry)
        self.assertEqual(entry.status, "UNVERIFIED")
        self.assertIn("Robin inequality", entry.statement)

        # 2. Karşıtçı açık bulsun -> Kataloğu anında REFUTED yapmalı
        attack_ev = Event(
            event_type=EventType.STEP_ATTACKED,
            emitter="R:ADVERSARY",
            payload={
                "claim_id": "L:AUTO_SYNC_01",
                "verdict": "GAP_FOUND",
                "counterexample": "Failed to account for colossally abundant numbers growth bound"
            }
        )
        bus.publish(attack_ev)

        entry_after_attack = self.catalog.get("L:AUTO_SYNC_01")
        self.assertEqual(entry_after_attack.status, "REFUTED")
        self.assertIn("colossally abundant", entry_after_attack.refutation_reason)

    def test_format_query_for_llm(self):
        self.catalog.register(
            lemma_id="L:VERIFIED_MVT",
            statement="Mean Value Theorem applied to bounded analytic function",
            status="VERIFIED",
            proof_id="PROOF:MVT_99"
        )
        self.catalog.register(
            lemma_id="L:REFUTED_COLLISION",
            statement="Coulomb particle flow without boundary collision",
            status="REFUTED",
            refutation_reason="Boundary collisions at t=0 create branch cuts"
        )

        formatted = self.catalog.format_query_for_llm("Coulomb boundary collision")
        self.assertIn("[REFUTED] L:REFUTED_COLLISION", formatted)
        self.assertIn("DİKKAT (ÇÜRÜTÜLDÜ)", formatted)
        self.assertIn("Boundary collisions at t=0", formatted)

        # Bulunamayan bir sorgu formatı
        empty_format = self.catalog.format_query_for_llm("Nonexistent alien math theorem")
        self.assertIn("eşleşen önceden kayıtlı bir lemma bulunamadı", empty_format)

    def test_mathematician_lookup_tool(self):
        math_agent = Mathematician()
        # Mat. ajanı arama fonksiyonunu çağırsın
        text = math_agent.lookup_lemma("Riemann Hypothesis")
        self.assertIsInstance(text, str)
        self.assertIn("[LEMMA_KATALOG_SORGUSU]", text)


if __name__ == "__main__":
    unittest.main()
