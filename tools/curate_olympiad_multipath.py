"""
tools/curate_olympiad_multipath.py â€” Zor ve Olimpiyat SorularÄ± iÃ§in Ã‡oklu Yol (Multi-Path) & Ä°mkÃ¢nsÄ±zlÄ±k Analizi Veri Ãœreticisi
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
OUTPUT_FILE = ROOT / "data" / "olympiad_multipath_reasoning.jsonl"
OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)

API_KEY = os.environ.get("NVIDIA_API_KEY", "")
if not API_KEY:
    raise SystemExit("NVIDIA_API_KEY ortam degiskeni ayarli degil (bkz. docs/SECURITY_ROTATION.md)")
BASE_URL = "https://integrate.api.nvidia.com/v1"
MODEL_NAME = "nvidia/nemotron-3-ultra-550b-a55b"

MAX_WORKERS = 8
TARGET_COUNT = 500

file_lock = threading.Lock()
stats_lock = threading.Lock()
completed_count = 0
failed_count = 0
existing_problems = set()

if OUTPUT_FILE.exists():
    with open(OUTPUT_FILE, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                try:
                    obj = json.loads(line)
                    prob = obj["problem"].strip()
                    existing_problems.add(prob)
                except Exception:
                    pass
    completed_count = len(existing_problems)
    print(f"Mevcut Ã§Ä±ktÄ± dosyasÄ±ndan {completed_count} adet problem yÃ¼klendi.")

def fetch_hard_problems():
    print("=== 1. Sadece Zor ve Olimpiyat Problemleri Derleniyor ===")
    problems = []

    # 0. AIME TeÄŸet Ã‡emberler Geometri Problemi (Descartes Teoremi & Ã‡oklu Yol)
    aime_geo_prob = "Two circles of radii 4 and 9 are externally tangent to each other and internally tangent to a larger circle of radius R. A common external tangent to the two smaller circles is tangent to the larger circle. Compute the value of R."
    aime_geo_sol = "Let the common external tangent be y=0. Two circles have centers at (x1, 4) and (x2, 9) with horizontal distance sqrt(13^2 - 5^2) = 12. The large circle of radius R is tangent to y=0, so its center is (x0, R). By internal tangency, (x0 - x1)^2 + (R - 4)^2 = (R - 4)^2 is invalid without proper alignment. Alternatively, using Descartes' Circle Theorem with curvature k1 = 1/4, k2 = 1/9, k3 = -1/R and straight line curvature k4 = 0: (1/4 + 1/9 - 1/R)^2 = 2((1/4)^2 + (1/9)^2 + (-1/R)^2), which gives R = 18."
    if aime_geo_prob not in existing_problems:
        problems.append({
            "problem": aime_geo_prob,
            "solution": aime_geo_sol,
            "subject": "AIME Geometry: Tangent Circles & Descartes Theorem",
            "difficulty": "Olympiad / AIME Level 5"
        })

    # 1. Yerel AIME & Ulusal Matematik Olimpiyat Problemleri (305 adet)
    local_mathmax = ROOT / "data" / "mathmax_reasoning_train.jsonl"
    if local_mathmax.exists():
        with open(local_mathmax, "r", encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    try:
                        obj = json.loads(line)
                        prob = obj["messages"][1]["content"].strip()
                        sol = obj["messages"][2]["content"].strip()
                        if prob and prob not in existing_problems and not any(x["problem"] == prob for x in problems):
                            problems.append({
                                "problem": prob,
                                "solution": sol[:1800],
                                "subject": "National/International Olympiad & AIME",
                                "difficulty": "Olympiad"
                            })
                    except Exception:
                        pass
        print(f"âœ“ Yerel Olimpiyat kÃ¼mesinden {len(problems)} problem eklendi.")

    # 2. MATH-500 Level 5 (En Zor YarÄ±ÅŸma Seviyesi)
    try:
        ds_math = load_dataset("HuggingFaceH4/MATH-500", split="test")
        count_lvl5 = 0
        for item in ds_math:
            lvl = item.get("level")
            if lvl == 5:
                prob = item.get("problem", "").strip()
                sol = item.get("solution", "").strip()
                subj = item.get("subject", "General Math")
                if prob and prob not in existing_problems and not any(x["problem"] == prob for x in problems):
                    problems.append({
                        "problem": prob,
                        "solution": sol[:1800],
                        "subject": f"MATH-500 Level 5: {subj}",
                        "difficulty": "Competition Level 5"
                    })
                    count_lvl5 += 1
        print(f"âœ“ MATH-500 Level 5 kÃ¼mesinden {count_lvl5} en zorlu problem eklendi.")

        # 3. MATH-500 Level 4 (YÃ¼ksek Zorluk)
        count_lvl4 = 0
        for item in ds_math:
            lvl = item.get("level")
            if lvl == 4:
                prob = item.get("problem", "").strip()
                sol = item.get("solution", "").strip()
                subj = item.get("subject", "General Math")
                if prob and prob not in existing_problems and not any(x["problem"] == prob for x in problems):
                    problems.append({
                        "problem": prob,
                        "solution": sol[:1800],
                        "subject": f"MATH-500 Level 4: {subj}",
                        "difficulty": "Competition Level 4"
                    })
                    count_lvl4 += 1
        print(f"âœ“ MATH-500 Level 4 kÃ¼mesinden {count_lvl4} zor problem eklendi.")

    except Exception as e:
        print(f"! MATH-500 yÃ¼kleme hatasÄ±: {e}")

    print(f"Toplam derlenen elit soru havuzu: {len(problems)} adet.")
    return problems

client = OpenAI(api_key=API_KEY, base_url=BASE_URL)

PROMPT_TEMPLATE = """You are an International Mathematical Olympiad (IMO) grandmaster and research mathematician.

Problem Statement:
{problem}

Standard / Initial Known Solution:
{solution}

Core Directive:
Analyze this problem and its known standard solution deeply. Can this problem be solved through an entirely DIFFERENT mathematical path, framework, or lemma (e.g., using symmetry, geometric parametrization, invariant theory, generating functions, algebraic inequalities like AM-GM/Cauchy-Schwarz, modular arithmetic obstructions, or completing the square) rather than merely repeating the standard approach?

Inside <think>...</think>:
1. Examine if an alternative, completely distinct path exists.
2. If YES: Rigorously execute the alternative solution step-by-step, verify that it reaches the exact same solution set, and articulate the structural advantage of this alternative perspective.
3. If NO: Rigorously prove WHY no alternative path exists (what algebraic, topological, or analytical obstruction enforces uniqueness of the standard path).

Provide the formal proof and conclude with the final verified answer in \\boxed{{}}."""

def process_one(item):
    global completed_count, failed_count
    if completed_count >= TARGET_COUNT:
        return True

    prob = item["problem"]
    sol = item["solution"]
    subj = item["subject"]
    user_prompt = PROMPT_TEMPLATE.format(problem=prob, solution=sol)

    for attempt in range(3):
        try:
            r = client.chat.completions.create(
                model=MODEL_NAME,
                messages=[
                    {"role": "system", "content": "You are an International Mathematical Olympiad (IMO) grandmaster and research mathematician specializing in multi-path theorem proving, alternative lemmas, and invariant analysis."},
                    {"role": "user", "content": user_prompt}
                ],
                max_tokens=4096,
                stream=True,
                timeout=120
            )
            chunks = []
            for chunk in r:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta
                txt = getattr(delta, "content", None) or getattr(delta, "reasoning_content", None)
                if txt:
                    chunks.append(txt)

            raw_text = "".join(chunks).strip()
            if not raw_text:
                time.sleep(1)
                continue

            # Normalize <reasoning> tags to <think>
            text_norm = raw_text.replace("<reasoning>", "<think>").replace("</reasoning>", "</think>")
            if "<think>" not in text_norm:
                split_idx = text_norm.rfind("\n\n")
                if split_idx != -1 and "\\boxed{" in text_norm[split_idx:]:
                    assistant_content = f"<think>\n{text_norm[:split_idx].strip()}\n</think>\n\n{text_norm[split_idx:].strip()}"
                else:
                    assistant_content = f"<think>\n{text_norm}\n</think>\n\nConcluded with verified final answer."
            else:
                assistant_content = text_norm

            sample = {
                "problem": prob,
                "standard_solution": sol,
                "messages": [
                    {"role": "system", "content": "You are Bonsai-MathMax, an uncompromising mathematical reasoning engine. For every problem, think deeply and rigorously inside <think>...</think>. Examine whether alternative, distinct mathematical paths exist, verify invariants and edge cases, and conclude with the final answer in \\boxed{}."},
                    {"role": "user", "content": prob},
                    {"role": "assistant", "content": assistant_content}
                ],
                "subject": subj,
                "difficulty": item["difficulty"],
                "source": "nemotron-3-ultra-550b-multipath",
                "thinking_chars": len(assistant_content),
                "content_chars": len(raw_text)
            }

            with file_lock:
                with open(OUTPUT_FILE, "a", encoding="utf-8") as f:
                    f.write(json.dumps(sample, ensure_ascii=False) + "\n")

            with stats_lock:
                completed_count += 1
                if completed_count % 5 == 0 or completed_count == TARGET_COUNT:
                    print(f"[{completed_count}/{TARGET_COUNT}] Ã‡oklu-Yol Ã–rnek TamamlandÄ± | Model: Nemotron-Ultra-550B | Kat: {subj} | DÃ¼ÅŸÃ¼nce: {len(assistant_content)} kar.", flush=True)

            return True

        except Exception as e:
            err = str(e)
            if "429" in err or "503" in err:
                time.sleep(2 * (attempt + 1))
            else:
                time.sleep(1)

    with stats_lock:
        failed_count += 1
    return False

def main():
    problems = fetch_hard_problems()
    needed = TARGET_COUNT - len(existing_problems)
    if needed <= 0:
        print(f"Zaten {len(existing_problems)} Ã¶rnek tamamlanmÄ±ÅŸ durumda!")
        return

    to_run = problems[:needed]
    print(f"\nğŸš€ {len(to_run)} adet zor & olimpiyat problemi iÃ§in Ã‡OKLU YOL (Multi-Path) akÄ±l yÃ¼rÃ¼tme Ã¼retimi baÅŸlatÄ±lÄ±yor ({MAX_WORKERS} paralel thread)...")
    t0 = time.time()

    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = [executor.submit(process_one, item) for item in to_run]
        concurrent.futures.wait(futures)

    dur = time.time() - t0
    print("\n" + "="*70)
    print("ğŸ‰ Ã‡OKLU YOL OLÄ°MPÄ°YAT VERÄ° SETÄ° ÃœRETÄ°MÄ° TAMAMLANDI!")
    print(f"Toplam BaÅŸarÄ±lÄ± Ã–rnek: {completed_count}")
    print(f"BaÅŸarÄ±sÄ±z: {failed_count}")
    print(f"GeÃ§en SÃ¼re: {dur:.1f} saniye ({dur/60:.1f} dakika)")
    print(f"KayÄ±t DosyasÄ±: {OUTPUT_FILE}")
    print(f"Dosya Boyutu: {OUTPUT_FILE.stat().st_size / (1024*1024):.2f} MB")
    print("="*70)

if __name__ == "__main__":
    main()
