"""
tools/test_qwen_cloud.py â€” Test Qwen Cloud API key and reasoning output
"""
import os
import sys
from openai import OpenAI

API_KEY = os.environ.get("QWENCLOUD_API_KEY", "")
if not API_KEY:
    raise SystemExit("QWENCLOUD_API_KEY ortam degiskeni ayarli degil (bkz. docs/SECURITY_ROTATION.md)")
BASE_URL = "https://maas.qwencloudapi.com/compatible-mode/v1"

client = OpenAI(
    api_key=API_KEY,
    base_url=BASE_URL,
)

problem = "Find the remainder when 2^2025 is divided by 13."
messages = [
    {"role": "system", "content": "You are a master competition mathematician. Think deeply and rigorously inside reasoning, then provide clean step-by-step proof ending in \\boxed{}."},
    {"role": "user", "content": problem}
]

print("=== Sending request to Qwen Cloud (qwen3.8-max) ===")
try:
    completion = client.chat.completions.create(
        model="qwen3.8-max",
        messages=messages,
        extra_body={"enable_thinking": True},
        stream=True
    )

    reasoning_text = []
    content_text = []
    is_answering = False

    sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    print("\n" + "="*20 + " Thinking Process " + "="*20)
    for chunk in completion:
        if not chunk.choices:
            continue
        delta = chunk.choices[0].delta
        if hasattr(delta, "reasoning_content") and delta.reasoning_content:
            if not is_answering:
                print(delta.reasoning_content, end="", flush=True)
                reasoning_text.append(delta.reasoning_content)
        if hasattr(delta, "content") and delta.content:
            if not is_answering:
                print("\n" + "="*20 + " Final Response " + "="*20)
                is_answering = True
            print(delta.content, end="", flush=True)
            content_text.append(delta.content)

    print("\n\n" + "="*60)
    print(f"Reasoning Length: {len(''.join(reasoning_text))} chars")
    print(f"Content Length: {len(''.join(content_text))} chars")
    print("API CALL SUCCESSFUL!")

except Exception as e:
    print(f"ERROR: {type(e).__name__}: {e}")
