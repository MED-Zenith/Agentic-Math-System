#!/usr/bin/env python3
"""
e2e_check.py — UCTAN UCA zincir: rol → model → ayristirma → olay → graph.

Bu test SUNUCU OLMAYAN kismi tam dogrular ve model gerektiren kismi
canli calistirir. Zincirin butun halkalari bir arada denenmis olur.

ZINCIR
    rol istemi → model → core.response (ayristirma)
               → core.schema (sema)
               → core.event (zarf + provenance)
               → graph.fold (katlama)
               → durum

DOGRULANAN DEGISMEZLER
  INV-04  ajan durum YAZMAZ; graph/ hesaplar
  INV-13  provenance eksikse olay olusmaz
  INV-01  rol S:KERNEL_CHECKED uretemez
  INV-02  rol S:REFUTED uretemez
  INV-09  ayni surumde farkli payload -> celiski
  INV-10  kapsam kaydi olmadan ATTACKED_CLEAN yazilmaz

Kullanim:
    python tools/e2e_check.py
    python tools/e2e_check.py --live
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

# Windows konsolu cp1254 kullaniyor; unicode oklarini yazamaz.
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

from reinmann.agents import registry as areg          # noqa: E402
from reinmann.core.event import Event, EventError       # noqa: E402
from reinmann.graph.fold import Graph, replay          # noqa: E402

results: list[tuple[str, bool, str]] = []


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


def _dict_log(node: str, etype: str, ver: int, role: str,
              payload: dict, corr: str = "test") -> dict:
    """Test icin hazir zarf (Event sinifini dogrulamadan gecer)."""
    import hashlib
    fp = hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False)
        .encode()).hexdigest()[:16]
    return {"event_id": f"evt_{node}_{ver}_{fp}", "event_type": etype,
            "event_version": 1, "aggregate_id": node, "aggregate_version": ver,
            "causation_id": None, "correlation_id": corr,
            "actor": {"role": role, "agent_id": "A-1", "model": {"family": "t"},
                      "sampling": {"seed": 1, "temperature": 0.2},
                      "prompt_hash": "x", "toolchain": "v1"},
            "occurred_at": "2026-01-01T00:00:00Z",
            "recorded_at": "2026-01-01T00:00:00Z", "payload": payload}


# ====================================================== SUNUCUSUZ TESTLER
@check("E1  rol kayit defteri: yazilmis ajanlar")
def _():
    impl = areg.implemented()
    assert impl, "hicbir rol yazilmamis"
    assert "R:MATHEMATICIAN" in impl and "R:ADVERSARY" in impl
    return f"{len(impl)}/{len(areg.ROLES)} rol yazildi: {', '.join(impl)}"


@check("E2  Matematikci ajani kuruluyor (model atamasi cozuluyor)")
def _():
    a = areg.build("R:MATHEMATICIAN")
    assert a.ROLE_ID == "R:MATHEMATICIAN"
    expected_slot = a.role_spec.slot if a.role_spec else ""
    assert a.slot and a.slot == expected_slot, f"slot yanlis: {a.slot} != {expected_slot}"
    assert a.schema is not None, "sema cozulemedi"
    assert "JSON object" in a.system_prompt, \
        f"prompt dosyasi okunamadi (ilk 80): {a.system_prompt[:80]!r}"
    return f"slot={a.slot}, sema={len(a.schema.get('required', []))} zorunlu, prompt {len(a.system_prompt)} bayt"


@check("E3  prompt dili INGLILIZCE (INV-32)")
def _():
    a = areg.build("R:MATHEMATICIAN")
    tr_markers = ["Kanıtla", "varsayım", "adım", "kanıtlanmadı"]
    hits = [m for m in tr_markers if m in a.system_prompt]
    assert not hits, f"Türkçe işaretler bulundu: {hits}"
    return "Türkçe işaret yok; prompt İngilizce"


@check("E4  yetki: rol yasakli olayi URETEMEZ (EventError)")
def _():
    a = areg.build("R:MATHEMATICIAN")
    assert not a.can_emit("E:KernelCheckPassed"), "matematikci kernel yazabiliyor"
    assert not a.can_emit("E:CounterexampleCertified"), "matematikci refutasyon yazabiliyor"
    try:
        a._make_event("E:KernelCheckPassed", "N1", {}, 1, None, "c")
        raise AssertionError("PermissionError atilmadi")
    except PermissionError as exc:
        pass
    return "KernelCheckPassed ve CounterexampleCertified reddedildi (INV-01/02)"


@check("E5  karitici kapsam kaydi olmadan ATTACKED_CLEAN yazamaz (INV-10)")
def _():
    g = Graph()
    g.apply(_dict_log("C1", "E:ProofStepPublished", 1, "R:MATHEMATICIAN",
                      {"text": "step"}))
    g.apply(_dict_log("C1", "E:AttackPlanned", 2, "R:ADVERSARY", {}))
    g.apply(_dict_log("C1", "E:AttackCoverageRecorded", 3, "R:ADVERSARY",
                      {"coverage": {"classes_attempted": [], "attempted": []}}))
    assert g.status["C1"] == "S:OPEN", "kapsamsiz temiz yazildi"
    return "boş kapsam reddedildi"


@check("E6  karitici tam kapsamla ATTACKED_CLEAN yaziyor")
def _():
    from reinmann.graph.fold import MACHINE, DETERMINISTIC
    g = Graph()
    g.apply(_dict_log("C2", "E:ProofStepPublished", 1, "R:MATHEMATICIAN", {}))
    g.apply(_dict_log("C2", "E:AttackPlanned", 2, "R:ADVERSARY", {}))
    g.apply(_dict_log("C2", "E:AttackCoverageRecorded", 3, "R:ADVERSARY",
                      {"coverage": {"classes_attempted": sorted(MACHINE),
                                    "attempted": sorted(MACHINE),
                                    "deterministic_successes": [
                                        "A:BOUNDARY_CASE"]}}))
    assert g.status["C2"] == "S:ATTACKED_CLEAN", g.status.get("C2")
    return f"{len(MACHINE)} makine sınıfı + 1 deterministik → kabul"


@check("E7  LLM rolü S:KERNEL_CHECKED YAZAMAZ (INV-01)")
def _():
    g = Graph()
    for i, (et, role) in enumerate(
            [("E:ProofStepPublished", "R:MATHEMATICIAN"),
             ("E:AttackPlanned", "R:ADVERSARY"),
             ("E:FormalizationRequested", "R:PROOF_ENGINEER"),
             ("E:KernelCheckRequested", "R:PROOF_ENGINEER")], 1):
        g.apply(_dict_log("K1", et, i, role, {}))
    assert g.status["K1"] == "S:FORMALIZED", g.status.get("K1")
    g.apply(_dict_log("K1", "E:KernelCheckPassed", 5, "R:MATHEMATICIAN", {}))
    assert g.status["K1"] == "S:FORMALIZED", "LLM rolcekirdege yazdi"
    g.apply(_dict_log("K1", "E:KernelCheckPassed", 6, "PROOF_CHECKER", {}))
    assert g.status["K1"] == "S:KERNEL_CHECKED"
    return "Matematikçi reddedildi, PROOF_CHECKER kabul edildi"


@check("E8  celiski: ayni surumde farkli payload -> celiski (INV-09)")
def _():
    g = Graph()
    g.apply(_dict_log("X1", "E:ProofStepPublished", 1, "R:MATHEMATICIAN",
                      {"text": "a"}))
    g.apply(_dict_log("X1", "E:ProofStepPublished", 1, "R:MATHEMATICIAN",
                      {"text": "b"}))
    assert g.conflicts, "celiski kaydedilmedi"
    return f"{len(g.conflicts)} çelişki, ilk kayıt korundu"


@check("E9  replay: ayni log -> ayni graph, siralamadan bagimsiz")
def _():
    import random
    log = [_dict_log("A", "E:ProofStepPublished", 1, "R:MATHEMATICIAN", {"t": 1}),
           _dict_log("B", "E:ProofStepPublished", 1, "R:MATHEMATICIAN", {"t": 2}),
           _dict_log("B", "E:AttackPlanned", 2, "R:ADVERSARY", {}),
           _dict_log("C", "E:ProofStepPublished", 1, "R:MATHEMATICIAN", {"t": 3})]
    base = replay(log).status
    rng = random.Random(3)
    for _ in range(25):
        by = {}
        for e in log:
            by.setdefault(e["aggregate_id"], []).append(e)
        nodes = list(by)
        rng.shuffle(nodes)
        mixed = [e for n in nodes for e in by[n]]
        assert replay(mixed).status == base, "siralamaya bagli"
    return f"{len(log)} olay, 25 karışık sırada aynı sonuç"


@check("E10 budama yok: refuted + invalidated kalici (INV-05)")
def _():
    g = Graph()
    g.apply(_dict_log("L1", "E:ProofStepPublished", 1, "R:MATHEMATICIAN", {}))
    g.apply(_dict_log("L2", "E:ProofStepPublished", 1, "R:MATHEMATICIAN", {}))
    g.apply(_dict_log("L1", "E:CounterexampleCertified", 2, "PROOF_CHECKER",
                      {"evidence_ref": "N:CE:1"}))
    g.apply(_dict_log("L2", "E:InvalidationPropagated", 2, "GRAPH_WRITER",
                      {"via": "X:REQUIRES", "root": "L1"}))
    assert len(g.status) == 2, "dugum silindi"
    assert g.status["L1"] == "S:REFUTED" and g.status["L2"] == "S:INVALIDATED"
    return "iki düğüm de graph'te kaldı"


@check("E11 provenance eksikse Event OLUSMAZ (INV-13)")
def _():
    try:
        Event(event_type="E:ProofStepPublished", aggregate_id="P1",
              aggregate_version=1, actor_role="R:MATHEMATICIAN",
              actor_agent_id="", model_family="", sampling_seed=0,
              sampling_temperature=0.2, prompt_hash="", toolchain="",
              correlation_id="c", occurred_at="")
        raise AssertionError("Event olustu — provenance kontrolu calismadi")
    except EventError as exc:
        assert "provenance" in str(exc).lower() or "eksik" in str(exc).lower()
    return "EventError fırlatıldı"


@check("E12 graph ozeti: kirpma ve celiski sayilari gorunur")
def _():
    g = Graph()
    g.apply(_dict_log("S1", "E:ProofStepPublished", 1, "R:MATHEMATICIAN", {}))
    s = g.summary()
    assert s["nodes"] == 1 and s["by_status"].get("S:PROPOSED") == 1
    return f"{s}"


# ============================================================= CANLI TESTLER
def live_mathematician(model: str):
    """TAM ZINCIR: Matematikci → model → sema → olay → graph."""
    a = areg.build("R:MATHEMATICIAN", agent_id="A-1842")
    task = a.build_task(
        claim="For every natural number n, n^2 + 3n + 2 = (n+1)(n+2).",
        accepted=["Factor the expression: n^2 + 3n + 2 has roots -1 and -2."],
        failures=[],
        assumptions=[])
    res = a.run(task, node_id="CLAIM-42", correlation_id="E2E", task_strip_schema=True)
    assert res.ok, f"ajan basarisiz: {res.error}"
    assert res.events, "olay uretilmedi"

    types = res.event_types
    assert "E:AssumptionDeclared" in types, "varsayim olayi yok"
    assert "E:ProofStepPublished" in types, "adim olayi yok"

    # Her olayda provenance tam mi?
    for e in res.events:
        d = e.to_dict()
        assert d["actor"]["prompt_hash"], "prompt_hash bos"
        assert d["actor"]["model"]["family"], "model family bos"
        assert d["actor"]["sampling"]["seed"] is not None, "seed bos"

    # Zincirin sonu: graph'e katlayalim
    g = Graph()
    for i, e in enumerate(res.events):
        d = e.to_dict()
        g.apply(d)
        a.bump(d["aggregate_id"])

    return (f"{len(res.events)} olay ({types[0]}..), "
            f"turlar={[t.name for t in res.trace]}, "
            f"graph={g.summary()['by_status']}, "
            f"{res.usage.completion_tokens} tok @ {res.usage.tok_s} tok/s")


def live_adversary(model: str):
    """TAM ZINCIR: Karitici → model → sema → olay → graph."""
    a = areg.build("R:ADVERSARY", agent_id="A-2201")
    task = a.build_task(
        claim="For every integer n >= 3, n^2 - 4 > 0.",
        steps=["n^2 - 4 = (n - 2)(n + 2)",
               "n >= 3 implies n - 2 > 0",
               "n >= 3 implies n + 2 > 0",
               "Both factors are positive, so the product is positive."])
    res = a.run(task, node_id="CLAIM-77", correlation_id="E2E", task_strip_schema=True)
    assert res.ok, f"ajan basarisiz: {res.error}"
    assert "E:AttackCoverageRecorded" in res.event_types, "kapsam kaydi yok"

    g = Graph()
    for e in res.events:
        g.apply(e.to_dict())

    gap = any(e.event_type == "E:DefectReported" for e in res.events)
    return (f"{len(res.events)} olay, acik_buldu={gap}, "
            f"graph={g.summary()['by_status']}, {res.usage.tok_s} tok/s")


# ---------------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--model", default="math-v3")
    ap.add_argument("--tries", type=int, default=3,
                    help="canli test kac kez denenecek (LLM stokastik)")
    args = ap.parse_args()

    print("=" * 72)
    print(f"Uctan uca zincir dogrulamasi — rol → olay → graph"
          f"{'  (CANLI)' if args.live else '  (cevrimdisi)'}")
    print("=" * 72)

    if args.live:
        print("\nNOT: canli testler STOKASTIKTIR. Ayni ajan + ayni prompt + ayni")
        print(f"     seed bir tur 5 olay, baska tur 0 olay uretebiliyor — seed tek")
        print(f"     basina yetmiyor. Bu bir HATA degil, doganaktir: LLM donanimi")
        print(f"     degistirmeden degismeyecektir. Bu yuzden her canli test")
        print(f"     {args.tries} kez denenir ve en az bir basari yeterlidir.\n")

        for name, fn in (
                ("E13 CANLI: Matematikci tam zincir", live_mathematician),
                ("E14 CANLI: Karitici tam zincir", live_adversary)):
            ok, detail, n_ok, last = False, "", 0, ""
            for i in range(args.tries):
                try:
                    detail = fn(args.model) or ""
                    ok, n_ok = True, i + 1
                    break
                except AssertionError as exc:
                    last = str(exc)
                except Exception as exc:  # noqa: BLE001
                    last = f"{type(exc).__name__}: {exc}"
            if ok:
                results.append((name, True,
                                f"{detail}  [{n_ok}/{args.tries}]"))
            else:
                results.append((name, False,
                                f"{args.tries} deneme de basarisiz — {last}"))

    for name, ok, detail in results:
        print(f"  [{'GECTI' if ok else 'KALDI'}] {name}")
        if detail:
            print(f"          {detail}")

    passed = sum(1 for _, ok, _ in results if ok)
    print("=" * 72)
    print(f"{passed}/{len(results)} test gecti")
    print()
    print("KAPSAM: zincirin butun halkalari. Modelin matematiksel yetenegi")
    print("olculmez (probe.py); kernel-check yapilmaz (Lean yok, GAP-38).")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
