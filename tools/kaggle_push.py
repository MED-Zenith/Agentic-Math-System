#!/usr/bin/env python3
"""
kaggle_push.py — Kaggle kernel gonderme araci.

DUZELTME (2026-10-01). Onceki surum "token yazma yetkisi yok"
diyordu. BU YANLISTI. Gercek neden baska:

  Kurulu kaggle CLI 1.7.4.5, KGAT_ Bearer token'ini DESTEKLEMIYOR:
  HTTP Basic gonderiyor, Kaggle HTML donuyor ("Expecting value: line 1
  column 1"). Kurulu paket 1.x serisinde kalmis; PyPI'de 2.x serisi
  var. 2.2.4 kurulunca `kagglesdk` uzerinden `get_access_token_from_env`
  ile Bearer destegi geliyor ve push CALISIYOR.

  Ben o zaman elimle POST /kernels/push yazip 4 farkli bicim denedim
  (multipart, zip, api-version basligi, Basic) -> hepsi 401. O 401
  "yetki yok" DEGILDI; "bu istemci/protokol yanlis" demisti. Yani
  olcum dogru, YORUM YANLISTI. Gercek istemciyi kullanmak gerekirdi.

  DERS: bir API'ye erisim sorunu "401 dondu" diye kapanmaz. Once
  gercek istemciyi bulup onunla dene. Elle yazilan protokol
  denemeleri yetki tanisina kanit degildir.

Kullanim:
    python tools/kaggle_push.py            # surum + kimlik + hazirlik
    python tools/kaggle_push.py --push     # gonder ve calistir
    python tools/kaggle_push.py --status   # durum
    python tools/kaggle_watch.py           # bitene kadar izle, sonucu indir

GUVENLIK
  Token YALNIZCA KAGGLE_API_TOKEN ortam degiskeni ve Authorization
  basliginda kullanilir. Hicbir dosyaya yazilmaz, hicbir yerde basilmaz.
"""
from __future__ import annotations

import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
NB_DIR = ROOT / "ops" / "kaggle" / "notebook"
NB = NB_DIR / "kernel.ipynb"
META = NB_DIR / "kernel-metadata.json"
SLUG = "muhafz/reinmann-t4-x2-benchmark"
VENV_PY = r"F:\build\tfprobe\Scripts\python.exe"
KAGGLE = r"F:\build\tfprobe\Scripts\kaggle.exe"


def token() -> str | None:
    v = os.environ.get("KAGGLE_API_TOKEN")
    if v:
        return v
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "[Environment]::GetEnvironmentVariable('KAGGLE_API_TOKEN','User')"],
        capture_output=True, text=True, timeout=30)
    return out.stdout.strip() or None


def ensure_token() -> bool:
    """Alt sureclere (kaggle.exe) tokeni tasi. setx YAPMAZ."""
    if os.environ.get("KAGGLE_API_TOKEN"):
        return True
    t = token()
    if t:
        os.environ["KAGGLE_API_TOKEN"] = t
    return bool(t)


def kaggle(*a, timeout=1800):
    if not ensure_token():
        print("HATA: KAGGLE_API_TOKEN yok")
        return 1, "", ""
    r = subprocess.run([KAGGLE, *a], capture_output=True, text=True,
                       timeout=timeout)
    return r.returncode, r.stdout or "", r.stderr or ""


def check_cli() -> bool:
    """1.x -> 2.x. Push YALNIZCA 2.x ile calisir."""
    r = subprocess.run([VENV_PY, "-c", "import kaggle;print(kaggle.__version__)"],
                       capture_output=True, text=True, timeout=120)
    v = (r.stdout or "").strip().splitlines()[-1] if r.stdout else "?"
    ok = v.startswith("2.")
    print(f"  kaggle surumu : {v}  {'OK (Bearer destekli)' if ok else 'ESKI — 2.x kur'}")
    if not ok:
        print(f"    kurulum: {VENV_PY} -m pip install --upgrade kaggle==2.2.4")
    return ok


def check_token() -> bool:
    t = token()
    if not t:
        print("  token        : YOK")
        return False
    print(f"  token        : {len(t)} karakter, KGAT_={t.startswith('KGAT_')}")
    try:
        req = urllib.request.Request(
            "https://www.kaggle.com/api/v1/oauth2/introspect",
            data=("" if False else f'{{"token":"{t}"}}').encode(),
            headers={"Authorization": f"Bearer {t}",
                     "Content-Type": "application/json"},
            method="POST")
        with urllib.request.urlopen(req, timeout=60) as resp:
            print(f"  introspect   : HTTP {resp.status} — gecerli")
            return True
    except urllib.error.HTTPError as e:
        print(f"  introspect   : HTTP {e.code} — gecersiz")
        return False


def check_files() -> bool:
    ok = True
    for p in (NB, META):
        e = p.exists()
        ok &= e
        print(f"  [{'OK ' if e else 'HATA'}] {p.relative_to(ROOT)}"
              + (f"  {p.stat().st_size} bayt" if e else "  EKSIK"))
    if not ok:
        return False
    print()
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "kaggle_check.py")],
                       capture_output=True, text=True, timeout=300)
    for line in (r.stdout or "").strip().splitlines()[-3:]:
        print("  " + line)
    return r.returncode == 0


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    print("=" * 68)
    print("Kaggle push — kaggle 2.x CLI + KGAT_ Bearer")
    print("=" * 68)
    print()
    if mode == "--push":
        if not check_cli():
            return 1
        print()
        print(f"  {SLUG} gonderiliyor ve calistiriliyor...")
        code, out, err = kaggle("kernels", "push", "-p", str(NB_DIR))
        print((out + err).strip()[-1500:])
        return code
    if mode == "--status":
        code, out, err = kaggle("kernels", "status", SLUG)
        print((out + err).strip())
        return code
    check_cli()
    print()
    ok_tok = check_token()
    print()
    ok_files = check_files()
    print()
    print("  bir sonraki adim:")
    print(f"    python tools/kaggle_push.py --push     # gonder + calistir")
    print(f"    python tools/kaggle_watch.py           # bitene kadar izle")
    print(f"    https://www.kaggle.com/code/{SLUG}")
    return 0 if (ok_tok and ok_files) else 1


if __name__ == "__main__":
    sys.exit(main())
