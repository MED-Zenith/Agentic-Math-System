"""Yeni vllm saglayicisi + slot tabanli secim — DOGRULAMA.

NEDEN VAR
  registry.py'de saglayici secimini MANIFEST'ten okuyacak sekilde
  degistirdik. Bu, spec/resources.json ilkesidir ("politika donanimi
  bilmez", INV-23). Iki sey KIRILABILIR:
    1) Laptop davranisi bozulur (varsayilan saglayici artik vllm olur)
    2) VLLMModel ChatModel sozlesmesini TUTMAZ

  Bu test ikisini de OLcer. Ollama sunucusu gerektirmez; HTTP
  cagrilari sahte (mock) sunucuyla yapilir.

Kullanim:  python tools/vllm_check.py
"""
from __future__ import annotations

import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

PASS, FAIL = [], []


def check(name, cond, detail=""):
    (PASS if cond else FAIL).append(name)
    print(f"  [{'OK ' if cond else 'HATA'}] {name}" + (f"  -> {detail}" if detail else ""))
    return cond


# --- sahte vLLM sunucusu --------------------------------------------------
# Gercek bir OpenAI-uyumlu yanit dondurur; boylece saglayicinin HTTP
# sozlesmesi gercekten denenmis olur (uydurma degil).
RESPONSE_TEXT = ('{"type":"proof_attempt","role":"R:MATHEMATICIAN",'
                 '"claim":"C","assumptions":["A1"],"steps":[]}')


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # sessiz
        pass

    def _json(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path.startswith("/v1/models"):
            self._json({"data": [{"id": "math"}]})
        else:
            self._json({"error": "yok"}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(n) or b"{}")
        Handler.last_payload = payload
        # TRUNCATED senaryosu: max_tokens kucukse bitis reason 'length'
        mt = payload.get("max_tokens", 100)
        text = RESPONSE_TEXT if mt >= 200 else RESPONSE_TEXT[:20]
        self._json({
            "choices": [{"text": text,
                         "finish_reason": "stop" if mt >= 200 else "length"}],
            "usage": {"prompt_tokens": len(payload.get("prompt", "")) // 4,
                      "completion_tokens": mt},
        })


srv = HTTPServer(("127.0.0.1", 0), Handler)
PORT = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
URL = f"http://127.0.0.1:{PORT}"
print("=" * 70)
print("vLLM SAGLAYICI + SLOT SECIMI DOGRULAMASI")
print("=" * 70)
print(f"\nsahte sunucu: {URL}\n")

from reinmann.llm.base import ChatModel, Request
from reinmann.llm.providers.vllm_http import VLLMModel

# --- 1) sozlesme ----------------------------------------------------------
print(">> 1) ChatModel sozlesmesi")
m = VLLMModel(model_id="math", url=URL, max_context=16384)
check("ChatModel protokolune uyuyor", isinstance(m, ChatModel))
check("health() var", callable(getattr(m, "health", None)))
check("generate() var", callable(getattr(m, "generate", None)))
for attr in ("model_id", "family", "max_context"):
    check(f"ozellik: {attr}", hasattr(m, attr))

# --- 2) health ------------------------------------------------------------
print("\n>> 2) health()")
h = m.health()
check("health ok", h.get("ok") is True, str(h.get("served")))
check("served modeli gorunuyor", "math" in (h.get("served") or []))

bad = VLLMModel(model_id="math", url="http://127.0.0.1:1")
hb = bad.health()
check("olmayan sunucu hata donuyor (sessizce gecmiyor)",
      hb.get("ok") is False, str(hb.get("error"))[:50])

# --- 3) generate ----------------------------------------------------------
print("\n>> 3) generate()")
req = Request(prompt="p", system="s", num_predict=400, temperature=0.2)
ex, usage = m.generate(req)
check("ayristirma basarili", ex.ok, ex.status.value)
check("olay semasi dolu", isinstance(ex.data, dict) and "claim" in (ex.data or {}))
check("prompt token sayildi", usage.prompt_tokens > 0, str(usage.prompt_tokens))
check("completion token sayildi", usage.completion_tokens > 0,
      str(usage.completion_tokens))
check("sure olculdu", usage.eval_s > 0, f"{usage.eval_s} sn")
check("tok/s hesaplandi", usage.tok_s > 0, str(usage.tok_s))
check("istem gonderildi", "max_tokens" in Handler.last_payload)
check("sistem+prompt birlestirildi",
      "s" in Handler.last_payload.get("prompt", ""))

# --- 4) TRUNCATED + butce artisi ------------------------------------------
print("\n>> 4) TRUNCATED davranisi (Ollama ile ayni olmali)")
m2 = VLLMModel(model_id="math", url=URL, max_context=16384)
ex2, _ = m2.generate(Request(prompt="p", num_predict=10, temperature=0.2))
check("kucuk butce TRUNCATED veriyor", ex2.status.value == "TRUNCATED",
      ex2.status.value)
check("last_truncated isareti", m2.last_truncated is True)
check("butce buyutuldu ve yeniden denendi",
      Handler.last_payload.get("max_tokens", 0) > 10,
      f"max_tokens={Handler.last_payload.get('max_tokens')}")

# --- 5) seed / reproducible ----------------------------------------------
print("\n>> 5) seed ve reproducible")
m.generate(Request(prompt="p", num_predict=400, seed=42))
check("seed gonderildi", Handler.last_payload.get("seed") == 42)
m.generate(Request(prompt="p", num_predict=400, seed=42, reproducible=True))
check("reproducible -> temperature 0",
      Handler.last_payload.get("temperature") == 0.0)
check("reproducible -> top_p kaldirildi", "top_p" not in Handler.last_payload)

# --- 6) registry: slot tabanli secim ------------------------------------
print("\n>> 6) registry saglayici secimi (INV-23)")
from reinmann.llm.registry import get_registry

reg = get_registry()
slots = [s.get("id") for s in reg.slots()]
check("math-v3-t4 yuvasi var", "math-v3-t4" in slots, str(slots))
t4 = reg.slot("math-v3-t4")
check("t4 provider=vllm", (t4 or {}).get("provider") == "vllm")
check("t4 endpoint tanimli", bool((t4 or {}).get("endpoint")))

# GERI UYUM: eski slot degismedi
lm = reg.slot("math-v3")
check("eski slot provider degismedi (openai_compatible)",
      (lm or {}).get("provider") == "openai_compatible",
      str((lm or {}).get("provider")))

# secim gercekten calisiyor mu
from reinmann.llm.providers.ollama import OllamaModel
mi = reg.model("R:MATHEMATICIAN")
check("R:MATHEMATICIAN varsayilan Ollama aliyor",
      isinstance(mi, OllamaModel), type(mi).__name__)
check("bu laptop davranisi degistirmedi", isinstance(mi, OllamaModel))

# t4 yuvasindan model uretebilir mi?
# OLCULEN HATA: ilk denemede reg.slot'u PATCH'ledim ve R:MATHEMATICIAN
# soruldu; ancak roles.yaml'da bu rol "math-v3" yuvasina bagli, t4'e
# DEGIL. Dolayisiyla dogru olarak OllamaModel dondu ve test hatayi
# "kaynak kod hatasi" sanma riski vardi. Gercek soru: ROL ATAMASI
# degistiginde secim degisiyor mu? (Donanim profili degisiyor -> yuva
# degisiyor -> ajan baska saglayici aliyor.)
orig_slot = reg.slot
orig_role = reg.role


def patched_role(rid):
    sp = orig_role(rid)
    if rid == "R:MATHEMATICIAN":
        from reinmann.llm.registry import RoleSpec
        return RoleSpec(role_id=rid, slot="math-v3-t4",
                        temperature=0.2, top_p=1.0, num_predict=900,
                        schema_name="proof_attempt", surfaces=[])
    return sp


def patched_slot(sid):
    s = orig_slot(sid)
    if sid == "math-v3-t4" and s:
        s = dict(s)
        s["endpoint"] = URL          # sahte sunucuya yonlendir
    return s


reg.role = patched_role
reg.slot = patched_slot
reg._cache.pop("model", None)
reg._cache.pop("model_key", None)
mt4 = reg.model("R:MATHEMATICIAN")
check("rol atamasi degisince VLLMModel seciliyor",
      isinstance(mt4, VLLMModel), type(mt4).__name__)
if isinstance(mt4, VLLMModel):
    ex4, _ = mt4.generate(Request(prompt="p", num_predict=400))
    check("t4 modeli gercekten cagriliyor", ex4.ok, ex4.status.value)
    # cache: ayni slot -> ayni ornek
    mt4b = reg.model("R:MATHEMATICIAN")
    check("cache ayni ornegi donuyor", mt4b is mt4)
reg.role = orig_role
reg.slot = orig_slot
reg._cache.pop("model", None)
reg._cache.pop("model_key", None)

# --- 7) ajan entegrasyonu ------------------------------------------------
print("\n>> 7) ajan entegrasyonu (gercek kod)")
try:
    # OLCULEN HATA: sinif adlari "MathematicianAgent"/"AdversaryAgent"
    # DEGIL, "Mathematician"/"Adversary". ImportError veriyordu ve
    # bunu kaynak kod hatasi sanmak kolaydi. Dogru adlar:
    from reinmann.agents.mathematician.agent import Mathematician
    from reinmann.agents.adversary.agent import Adversary
    check("Mathematician import", True)
    check("Adversary import", True)
    a = Mathematician(model=m, agent_id="A-0001")
    check("ajan modeli aliyor", a.model is not None)
    check("ajan rol istemi okuyabiliyor", len(a.system_prompt) > 500,
          f"{len(a.system_prompt)} karakter")
    check("ajan rolu dogru", a.ROLE_ID == "R:MATHEMATICIAN", a.ROLE_ID)
    res = a.run("Prove: n^2+3n+2=(n+1)(n+2).", node_id="N-1",
                correlation_id="C-1", max_attempts=1, task_strip_schema=True)
    check("ajan calisti", res.trace != [],
          f"parse={res.extracted.status.value if res.extracted else None} "
          f"olay={len(res.events)}")
    check("ajan olay uretebildi VEYA neden uretemedigini bildirdi",
          res.ok or res.error is not None,
          str(res.error)[:70] if res.error else "OK")
    if res.events:
        check("olay provenance dolu (INV-13)",
              bool(res.events[0].prompt_hash) and bool(res.events[0].toolchain),
              f"hash={res.events[0].prompt_hash[:8]}")
    ad = Adversary(model=m, agent_id="A-0002")
    check("adversary rolu dogru", ad.ROLE_ID == "R:ADVERSARY", ad.ROLE_ID)
except Exception as e:  # noqa: BLE001
    import traceback
    check("ajan entegrasyonu", False, f"{type(e).__name__}: {e}")
    traceback.print_exc()

srv.shutdown()
print("\n" + "=" * 70)
print(f"SONUC: {len(PASS)} gecti, {len(FAIL)} kaldi")
for f in FAIL:
    print(f"  - {f}")
print("=" * 70)
sys.exit(0 if not FAIL else 1)
