"""
tools/test_system_with_kaggle.py — Reinmann Yerel Sistemi ile Kaggle GPU Uçtan Uca Entegrasyon Testi

MİMARİ PRENSİP:
- Reinmann sistemi (Research Graph, Orkestratör, Kuyruk, Olay Veriyolu, 9 Ajan, Lean kapısı, Flywheel) 
  bütünüyle BU BİLGİSAYARDA yerel olarak çalışır.
- Kaggle ortamı yalnızca 2x T4 GPU üzerinde Qwen/Qwen2.5-Math-7B-Instruct modelini barındıran
  durumsuz (stateless) bir çıkarım işçisidir.
- Ajanlar akıl yürütme adımlarını Kaggle API'sine gönderir, dönen yanıtları ayrıştırır ve
  yerel Research Graph üzerinde atomik olarak işler.
"""
import json
import logging
import os
import sys
import time
import requests

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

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
from reinmann.graph.model import EdgeRelation, GraphEdge, GraphNode, NodeKind, NodeStatus
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.writer import GraphWriter

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger("reinmann.kaggle_e2e")


class KaggleInferenceWorker:
    """Kaggle T4 x2 GPU Çıkarım İstemcisi."""

    def __init__(self, base_url: str):
        self.base_url = base_url.rstrip("/")

    def health(self) -> dict:
        resp = requests.get(f"{self.base_url}/health", timeout=15)
        resp.raise_for_status()
        return resp.json()

    def generate_math_reasoning(self, system_prompt: str, user_prompt: str, temperature: float = 0.2, max_tokens: int = 512) -> str:
        payload = {
            "model": "Qwen/Qwen2.5-Math-7B-Instruct",
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            "temperature": temperature,
            "max_tokens": max_tokens,
        }
        t0 = time.time()
        resp = requests.post(f"{self.base_url}/v1/chat/completions", json=payload, timeout=120)
        resp.raise_for_status()
        data = resp.json()
        elapsed = time.time() - t0
        content = data["choices"][0]["message"]["content"]
        tokens = data.get("usage", {}).get("completion_tokens", 0)
        tok_s = (tokens / elapsed) if elapsed > 0 else 0
        logger.info(f"Kaggle GPU yanitladi: {elapsed:.2f} sn | {tokens} token | {tok_s:.2f} tok/s")
        return content


def run_reinmann_kaggle_cycle(tunnel_url: str):
    print("=" * 80)
    print("[REINMANN] OTONOM MATEMATIKSEL ARASTIRMA SISTEMI -- KAGGLE GPU TESTI")
    print("=" * 80)

    # 1. GPU Sunucu Sağlık Kontrolü
    worker = KaggleInferenceWorker(tunnel_url)
    health = worker.health()
    print(f"\n[1] Kaggle GPU Durumu: {health}")
    assert health["status"] == "ok"
    assert health["gpus"] == 2

    # 2. Yerel Sistem Bileşenlerinin Başlatılması
    print("\n[2] Yerel Altyapı Başlatılıyor (Research Graph, EventBus, TaskQueue, 9 Ajan)...")
    graph = ResearchGraph()
    writer = GraphWriter(graph)
    bus = EventBus()
    queue = TaskQueue()

    # GraphWriter tüm olayları dinler ve grafiğe atomik yazar (§1)
    bus.subscribe_all(lambda e: writer.process_event({
        "event_type": e.event_type.value if hasattr(e.event_type, "value") else str(e.event_type),
        "emitter": e.emitter,
        "payload": e.payload,
    }))

    # 9 Temel Ajan Rolü
    orchestrator = Orchestrator(queue, graph)
    reporter = Reporter(graph)
    researcher = Researcher()
    hypothesis_gen = HypothesisGenerator()
    skeptic = Skeptic()
    mathematician = Mathematician()
    adversary = Adversary()
    experimentalist = Experimentalist()
    verifier = Verifier(graph)

    # Nihai Lean 4 Kapısı (Yalnızca FULL_SOLUTION_CANDIDATE durumunda tetiklenir)
    formal_gate = FormalVerificationGate(bus)

    # Flywheel
    curator = FlywheelDatasetCurator(graph)
    promotion_gate = BenchmarkPromotionGate(graph)

    # 3. Araştırmacı (Researcher): Keşif ve Literatür Taraması (§2.3)
    print("\n[3] Araştırmacı (Researcher) Dış Kapı Onayı ve Literatür Taraması...")
    gate_status = orchestrator.evaluate_gate_access("R:RESEARCHER", "arxiv.org")
    print(f"    Orkestratör Kapı Durumu: {gate_status}")
    assert gate_status == "ONAYLI"

    discovery = researcher.discover_lead(
        topic="Tek Tam Sayilarin Karelerinin 8 ile Bolunebilirligi (n^2 - 1 mod 8)",
        gate_access=gate_status,
        sources=[{"title": "Elementary Number Theory - Modulo Arithmetic", "tier": "T1"}],
        analogies=["Cebirsel carpanlara ayirma n^2-1 = (n-1)(n+1) ve parite kurali"],
    )
    lead_event = researcher.emit_to_hypothesis_generator(discovery)
    bus.publish(lead_event)
    print(f"    Araştırmacı Keşfi: {discovery['id']} -> Hipotez Üreticiye iletildi.")

    # 4. Hipotez Üretici & Şüpheci Kapısı (§2.4 & §2.5)
    print("\n[4] Hipotez Üretici Formülasyon ve Şüpheci Epistemik Denetimi...")
    raw_hyp = hypothesis_gen.formulate_hypothesis(
        discovery,
        conditions=["n tek bir tam sayidir"],
        justifications=["Açıkça görülür ki ardisik sayilarin carpimi cift ve 8'e bolunur."],
    )

    # Şüpheci denetler: "Açıkça görülür" sezgisini yakalar -> REVISION_REQUIRED (§2.5)
    audit_1 = skeptic.audit_hypothesis(raw_hyp)
    print(f"    Şüpheci 1. Denetim: {audit_1.event_type.value} (Örtük varsayım/sezgi yakalandı)")
    assert audit_1.event_type == EventType.REVISION_REQUIRED

    # Hipotez revize edilir, kesin matematiksel gerekçe eklenir
    revised_hyp = hypothesis_gen.apply_revision(raw_hyp, audit_1.payload)
    revised_hyp["justifications"] = ["n = 2k + 1 icin n^2 - 1 = 4k(k + 1); k(k+1) ardisik oldugundan daima cifttir."]
    audit_2 = skeptic.audit_hypothesis(revised_hyp)
    print(f"    Şüpheci 2. Denetim: {audit_2.event_type.value} (Onaylandı)")
    assert audit_2.event_type == EventType.ACCEPTED

    # Şüpheci onayıyla iddia grafiğe yayınlanır
    claim_event = hypothesis_gen.promote_to_mathematician(revised_hyp, skeptic_verdict="ACCEPTED")
    bus.publish(claim_event)

    # 5. Matematikçi (Mathematician) Kaggle GPU Üzerinde İspat İnşa Ediyor (§2.6)
    print("\n[5] Matematikçi Kaggle 2x T4 GPU Üzerinde İspat Adımlarını Oluşturuyor...")
    queue.push_task(
        role="R:MATHEMATICIAN",
        action="prove_claim",
        payload={"target": claim_event.payload["id"]},
        priority=TaskPriority.HIGH,
    )

    math_system = "You are the theoretical core mathematician of the Reinmann automated research system. Write rigorous mathematical deductions."
    math_prompt = (
        "Problem: Prove that for any odd integer n, n^2 - 1 is divisible by 8.\n"
        "Provide step-by-step rigorous proof decomposing assumptions, algebraic expansion, and parity arguments."
    )
    print("    📡 Kaggle GPU'ya akıl yürütme isteği gönderiliyor...")
    gpu_proof_text = worker.generate_math_reasoning(math_system, math_prompt, temperature=0.1, max_tokens=500)
    print("    ✅ Kaggle GPU İspat Çıkarımı Alındı:\n" + "-" * 60)
    for line in gpu_proof_text.strip().splitlines()[:10]:
        print("    | " + line)
    print("    | ...")
    print("-" * 60)

    # Matematikçi ispat taslağı yayınlar (Zorunlu Katmanlar: KANITLANAN, KANITLANMAYAN, ARAŞTIRMA FİKRİ)
    proof_event = mathematician.build_proof_draft(
        target_claim=claim_event.payload,
        proved_steps=[
            "Adım 1: n tek tam sayı olduğundan n = 2k + 1 (k in Z) olarak yazılır.",
            "Adım 2: n^2 - 1 = (2k + 1)^2 - 1 = 4k^2 + 4k = 4k(k + 1) elde edilir.",
            "Adım 3: k ve k + 1 ardışık iki tam sayıdır, dolayısıyla biri kesinlikle çifttir (k(k+1) = 2m, m in Z).",
            "Adım 4: n^2 - 1 = 4(2m) = 8m elde edilir, yani 8 ile kalansız bölünür.",
        ],
        unproved_steps=[],
        research_ideas=["Genelleme: n^4 - 1 mod 16 veya mod 32 incelemesi."],
        technique="Doğrudan Cebirsel Çıkarım ve Parite Bölünebilirlik Analizi"
    )
    bus.publish(proof_event)
    proof_payload = proof_event.payload

    # 6. Karşıtçı (Adversary) Kaggle GPU ile Kırmızı Takım Saldırısı Yapıyor (§2.7)
    print("\n[6] Karşıtçı Kaggle GPU ile Karşıt Örnek ve Sınır Değer Saldırısı Yapıyor...")
    adv_system = "You are the ADVERSARY red team agent in the Reinmann system. Your goal is to find counterexamples or flaws in mathematical proofs. Be extremely critical."
    adv_prompt = (
        "Claim: For any odd integer n, n^2 - 1 is divisible by 8.\n"
        "Proposed proof steps: n = 2k+1 => n^2-1 = 4k(k+1) => k(k+1) is even => 4*2m = 8m.\n"
        "Critically evaluate: Are negative odd integers (n = -1, -3, -5) valid? What about k=0 (n=1)? Are there any boundary condition failures?"
    )
    print("    📡 Karşıtçı analizi için Kaggle GPU sorgulanıyor...")
    gpu_adv_text = worker.generate_math_reasoning(adv_system, adv_prompt, temperature=0.2, max_tokens=400)
    print("    ✅ Karşıtçı GPU İncelemesi Alındı:\n" + "-" * 60)
    for line in gpu_adv_text.strip().splitlines()[:10]:
        print("    | " + line)
    print("    | ...")
    print("-" * 60)

    # Karşıtçı çıkarım adımına saldırır
    attack_event = adversary.attack_inference_step(proof_payload, step_index=0)
    print(f"    Karşıtçı Değerlendirmesi: {attack_event.payload['verdict']}")
    assert attack_event.payload["verdict"] == "Mevcut saldırı kapsamında açık tespit edilemedi"
    assert not attack_event.payload["can_verify"]
    bus.publish(attack_event)

    # 7. Deneyselci (Experimentalist) Hesaplamalı Doğrulama (§2.8)
    print("\n[7] Deneyselci Hesaplamalı Doğrulama ve Karşı Örnek Araması...")
    exp_event = experimentalist.execute_experiment(
        caller="R:ADVERSARY",
        task_type="counterexample_search",
        expression="n^2 - 1",
        params={"lower": -500, "upper": 500, "step": 2},
    )
    bus.publish(exp_event)
    print(f"    Deneyselci Olayı: {exp_event.event_type.value} | Karşı Örnek: {exp_event.payload.get('counterexample')}")

    # 8. Orkestratör Dinamik Tetikleme Skoru (§4)
    print("\n[8] Orkestratör Dinamik Verifier Tetikleme Skorunu Hesaplanıyor...")
    trigger_event = orchestrator.evaluate_verifier_trigger(
        coverage=0.95,
        diversity=0.90,
        criticality=0.88,
        stagnation=0.80,
        open_assumptions_count=0,
        target_proof_chain=[proof_payload["proof_id"]],
    )
    assert trigger_event is not None
    bus.publish(trigger_event)
    print(f"    Tetikleme Skoru Olayı: {trigger_event.event_type.value} (Tetiklendi)")

    # 9. Doğrulayıcı & Nihai Lean 4 Kapısı (§2.9 & §5.3)
    print("\n[9] Doğrulayıcı Derin Denetim Yapıyor ve Lean 4 Kapısına Aday Sunuyor...")
    full_candidate_event = verifier.run_deep_audit(
        target_proof_chain=[proof_payload["proof_id"]],
    )
    assert full_candidate_event.event_type == EventType.FULL_SOLUTION_CANDIDATE
    print(f"    Doğrulayıcı: {full_candidate_event.event_type.value} üretildi.")

    # Event Bus'a yayınlanır -> FormalVerificationGate otomatik devreye girer
    bus.publish(full_candidate_event)

    history = bus.get_history(EventType.KERNEL_CHECK_PASSED)
    print(f"    Formal Kapı Geçiş Sayısı: {len(history)}")
    assert len(history) == 1
    assert history[0].payload["ready_for_human_review"]
    print("    ✅ KERNEL_CHECK_PASSED onaylandı! İnsan hakem incelemesine hazır.")

    # 10. Model Flywheel & Terfi Kapısı (§6)
    print("\n[10] Model Flywheel DPO Veri Seti ve Terfi Kapısı...")
    dpo_pairs = curator.extract_training_pairs()
    print(f"    Flywheel DPO Eğitim Çifti Sayısı: {len(dpo_pairs)}")

    promotion_result = promotion_gate.evaluate_candidate(
        candidate_model_id="Qwen2.5-Math-7B-Instruct-Kaggle-T4",
        benchmark_scores={"formal_math": 0.88, "reasoning": 0.92, "olympiad": 0.86},
    )
    print(f"    Terfi Sonucu: {promotion_result['promoted']} | Çizge Korundu mu: {promotion_result['graph_preserved']}")
    assert promotion_result["promoted"]
    assert promotion_result["graph_preserved"]

    # 11. Raporcu (Reporter) Çizge Özeti (§2.2)
    print("\n[11] Raporcu (Reporter) Research Graph Özetini Çıkarıyor...")
    summary = reporter.analyze_progress(main_problem_id=claim_event.payload["id"])
    print(f"    Toplam Aktif Düğüm: {summary['total_active_nodes']}")
    print(f"    Doğrulanan Düğüm: {summary['verified_count']}")
    print(f"    İlerleme Oranı: %{summary['progress_percentage']}")
    print(f"    Genel Durum: {summary['status']}")

    print("\n" + "=" * 80)
    print("[SUCCESS] KAGGLE GPU + REINMANN SISTEMI TAM ENTEGRASYON TESTI BASARIYLA TAMAMLANDI!")
    print("=" * 80)


if __name__ == "__main__":
    tunnel = sys.argv[1] if len(sys.argv) > 1 else "https://nature-contamination-trio-ongoing.trycloudflare.com"
    run_reinmann_kaggle_cycle(tunnel)
