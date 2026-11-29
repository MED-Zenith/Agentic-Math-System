"""
tools/build_astra_referee_task.py — GPT-6 Astra Yüce Hakem (Supreme Oracle) Kaggle Görevi Derleyicisi

İşlev:
1. Round 4'te üretilen en kritik dönüm noktası lemmalarını seçer.
2. Bu lemmaları Kaggle Community Benchmarks (@kbench.task) standart Python görev dosyasına dönüştürür.
3. 'kaggle benchmarks tasks run <task> -m gpt-6-astra' ile doğrudan GPT-6 Astra'nın analitik hakemliğini çalıştırır.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BENCH_DIR = ROOT / "ops" / "kaggle" / "benchmark_task"
BENCH_DIR.mkdir(parents=True, exist_ok=True)
TASK_FILE = BENCH_DIR / "astra_referee_task.py"

# En kritik 5 Yüce Hakem Problemi
PIVOTAL_LEMMAS = [
    {
        "id": "LEMMA-BRIDGE-1",
        "title": "Coulomb Repulsion Energy Divergence at Zero Collision",
        "statement": (
            "Let H_t(z) be the de Bruijn-Newman family satisfying partial_t H_t = -1/4 partial_z^2 H_t. "
            "Let {z_j(t)} be its zeros. The interaction potential is V(t) = -sum_{j < k} log |z_j(t) - z_k(t)|. "
            "Prove that as min_{j != k} |z_j(t) - z_k(t)| -> 0, V(t) -> +infty and dV/dt >= 0 under the Dyson flow, "
            "constituting an insurmountable barrier against real zero collisions."
        )
    },
    {
        "id": "LEMMA-BRIDGE-2",
        "title": "Bifurcation Obstruction for Real Analytic Heat Flow",
        "statement": (
            "Prove that a real entire function evolving under backward heat flow partial_t f = -1/4 f'' "
            "cannot produce non-real zeros unless at least two real zeros coalesce into a multiple root. "
            "Deduce that absence of real zero collisions implies preservation of real-rootedness."
        )
    },
    {
        "id": "LEMMA-BRIDGE-3",
        "title": "Montgomery Level Repulsion Prohibits Finite-Time Merging",
        "statement": (
            "Show that under Montgomery's pair correlation R_2(u) = 1 - (sin(pi u)/(pi u))^2, "
            "the probability measure of zero spacing P(|gamma_j - gamma_{j+1}| <= epsilon) decays as O(epsilon^3) as epsilon -> 0, "
            "implying almost-sure collision-free flow down to t = 0."
        )
    },
    {
        "id": "LEMMA-BRIDGE-4",
        "title": "Rigorous Equivalence of Collision-Free Flow and the Riemann Hypothesis",
        "statement": (
            "Prove that if H_t(z) has only real zeros for t > 0 and no real zeros collide as t -> 0^+, "
            "then the de Bruijn-Newman constant Lambda <= 0. Combining this with the Rodgers-Tao theorem (Lambda >= 0), "
            "conclude that Lambda = 0, which is logically equivalent to the Riemann Hypothesis."
        )
    },
    {
        "id": "LEMMA-BRIDGE-5",
        "title": "Adversarial Integrity Check: Absence of Escape into C \\ R",
        "statement": (
            "Critique the following adversarial attack: 'Can a sequence of zeros escape to infinity in the complex plane "
            "without colliding on the real axis?' Prove using Phragmen-Lindelof and order-1 growth of Xi(s) that "
            "no zeros can enter from infinity for finite t."
        )
    }
]

code_content = '''"""
Kaggle Benchmark Task: Reinmann RH Supreme Referee (GPT-6 Astra)
"""
import kaggle_benchmarks as kbench

PIVOTAL_LEMMAS = ''' + json.dumps(PIVOTAL_LEMMAS, indent=2) + '''

@kbench.task(name="Reinmann RH Supreme Referee")
def evaluate_rh_foundation() -> bool:
    """GPT-6 Astra evaluates the 5 pivotal mathematical bridge lemmas."""
    print("=== REINMANN RH YÜCE HAKEM İNCELEMESİ (GPT-6 ASTRA) ===")
    
    passed_all = True
    for item in PIVOTAL_LEMMAS:
        lemma_id = item["id"]
        title = item["title"]
        stmt = item["statement"]
        
        prompt = f"""You are the Supreme Chief Referee of the Reinmann Mathematical Research Engine.
Examine this pivotal Riemann Hypothesis bridge lemma with uncompromising mathematical rigor.

Lemma ID: {lemma_id}
Title: {title}
Statement:
{stmt}

Your task:
1. Provide a rigorous mathematical assessment of whether this proposition is analytically sound.
2. Verify all boundary conditions, asymptotic behaviors, and growth orders.
3. Expose any hidden gaps or assumptions.
4. Give a certified verdict: [VERDICT: ACCEPTED] or [VERDICT: REVISION_REQUIRED] with an Epistemic Certainty Score [SCORE: 0-100].
"""
        print(f"\\n--- İNCELENİYOR: {lemma_id}: {title} ---")
        response = kbench.llm.prompt(prompt)
        print(response)
        
        if "[VERDICT: ACCEPTED]" not in str(response):
            passed_all = False
            
    return passed_all
'''

with open(TASK_FILE, "w", encoding="utf-8") as f:
    f.write(code_content)

print(f"Kaggle Benchmark Yüce Hakem Görevi oluşturuldu: {TASK_FILE}")
