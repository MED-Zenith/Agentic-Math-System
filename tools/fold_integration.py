"""Aggregate surum kurali — CANLI TEST (GPU gerekmez).

BULGU (T4 kosusu 12, 2026-09-30):
  Matematikci ajani 5 olay uretiyordu:
    E:AssumptionDeclared  agg=N-0001     ver=1
    E:AssumptionDeclared  agg=N-0001     ver=2
    E:ProofStepPublished  agg=N-0001#S1  ver=3   <- OLUM MEKTUBU
    E:ProofStepPublished  agg=N-0001#S2  ver=4   <- OLUM MEKTUBU
    E:ProofStepPublished  agg=N-0001#S3  ver=5   <- OLUM MEKTUBU
  graph/fold.py "surum atladi: 3/4/5" yazip DAGUM = 0 verdi.
  Bu, "olay uretiyor ama graph={}" belirtisinin KOK NEDENI.

  spec/event_contract.json: "aggregate_version: monoton artan,
  AYNI aggregate icin 1,2,3..." -> her aggregate kendi dizisinden
  baslar. Eski kod TEK sayaci tum aggregate'lar arasinda paylasiyordu.

KAPSAM
  Ajan to_events() ciktisini alir, fold.Graph'e uygular ve sonucu
  denetler. Gercek model GEREKMEZ — sema uyumlu sabit veri yeterlidir.
  Amac kod yolunu (version -> fold -> status) test etmektir.

Kullanim:  python tools/fold_integration.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"  [{'OK ' if cond else 'HATA'}] {name}"
          + (f"  -> {detail}" if detail else ""))
    return cond


print("=" * 70)
print("AGGREGATE SURUM KURALI — CANLI KATLAMA TESTI")
print("=" * 70)

from reinmann.agents.mathematician.agent import Mathematician
from reinmann.agents.adversary.agent import Adversary
from reinmann.graph import fold

# ---------------------------------------------------------------- mathematician
print("\n>> 1) Matematikci: surum dizisi + katlama")
data = {
    "type": "proof_attempt",
    "role": "R:MATHEMATICIAN",
    "claim": "For all n, n^2+3n+2=(n+1)(n+2).",
    "assumptions": ["A1: n is natural", "A2: distributive law"],
    "steps": [
        {"n": 1, "text": "Expand.", "justification": "distributive",
         "uses": ["A2"]},
        {"n": 2, "text": "Collect.", "justification": "commutativity",
         "uses": ["A2"]},
        {"n": 3, "text": "Conclude.", "justification": "identical",
         "uses": ["A1"]},
    ],
}
m = Mathematician(agent_id="A-0001")
evs = m.to_events(data, node_id="N-0001", correlation_id="C-0001")
print(f"\n  {len(evs)} olay:")
for e in evs:
    print(f"    {e.event_type:<26} agg={e.aggregate_id:<14} "
          f"v={e.aggregate_version}")

# KURAL: her aggregate icin 1'den baslar, atlama yok
by_agg: dict[str, list[int]] = {}
for e in evs:
    by_agg.setdefault(e.aggregate_id, []).append(e.aggregate_version)
ok_seq = True
for agg, vs in by_agg.items():
    if vs != list(range(1, len(vs) + 1)):
        ok_seq = False
        print(f"    HATA: {agg} surumleri {vs}, 1..{len(vs)} olmali")
check("her aggregate 1'den baslar, atlama yok", ok_seq, str(by_agg))
check("farkli aggregate'lar var (adimlar ayri)", len(by_agg) == 4,
      f"{len(by_agg)} aggregate: {list(by_agg)}")

# KATLAMA
g = fold.Graph()
for e in evs:
    g.apply(e.to_dict())
print(f"\n  uygulanan={len(g.applied)}  durum={dict(g.status)}")
print(f"  celiski={len(g.conflicts)}  olum mektubu={len(g.dead_letters)}")
for dl in g.dead_letters:
    print(f"    OLUM: {dl}")
check("katlama sonrasi durum BOS DEGIL", bool(g.status), str(dict(g.status)))
check("OLUM MEKTUBU YOK", not g.dead_letters, f"{len(g.dead_letters)} adet")
check("celiski yok", not g.conflicts, f"{len(g.conflicts)} adet")
check("her adim S:PROPOSED",
      sum(1 for v in g.status.values() if v == "S:PROPOSED") == 3,
      str(g.status))

# ---------------------------------------------------------------- adversary
print("\n>> 2) Adversary: bulgular ayri aggregate")
adata = {
    "type": "attack_report",
    "role": "R:ADVERSARY",
    "target_id": "N-0002",
    "status": "GAP_FOUND",
    "scope": {"classes_attempted": ["A:BOUNDARY_CASE"],
              "steps_examined": 3},
    "findings": [
        {"step": 1, "problem": "assumes n>2", "reason": "edge",
         "required_condition": "n>=0", "counterexample": "n=0",
         "severity": "HIGH"},
        {"step": 2, "problem": "cites lemma X", "reason": "unproven",
         "required_condition": "lemma X", "counterexample": "",
         "severity": "MEDIUM"},
    ],
}
a = Adversary(agent_id="A-0002")
aevs = a.to_events(adata, node_id="N-0002", correlation_id="C-0002")
print(f"\n  {len(aevs)} olay:")
for e in aevs:
    print(f"    {e.event_type:<30} agg={e.aggregate_id:<16} "
          f"v={e.aggregate_version}")

g2 = fold.Graph()
for e in aevs:
    g2.apply(e.to_dict())
print(f"\n  uygulanan={len(g2.applied)}  durum={dict(g2.status)}")
print(f"  celiski={len(g2.conflicts)}  olum mektubu={len(g2.dead_letters)}")
for dl in g2.dead_letters:
    print(f"    OLUM: {dl}")
check("adversary durumu BOS DEGIL", bool(g2.status), str(dict(g2.status)))
# INV-10: "temiz" ilan etmek icin TUM makine siniflari denenmis olmali.
# Test verisi yalnizca BIR sinif denedi -> dogru olarak reddedildi.
# Bu bir hata DEGIL, kuralin calistiginin kaniti.
inv10 = [dl for dl in g2.dead_letters if "INV-10" in dl[1]]
check("INV-10 eksik kapsami REDDETTI (dogru davranis)", len(inv10) == 1,
      inv10[0][1] if inv10 else "kapsam kaydi yetersiz yazilmadi")

# TAM kapsamla tekrar: tum MACHINE siniflari denenmis olmali
#
# DUZELTME (2026-10-02): bu blok eskiden hem "tam kapsam KABUL" hem
# "S:ATTACKED_CLEAN yazildi" diyordu — ama `adata` icinde BULGU
# (findings) vardir. Yani test, bulgu varken 'temiz' yazilmasini
# bekliyordu.
#
# Bu, spec'e aykiridir:
#   spec/statuses.json  S:ATTACKED_CLEAN = "Kayitli saldiri kapsami
#   uygulandi, ACIK BULUNMADI."
# Olcum: tools/false_claim_probe.py — karitici "The claim is false"
# dedi (status GAP_FOUND) ve ayni anda iddia S:ATTACKED_CLEAN oldu.
#
# Asagida IKI senaryo ayrildi:
#   (a) tam kapsam + BULGU YOK  -> S:ATTACKED_CLEAN  (dogru)
#   (b) tam kapsam + BULGU VAR   -> S:ATTACKED_CLEAN YAZILMAZ
# Ikisi de eskiden tek blokta test ediliyordu ve (b) yanlis geciyordu.
from reinmann.graph.fold import MACHINE

tam_kapsam = {
    "classes_attempted": sorted(MACHINE),
    "steps_examined": 12,
    "boundary_cases_tested": 2,
}

# (a) bulgu YOK
adata_clean = dict(adata)
adata_clean["scope"] = tam_kapsam
adata_clean["findings"] = []
adata_clean["status"] = "NO_DEFECT_IN_SCOPE"
a2 = Adversary(agent_id="A-0003")
g4 = fold.Graph()
for e in a2.to_events(adata_clean, node_id="N-0003", correlation_id="C-0003"):
    g4.apply(e.to_dict())
print(f"\n  (a) tam kapsam + bulgu YOK: durum={dict(g4.status)}")
for dl in g4.dead_letters:
    print(f"    OLUM: {dl}")
check("(a) tam kapsam, bulgu yok -> KABUL", not g4.dead_letters,
      f"{len(g4.dead_letters)} olum")
check("(a) S:ATTACKED_CLEAN yazildi",
      "S:ATTACKED_CLEAN" in g4.status.values(), str(dict(g4.status)))

# (b) bulgu VAR
adata_gap = dict(adata)
adata_gap["scope"] = tam_kapsam
g5 = fold.Graph()
for e in a2.to_events(adata_gap, node_id="N-0004", correlation_id="C-0004"):
    g5.apply(e.to_dict())
print(f"  (b) tam kapsam + bulgu VAR: durum={dict(g5.status)}")
for dl in g5.dead_letters:
    print(f"    OLUM: {dl}")
check("(b) bulgu varken S:ATTACKED_CLEAN YAZILMADI",
      "S:ATTACKED_CLEAN" not in g5.status.values(),
      str(dict(g5.status)))
check("(b) bulgu 'temiz' degil, acik kaldi",
      any(v in ("S:OPEN", "S:BLOCKED_ASSUMPTION", "S:REFUTED")
          for v in g5.status.values()), str(dict(g5.status)))


# ---------------------------------------------------------------- idempotency
print("\n>> 3) Idempotency (INV-09): ayni olayi iki kez uygula")
g3 = fold.Graph()
for e in evs:
    g3.apply(e.to_dict())
n1 = len(g3.status)
n_applied_1 = len(g3.applied)
for e in evs:                      # ayni event_id -> dedup
    g3.apply(e.to_dict())
n2 = len(g3.status)
n_applied_2 = len(g3.applied)
check("ayni olaylar iki kez -> degisiklik yok", n1 == n2,
      f"{n1} -> {n2}")
# GLM audit F4.1: 'or True' totoloji kaldırıldı. Gerçek idempotency iddiası:
# yeniden teslim, uygulanan (benzersiz) olay sayısını da DEĞİŞTİRMEMELİ.
check("uygulanan (benzersiz) olay sayisi degismedi",
      n_applied_2 == n_applied_1,
      f"applied={n_applied_1} -> {n_applied_2}")

# ---------------------------------------------------------------- sonuc
print("\n" + "=" * 70)
print(f"SONUC: {len(PASS)} gecti, {len(FAIL)} kaldi")
for f in FAIL:
    print(f"  - {f}")
print("=" * 70)
sys.exit(0 if not FAIL else 1)
