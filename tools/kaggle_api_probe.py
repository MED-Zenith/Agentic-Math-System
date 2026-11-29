"""Kaggle kernel API testi — Bearer token ile.

Neden var: kurulu kaggle CLI 1.7.4.5 KGAT_ Bearer'i desteklemiyor
(Basic gonderiyor, Kaggle HTML donuyor). API dogrudan cagriliyor.
Bu dosya hangi yazma ucunun calistigini OLCER; varsaymaz.
"""
import json
import os
import sys
import urllib.error
import urllib.request

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

TOK = os.environ.get("KAGGLE_API_TOKEN") or os.popen(
    "powershell -NoProfile -Command \"[Environment]::GetEnvironmentVariable("
    "'KAGGLE_API_TOKEN','User')\"").read().strip()

HOSTS = ["https://api.kaggle.com/api/v1", "https://www.kaggle.com/api/v1"]


def call(method, path, body=None):
    url = path if path.startswith("http") else path
    data = json.dumps(body).encode() if body is not None else None
    h = {"Authorization": f"Bearer {TOK}"}
    if data:
        h["Content-Type"] = "application/json"
    r = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(r, timeout=90) as resp:
            return resp.status, resp.read()[:400]
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:400]
    except Exception as e:  # noqa: BLE001
        return -1, str(e)[:200].encode()


print("=" * 70)
print("KAGGLE API YAZMA UCU TARAMASI")
print("=" * 70)
print(f"token: {len(TOK)} karakter, KGAT_={TOK.startswith('KGAT_')}\n")

# 1) introspect — calistigini biliyoruz, dogrulama icin
for host in HOSTS:
    code, body = call("POST", f"{host}/oauth2/introspect", {"token": TOK})
    tag = "JSON" if body[:1] in (b"{", b"[") else "HTML/bozuk"
    print(f"introspect  {host:<42} {code}  {tag}")

# 2) okuma ucu — kernels listesi
for host in HOSTS:
    code, body = call("GET", f"{host}/kernels/list?mine=true&pageSize=5")
    tag = "JSON" if body[:1] in (b"{", b"[") else "HTML/bozuk"
    print(f"kernels/list{host:<41} {code}  {tag}")

# 3) yazma ucu — kernel push
for host in HOSTS:
    code, body = call("POST", f"{host}/kernels/push", {})
    tag = "JSON" if body[:1] in (b"{", b"[") else "bozuk"
    print(f"kernels/push{host:<41} {code}  {tag}  {body[:120]!r}")

# 4) yazma ucu — dataset create (daha once denendi: 400)
for host in HOSTS:
    code, body = call("POST", f"{host}/datasets/create",
                      {"title": "Reinmann probe test"})
    tag = "JSON" if body[:1] in (b"{", b"[") else "bozuk"
    print(f"ds/create   {host:<42} {code}  {tag}  {body[:120]!r}")
