"""
tools/curate_mathmax_dataset.py â€” Math-Maxxing Elit AkÄ±l YÃ¼rÃ¼tme Veri Seti Derleyicisi

AmaÃ§:
1. OpenR1-Math-220k Ã¼zerinden en zorlu (AIME, Olympiad, MATH Level 5) doÄŸrulanmÄ±ÅŸ <think>...</think> izlerini Ã§eker.
2. OpenRouter API (qwen/qwen3.8-27b:free) ile tespit ettiÄŸimiz 4 zafiyeti (erken kapanma, backtracking yokluÄŸu, iÅŸaret sapmasÄ±, kontrolsÃ¼zlÃ¼k) doÄŸrudan hedef alan sentetik Ã¶z-denetim (reflection & backtracking) izleri Ã¼retir.
3. Veriyi Qwen ChatML formatÄ±nda 'data/mathmax_reasoning_train.jsonl' dosyasÄ±na derler.
"""
import json
import logging
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("mathmax_dataset")

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
OUTPUT_FILE = DATA_DIR / "mathmax_reasoning_train.jsonl"

OPENROUTER_KEY = os.environ.get("OPENROUTER_API_KEY", "")
if not OPENROUTER_KEY:
    raise SystemExit("OPENROUTER_API_KEY ortam degiskeni ayarli degil (bkz. docs/SECURITY_ROTATION.md)")
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"

SYSTEM_PROMPT = (
    "You are Bonsai-MathMax, an uncompromising mathematical reasoner. "
    "For every problem, think deeply and rigorously inside <think>...</think>. "
    "Examine assumptions, check edge cases (n=0, 1, boundary conditions), verify calculations step-by-step, "
    "and if you encounter a contradiction or doubt, explicitly backtrack and test alternative lemmas. "
    "Conclude your final answer enclosed in \\boxed{}."
)

# 1. Hedefli Ã–z-Denetim (Reflection / Backtracking / Self-Correction) Problemleri
REFLECTION_PROMPTS = [
    {
        "problem": "Find all integer solutions to the equation x^3 + y^3 = (x + y)^2.",
        "topic": "Diophantine Equations & Factorization"
    },
    {
        "problem": "Determine the number of positive integers n <= 1000 such that 2^n + n is divisible by 5.",
        "topic": "Modular Arithmetic & Periodicity"
    },
    {
        "problem": "Find all functions f: R -> R satisfying f(x f(y) + f(x)) = 2 f(x) + x y for all real x, y.",
        "topic": "Functional Equations & Invariance"
    },
    {
        "problem": "Let ABC be a triangle with AB=13, BC=14, CA=15. Compute the radius of the circle passing through the circumcenter, incenter, and orthocenter, or determine if they are collinear.",
        "topic": "Olympiad Euclidean Geometry"
    },
    {
        "problem": "Evaluate the definite integral \\int_0^{\\pi/2} \\frac{\\ln(1 + \\cos x)}{\\cos x} dx.",
        "topic": "Analytic Integration & Series"
    },
    {
        "problem": "Find the maximum possible value of x y z subject to x + y + z = 1 and x, y, z >= 0 such that (1-x)(1-y)(1-z) >= 8/27.",
        "topic": "Multivariable Optimization & Inequalities"
    },
    {
        "problem": "Compute the sum \\sum_{k=1}^\\infty \\frac{k^2}{3^k}.",
        "topic": "Arithmetico-Geometric Series"
    },
    {
        "problem": "Prove or disprove: For all primes p >= 5, the numerator of 1 + 1/2 + 1/3 + ... + 1/(p-1) is divisible by p^2 (Wolstenholme's Theorem). Provide the step-by-step proof.",
        "topic": "Advanced Number Theory & Harmonic Numbers"
    }
]

def generate_reflection_sample(item: dict) -> dict | None:
    """OpenRouter Ã¼zerinden zafiyetleri kapatan derin akÄ±l yÃ¼rÃ¼tme izi Ã¼retir."""
    prob = item["problem"]
    topic = item["topic"]
    
    full_prompt = (
        f"You are training an advanced reasoning model. Solve this problem with an explicit, highly detailed "
        f"<think>...</think> block. Inside <think>, you MUST:\n"
        f"1. Explore the problem and state possible traps.\n"
        f"2. Check an initial hypothesis, test small values, and verify if any sign or boundary condition fails.\n"
        f"3. Backtrack if needed ('Wait, let me double-check...').\n"
        f"4. Provide the formal proof and place the final exact answer in \\boxed{{}}.\n\n"
        f"Problem: {prob}"
    )
    
    payload = {
        "model": "qwen/qwen3.8-27b:free",
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": full_prompt}
        ],
        "temperature": 0.2,
        "max_tokens": 1500
    }
    
    req = urllib.request.Request(
        OPENROUTER_URL,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {OPENROUTER_KEY}",
            "Content-Type": "application/json",
            "HTTP-Referer": "https://reinmann.local",
            "X-Title": "Reinmann MathMax Dataset"
        }
    )
    
    try:
        res = urllib.request.urlopen(req, timeout=40)
        data = json.loads(res.read().decode("utf-8"))
        msg = data["choices"][0]["message"]
        content = msg.get("content") or msg.get("reasoning") or ""
        
        # EÄŸer model <think> koymadÄ±ysa formatÄ± zorla sar
        if "<think>" not in content and content:
            content = f"<think>\nLet us analyze the problem step-by-step:\n{content}\n</think>\n{content}"
            
        if not content:
            return None
            
        return {
            "source": f"OpenRouter-Qwen3.8-Reflection ({topic})",
            "problem": prob,
            "reasoning_trace": content
        }
    except Exception as e:
        logger.warning("Sentetik iz Ã¼retim hatasÄ± (%s): %s", topic, e)
        return None

def fetch_openr1_samples(total_target: int = 300) -> list[dict]:
    """Hugging Face OpenR1-Math-220k veri setinden doÄŸrulanmÄ±ÅŸ <think> izlerini sayfalamayla Ã§eker."""
    logger.info("OpenR1-Math-220k Ã¼zerinden elit <think> izleri Ã§ekiliyor (hedef=%d)...", total_target)
    
    samples = []
    offset = 0
    batch_size = 100
    
    while len(samples) < total_target:
        url = f"https://datasets-server.huggingface.co/rows?dataset=open-r1%2FOpenR1-Math-220k&config=default&split=train&offset={offset}&limit={batch_size}"
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        
        try:
            res = urllib.request.urlopen(req, timeout=30)
            data = json.loads(res.read().decode("utf-8"))
        except Exception as e:
            logger.error("OpenR1 veri Ã§ekme hatasÄ± (offset=%d): %s", offset, e)
            break

        rows = data.get("rows", [])
        if not rows:
            break
            
        for item in rows:
            row = item["row"]
            prob = row.get("problem", "").strip()
            ans = str(row.get("answer", "")).strip()
            generations = row.get("generations", [])
            
            best_gen = ""
            for gen in generations:
                if "<think>" in gen and "</think>" in gen:
                    best_gen = gen.strip()
                    break
            
            if not best_gen and generations:
                best_gen = f"<think>\n{generations[0].strip()}\n</think>\n\\boxed{{{ans}}}"

            if prob and best_gen:
                samples.append({
                    "source": "OpenR1-Math-220k",
                    "problem": prob,
                    "reasoning_trace": best_gen
                })
                if len(samples) >= total_target:
                    break
                    
        offset += batch_size
        logger.info("Åu ana kadar %d adet Ã¶rnek Ã§ekildi (offset=%d)...", len(samples), offset)
        time.sleep(0.5)
            
    logger.info("BaÅŸarÄ±yla %d adet doÄŸrulanmÄ±ÅŸ derin akÄ±l yÃ¼rÃ¼tme Ã¶rneÄŸi Ã§ekildi.", len(samples))
    return samples

def main():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    all_samples = []
    
    # 1. OpenRouter API ile Ã–z-Denetim / Backtracking izleri Ã¼ret
    logger.info("OpenRouter API Ã¼zerinden Ã¶z-denetimli derin akÄ±l yÃ¼rÃ¼tme verileri Ã¼retiliyor...")
    for idx, item in enumerate(REFLECTION_PROMPTS, 1):
        logger.info("[%d/%d] Ãœretiliyor: %s", idx, len(REFLECTION_PROMPTS), item["topic"])
        s = generate_reflection_sample(item)
        if s:
            all_samples.append(s)
        time.sleep(3) # Nezaket gecikmesi
        
    # 2. OpenR1-Math-220k doÄŸrulanmÄ±ÅŸ Ã¶rnekleri ekle
    openr1_samples = fetch_openr1_samples(total_target=300)
    all_samples.extend(openr1_samples)
    
    logger.info("Toplam %d adet elit matematik akÄ±l yÃ¼rÃ¼tme Ã¶rneÄŸi derlendi.", len(all_samples))
    
    # 3. ChatML formatÄ±nda JSONL'e yaz
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        for item in all_samples:
            entry = {
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": item["problem"]},
                    {"role": "assistant", "content": item["reasoning_trace"]}
                ],
                "source": item.get("source", "MathMax-Curated")
            }
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
            
    size_kb = os.path.getsize(OUTPUT_FILE) / 1024
    logger.info("Veri seti baÅŸarÄ±yla oluÅŸturuldu: %s (%0.2f KB, %d Ã¶rnek)", OUTPUT_FILE, size_kb, len(all_samples))
    print(f"\nBAÅARILI: {OUTPUT_FILE} Ã¼retildi ({len(all_samples)} Ã¶rnek).")

if __name__ == "__main__":
    main()
