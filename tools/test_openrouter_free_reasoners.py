"""
tools/test_openrouter_free_reasoners.py â€” Ãœcretsiz AkÄ±l YÃ¼rÃ¼tme Modellerini Test Eden AraÃ§
"""
import os
import urllib.request
import json
import time

KEY = os.environ.get("OPENROUTER_API_KEY", "")
if not KEY:
    raise SystemExit("OPENROUTER_API_KEY ortam degiskeni ayarli degil (bkz. docs/SECURITY_ROTATION.md)")
URL = "https://openrouter.ai/api/v1/chat/completions"

CANDIDATES = [
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free",
    "google/gemma-4-31b-it:free",
    "google/gemma-4-26b-a4b-it:free",
    "qwen/qwen3.8-27b:free",
    "nvidia/nemotron-3-super-120b-a12b:free",
    "openrouter/free"
]

prompt = (
    "You are an elite mathematical reasoning engine. "
    "For the following problem, think rigorously in <think>...</think>, "
    "check boundary cases and self-correct any doubts, then place final answer in \\boxed{}.\n\n"
    "Problem: Find the remainder when 2^2025 is divided by 13."
)

for model in CANDIDATES:
    print(f"\n--- Model Test Ediliyor: {model} ---")
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 512,
        "temperature": 0.1
    }
    req = urllib.request.Request(
        URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {KEY}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://reinmann.local",
            "X-Title": "Reinmann MathMax"
        }
    )
    t0 = time.time()
    try:
        res = urllib.request.urlopen(req, timeout=20)
        data = json.loads(res.read().decode("utf-8"))
        dur = time.time() - t0
        content = data["choices"][0]["message"]["content"]
        print(f"BAÅARILI ({dur:.2f} saniye):")
        print(content[:600] + "...")
        print("KULLANILACAK MODEL OLARAK UYGUNDUR!")
        break
    except Exception as e:
        print(f"Hata ({model}): {e}")
