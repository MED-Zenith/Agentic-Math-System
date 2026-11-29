"""make_events.py — ALLOWED_EMITTERS'i spec/event_contract.json'dan URETIR.

NEDEN GEREKLI (OLCULECEK BIR HATA)
  core/event.py icindeki ALLOWED_EMITTERS ELLE yazilmis bir sozluktu
  ve spec'ten kOPMIS bir kopya idi. spec'te 68 olay var, kodda 25.
  43 olay "tanimsiz olay tipi" ile REDDEDILIYORDU — aralarinda
  E:FormalizationFailed, E:TaskCreated, E:ProofStepRevised,
  E:CounterexampleProduced, E:TheoremUseDeclared...

  Bu, PROOF_ENGINEER yazilirken ortaya cikti: ajan dogru olayi
  uretiyordu, zarf reddediyordu. Hatayi ajanda aramak yerine
  sozlesme koptugunu fark etmek gerekti.

  ELLE TUTULAN IKINCI KOPYA KAYAR. Bu dosya kopyayi spec'ten turetir;
  kopya elle degil, uretilim ile guncellenir (ayni desen:
  tools/make_schemas.py -> "elle yazilmadi").

  INV-01 KORUNUR: tablo izin veren roLLERI degil, olayin KIMDEN
  gelebilecegini tutar. Uretimde sadece spec'teki ciftler yazilir.

Kullanim:
    python tools/make_events.py            # goster (yazmaz)
    python tools/make_events.py --write    # event.py'yi yeniden yaz
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "spec" / "event_contract.json"
EVENT_PY = ROOT / "src" / "reinmann" / "core" / "event.py"

BEGIN = "# --- BEGIN GENERATED: ALLOWED_EMITTERS (tools/make_events.py) ---"
END = "# --- END GENERATED ---"

HEADER = '''# spec/event_contract.json -> catalog "emits" alanindan TURETILDI.
# ELLE YAZILMAZ: tools/make_events.py --write ile guncellenir.
#
# NEDEN URETILIYOR (olculen hata, 2026-10-02)
#   ELLE yazilmis bir kopya spec'ten koydu: 68 olaydan 25'i vardi.
#   43 olay reddediliyordu; aralarinda E:FormalizationFailed ve
#   E:TaskCreated. PROOF_ENGINEER yazilirken ortaya cikti.
#   Elle tutulan ikinci kopya KAYAR; bu yuzden uretilir.
#
# Bu tablo IZIN veren rolleri tutar, UYGULANMIS oldugunu degil.
# Bir olayin burada olmasi, kodun onu uretebildigi anlamina gelmez.
#
# INV-01: E:KernelCheckPassed yalnizca PROOF_CHECKER. Bu bir izin
# kisitidir; ikinci kapı graph/fold.py'deki KERNEL_ACTORS'tur.
'''


def build() -> str:
    cat = json.loads(SPEC.read_text(encoding="utf-8"))["catalog"]
    # FILTRE YOK. spec ne diyorsa o yazilir.
    #
    # OLCULEN HATA: once "yalniz servislerden biri uretebilen
    # olaylari haric tut" filtresi koydum. Bu filtre
    # E:KernelCheckPassed / E:KernelCheckFailed /
    # E:CounterexampleCertified olaylarini SILDIlER — cunku tek
    # uretici PROOF_CHECKER'dir, o da bir servistir.
    #
    # Yani URETICI TABLOyu kazdi ve INV-01'in kendisi bozuldu.
    # Bu, "tablo izin verir, uygulanmisligi bildirmez" ilkesinin
    # istisnasiz oldugunu gosterir: PROOF_CHECKER servis olsa da
    # tablonun icinde OLMALI.
    #
    # Ders: bir uretim aracini gereksiz yere akilli kilmak,
    # kaynak verinin onune gecmek demektir. Kopyala, yorumlama.
    items = [(c["id"], sorted(c["emits"]))
             for c in sorted(cat, key=lambda x: x["id"])]
    w = max(len(k) for k, _ in items) + 3
    lines = [HEADER, "ALLOWED_EMITTERS: dict[str, set[str]] = {"]
    for k, emits in items:
        vals = ", ".join(f'"{e}"' for e in emits)
        lines.append(f'    "{k}":' + " " * max(1, w - len(k) - 2)
                     + f"{{{vals}}},")
    lines.append("}")
    return BEGIN + "\n" + "\n".join(lines) + "\n" + END


def main() -> int:
    block = build()
    src = EVENT_PY.read_text(encoding="utf-8")
    if BEGIN not in src:
        print("HATA: isaret bulunamadi. Elle yerlestirmek gerekiyor:\n")
        print(block)
        return 1
    new = re.sub(re.escape(BEGIN) + r".*?" + re.escape(END), block, src,
                 flags=re.S)
    n = len(json.loads(SPEC.read_text(encoding="utf-8"))["catalog"])
    if "--write" in sys.argv:
        EVENT_PY.write_text(new, encoding="utf-8")
        print(f"YAZILDI: core/event.py  ({n} olay)")
        return 0
    print(f"gosterildi ({n} olay). yazmak icin: --write")
    print(f"degisiklik var mi: {new != src}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
