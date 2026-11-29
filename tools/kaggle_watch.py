"""Iki Kaggle kernel'ini izler: benchmark + sistem.

Kullanim:  python tools/kaggle_watch.py --all
           python tools/kaggle_watch.py <slug>
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "ops" / "kaggle" / "result"
EXE = r"F:\build\tfprobe\Scripts\kaggle.exe"

# title'dan tureyen GERCEK slug'lar (id degil!)
SLUGS = {
    "benchmark": "muhafz/reinmann-t4-x2-benchmark",
    "sistem": "muhafz/reinmann-t4-x2-system",
    "trainer": "muhafz/reinmann-math-reasoning-trainer",
    "eval_4096": "muhafz/reinmann-mathmax-eval-4096",
}

# bitis durumlari
END = ("COMPLETE", "ERROR", "FAIL", "CANCEL", "KernelWorkerStatus.COMPLETE")


def token_env() -> bool:
    """Alt sureclere GECERLI tokeni tasi.

    OLCULEN HATA (3 deneme):
      Ortamda iki farkli KAGGLE_API_TOKEN vardi.
        - shell/process env  : hash 7174e21a  -> 401 (BOZUK)
        - User kapsaminda    : hash a90cc558  -> 200 (GECERLI)
      Eski surum "env'de varsa kullan" mantigiyla calistigi icin
      BOZUK olani seciyordu. Uzunluk (37) ve onek (KGAT_) ayni
      oldugu icin ilk bakista gecerli gorunuyordu; ayirt edici
      deney sadece KARSILASTIRMA (hash) oldu.

    DERS: bir sifrenin gecerliligi onek ve uzunlukla DEGIL, o
    sifreyle yapilan istegin sonucuyla anlasilir. Burada iki
    benzer gorunen deger vardi.

    Cozum: User kapsamini DAIMA oku ve onu esas al.
    """
    ps = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "[Environment]::GetEnvironmentVariable('KAGGLE_API_TOKEN','User')"],
        capture_output=True, timeout=60)
    v = ps.stdout.decode("utf-8", errors="replace").strip()
    if v.startswith("KGAT_"):
        os.environ["KAGGLE_API_TOKEN"] = v
    else:
        t = os.environ.get("KAGGLE_API_TOKEN", "")
        if not t:
            print("HATA: KAGGLE_API_TOKEN yok (User kapsaminda da "
                  "yok).", flush=True)
            return False
        print(f"UYARI: User kapsaminda gecerli token yok; "
              f"process env kullaniliyor ({len(t)} karakter) — "
              "401 alabilir.", flush=True)
    t = os.environ.get("KAGGLE_API_TOKEN", "")
    print(f"token hazir ({len(t)} karakter, User kapsamindan)", flush=True)
    return True


# OLCULEN HATA (2. kez): token os.environ'a yaziliyordu ama alt
# surec yine 401 aliyordu. PowerShell'de ayni komut CALISIYORDU.
# Ayirt edici deney: subprocess'a env=env ACIKCA gecirilince
# calisiyor, devralinan os.environ ile calismiyordu.
# Bu yuzden tokeni EXPLICIT env ile geciriyoruz; os.environ'a
# yazmaya guvenmiyoruz.
def kenv() -> dict:
    """Alt sureclere acikca gecirilecek ortam.

    OLCULEN HATA: once PYTHONIOENCODING=utf-8 ve PYTHONUTF8=1 de
    ekledim. Bu kaggle.exe'yi BOZDU: yanit BOS donuyordu ve
    ardindan 401 mesaji geliyordu. Ayirt edici deney: ayni token
    ile, bu iki degisken OLMADAN calisiyordu.
    Ders: kaggle.exe'nin kendi kodlamasina dokunma; cikti tarafinda
    decode et (bytes modu, utf-8, errors=replace).
    """
    e = os.environ.copy()
    e["KAGGLE_API_TOKEN"] = os.environ.get("KAGGLE_API_TOKEN", "")
    return e


def status(slug: str) -> str:
    r = subprocess.run([EXE, "kernels", "status", slug],
                       capture_output=True, env=kenv(), timeout=180)
    out = r.stdout.decode("utf-8", errors="replace")
    line = (out or r.stderr.decode("utf-8", "replace")).strip().splitlines()
    line = line[0] if line else "(yok)"
    if "Permission" in line or "401" in line:
        # Bu bir slug hatasi DEGIL, yetki hatasi. Ayirt et.
        return "YETKI_HATASI (token degil, yetki)"
    return line.split('"')[-2] if '"' in line else line


def status(slug: str) -> str:
    # OLCULEN HATA: text=True idi; Windows cp1254 kaggle.exe'nin
    # UTF-8 ciktisini bozuyordu (UnicodeDecodeError, readerthread
    # icinde -> izleyici sessizce oluyordu). bytes al, decode et.
    r = subprocess.run([EXE, "kernels", "status", slug],
                       capture_output=True, env=kenv(), timeout=180)
    out = r.stdout.decode("utf-8", errors="replace")
    err = r.stderr.decode("utf-8", errors="replace")
    line = (out or err or "").strip().splitlines()
    line = line[0] if line else "(yok)"
    if "Permission" in line or "401" in line:
        # Bu bir slug hatasi DEGIL, yetki hatasi. Ayirt et.
        return "YETKI_HATASI (token degil, yetki)"
    return line.split('"')[-2] if '"' in line else line


def main() -> int:
    if not token_env():
        return 1
    argv = [a for a in sys.argv[1:] if not a.startswith("--")]
    tmo = 5400
    if "--timeout" in argv:
        i = argv.index("--timeout")
        tmo = int(argv[i + 1])
        del argv[i:i + 2]
    if "--all" in argv:
        argv = [a for a in argv if a != "--all"]
        targets = SLUGS
    elif argv:
        arg = argv[0]
        if arg in SLUGS:
            targets = {arg: SLUGS[arg]}
        else:
            targets = {"secili": arg}
    else:
        targets = SLUGS

    OUT.mkdir(parents=True, exist_ok=True)
    print("=" * 68, flush=True)
    print("KAGGLE IZLEYICI — " + ", ".join(targets.values()))
    print("=" * 68, flush=True)

    t0 = time.time()
    last: dict[str, str] = {}
    finished: set[str] = set()
    while time.time() - t0 < tmo:
        for name, slug in targets.items():
            if slug in finished:
                continue
            try:
                st = status(slug)
            except Exception as e:  # noqa: BLE001
                st = f"HATA {type(e).__name__}"
            if st != last.get(slug):
                print(f"[{int(time.time() - t0):5d} sn] {name:10s} {st}",
                      flush=True)
                last[slug] = st
            if any(k in st for k in END):
                finished.add(slug)
        if len(finished) == len(targets):
            break
        time.sleep(45)

    for name, slug in targets.items():
        print(f"\n{'=' * 68}\n{name}: {slug}\nson durum: {last.get(slug)}\n"
              f"{'=' * 68}", flush=True)
        d = OUT / name
        d.mkdir(parents=True, exist_ok=True)
        # OLCULEN HATA: text=True idi; Windows cp1254 kaggle.exe'nin
        # UTF-8 ciktisini bozuyordu (UnicodeDecodeError, readerthread
        # icinde -> izleyici sessizce oluyordu). bytes al, decode et.
        r = subprocess.run([EXE, "kernels", "logs", slug],
                           capture_output=True, env=kenv(), timeout=1200)
        log = r.stdout.decode("utf-8", errors="replace")
        (d / "logs.txt").write_text(log, encoding="utf-8")
        print(f"log kaydedildi: {d / 'logs.txt'} "
              f"({len(log)} karakter)", flush=True)
        subprocess.run([EXE, "kernels", "output", slug, "-p", str(d), "-o"],
                       capture_output=True, env=kenv(), timeout=2400)
        for js in d.glob("*.json"):
            if js.stat().st_size == 0:
                continue
            print(f"\n--- {js.name} ---", flush=True)
            print(js.read_text(encoding="utf-8", errors="replace")[:3000],
                  flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
