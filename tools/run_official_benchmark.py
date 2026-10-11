"""
tools/run_official_benchmark.py — Resmi AIME 2024 ve MATH-500 Benchmark Değerlendiricisi
"""
import json
import logging
import re
import sys
import time
import urllib.request
from pathlib import Path
import requests

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("official_benchmark")

ROOT = Path(__file__).resolve().parent.parent
REPORT_FILE = ROOT / "reports" / "official_benchmark_results.json"


def extract_boxed_answer(text: str) -> str:
    """Metin içerisindeki son \\boxed{...} ifadesini dengeli parantez ile çıkarır."""
    idx = text.rfind(r"\boxed{")
    if idx == -1:
        matches = re.findall(r"\\boxed\{([^}]+)\}", text)
        return matches[-1].strip() if matches else ""
    
    start = idx + len(r"\boxed{")
    depth = 1
    end = start
    while end < len(text) and depth > 0:
        if text[end] == '{':
            depth += 1
        elif text[end] == '}':
            depth -= 1
        end += 1
    return text[start:end-1].strip()


def normalize_answer(ans: str) -> str:
    """Temel LaTeX ve boşluk normalizasyonu."""
    s = ans.strip()
    s = re.sub(r"\\text\{([^}]+)\}", r"\1", s)
    s = s.replace(r"\left", "").replace(r"\right", "")
    s = s.replace("$", "").replace(" ", "")
    # Eğer tamsayı ise int'e çevirerek baştaki sıfırları (025 -> 25) temizle
    try:
        val = int(s)
        return str(val)
    except ValueError:
        pass
    return s


def check_correctness(predicted: str, ground_truth: str) -> bool:
    norm_p = normalize_answer(predicted)
    norm_g = normalize_answer(ground_truth)
    if norm_p == norm_g:
        return True
    # Kesir kontrolü: \frac{a}{b} vs a/b
    norm_p_frac = norm_p.replace(r"\frac", "").replace("{", "(").replace("}", ")")
    norm_g_frac = norm_g.replace(r"\frac", "").replace("{", "(").replace("}", ")")
    if norm_p_frac == norm_g_frac:
        return True
    return False


def fetch_aime_2024_problems(limit: int = 10) -> list:
    """HuggingFace datasets server üzerinden resmi AIME 2024 problemlerini çeker."""
    logger.info(f"HuggingFace üzerinden resmi AIME 2024 problemleri çekiliyor (limit={limit})...")
    url = f"https://datasets-server.huggingface.co/rows?dataset=HuggingFaceH4%2Faime_2024&config=default&split=train&offset=0&limit={limit}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    res = urllib.request.urlopen(req, timeout=15)
    data = json.loads(res.read().decode("utf-8"))
    problems = []
    for item in data.get("rows", []):
        row = item["row"]
        problems.append({
            "benchmark": "AIME 2024",
            "id": f"AIME24_{row.get('id', len(problems)+1)}",
            "problem": row.get("problem", ""),
            "answer": str(row.get("answer", "")).strip(),
            "subject": "Olympiad / Competition Math",
            "level": "AIME"
        })
    return problems


def fetch_math500_problems(limit: int = 10) -> list:
    """HuggingFace datasets server üzerinden resmi MATH-500 problemlerini çeker."""
    logger.info(f"HuggingFace üzerinden resmi MATH-500 problemleri çekiliyor (limit={limit})...")
    url = f"https://datasets-server.huggingface.co/rows?dataset=HuggingFaceH4%2FMATH-500&config=default&split=test&offset=0&limit={limit}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    res = urllib.request.urlopen(req, timeout=15)
    data = json.loads(res.read().decode("utf-8"))
    problems = []
    for item in data.get("rows", []):
        row = item["row"]
        problems.append({
            "benchmark": "MATH-500",
            "id": f"MATH_{len(problems)+1}_{row.get('subject', '').replace(' ', '_')}",
            "problem": row.get("problem", ""),
            "answer": str(row.get("answer", "")).strip(),
            "subject": row.get("subject", "Math"),
            "level": str(row.get("level", "3"))
        })
    return problems


def evaluate_model_on_benchmark(base_url: str, problems: list) -> dict:
    url = f"{base_url.rstrip('/')}/v1/chat/completions"
    results = []
    correct_count = 0
    total_tokens = 0
    total_elapsed = 0.0

    print("\n" + "="*85)
    print(f"🚀 RESMİ BENCHMARK SINAVI BAŞLADI: {len(problems)} SORU")
    print("="*85)

    for idx, prob in enumerate(problems, 1):
        print(f"\n▶ [{idx}/{len(problems)}] [{prob['benchmark']}] Soru ID: {prob['id']} ({prob['subject']})...")
        
        system_prompt = "Please reason step by step, and put your final answer within \\boxed{}."
        user_prompt = prob["problem"]
        
        payload = {
            "model": "Qwen/Qwen2.5-Math-7B-Instruct",
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt}
            ],
            "temperature": 0.0,
            "max_tokens": 1024
        }
        
        t0 = time.time()
        try:
            resp = requests.post(url, json=payload, timeout=120)
            resp.raise_for_status()
            data = resp.json()
            elapsed = time.time() - t0
            
            content = data["choices"][0]["message"]["content"]
            usage = data.get("usage", {})
            tokens = usage.get("completion_tokens", len(content.split()))
            tok_s = (tokens / elapsed) if elapsed > 0 else 0
            
            total_tokens += tokens
            total_elapsed += elapsed
            
            extracted = extract_boxed_answer(content)
            is_correct = check_correctness(extracted, prob["answer"])
            if is_correct:
                correct_count += 1
            
            status_str = "✅ DOĞRU" if is_correct else "❌ YANLIŞ"
            print(f"   Çıkarılan Cevap: '\\boxed{{{extracted}}}' | Beklenen: '{prob['answer']}' | {status_str}")
            print(f"   Hız: {tok_s:.2f} tok/s | Süre: {elapsed:.2f}s | Token: {tokens}")
            
            results.append({
                "benchmark": prob["benchmark"],
                "id": prob["id"],
                "subject": prob["subject"],
                "level": prob["level"],
                "problem": prob["problem"][:200] + "...",
                "expected": prob["answer"],
                "extracted": extracted,
                "is_correct": is_correct,
                "elapsed_s": round(elapsed, 2),
                "tokens": tokens,
                "tok_per_s": round(tok_s, 2),
                "response_sample": content[:250] + "..." if len(content) > 250 else content
            })
            
        except Exception as e:
            print(f"   İstek Hatası: {e}")
            results.append({
                "benchmark": prob["benchmark"],
                "id": prob["id"],
                "error": str(e),
                "is_correct": False
            })

    accuracy = (correct_count / len(problems)) * 100 if problems else 0
    avg_speed = (total_tokens / total_elapsed) if total_elapsed > 0 else 0
    
    summary = {
        "benchmark_date": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total_problems": len(problems),
        "correct": correct_count,
        "accuracy_pct": round(accuracy, 2),
        "total_tokens": total_tokens,
        "total_elapsed_s": round(total_elapsed, 2),
        "avg_throughput_tok_s": round(avg_speed, 2),
        "details": results
    }
    return summary


def contamination_gate() -> None:
    """GLM audit F1.2: Eğitim korpusunda eval sızıntısı varsa benchmark anlamsızdır.

    Fail-closed kapı: tools/decontam_eval_sets.py --check exit 1 dönerse
    değerlendirme BAŞLAMAZ (skor güvenilmez olur).
    """
    import subprocess
    result = subprocess.run(
        [sys.executable, str(ROOT / "tools" / "decontam_eval_sets.py"), "--check"],
        capture_output=True, text=True, cwd=str(ROOT),
    )
    if result.returncode != 0:
        print("[CONTAMINATION GATE] Egitim verisinde eval sizintisi bulundu — benchmark IPTAL.")
        print("Once temizleyin: python tools/decontam_eval_sets.py --apply")
        tail = (result.stdout or "").strip().splitlines()[-12:]
        print("\n".join(tail))
        raise SystemExit(2)
    print("[CONTAMINATION GATE] Temiz — eval/train ayrimi dogrulandi.")


def main():
    contamination_gate()

    if len(sys.argv) > 1:
        base_url = sys.argv[1]
    else:
        base_url = "https://pamela-hydrogen-side-peter.trycloudflare.com"

    print(f"Hedef GPU Sunucusu: {base_url}")
    
    # 5 AIME 2024 + 5 MATH-500 sorusu (Farklı seviye ve dallardan dengeli bir set)
    aime_problems = fetch_aime_2024_problems(limit=5)
    math_problems = fetch_math500_problems(limit=5)
    
    all_problems = aime_problems + math_problems
    
    summary = evaluate_model_on_benchmark(base_url, all_problems)
    
    REPORT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(REPORT_FILE, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, ensure_ascii=False)
        
    print("\n" + "="*85)
    print("🏁 RESMİ BENCHMARK DEĞERLENDİRME SONUCU")
    print("="*85)
    print(f"Toplam Soru: {summary['total_problems']}")
    print(f"Doğru Sayısı: {summary['correct']} / {summary['total_problems']}")
    print(f"Başarı Oranı: %{summary['accuracy_pct']}")
    print(f"Ortalama Hız: {summary['avg_throughput_tok_s']} tok/s")
    print(f"Toplam Süre: {summary['total_elapsed_s']} saniye")
    print(f"Rapor Kaydedildi: {REPORT_FILE}")
    print("="*85)

if __name__ == "__main__":
    main()
