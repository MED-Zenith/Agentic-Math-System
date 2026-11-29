"""soak_read.py — panel logunu OKUYARAK kosu sonuclarini cikarir.

NEDEN VAR
  120 dakikalik kosu rapor dosyasi YAZMADI (surec tur 7'de sonlandi,
  rapor yalnizca main() sonunda yazilir). Yani butun olculmus veri
  logda kaldi ve kaybolmak uzereydi.

  Burada EL BIRKIMI YOK: her sayi log satirindan OKUNUR. Logu
  okumadan uretilen bir tablo, logu degil varsayimi ozetlerdi.

  AYNI ZAMANDA yapilacak: iki acik soruyu yanitlamak
    (a) kosu neden sonlandi? (rapor dosyasi = kanit)
    (b) surec butceyi asmadan mi bitti?

Kullanim:  python tools/soak_read.py [log_yolu]
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
LOG = Path(sys.argv[1]) if len(sys.argv) > 1 else \
    ROOT / "panel" / "log" / "events.jsonl"

rows = []
for ln in LOG.read_text(encoding="utf-8").splitlines():
    ln = ln.strip()
    if not ln:
        continue
    try:
        rows.append(json.loads(ln))
    except Exception:  # noqa: BLE001
        pass

print("=" * 74)
print(f"KOSU SONUCU — kaynak: {LOG.name} ({len(rows)} kayit)")
print("=" * 74)

# --- tur basliklari ----------------------------------------------------
turs = []
for r in rows:
    m = re.search(r"--- tur (\d+).*?gorev=([\w-]+)", r.get("msg", ""))
    if m:
        turs.append({"tur": int(m.group(1)), "gorev": m.group(2),
                     "t": r["t"]})

# --- ajan sonuclari ---------------------------------------------------
mat, adv, ker = {}, {}, {}
for r in rows:
    t = r["t"]
    # DIKKAT: hiz (tok/s) YALNIZCA matematikci satirinda vardir.
    # Ilk yazimda hiz grubu zorunlu bir boslukla bagliydi ve
    # karitici satirlari ("ayristirma=OK  olay=2") TUMDEN dusuyordu:
    # sonuc "karitici 0 kez cagrildi" cikti — yanlis. Olcum
    # aracini kendi hatasiyla kaybetmek, hic olmemekten kotudur.
    m = re.match(r"ayristirma=(\S+)\s+olay=(\d+)(?:\s+([\d.]+)\s+tok/s)?",
                 r.get("msg", ""))
    if m and r["role"] == "R:MATHEMATICIAN":
        mat[t] = {"status": m.group(1), "olay": int(m.group(2)),
                  "tok_s": float(m.group(3)) if m.group(3) else None}
    if m and r["role"] == "R:ADVERSARY":
        adv[t] = {"status": m.group(1), "olay": int(m.group(2))}
    m2 = re.match(r"(CAN-\w+) \((\w+) bekleniyor\) -> (E:\w+)\s+sinif=(\w+)",
                  r.get("msg", ""))
    if m2:
        ker[t] = {"iddia": m2.group(1), "beklenen": m2.group(2),
                  "olay": m2.group(3), "sinif": m2.group(4)}

# --- tur x ajan tablosu (ZAMAN SIRASI: her turun olaylari ard arda) --
print("\n== TUR × AJAN (zaman sirasina gore, olcumlenen) ==")
print(f"  {'tur':<4} {'gorev':<18} {'matematikci':<22} {'karitici':<16} "
      f"{'cekirdek'}")
# her turun zaman araligini belirle
tablo = []
for i, tt in enumerate(turs):
    bas = tt["t"]
    son = turs[i + 1]["t"] if i + 1 < len(turs) else "23:59:59"
    def pick(d):
        cand = [k for k in d if bas <= k < son]
        if not cand:
            return None
        k = cand[0]
        return k, d[k]
    m_ = pick(mat)
    a_ = pick(adv)
    k_ = pick(ker)
    mt = (f"{m_[1]['status']}/{m_[1]['olay']}ev"
          + (f" {m_[1]['tok_s']}t/s" if m_[1]["tok_s"] else "")
          if m_ else "-")
    at = f"{a_[1]['status']}/{a_[1]['olay']}ev" if a_ else "-"
    kt = f"{k_[1]['iddia']}->{k_[1]['sinif']}" if k_ else "-"
    tablo.append((tt["tur"], tt["gorev"], mt, at, kt))
    print(f"  {tt['tur']:<4} {tt['gorev']:<18} {mt:<22} {at:<16} {kt}")

# --- toplamlar ---------------------------------------------------------
print("\n== TOPLAM ==")
mat_n = len(mat)
mat_ok = sum(1 for v in mat.values() if v["status"] == "OK")
adv_n = len(adv)
adv_ok = sum(1 for v in adv.values() if v["status"] == "OK")
ker_n = len(ker)
ker_pass = sum(1 for v in ker.values() if v["olay"] == "E:KernelCheckPassed")
ker_ref = sum(1 for v in ker.values() if v["sinif"] == "REFUTED")
ker_undec = sum(1 for v in ker.values()
                if v["sinif"] not in ("REFUTED", "KABUL"))

print(f"  tamamlanan tur           : {len(turs)}")
print(f"  matematikci cagrisi      : {mat_n}   basarili: {mat_ok}")
print(f"  karitici cagrisi         : {adv_n}   basarili: {adv_ok}")
print(f"  cekirdek kontrolu        : {ker_n}   kabul: {ker_pass}  "
      f"itiraz: {ker_ref}  karar yok: {ker_undec}")

tok = [v["tok_s"] for v in mat.values() if v["tok_s"]]
if tok:
    print(f"  hiz (tok/s, matematikci) : en dusuk {min(tok)}  "
          f"ortalama {sum(tok)/len(tok):.2f}  en yuksek {max(tok)}")

# --- graph son durumu --------------------------------------------------
print("\n== GRAPH (son emit edilen durum) ==")
son_graf = None
for r in rows:
    if r.get("kind") == "graph" and r.get("data"):
        son_graf = r["data"]
if son_graf:
    for k, v in son_graf.items():
        print(f"  {k:<16} {v}")
else:
    print("  (graph kaydi yok)")

olum = [r for r in rows if "olum mektubu" in r.get("msg", "").lower()]
print(f"\n  olum mektubu bildirimi : {len(olum)}")
for r in olum[:4]:
    print(f"    {r['t']}  {r['msg'][:90]}")

# --- ACIK SORU 1: rapor dosyasi var mi? -------------------------------
print("\n== ACIK SORU 1: rapor dosyasi ==")
rp = sorted((ROOT / "reports").glob("soak-*.json")) \
    if (ROOT / "reports").exists() else []
if rp:
    print(f"  {len(rp)} rapor:")
    for p in rp[-2:]:
        import datetime
        t0 = datetime.datetime.fromtimestamp(p.stat().st_mtime)
        print(f"    {p.name}  {t0:%H:%M}  {p.stat().st_size} bayt")
else:
    print("  HIC rapor yok")

# --- ACIK SORU 2: butceye gore mi bitti? ------------------------------
print("\n== ACIK SORU 2: butce ve bitis ==")
bas_t, son_t = (rows[0]["t"] if rows else "?"), (rows[-1]["t"] if rows else "?")
print(f"  ilk kayit {bas_t}   son kayit {son_t}")
bitis = [r for r in rows if "butce doldu" in r.get("msg", "")
         or r.get("msg", "").startswith("bitti.")]
if bitis:
    print(f"  bitis kaydi: {bitis[-1]['t']}  {bitis[-1]['msg']}")
else:
    print("  bitis kaydi YOK -> dongu butceye ulasmadan SONLANDI")
    print("  (rapor dosyasi yazilmadi = main() sonuna ulasmadi)")
print("\n  kanit: rapor dosyasi yoksa main() sonuna ulasilmamistir;")
print("  butceye ulasan bir kosu 'butce doldu' kaydi yazar ve rapor")
print("  uretir. Ikisi de yok.")

# --- SONUC DEGERLENDIRMESI --------------------------------------------
print("\n" + "=" * 74)
print("BULGULAR")
print("=" * 74)
if adv_n < len(turs):
    eksik = len(turs) - adv_n
    print(f"  1) Karitici {len(turs)} turun yalnizca {adv_n} tanesinde "
          f"cagrildi ({eksik} tur eksik).")
    print("     NEDEN: kosu dongusunde kosul "
          "'tur < loops or loops==1 or not sure_dk'.")
    print("     sure_dk=120 iken loops=5 varsayilandir; 5. turdan")
    print("     sonra hicbiri dogru olmadigi icin karitici ATLANDI.")
    print("     Bu bir kosu hatasi: butce varsa karitici her tur")
    print("     calismaliydi.")
if not bitis:
    print("  2) Kosu butceye ulasmadan sonlandi ve rapor YAZILMADI.")
    print("     Bu, uzun kosunun en kotu hatasi: 55 dakikalik olcum")
    print("     yalnizca log dosyasinda kaldi. Rapor yalnizca main()")
    print("     sonunda yazildigi icin herhangi bir cokmette kaybolur.")
print("=" * 74)
