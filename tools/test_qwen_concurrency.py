"""
tools/test_qwen_concurrency.py â€” Test concurrency and rate limits on Qwen Cloud API
"""
import os
import concurrent.futures
import time
from openai import OpenAI

API_KEY = os.environ.get("QWENCLOUD_API_KEY", "")
if not API_KEY:
    raise SystemExit("QWENCLOUD_API_KEY ortam degiskeni ayarli degil (bkz. docs/SECURITY_ROTATION.md)")
BASE_URL = "https://maas.qwencloudapi.com/compatible-mode/v1"

client = OpenAI(api_key=API_KEY, base_url=BASE_URL)

def call_one(idx):
    t0 = time.time()
    try:
        r = client.chat.completions.create(
            model="qwen3.8-max",
            messages=[
                {"role": "system", "content": "Think briefly, output \\boxed{}."},
                {"role": "user", "content": f"Calculate {idx} * {idx} + 1."}
            ],
            extra_body={"enable_thinking": True},
            stream=False
        )
        msg = r.choices[0].message
        reasoning = getattr(msg, "reasoning_content", "") or ""
        content = msg.content or ""
        dur = time.time() - t0
        return (idx, True, dur, len(reasoning), len(content))
    except Exception as e:
        dur = time.time() - t0
        return (idx, False, dur, str(e), "")

print("=== Testing 5 concurrent requests ===")
t_start = time.time()
with concurrent.futures.ThreadPoolExecutor(max_workers=5) as ex:
    futs = [ex.submit(call_one, i) for i in range(1, 6)]
    for f in concurrent.futures.as_completed(futs):
        idx, ok, dur, r_len, c_len = f.result()
        print(f"Task {idx}: Success={ok}, Dur={dur:.2f}s, ReasoningChars={r_len}")

print(f"Total time for 5 concurrent calls: {time.time() - t_start:.2f}s")
