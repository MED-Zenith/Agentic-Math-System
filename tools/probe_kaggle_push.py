"""Kaggle kernels/push'i GERCEK bir notebook ile dener.

NEDEN VAR
  Onceki olcum `POST /kernels/push` -> 401 idi, ama govde `{}` idi.
  401 su iki karisik anlama gelebilir:
    (a) yetki yok
    (b) istek bicimi yanlis -> sunucu "kimligin yok" diyor
  Ikisi "yazamiyorum" sonucuna yol acsa da, ayirt etmek gerekir.
  Cunku (b) dogru islem bicimiyle COZULURSE, notebook buradan
  gonderilebilir ve kullaniciya tarayici adimi gerekmez.

  Kaggle kernels/push bekledigi: multipart/form-data
      metadata : kernel-metadata.json icerigi (string)
      file     : .ipynb dosyasi
  Hicbir sifreli alan (token) gonderilmez; Authorization basliginda.
"""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
import uuid
import zipfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
NB = ROOT / "ops" / "kaggle" / "notebook" / "kernel.ipynb"
KERNEL_SLUG = "muhafz/reinmann-t4x2-bench"


def token() -> str | None:
    v = os.environ.get("KAGGLE_API_TOKEN")
    if v:
        return v
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "[Environment]::GetEnvironmentVariable('KAGGLE_API_TOKEN','User')"],
        capture_output=True, text=True, timeout=30)
    return out.stdout.strip() or None


TOK = token()
print("=" * 70)
print("KAGGLE kernels/push — GERCEK notebook ile")
print("=" * 70)
print(f"token: {len(TOK)} karakter (deger yazilmiyor)")
print(f"notebook: {NB.name}  ({NB.stat().st_size} bayt)")


def multipart(fields: dict[str, str], files: dict[str, tuple[str, bytes]]):
    b = uuid.uuid4().hex
    buf = io.BytesIO()
    for k, v in fields.items():
        buf.write(f"--{b}\r\n".encode())
        buf.write(f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode())
        buf.write(v.encode() if isinstance(v, str) else v)
        buf.write(b"\r\n")
    for k, (fn, data) in files.items():
        buf.write(f"--{b}\r\n".encode())
        buf.write(f'Content-Disposition: form-data; name="{k}"; '
                  f'filename="{fn}"\r\n'.encode())
        buf.write(b"Content-Type: application/octet-stream\r\n\r\n")
        buf.write(data)
        buf.write(b"\r\n")
    buf.write(f"--{b}--\r\n".encode())
    return buf.getvalue(), f"multipart/form-data; boundary={b}"


def post(url: str, body: bytes, ctype: str, hdrs: dict | None = None):
    h = {"Authorization": f"Bearer {TOK}", "Content-Type": ctype}
    h.update(hdrs or {})
    r = urllib.request.Request(url, data=body, headers=h, method="POST")
    try:
        with urllib.request.urlopen(r, timeout=300) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:  # noqa: BLE001
        return -1, str(e).encode()


meta = {
    "id": KERNEL_SLUG,
    "title": "Reinmann T4 x2 benchmark",
    "code_file": "kernel.ipynb",
    "language": "python",
    "kernel_type": "notebook",
    "is_private": True,
    "enable_gpu": True,
    "accelerator": "GPU T4 x2",
    "keywords": ["reinmann", "benchmark"],
}
nb_bytes = NB.read_bytes()

# --- deneme 1: duz multipart (metadata + file) --------------------------
print("\n>> deneme 1: multipart (metadata + file)")
body, ctype = multipart(
    {"metadata": json.dumps(meta)},
    {"file": (NB.name, nb_bytes)},
)
code, out = post("https://www.kaggle.com/api/v1/kernels/push", body, ctype)
print(f"  HTTP {code}  ({len(out)} bayt yanit)")
print(f"  yanit: {out[:300].decode('utf-8', 'replace')}")

# --- deneme 2: zip arsiv (bazi API surumleri zip ister) ----------------
print("\n>> deneme 2: zip arsiv (kernel.ipynb + kernel-metadata.json)")
zb = io.BytesIO()
with zipfile.ZipFile(zb, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("kernel.ipynb", nb_bytes)
    z.writestr("kernel-metadata.json", json.dumps(meta, indent=2))
body2, ctype2 = multipart({}, {"kernel.zip": ("kernel.zip", zb.getvalue())})
code2, out2 = post("https://www.kaggle.com/api/v1/kernels/push", body2, ctype2)
print(f"  HTTP {code2}  ({len(out2)} bayt yanit)")
print(f"  yanit: {out2[:300].decode('utf-8', 'replace')}")

# --- deneme 3: multipart + Kaggle API version basligi -------------------
print("\n>> deneme 3: + X-Kaggle-ApiVersion basligi")
code3, out3 = post("https://www.kaggle.com/api/v1/kernels/push", body, ctype,
                   {"X-Kaggle-ApiVersion": "1.6.17"})
print(f"  HTTP {code3}  ({len(out3)} bayt yanit)")
print(f"  yanit: {out3[:300].decode('utf-8', 'replace')}")

# --- deneme 4: basit kimlik dogrulama (Basic) --------------------------
print("\n>> deneme 4: HTTP Basic (KGAT_ ile) — karsilastirma")
r = urllib.request.Request(
    "https://www.kaggle.com/api/v1/kernels/push", data=b"{}", method="POST")
r.add_header("Authorization", "Basic " + TOK)
try:
    with urllib.request.urlopen(r, timeout=60) as resp:
        c4 = resp.status
        o4 = resp.read()[:200]
except urllib.error.HTTPError as e:
    c4, o4 = e.code, e.read()[:200]
except Exception as e:  # noqa: BLE001
    c4, o4 = -1, str(e)[:120].encode()
print(f"  HTTP {c4}  {o4.decode('utf-8','replace')[:200]}")

print("\n" + "=" * 70)
ok = {k: v for k, v in {"multipart": code, "zip": code2,
                        "apiVersion": code3, "basic": c4}.items()
      if v in (200, 201)}
if ok:
    print("SONUC: PUSH CALISTI ->", ok)
else:
    print("SONUC: hicbir bicim calismadi ->", {"multipart": code, "zip": code2,
                                               "apiVersion": code3, "basic": c4})
    print("  401 = tokenin BU UC NOKTAYA yazma yetkisi yok (bicim denendi).")
print("=" * 70)
