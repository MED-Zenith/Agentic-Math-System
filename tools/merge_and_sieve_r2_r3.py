"""
tools/merge_and_sieve_r2_r3.py — Round 2 Eleme ve Round 2 + Round 3 Master Birleştirici

İşlev:
1. Round 2 (data/qwen_max_1000_reasoning.jsonl - 1015 örnek) üzerinde sıkı elek (sieve) uygular:
   - Round 3'te zaten çoklu-yol olarak çözülmüş olan 422 ortak problemi çıkarır.
   - <think>...</think> yapısı tam olmayanları eler.
   - \\boxed{} formatında geçerli bir sonuca ulaşamayanları eler.
   - Dejeneratif tekrarlı döngü (loop) içerenleri eler.
   - Çok kısa (<400 karakter) ve aşırı uzun / patolojik (>35.000 karakter) örnekleri eler.
2. Round 3 (data/olympiad_multipath_reasoning.jsonl - 423 örnek) doğrulanmış çoklu-yol veri setini alır.
3. İkisini mükerrersiz, kusursuz ChatML formatında birleştirerek 'data/reinmann_master_r2_r3.jsonl' üretir.
4. Kaggle eğitim dizinine kopyalar / hazırlar.
"""
import json
import logging
import os
import re
import sys
from pathlib import Path

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("merge_sieve")

ROOT = Path(__file__).resolve().parent.parent
R2_FILE = ROOT / "data" / "qwen_max_1000_reasoning.jsonl"
R3_FILE = ROOT / "data" / "olympiad_multipath_reasoning.jsonl"
OUTPUT_FILE = ROOT / "data" / "reinmann_master_r2_r3.jsonl"
STATS_FILE = ROOT / "reports" / "r2_sieve_and_master_merge_report.json"


def extract_boxed(text: str) -> str:
    if not text:
        return ""
    idx = text.rfind(r"\boxed{")
    if idx == -1:
        matches = re.findall(r"\\boxed\{([^{}]*(?:\{[^{}]*\}[^{}]*)*)\}", text)
        return matches[-1].strip() if matches else ""
    start = idx + len(r"\boxed{")
    depth, end = 1, start
    while end < len(text) and depth > 0:
        if text[end] == "{":
            depth += 1
        elif text[end] == "}":
            depth -= 1
        end += 1
    return text[start : end - 1].strip()


def has_repetitive_loop(text: str) -> bool:
    """Tekrarlayan n-gram döngülerini yakalar."""
    words = text.split()
    if len(words) < 30:
        return False
    for i in range(0, min(len(words) - 10, 400), 5):
        ngram = " ".join(words[i : i + 8])
        if len(ngram) > 30 and text.count(ngram) > 5:
            return True
    return False


def normalize_key(text: str) -> str:
    """Problem metnini normalize ederek eşleştirme anahtarı üretir."""
    return re.sub(r"\s+", " ", text.strip().lower()[:120])


def main():
    logger.info("=== 1. Round 2 ve Round 3 Dosyaları Yükleniyor ===")
    if not R2_FILE.exists():
        logger.error("Round 2 dosyası bulunamadı: %s", R2_FILE)
        sys.exit(1)
    if not R3_FILE.exists():
        logger.error("Round 3 dosyası bulunamadı: %s", R3_FILE)
        sys.exit(1)

    # 1. Round 3 yükle
    r3_samples = []
    r3_keys = set()
    with open(R3_FILE, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                item = json.loads(line)
                prob = item["messages"][1]["content"]
                k = normalize_key(prob)
                r3_keys.add(k)
                r3_samples.append(item)

    logger.info("Round 3 Yüklendi: %d adet doğrulanmış çoklu-yol örnek.", len(r3_samples))

    # 2. Round 2 yükle ve elek uygula
    r2_raw_samples = []
    with open(R2_FILE, "r", encoding="utf-8") as f:
        for line in f:
            if line.strip():
                r2_raw_samples.append(json.loads(line))

    logger.info("Round 2 Ham Veri: %d adet örnek bulundu.", len(r2_raw_samples))

    r2_passed = []
    drop_stats = {
        "already_in_r3_multipath": 0,
        "missing_think_tags": 0,
        "missing_boxed_answer": 0,
        "repetitive_loop_detected": 0,
        "too_short_less_400_chars": 0,
        "too_long_over_35k_chars": 0,
        "duplicate_within_r2": 0,
    }

    seen_r2_keys = set()

    for item in r2_raw_samples:
        prob = item["messages"][1]["content"]
        sol = item["messages"][2]["content"]
        k = normalize_key(prob)

        # R3'te zaten çoklu-yol olarak varsa, R3'teki üstün sürüm korunur
        if k in r3_keys:
            drop_stats["already_in_r3_multipath"] += 1
            continue

        if k in seen_r2_keys:
            drop_stats["duplicate_within_r2"] += 1
            continue
        seen_r2_keys.add(k)

        if "<think>" not in sol or "</think>" not in sol:
            drop_stats["missing_think_tags"] += 1
            continue

        ans = extract_boxed(sol)
        if not ans:
            drop_stats["missing_boxed_answer"] += 1
            continue

        if len(sol) < 400:
            drop_stats["too_short_less_400_chars"] += 1
            continue

        if len(sol) > 35000:
            drop_stats["too_long_over_35k_chars"] += 1
            continue

        if has_repetitive_loop(sol):
            drop_stats["repetitive_loop_detected"] += 1
            continue

        # Eleği geçen elit örnek
        r2_passed.append(item)

    logger.info("Round 2 Elek İstatistikleri:")
    for reason, count in drop_stats.items():
        logger.info("   - %s: %d", reason, count)

    logger.info("Round 2 Elekten Başarıyla Geçen Elit Örnek Sayısı: %d", len(r2_passed))

    # 3. Master Birleştirme: Round 3 (423) + Temiz Round 2 (528)
    master_samples = []

    # Round 3 örnekleri başa (yüksek öncelikli multi-path)
    for it in r3_samples:
        master_samples.append({
            "messages": it["messages"],
            "source": f"R3-MultiPath:{it.get('source', 'unknown')}",
            "round": "Round-3"
        })

    # Round 2 örnekleri
    for it in r2_passed:
        master_samples.append({
            "messages": it["messages"],
            "source": f"R2-Reasoning:{it.get('source', 'unknown')}",
            "round": "Round-2"
        })

    logger.info("=== 3. Master Veri Seti Yazılıyor: %s ===", OUTPUT_FILE)
    OUTPUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_FILE, "w", encoding="utf-8") as f:
        for item in master_samples:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")

    size_mb = OUTPUT_FILE.stat().st_size / (1024 * 1024)
    logger.info(
        "Master Veri Seti Hazır: %s (Toplam %d örnek, Boyut: %.2f MB)",
        OUTPUT_FILE.name,
        len(master_samples),
        size_mb,
    )

    # İstatistik Raporunu Kaydet
    STATS_FILE.parent.mkdir(parents=True, exist_ok=True)
    report_data = {
        "round3_total": len(r3_samples),
        "round2_raw_total": len(r2_raw_samples),
        "round2_sieve_drops": drop_stats,
        "round2_clean_passed": len(r2_passed),
        "master_combined_total": len(master_samples),
        "master_file": str(OUTPUT_FILE),
        "master_size_mb": round(size_mb, 2),
    }
    with open(STATS_FILE, "w", encoding="utf-8") as f:
        json.dump(report_data, f, indent=2)

    print("\n" + "=" * 70)
    print(f"MASTER VERİ SETİ BAŞARIYLA OLUŞTURULDU!")
    print(f"Toplam Örnek: {len(master_samples)}")
    print(f"  - Round 3 (Çoklu-Yol & İmkânsızlık Kanıtı): {len(r3_samples)} örnek")
    print(f"  - Round 2 (Temizlenmiş Tekil Derin Akıl Yürütme): {len(r2_passed)} örnek")
    print(f"Dosya: {OUTPUT_FILE} ({size_mb:.2f} MB)")
    print("=" * 70)


if __name__ == "__main__":
    main()
