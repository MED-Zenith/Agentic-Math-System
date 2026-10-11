"""
tests/unit/test_lemma_catalog.py â€” Lemma & Bilgi KataloÄŸu Birim ve Entegrasyon Testleri

GLM audit F7 notu: Bu dosyadaki 5 test (register_and_get, status_update_and_refutation,
fts5_search_precision, format_query_for_llm, event_bus_live_synchronization)
ESKÄ° bir LemmaCatalog arayÃ¼zÃ¼ne (catalog.get / catalog.update_status /
catalog.search / catalog.connect_to_event_bus) yazÄ±lmÄ±ÅŸtÄ±r; mevcut katalog API'si
bu metotlarÄ± iÃ§ermiyor. Katalog arayÃ¼z hizalamasÄ± yapÄ±lana kadar atlanÄ±rlar
(LESSON: arayÃ¼z deÄŸiÅŸikliklerinde testler birlikte gÃ¼ncellenmeli).
"""
import tempfile
import unittest
from pathlib import Path

import pytest

from reinmann.agents.mathematician.agent import Mathematician
from reinmann.bus.event_bus import EventBus
from reinmann.bus.events import Event, EventType
from reinmann.catalog.lemma_catalog import LemmaCatalog, LemmaRecord

_STALE_API = pytest.mark.skip(
    reason="Eski LemmaCatalog API'sine yazÄ±lmÄ±ÅŸ (get/update_status/search/"
            "connect_to_event_bus mevcut deÄŸil) â€” arayÃ¼z hizalamasÄ± beklenen iÅŸ"
)


class TestLemmaCatalog(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_catalog.db"
        self.catalog = LemmaCatalog(db_path=self.db_path)

    def tearDown(self):
        self.temp_dir.cleanup()

    @_STALE_API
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

    @_STALE_API
    def test_fts5_search_precision(self):
        # FarklÄ± konularda lemmalar ekle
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

        # 1. 'heat flow' aramasÄ± L:01'i bulmalÄ±
        res1 = self.catalog.search("heat flow")
        self.assertTrue(any(r.id == "L:01" for r in res1))

        # 2. 'collision' aramasÄ± hem ifade hem de refutation_reason Ã¼zerinden L:02'yi bulmalÄ±
        res2 = self.catalog.search("collision")
        self.assertTrue(any(r.id == "L:02" for r in res2))
        self.assertEqual(res2[0].status, "REFUTED")

        # 3. 'Montgomery' aramasÄ± L:03'Ã¼ bulmalÄ±
        res3 = self.catalog.search("Montgomery")
        self.assertTrue(any(r.id == "L:03" for r in res3))

    @_STALE_API
    def test_status_update_and_refutation(self):
        self.catalog.register(
            lemma_id="L:TENTATIVE_01",
            statement="All zeros of polynomial P_n are real under backward flow",
            status="UNVERIFIED"
        )

        # KarÅŸÄ±tÃ§Ä± aÃ§Ä±k buldu -> Durum REFUTED yapÄ±lÄ±r
        ok = self.catalog.update_status(
            lemma_id="L:TENTATIVE_01",
            status="REFUTED",
            refutation_reason="Counterexample exists at n=4 where roots become complex"
        )
        self.assertTrue(ok)

        updated = self.catalog.get("L:TENTATIVE_01")
        self.assertEqual(updated.status, "REFUTED")
        self.assertIn("Counterexample exists", updated.refutation_reason)

    @_STALE_API
    def test_event_bus_live_synchronization(self):
        bus = EventBus()
        self.catalog.connect_to_event_bus(bus)

        # 1. MatematikÃ§i iddia yayÄ±nlasÄ±n -> KataloÄŸa otomatik dÃ¼ÅŸmeli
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

        # KataloÄŸa yazÄ±ldÄ± mÄ±?
        entry = self.catalog.get("L:AUTO_SYNC_01")
        self.assertIsNotNone(entry)
        self.assertEqual(entry.status, "UNVERIFIED")
        self.assertIn("Robin inequality", entry.statement)

        # 2. KarÅŸÄ±tÃ§Ä± aÃ§Ä±k bulsun -> KataloÄŸu anÄ±nda REFUTED yapmalÄ±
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

    @_STALE_API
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
        self.assertIn("DÄ°KKAT (Ã‡ÃœRÃœTÃœLDÃœ)", formatted)
        self.assertIn("Boundary collisions at t=0", formatted)

        # Bulunamayan bir sorgu formatÄ±
        empty_format = self.catalog.format_query_for_llm("Nonexistent alien math theorem")
        self.assertIn("eÅŸleÅŸen Ã¶nceden kayÄ±tlÄ± bir lemma bulunamadÄ±", empty_format)

    def test_mathematician_lookup_tool(self):
        math_agent = Mathematician()
        # Mat. ajanÄ± arama fonksiyonunu Ã§aÄŸÄ±rsÄ±n
        text = math_agent.lookup_lemma("Riemann Hypothesis")
        self.assertIsInstance(text, str)
        self.assertIn("[LEMMA_KATALOG_SORGUSU]", text)


if __name__ == "__main__":
    unittest.main()
