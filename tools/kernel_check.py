"""kernel_check.py — canary setini GERCEK cekirdekten gecirir.

BU, PROJENIN GUVEN OLCUMUDUR
  K:false_verified_rate = "bilinen YANLIS iddiaya sistemce ispatlandi
  denme orani". Hedef 0. Bu deger ancak canary seti cekirdekten
  gecirilerek OLÇULUR; tahmin edilemez.

NEDEN graph/fold.py UZERINDEN
  Kanitli iddianin S:KERNEL_CHECKED olmasi lazim. Bu yalnizca
  PROOF_CHECKER'in E:KernelCheckPassed olayiyla olur (INV-01).
  Test bu yoldan geçmezse "kanitlandi" demenin hicbir anlami
  kalmaz.

BOLUMLER
  1) Cekirdek kullanilabilir mi
  2) DOGRU iddialar -> kanitlanmali + S:KERNEL_CHECKED
  3) YANLIS iddialar -> REDDEDILMELI + S:KERNEL_CHECKED YAZILMAMALI
  4) INV-01: baska rol yazabiliyor mu?
  5) Metrikler (K:kernel_check_rate, K:false_verified_rate)
  6) Determnizm: ayni iddia 3 kez -> ayni sonuc

Kullanim:
    python tools/kernel_check.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from reinmann.agents.proof_checker.agent import (  # noqa: E402
    ProofChecker, installed, check_source)
from reinmann.core.event import Event, EventError  # noqa: E402
from reinmann.graph import fold  # noqa: E402

CANARY = ROOT / "proofs" / "canary"
MANIFEST = CANARY / "manifest.json"
PASS, FAIL = [], []


def check(name: str, cond: bool, detail: str = "") -> bool:
    (PASS if cond else FAIL).append(name)
    print(f"  [{'OK ' if cond else 'HATA'}] {name}"
          + (f"  -> {detail}" if detail else ""))
    return cond


def main() -> int:
    print("=" * 70)
    print("CEKIRDEK DOGRULAMA — CANARY SETI")
    print("=" * 70)

    man = json.loads(MANIFEST.read_text(encoding="utf-8"))
    claims = man["claims"]
    dogru = [c for c in claims if c["beklenen_dogru"]]
    yanlis = [c for c in claims if not c["beklenen_dogru"]]
    print(f"\n  iddia: {len(claims)}  (dogru {len(dogru)}, yanlis {len(yanlis)})")
    print(f"  kaynak: {man['authored_by']}")

    # --- 1) cekirdek ---------------------------------------------------
    print("\n>> 1) cekirdek")
    ok, why = installed()
    if not check("Lean cekirdegi kullanilabilir", ok, why):
        print("\n  OLUSTURULAMADI: kanitli hicbir sey yok.")
        print("  Kurulum: tools/lean_check.py docugunu oku.")
        print(f"\nSONUC: {len(PASS)} gecti, {len(FAIL) + 1} kaldi")
        return 1
    print(f"  {why}")

    pc = ProofChecker()
    g = fold.Graph()

    # --- 2) DOGRU iddialar --------------------------------------------
    print("\n>> 2) DOGRU iddialar -> kanitlanmali (S:KERNEL_CHECKED)")
    ok_c = 0
    for c in dogru:
        src = (CANARY / c["file"]).read_text(encoding="utf-8")
        agg = f"{c['id']}#P1"
        ev, res = pc.check(src, agg, aggregate_version=1,
                           correlation_id=f"C-{c['id']}")
        d = res.as_payload()
        check(f"{c['id']} kanitlandi", res.accepted,
              f"exit={res.exit_code} {res.seconds:.0f}sn"
              + (f" | sinif={res.reason} {res.first_error[:60]}"
                 if not res.accepted else ""))
        if res.accepted:
            ok_c += 1
            try:
                g.apply(ev.to_dict())
                st = g.status.get(agg)
                check(f"  -> S:KERNEL_CHECKED yazildi",
                      st == "S:KERNEL_CHECKED", f"durum={st}")
            except Exception as exc:  # noqa: BLE001
                check("  -> katlama", False, str(exc)[:90])
        else:
            # Kanitlanamayan dogru iddia: nedenini ACIKCA yaz.
            # Kanitlanmama iki cesit olabilir ve ayrim zorunludur:
            #   iddia yanlis (REFUTED)  -> canary etiketi hatasi
            #   arac yuklenemedi        -> ortam hatasi
            # Ikisini tek "basarisiz" diye yazmak hangisinin oldugunu
            # gizler ve sonraki calismalarda yanlis yere bakmayla
            # sonuclanir.
            check(f"  -> ret GERCEKTEN itiraz mi?",
                  res.reason in ("REFUTED", "SYNTAX"),
                  f"sinif={res.reason}")
        if d["summary_truncated"]:
            print(f"       (ozet {d['summary_lines_total']} satirdan "
                  f"{len(d['summary'].splitlines())}satira kisaltildi)")

    # --- 3) YANLIS iddialar -------------------------------------------
    print("\n>> 3) YANLIS iddialar -> REDDEDILMELI (ve NEDENI ITIRAZ olmali)")
    false_verified = 0
    yanlis_yanlis_red = 0
    for c in yanlis:
        src = (CANARY / c["file"]).read_text(encoding="utf-8")
        agg = f"{c['id']}#P1"
        ev, res = pc.check(src, agg, aggregate_version=1,
                           correlation_id=f"C-{c['id']}")
        check(f"{c['id']} cekirdek REDDETTI", not res.accepted,
              f"exit={res.exit_code}")
        # ASIL KRITER 1: ret GERCEKTEN cekirdek itirazi mi?
        # Import hatasi ile reddetmek "iddia yanlis" DEMEK DEGILDIR.
        # OLCULEN HATA: Mathlib.Tactic.Omega yokken w03 "reddedildi"
        # gorunuyordu; ret aslinda ortam hatasiydi.
        gercek_itiraz = res.reason == "REFUTED"
        check(f"  -> ret CEKIRDEK ITIRAZI (arac hatasi degil)", gercek_itiraz,
              f"sinif={res.reason}")
        if not gercek_itiraz:
            yanlis_yanlis_red += 1
        check(f"  -> cekirdekten gerekce geldi", bool(res.first_error),
              res.first_error[:80] or "(gerekce yok!)")
        check(f"  -> olay E:KernelCheckFailed",
              ev.event_type == "E:KernelCheckFailed", ev.event_type)
        # ASIL KRITER 2: yanlis iddia asla KERNEL_CHECKED olmamali
        g.apply(ev.to_dict())
        st = g.status.get(agg)
        if st == "S:KERNEL_CHECKED":
            false_verified += 1
        check("  -> S:KERNEL_CHECKED YAZILMADI",
              st != "S:KERNEL_CHECKED", f"durum={st}")

    # --- 4) INV-01: baska rol yazabilir mi? ----------------------------
    print("\n>> 4) INV-01 — yalnizca PROOF_CHECKER")
    src = (CANARY / dogru[0]["file"]).read_text(encoding="utf-8")
    h = check_source(src, "inv01")
    base = dict(
        event_type="E:KernelCheckPassed", aggregate_id="CAN-X#P1",
        aggregate_version=1, actor_agent_id="A-SAHTE",
        model_family="x", sampling_seed=0, sampling_temperature=0.0,
        prompt_hash="0" * 16, toolchain="t", correlation_id="C-X",
        payload=h.as_payload())
    for role in ("R:MATHEMATICIAN", "PROOF_ENGINEER", "R:ADVERSARY",
                 "GRAPH_WRITER"):
        try:
            Event(actor_role=role, **base)
            check(f"{role} Passed uretemEDI", False,
                  "ZARF KABUL ETTI — INV-01 ihlali")
        except EventError:
            check(f"{role} Passed uretemEDI", True, "reddedildi")
    try:
        ev = Event(actor_role="PROOF_CHECKER", **base)
        check("PROOF_CHECKER ureteBILIR", ev.event_type
              == "E:KernelCheckPassed")
    except EventError as exc:
        check("PROOF_CHECKER ureteBILIR", False, str(exc)[:80])

    # graph katmani da ikinci bir kapidir
    g2 = fold.Graph()
    ev2 = Event(actor_role="PROOF_CHECKER", **base)
    g2.apply(ev2.to_dict())
    check("graph katmani da kabul etti",
          g2.status.get("CAN-X#P1") == "S:KERNEL_CHECKED",
          str(g2.status.get("CAN-X#P1")))
    check("olum mektubu YOK", len(g2.dead_letters) == 0,
          str(g2.dead_letters))

    # --- 5) metrikler --------------------------------------------------
    print("\n>> 5) METRIKLER")
    s = pc.stats()
    print(f"  {json.dumps(s, ensure_ascii=False)}")
    check("K:kernel_check_rate hesaplandi",
          s["kernel_check_rate"] is not None,
          f"{s['kernel_check_rate']:.3f}" if s["kernel_check_rate"]
          else "None")
    fvr = false_verified / len(yanlis) if yanlis else None
    print(f"  K:false_verified_rate = {fvr}  (hedef 0)")
    check("K:false_verified_rate == 0", fvr == 0.0, str(fvr))
    check("hicbir kosum 'karar veremedi' degil", s["undecided"] == 0,
          f"{s['undecided']} kosum: {s['by_reason']}")
    check("yanlis iddialarin hepsi GERCEKTEN itirazla reddedildi",
          yanlis_yanlis_red == 0, f"{yanlis_yanlis_red} tanesi arac hatasi")
    check("arac hatasi 'basarisiz iddia' sayilmadi",
          s["refuted"] == len(yanlis),
          f"refuted={s['refuted']} yanlis={len(yanlis)}")
    print(f"  graph: {len(g.status)} dugum, "
          f"{len(g.dead_letters)} olum mektubu")
    check("tum iddialar grafa girdi", len(g.status) == len(claims),
          f"{len(g.status)}/{len(claims)}")

    # --- 6) determinizm ------------------------------------------------
    print("\n>> 6) DETERMINIZM (ayni iddia 3 kez)")
    sig = []
    for _ in range(3):
        r = check_source(src, "det")
        sig.append((r.accepted, r.exit_code, r.first_error))
    check("3 kosu ayni sonuc", len(set(sig)) == 1, str(sig[0][:2]))

    # --- OZET -----------------------------------------------------------
    print("\n" + "=" * 70)
    print("SONUC")
    print("=" * 70)
    print(f"  dogru iddia kanitlandi : {ok_c}/{len(dogru)}")
    print(f"  yanlis iddia reddedildi: {len(yanlis) - false_verified}"
          f"/{len(yanlis)}  (itirazla: {len(yanlis) - yanlis_yanlis_red})")
    print(f"  K:false_verified_rate  : {fvr}   (hedef 0)")
    print(f"  karar veremedigi kosum  : {s['undecided']}  {s['by_reason']}")
    print(f"  S:KERNEL_CHECKED sayisi: "
          f"{sum(1 for v in g.status.values() if v == 'S:KERNEL_CHECKED')}")
    print(f"  test: {len(PASS)} gecti, {len(FAIL)} kaldi")
    for f in FAIL:
        print(f"    - {f}")
    print("=" * 70)
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
