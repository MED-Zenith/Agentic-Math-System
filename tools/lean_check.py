"""Lean cekirdek dogrulama altyapisi — KANIT.

NEDEN BU VAR
  OPEN-12: "Lean kurulu degil; kernel-check yapilamiyor." Bu dosya
  o acik isi kapatir ve bir daha ACILAMAZ hale getirir.

  Kurulum (bu oturumde yapildi, OLCULDU):
    elan 4.2.4 + Lean 4.34.1 -> F:\\elan
    mathlib4 (--depth 1 --filter=blob:none) -> F:\\mathlib4
    lake exe cache get -> 8961 dosya, DERLEME YOK

  DERLEME NEDEN YAPILMADI: mathlib'i kaynaktan derlemek ~30 GB RAM
  ister (Ryzen 7 5700U'da OOM). 'lake exe cache get' hazir .olean
  dosyalarini indirir; ayni sonucu 1/1000 maliyetle verir.

NE OLCULUYOR
  1) Kurulumun sagligi (elan/lean/lake surumleri)
  2) Bir dogru teoremin KANITLANMASI (cikirdek onayi)
  3) Bir YANLIS teoremin REDDEDILMESI (cikirdek itirazi)
  4) Tutarlilik: ayni teorem 3 kez -> hep ayni sonuc (determinizm)

  (3) OLCULMEZSE sistem su hatayi yapar: kanitlanmayan seyi
  kanitlanmis sayar. Bu, INV-01'in butun varlik sebebidir.

Kullanim:  python tools/lean_check.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ELAN_HOME = Path(os.environ.get("ELAN_HOME", r"F:\elan"))
LAKE = ELAN_HOME / "bin" / "lake.exe"
LEAN = ELAN_HOME / "bin" / "lean.exe"
MATHLIB = Path(os.environ.get("MATHLIB_DIR", r"F:\mathlib4"))
TESTDIR = MATHLIB / "Test"

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"  [{'OK ' if cond else 'HATA'}] {name}"
          + (f"  -> {detail}" if detail else ""))
    return cond


def lean_env() -> dict:
    e = os.environ.copy()
    e["ELAN_HOME"] = str(ELAN_HOME)
    e["PATH"] = str(ELAN_HOME / "bin") + os.pathsep + e.get("PATH", "")
    return e


def lean_run(fname: str, timeout: int = 900) -> tuple[int, str, float]:
    """Bir .lean dosyasini mathlib ortaminda derler.

    Donus: (exit_code, cikti, sure_sn)
    """
    t0 = time.perf_counter()
    r = subprocess.run([str(LAKE), "env", "lean", fname],
                       capture_output=True, text=True, env=lean_env(),
                       cwd=str(MATHLIB), timeout=timeout)
    out = ((r.stdout or "") + (r.stderr or "")).strip()
    return r.returncode, out, time.perf_counter() - t0


def main() -> int:
    print("=" * 70)
    print("LEAN CEKIRDEK DOGRULAMA ALTYAPISI")
    print("=" * 70)

    # --- 1) kurulum ---------------------------------------------------
    print("\n>> 1) kurulum")
    check("elan kurulu", (ELAN_HOME / "bin" / "elan.exe").exists(), str(ELAN_HOME))
    check("lake var", LAKE.exists(), str(LAKE))
    check("mathlib klonu var", MATHLIB.is_dir(), str(MATHLIB))
    if not LAKE.exists() or not MATHLIB.is_dir():
        print("\n  HATA: kurulum eksik. docs/70 bolum 1'e bakin.")
        return 1

    r = subprocess.run([str(LAKE), "--version"], capture_output=True, text=True,
                       env=lean_env(), timeout=120)
    lv = (r.stdout or "").strip().splitlines()
    print(f"  {lv[-1] if lv else '?'}")
    check("lake calisiyor", r.returncode == 0)

    n_olean = len(list((MATHLIB / ".lake" / "packages").rglob("*.olean"))) \
        if (MATHLIB / ".lake" / "packages").exists() else 0
    n_mathlib = len(list(MATHLIB.rglob("*.olean")))
    print(f"  olean dosyalari: {n_mathlib}")
    check("mathlib onbellegi YUKLU (derleme yapilmadi)", n_mathlib > 1000,
          f"{n_mathlib} .olean")

    TESTDIR.mkdir(exist_ok=True)

    # --- 2) dogru teorem ----------------------------------------------
    print("\n>> 2) DOGRU TEOREM — cekirdek onaylamali")
    good = '''import Mathlib.Tactic.Ring
import Mathlib.Tactic.NormNum

theorem reinmann_ring (n : Int) : n^2 + 3*n + 2 = (n+1)*(n+2) := by ring
theorem reinmann_norm : 2^10 = 1024 := by norm_num
theorem reinmann_rfl : 2 + 2 = 4 := rfl
'''
    (TESTDIR / "ReinmannGood.lean").write_text(good, encoding="utf-8")
    code, out, el = lean_run("Test/ReinmannGood.lean")
    print(f"  exit={code}  {el:.1f} sn")
    if out:
        for ln in out.splitlines()[:8]:
            print(f"    {ln}")
    check("DOGRU teoremler KANITLANDI (exit=0, cikti yok)",
          code == 0 and not out, f"exit={code}")

    # --- 3) yanlis teorem ----------------------------------------------
    print("\n>> 3) YANLIS TEOREM — cekirdek REDDETMELI")
    bad = '''theorem reinmann_bad : 2 + 2 = 5 := rfl
'''
    (TESTDIR / "ReinmannBad.lean").write_text(bad, encoding="utf-8")
    code, out, el = lean_run("Test/ReinmannBad.lean")
    print(f"  exit={code}  {el:.1f} sn")
    for ln in out.splitlines()[:4]:
        print(f"    {ln[:100]}")
    check("YANLIS teorem REDDEDILDI (exit!=0)", code != 0, f"exit={code}")
    check("red gerekcesi cekirdekten geldi",
          "2 + 2" in out and "5" in out,
          "kanitlanmayan sey itiraz edildi")

    # --- 4) determinizm -------------------------------------------------
    print("\n>> 4) DETERMINIZM (INV-09 benzeri: ayni girdi -> ayni cikti)")
    results = []
    for i in range(3):
        code, out, _ = lean_run("Test/ReinmannBad.lean")
        norm = " ".join(out.split())[:200]
        results.append((code, norm))
        print(f"  kosu {i+1}: exit={code}  {norm[:70]}")
    check("3 kosu ayni sonucu verdi",
          len({r[0] for r in results}) == 1
          and len({r[1] for r in results}) == 1,
          f"{[r[0] for r in results]}")

    # --- 5) ozet ---------------------------------------------------------
    print("\n>> 5) OZET")
    print(f"  dogrulama altyapisi: {'CALISIYOR' if not FAIL else 'EKSIK'}")
    print(f"  INV-01'in teknik on kosulu: "
          f"{'dogru teorem onaylandi + yanlis reddedildi' if not FAIL else 'SAKLANMADI'}")
    print("  Bu, K:kernel_check_rate olcumu icin GEREKLIDIR ama YETERLI")
    print("  DEGILDIR: sistemde PROOF_CHECKER rolunun kendisi henuz YOK.")

    print("\n" + "=" * 70)
    print(f"SONUC: {len(PASS)} gecti, {len(FAIL)} kaldi")
    for f in FAIL:
        print(f"  - {f}")
    print("=" * 70)
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
