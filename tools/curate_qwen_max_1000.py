"""
tools/curate_qwen_max_1000.py â€” 1000 Adet Ã‡eÅŸitlendirilmiÅŸ Qwen 3.8 Max AkÄ±l YÃ¼rÃ¼tme Veri Seti Ãœreticisi
"""
import concurrent.futures
import json
import os
import sys
import threading
import time
from pathlib import Path
from datasets import load_dataset
from openai import OpenAI

sys.stdout.reconfigure(encoding='utf-8', errors='replace')

ROOT = Path(__file__).resolve().parent.parent
OUTPUT_FILE = ROOT / "data" / "qwen_max_1000_reasoning.jsonl"
OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

API_KEY = os.environ.get("QWENCLOUD_API_KEY", "")
if not API_KEY:
    raise SystemExit("QWENCLOUD_API_KEY ortam degiskeni ayarli degil (bkz. docs/SECURITY_ROTATION.md)")
BASE_URL = "https://maas.qwencloudapi.com/compatible-mode/v1"
MODELS = ["kimi-k3", "qwen3.8-2.4t-a95b"]
current_model_idx = 0
model_lock = threading.Lock()

def get_current_model():
    with model_lock:
        return MODELS[min(current_model_idx, len(MODELS) - 1)]

def switch_to_next_model():
    global current_model_idx
    with model_lock:
        if current_model_idx < len(MODELS) - 1:
            current_model_idx += 1
            print(f"\nâš ï¸ Model kotasÄ± doldu! Bir sonraki modele geÃ§iliyor: {MODELS[current_model_idx]}", flush=True)
            return True
        return False

MAX_WORKERS = 16
TARGET_COUNT = 1000

SYSTEM_PROMPT = (
    "You are Bonsai-MathMax, an uncompromising mathematical reasoning engine. "
    "For every problem, think deeply and rigorously inside <think>...</think>. "
    "Examine assumptions, check edge cases (n=0, 1, boundary conditions), verify calculations step-by-step, "
    "and if you encounter a contradiction or doubt, explicitly backtrack and test alternative lemmas. "
    "Conclude your final answer enclosed in \\boxed{}."
)

file_lock = threading.Lock()
stats_lock = threading.Lock()
completed_count = 0
failed_count = 0
existing_problems = set()

# Mevcut dosya varsa oku (resume desteÄŸi)
if OUTPUT_FILE.exists():
    with open(OUTPUT_FILE, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    obj = json.loads(line)
                    prob = obj["messages"][1]["content"].strip()
                    existing_problems.add(prob)
                except Exception:
                    pass
    completed_count = len(existing_problems)
    print(f"Mevcut Ã§Ä±ktÄ± dosyasÄ±ndan {completed_count} adet problem yÃ¼klendi.")

def fetch_problems():
    print("=== 1. Ã‡eÅŸitlendirilmiÅŸ Problem Havuzu Derleniyor (Ã–nbellekten & Yerelden) ===")
    problems = []

    # 1. MATH-500: 7 Ana Matematik DalÄ± (500 adet)
    try:
        ds_math = load_dataset("HuggingFaceH4/MATH-500", split="test")
        for item in ds_math:
            p = item.get("problem", "").strip()
            subj = item.get("subject", "General Math")
            if p and p not in existing_problems and not any(x["problem"] == p for x in problems):
                problems.append({"problem": p, "subject": f"MATH-500: {subj}"})
        print(f"âœ“ MATH-500'den {len(problems)} problem eklendi.")
    except Exception as e:
        print(f"! MATH-500 yÃ¼kleme hatasÄ±: {e}")

    # 2. Yerel MathMax Olympiad / AIME Problemleri (305 adet)
    local_mathmax = ROOT / "data" / "mathmax_reasoning_train.jsonl"
    if local_mathmax.exists():
        count_local = 0
        with open(local_mathmax, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try:
                        obj = json.loads(line)
                        p = obj["messages"][1]["content"].strip()
                        if p and p not in existing_problems and not any(x["problem"] == p for x in problems):
                            problems.append({"problem": p, "subject": "AIME/Olympiad Competition"})
                            count_local += 1
                    except Exception:
                        pass
        print(f"âœ“ Yerel AIME/Olimpiyat kÃ¼mesinden {count_local} problem eklendi.")

    # 3. GSM8K: MantÄ±k, Aritmetik ve Denklem Problemleri (300 adet)
    try:
        ds_gsm = load_dataset("openai/gsm8k", "main", split="train[:400]")
        count_gsm = 0
        for item in ds_gsm:
            p = item.get("question", "").strip()
            if p and p not in existing_problems and not any(x["problem"] == p for x in problems):
                problems.append({"problem": p, "subject": "GSM8K Multi-Step Arithmetic & Logic"})
                count_gsm += 1
                if len(problems) >= TARGET_COUNT + 50:
                    break
        print(f"âœ“ GSM8K kÃ¼mesinden {count_gsm} problem eklendi.")
    except Exception as e:
        print(f"! GSM8K yÃ¼kleme hatasÄ±: {e}")

    print(f"Toplam Ã§eÅŸitlendirilmiÅŸ problem havuzu: {len(problems)} adet.")
    return problems[:TARGET_COUNT]

client = OpenAI(api_key=API_KEY, base_url=BASE_URL)

def process_one(item):
    global completed_count, failed_count
    if completed_count >= TARGET_COUNT:
        return True
    prob = item["problem"]
    subj = item["subject"]

    # 3 denemeli retry
    for attempt in range(3):
        active_model = get_current_model()
        try:
            r = client.chat.completions.create(
                model=active_model,
                messages=[
                    {"role": "system", "content": "You are a master mathematician. Think step by step inside reasoning, then provide rigorous proof ending in \\boxed{}."},
                    {"role": "user", "content": prob}
                ],
                extra_body={"enable_thinking": True},
                stream=True,
                timeout=60
            )
            reasoning_chunks = []
            content_chunks = []
            for chunk in r:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                if hasattr(delta, "reasoning_content") and delta.reasoning_content:
                    reasoning_chunks.append(delta.reasoning_content)
                if hasattr(delta, "content") and delta.content:
                    content_chunks.append(delta.content)
            
            reasoning = "".join(reasoning_chunks)
            content = "".join(content_chunks)

            if not content:
                time.sleep(1)
                continue

            # Assistant mesajÄ±nÄ± <think> ve formal yanÄ±t olarak birleÅŸtir
            if reasoning:
                assistant_content = f"<think>\n{reasoning.strip()}\n</think>\n{content.strip()}"
            else:
                assistant_content = content.strip()

            sample = {
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": prob},
                    {"role": "assistant", "content": assistant_content}
                ],
                "subject": subj,
                "source": f"{active_model}-reasoning",
                "thinking_chars": len(reasoning),
                "content_chars": len(content)
            }

            with file_lock:
                with open(OUTPUT_FILE, "a", encoding="utf-8") as f:
                    f.write(json.dumps(sample, ensure_ascii=False) + "\n")

            with stats_lock:
                completed_count += 1
                if completed_count % 10 == 0 or completed_count == TARGET_COUNT:
                    print(f"[{completed_count}/{TARGET_COUNT}] Ã–rnek TamamlandÄ± | Model: {active_model} | Kat: {subj} | DÃ¼ÅŸÃ¼nce: {len(reasoning)} kar.", flush=True)

            return True

        except Exception as e:
            err = str(e)
            if "403" in err or "quota" in err or "exhausted" in err:
                switch_to_next_model()
                time.sleep(1)
            elif "429" in err:
                time.sleep(2 * (attempt + 1))
            else:
                time.sleep(1)

    with stats_lock:
        failed_count += 1
    return False

def main():
    problems = fetch_problems()
    needed = TARGET_COUNT - len(existing_problems)
    if needed <= 0:
        print(f"Zaten {len(existing_problems)} Ã¶rnek tamamlanmÄ±ÅŸ durumda!")
        return

    to_run = problems[:needed + 20]
    print(f"\nğŸš€ {len(to_run)} adet ek problem iÃ§in Qwen 3.8 Max Ã§aÄŸrÄ±larÄ± baÅŸlatÄ±lÄ±yor ({MAX_WORKERS} paralel thread)...")
    t0 = time.time()

    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [executor.submit(process_one, item) for item in to_run]
        concurrent.futures.wait(futures)

    dur = time.time() - t0
    print("\n" + "="*70)
    print(f"ğŸ‰ VERÄ° KÃœMESÄ° ÃœRETÄ°MÄ° TAMAMLANDI!")
    print(f"Toplam BaÅŸarÄ±lÄ± Ã–rnek: {completed_count}")
    print(f"BaÅŸarÄ±sÄ±z: {failed_count}")
    print(f"GeÃ§en SÃ¼re: {dur:.1f} saniye ({dur/60:.1f} dakika)")
    print(f"KayÄ±t DosyasÄ±: {OUTPUT_FILE}")
    print(f"Dosya Boyutu: {OUTPUT_FILE.stat().st_size / (1024*1024):.2f} MB")
    print("="*70)

if __name__ == "__main__":
    main()
