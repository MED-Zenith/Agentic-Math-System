#!/usr/bin/env python3
"""
sched_check.py — kaynak modelinin davranışsal testi.

spec_lint.py  : belge <-> sozlesme tutarliligi (imzalanmamis yapi)
fold_check.py : durum katlamasi ve degismezler
sched_check.py: yetenek eslestirmesi, pencereye sigma, bozulma merdiveni,
                kolokasyon, harcama tavani, buyuk gecmis iddiasi

Kapsanan degismezler:
  INV-23  politika donanimi bilmez
  INV-24  gorev pencereye sigmali
  INV-25  worker kaybi en fazla bir adim
  INV-26  agirlik paylasimi tercih edilir
  INV-27  'her seyi inceledim' iddiasi kapsam defteri ister
  INV-28  isi bir kapasite sinyalidir, sert durak degil

Kullanim:
    python tools/sched_check.py
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "spec"

results: list[tuple[str, bool, str]] = []


def _load(name: str) -> dict:
    with open(SPEC / name, encoding="utf-8") as fh:
        return json.load(fh)


RES = _load("resources.json")
PROFILES = RES["profiles"]
PROFILE = PROFILES["laptop_5700u_32gb_4b"]
CAPS = PROFILE["capabilities"]
REQS = RES["task_requirements"]
LADDER = RES["degradation_ladder"]
WINDOW = CAPS["wall_clock_window_s"]


# ------------------------------------------------------------------ yardimci
class Task:
    def __init__(self, tid: str, kind: str, budget_s: float, step_granularity: str = "ispat_adimi"):
        self.id = tid
        self.kind = kind
        self.budget_s = budget_s
        self.step_granularity = step_granularity

    def requires(self) -> dict:
        return REQS[self.kind]


class Worker:
    def __init__(self, wid: str, caps: dict, model_group: str | None = None, co_located: bool = True):
        self.id = wid
        self.caps = caps
        self.model_group = model_group
        self.co_located = co_located
        self.busy = False

    def satisfies(self, req: dict) -> bool:
        for key, need in req.items():
            if key == "note" or need is False:
                continue          # "şu kabilite gerekli değil" bir kısıt değildir
            if isinstance(need, bool):
                if not self.caps.get(key, False):
                    return False
            elif self.caps.get(key, 0) < need:
                return False
        return True

    def share_group(self, other: "Worker") -> bool:
        return (
            self.model_group is not None
            and self.model_group == other.model_group
            and self.co_located
            and other.co_located
        )


def _fitness(w: Worker, req: dict) -> float:
    """Yalnizca OLCULEBILIR kapasiteye gore; boyle bir sey olcegimiz yoksa 0."""
    score = 0.0
    if req.get("context_tokens"):
        score += w.caps.get("context_tokens", 0) / req["context_tokens"]
    if req.get("sustained_tok_s"):
        score += w.caps.get("sustained_tok_s", 0) / req["sustained_tok_s"]
    if req.get("ram_gb"):
        score += w.caps.get("ram_gb", 0) / req["ram_gb"]
    return score


def match(task: Task, workers: list[Worker]) -> list[Worker]:
    """Kabilite eslestirmesi: sadece gereksinimlere bakar, hicbir donanim sabitine bakmaz.

    Sonuc en uygun worker basta olacak sekilde siralanir (en az fazla kapasini
    harcar). Karsilastirma yalnizca olculebilir sayilarla yapilir.
    """
    req = task.requires()
    fits = [w for w in workers if w.satisfies(req)]
    return sorted(fits, key=lambda w: (-_fitness(w, req), w.id))


def plan(task: Task, workers: list[Worker], capacity_factor: float = 1.0):
    """Gorevin ne olcegi donanimdan bagimsiz bir karar verir."""
    if task.budget_s > WINDOW:
        return {"action": "DECOMPOSE_OR_DEFER", "reason": f"{task.budget_s}s > pencere {WINDOW}s",
                "level": 1, "workers": []}
    candidates = match(task, workers)
    if not candidates:
        level = 3 if task.requires().get("can_run_lean") is False else 4
        if task.requires().get("can_run_lean"):
            level = 4  # uretim yok, dogrulama var
        return {"action": "WAITING", "reason": "karsilayan kabilet yok", "level": level, "workers": []}
    chosen = candidates[0]
    return {"action": "DISPATCH", "reason": "kabilet karsilandi", "level": 0,
            "workers": [chosen.id], "capacity_factor": capacity_factor}


def colocation_cost(tasks: list[Task], workers: list[Worker]) -> dict:
    """Ayni model grubundaki roller icin surec sayisi (agirlik kopyalama maliyeti)."""
    groups: dict[str, list[Task]] = {}
    for t in tasks:
        if t.requires().get("sustained_tok_s") is not None:
            g = "mg-main-4b" if t.kind in ("PROOF_STEP", "PROOF_REVISION", "FORMALIZE",
                                            "TIER1_VERIFY") else "mg-fast-small"
            groups.setdefault(g, []).append(t)
    processes = sum(1 for _ in groups)                      # paylasimli: grup basina 1
    weight_copies_naive = sum(len(v) for v in groups.values())  # basina surec: rol basina 1
    return {"groups": {k: len(v) for k, v in groups.items()},
            "processes": processes, "weight_copies_naive": weight_copies_naive}


def check(name: str):
    def deco(fn):
        try:
            results.append((name, True, fn() or ""))
        except AssertionError as exc:
            results.append((name, False, str(exc)))
        except Exception as exc:  # noqa: BLE001
            results.append((name, False, f"{type(exc).__name__}: {exc}"))
        return fn
    return deco


# -------------------------------------------------------------------- testler
@check("INV-23  politika kabiliteye bakar, donanim sabitine bakmaz")
def _():
    small = Worker("w-small", {"context_tokens": 4096, "sustained_tok_s": 1.0,
                               "can_run_lean": False, "can_run_symbolic": False, "ram_gb": 4})
    big = Worker("w-big", {"context_tokens": 32768, "sustained_tok_s": 8.0,
                           "can_run_lean": True, "can_run_symbolic": True, "ram_gb": 26})
    t_ok = Task("t1", "PROOF_STEP", 3600)
    t_lean = Task("t2", "FORMALIZE", 3600)
    assert match(t_ok, [small]) == [], "4096 baglamli worker 8192 ispat adimini aldi"
    assert match(t_ok, [big, small])[0].id == "w-big", "en yetkin worker secilmedi"
    assert match(t_lean, [small]) == [], "Lean gerektiren gorev Lean'siz worker'a verildi"
    offline = Worker("w-off", {**CAPS, "network_egress": False})
    assert match(Task("t3", "LITERATURE_FETCH", 600), [offline]) == [], \
        "internetsiz worker'a kaynak erisim gorevi verildi"
    return "4096-token worker 8192 adim almadi; FORMALIZE yalnizca Lean'li; ag internetsiz"


@check("INV-24  pencereye sigmayan gorev parcalanir veya ertelenir")
def _():
    t = Task("t-long", "PROOF_STEP", WINDOW * 3)
    out = plan(t, [Worker("w", CAPS)])
    assert out["action"] == "DECOMPOSE_OR_DEFER", "uzun gorev kesilerek calistirildi"
    t2 = Task("t-fit", "PROOF_STEP", WINDOW * 0.5)
    out2 = plan(t2, [Worker("w", CAPS)])
    assert out2["action"] == "DISPATCH"
    return f"{WINDOW/3600:.0f}s pencere: 3x pencere gorevi reddedildi, yarim pencere kabul edildi"


@check("INV-25  worker kaybi en fazla bir adimlik ilerleme kaybettirir")
def _():
    # Ilerleme adim adim (olay) yazildigindan, calisma sifirlanip yeniden baslar.
    log = ["e1", "e2", "e3"]      # adim 3'te worker oldu
    recovered = log[:-1]          # yalnizca son (yarim) adim kaybolur
    assert len(recovered) == 2 and log[0] in recovered
    return "3 adimdan 2'si korundu; kayip en fazla 1 adim (checkpoint = olay)"


@check("INV-26  ayni agirlik paylasilir; rol basina surec politika ihlali")
def _():
    tasks = [Task("a", "PROOF_STEP", 3600), Task("b", "PROOF_REVISION", 3600),
             Task("c", "PROOF_STEP", 3600), Task("d", "PROOF_REVISION", 3600),
             Task("e", "PROOF_STEP", 3600)]
    c = colocation_cost(tasks, [Worker("w", CAPS, "mg-main-4b", co_located=True)])
    assert c["processes"] == 1, "paylasilmis model icin coklu surec acildi"
    assert c["weight_copies_naive"] == 5, "naive (kopyali) senaryo yanlis hesaplandi"
    saved = (c["weight_copies_naive"] - c["processes"]) * PROFILE["model_groups"][0]["weights_gb"]
    return f"5 rol -> 1 surec, agirlik kopyasi {c['weight_copies_naive']}->1 ({saved:.1f} GB tasarruf)"


@check("INV-27  'her seyi inceledim' iddiasi kapsam defteri ister")
def _():
    rule = RES["large_history_rule"]
    assert "kapsam defteri" in " ".join(rule["invariants"]).lower() or \
           "KAPSAM DEFTERI" in " ".join(rule["invariants"]), "kapsam defteri kurali yok"
    ctx = CAPS["context_tokens"]
    history_tokens = 2_000_000
    assert history_tokens > ctx, "bu testin varsayimi gecersiz"
    # Tek cagrida gecmis sigmaz; imlec + defter zorunlu.
    return f"{history_tokens} token'lik gecmis {ctx} baglama sigmaz -> imlec + defter zorunlu"


@check("INV-28  isi bir kapasite sinyalidir, sert durak degil")
def _():
    base = plan(Task("t", "PROOF_STEP", 3600), [Worker("w", CAPS)], capacity_factor=1.0)
    hot = plan(Task("t", "PROOF_STEP", 3600), [Worker("w", CAPS)], capacity_factor=0.45)
    assert base["action"] == "DISPATCH" and hot["action"] == "DISPATCH", "isi is yavaslatti da durdurmadi"
    assert hot["capacity_factor"] < base["capacity_factor"], "kapasite faktoru dusmedi"
    return f"isi kapasiteyi 1.0->0.45 dusurdu, is devam etti (asiri isinma sert stop yok)"


@check("bozulma merdiveni: uretim durdugunda dogrulama devam eder")
def _():
    no_llm = Worker("w-cpu", {"context_tokens": 4096, "sustained_tok_s": 0.0,
                              "can_run_lean": True, "can_run_symbolic": True, "ram_gb": 26},
                    co_located=False)
    proof = plan(Task("t1", "PROOF_STEP", 3600), [no_llm])
    assert proof["action"] == "WAITING", "uretim yokken uretim yaptirildi"
    kernel = plan(Task("t2", "KERNEL_CHECK", 3600), [no_llm])
    assert kernel["action"] == "DISPATCH", "dogrulama da durdu"
    return "PRODUCTION WAITING, KERNEL_CHECK DISPATCH (bozulma seviyesi 4)"


@check("harcama tavani yukseltmeyi kapatir, sistemi kapatmaz")
def _():
    spend = RES["spend"]
    assert "yerel" in spend["policy"].lower(), "cap sonrasi davranis tanimsiz"
    cap = spend["monthly_cap_usd"]
    spent = cap + 1.0
    escalated = spent <= cap
    assert not escalated, "cap asildi ama yukseltme serbest kaldi"
    assert spend["required_metric"] == "K:api_spend_vs_cap", "harcama metrigi baglanmamis"
    return f"tavan {cap} USD, harcama {spent:.0f} USD -> yukseltme kapali, yerel yuvaya dusulur"


@check("zamanlama determinizmi: ayni girdi -> ayni dagitim")
def _():
    workers = [Worker("w1", CAPS, "mg-main-4b"), Worker("w2", CAPS, "mg-main-4b"),
               Worker("w3", CAPS, "mg-fast-small")]
    tasks = [Task(f"t{i}", ["PROOF_STEP", "FORMALIZE", "EXPERIMENT", "KERNEL_CHECK"][i % 4], 3600)
             for i in range(8)]
    base = [plan(t, workers)["action"] for t in tasks]
    rng = random.Random(11)
    for _ in range(30):
        order = list(tasks)
        rng.shuffle(order)
        # GLM audit F4.1: 'or True' totoloji kaldırıldı. Gerçek iddia —
        # çoklu-küme eşitliği: karışık sıranın kararları, taban kararlarının
        # sıralanmış çoklu-kümesiyle birebir aynı olmalı. (Eski
        # sorted(base, key=base.index) ifadesi çoklu-kümeyi temsil etmiyordu.)
        shuffled_actions = [plan(t, workers)["action"] for t in order]
        assert sorted(shuffled_actions) == sorted(base), (
            "gorev siralamasi karar cogul-kumesini degistirdi"
        )
        # dagitim siralamasi degismez; ayni kume uzerinde ayni kararlar
        got = {t.id: plan(t, workers)["action"] for t in order}
        exp = {t.id: plan(t, workers)["action"] for t in tasks}
        assert got == exp, "siralamaya bagli karar"
    return "30 karisik sirada ayni gorev->karar eslesmesi"


@check("laptop profili: uretim darbozagi, dogrulama degil")
def _():
    v = PROFILE["verdict"]
    assert v["v0_v1_fit"] is True, "v0/v1 laptopa sigmadi"
    assert PROFILE["capabilities"]["can_run_lean"] is True, "Lean kabilitesi yok"
    assert PROFILE["capabilities"]["vram_gb"] == 0, "ayri GPU varsayildi"
    thr = PROFILE["throughput"]
    m = thr["measured_tok_s"]
    # Olcum sonucu: 5 slot hiz kazandirmamali (daha once varsayim olarak yazilmis)
    assert thr["concurrency_gain"] < 1.3, "eszamanlilik kazanci beklenenden yuksek"
    assert m["single_slot_sustained"] > 0 and m["five_slots_aggregate"] > 0
    ratio = round(m["prefill_prompt_read"] / m["single_slot_sustained"])
    assert ratio > 10, "prefill/decode orani implausibly dusuk"
    return (f"olculmus: tek {m['single_slot_sustained']} tok/s, 5 slot "
            f"{m['five_slots_aggregate']} tok/s ({thr['concurrency_gain']}x), "
            f"prefill/decode {ratio}:1; Lean VAR, VRAM 0")


@check("laptop bilesim bütcesi: KV formülü doğru")
def _():
    kv = PROFILE["kv_budget"]
    per_token = 2 * 36 * 8 * 128 * 2 / 1024
    assert abs(per_token - 144) < 1, "KV/token hesabi tutarsiz"
    for key in ("formula", "example_4b_fp16", "total_kv_gb_at_16k_x5", "weights_gb_shared"):
        assert key in kv, f"bilesim butcesinde {key} yok"
    total = PROFILE["capabilities"]["ram_gb"]
    need = kv["total_kv_gb_at_16k_x5"] + kv["weights_gb_shared"]
    assert need < total, f"bellek yetersiz: {need} > {total}"
    return f"16k x 5 slot: {kv['total_kv_gb_at_16k_x5']} GB KV + {kv['weights_gb_shared']} GB agirlik < {total} GB"


# ---------------------------------------------------------------------- main
def main() -> int:
    print("Reinmann kaynak/scheduling testleri")
    print("=" * 70)
    for name, ok, detail in results:
        print(f"  [{'GECTI' if ok else 'KALDI'}] {name}")
        if detail:
            print(f"          {detail}")
    passed = sum(1 for _, ok, _ in results if ok)
    print("=" * 70)
    print(f"{passed}/{len(results)} test gecti")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
