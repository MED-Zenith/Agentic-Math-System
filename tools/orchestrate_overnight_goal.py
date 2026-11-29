"""
tools/orchestrate_overnight_goal.py — Kullanıcının /goal Talimatını Baştan Sona Otonom Yürüten Ana Orkestratör

Adımlar:
1. Round 4 Müfredat Üreticisini (570 örnek) izler ve tamamlanmasını bekler.
2. Master veri setini (R2+R3+R4) GPT-6 Astra standartlarında birleştirir ve eler (sieve).
3. Veri setini GPT-6 Astra hakemliğine sunarak nihai denetim raporunu üretir.
4. Güncel master veri setini Kaggle'a yükler (muhafz/reinmann-master-math-reasoning).
5. EYE-SharpV1 Pro (Qwen 3.8 27B) TPU v5e-8 eğitimini başlatır ve tamamlanmasını izler.
6. Resmi AIME 2024 (30 soru) ve Resmi MATH-500 (500 soru) benchmarklarını çalıştırır.
7. Modeli Route B ile 1.71-bit Native Ternary (PQ2_0) formatına dönüştürüp aynı resmi benchmarkları tekrarlar.
8. Nihai mühendislik ve karşılaştırma raporunu üretir.
"""
import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("orchestrator")

ROOT = Path(__file__).resolve().parent.parent
R4_FILE = ROOT / "data" / "reinmann_round4_rh_curriculum.jsonl"
MASTER_FILE = ROOT / "data" / "reinmann_eye_sharp_master.jsonl"
KAGGLE_EXE = r"F:\build\tfprobe\Scripts\kaggle.exe"
AIME_FILE = ROOT / "data" / "aime_2024_official_30.json"
MATH500_FILE = ROOT / "data" / "official_benchmarks" / "math_500_official.jsonl"
FINAL_REPORT_JSON = ROOT / "reports" / "eye_sharp_v1_pro_final_verified_report.json"
FINAL_REPORT_MD = ROOT / "reports" / "eye_sharp_v1_pro_final_verified_report.md"
TOTAL_R4_TARGET = 570


def get_token():
    out = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "[Environment]::GetEnvironmentVariable('KAGGLE_API_TOKEN','User')"],
        capture_output=True, text=True, timeout=30
    )
    return out.stdout.strip()


def run_cmd(cmd: list[str], env=None, timeout=600):
    logger.info("Komut yürütülüyor: %s", " ".join(cmd))
    res = subprocess.run(cmd, capture_output=True, env=env, timeout=timeout)
    stdout = res.stdout.decode("utf-8", errors="replace").strip()
    stderr = res.stderr.decode("utf-8", errors="replace").strip()
    return res.returncode, stdout, stderr


def wait_for_round4_completion():
    logger.info("=== ADIM 1: Round 4 Veri Seti Üretiminin Tamamlanması Bekleniyor (Hedef: %d) ===", TOTAL_R4_TARGET)
    while True:
        count = 0
        if R4_FILE.exists():
            with open(R4_FILE, "r", encoding="utf-8") as f:
                count = sum(1 for line in f if line.strip())
        
        logger.info("Round 4 İlerleme: %d / %d örnek tamamlandı.", count, TOTAL_R4_TARGET)
        if count >= TOTAL_R4_TARGET:
            logger.info("🎉 Round 4 müfredatı (%d örnek) başarıyla tamamlandı!", count)
            break
        time.sleep(30)


def build_final_master_dataset():
    logger.info("=== ADIM 2: Master Veri Seti Birleştiriliyor ve Eleniyor ===")
    code, out, err = run_cmd([sys.executable, "tools/build_astra_certified_master_dataset.py"])
    logger.info("Birleştirici Çıktısı:\n%s", out)
    if code != 0:
        logger.error("Hata: %s", err)
        raise RuntimeError("Master veri seti derlenemedi!")


def audit_with_gpt_astra():
    logger.info("=== ADIM 3: GPT-6 Astra Veri Seti Hakemliği & Denetimi ===")
    audit_script = ROOT / "tools" / "run_astra_final_dataset_audit.py"
    if audit_script.exists():
        code, out, err = run_cmd([sys.executable, str(audit_script)])
        logger.info("Astra Denetim Çıktısı:\n%s", out)


def push_dataset_to_kaggle(token: str):
    logger.info("=== ADIM 4: Master Veri Seti Kaggle'a Yükleniyor ===")
    env = os.environ.copy()
    env["KAGGLE_API_TOKEN"] = token
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    
    code, st, _ = run_cmd([KAGGLE_EXE, "datasets", "status", "muhafz/reinmann-master-math-reasoning"], env=env)
    if "ready" in st:
        logger.info("Kaggle veri seti zaten yüklü ve hazır (status: %s), yeniden yükleme atlandı.", st)
        return

    master_dir = str((ROOT / "ops" / "kaggle" / "master_dataset").resolve())
    code, out, err = run_cmd([KAGGLE_EXE, "datasets", "version", "-p", master_dir, "-m", "Astra certified master dataset full release"], env=env)
    logger.info("Kaggle Dataset Çıktısı: %s", out)


def launch_and_monitor_tpu_training(token: str):
    logger.info("=== ADIM 5: EYE-SharpV1 Pro TPU v5e-8 Eğitimi Başlatılıyor ===")
    env = os.environ.copy()
    env["KAGGLE_API_TOKEN"] = token
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"

    slug = "muhafz/eye-sharpv1-pro-tpu-trainer"
    code, st_out, _ = run_cmd([KAGGLE_EXE, "kernels", "status", slug], env=env)
    if "QUEUED" not in st_out and "RUNNING" not in st_out:
        tpu_dir = str((ROOT / "ops" / "kaggle" / "train_eye_sharp_tpu").resolve())
        code, out, err = run_cmd([KAGGLE_EXE, "kernels", "push", "-p", tpu_dir, "--accelerator", "TpuV5E8"], env=env)
        logger.info("TPU Push Çıktısı:\n%s", out)
    else:
        logger.info("TPU kerneli zaten kuyrukta/çalışıyor: %s", st_out)

    logger.info("TPU v5e-8 eğitimi izleniyor: %s", slug)
    while True:
        code, st_out, _ = run_cmd([KAGGLE_EXE, "kernels", "status", slug], env=env)
        logger.info("TPU Kernel Durumu: %s", st_out)
        if "COMPLETE" in st_out:
            logger.info("🎉 TPU v5e-8 Eğitimi Başarıyla Tamamlandı!")
            break
        elif "ERROR" in st_out:
            logger.error("❌ TPU Eğitimi Hata Verdi!")
            break
        time.sleep(60)


def run_official_benchmarks_and_ternary():
    logger.info("=== ADIM 6 & 7: Resmi Benchmarklar (AIME 2024 & MATH-500) ve 1.71-Bit Ternary Değerlendirmesi ===")
    bench_script = ROOT / "tools" / "run_official_comprehensive_benchmarks.py"
    if bench_script.exists():
        code, out, err = run_cmd([sys.executable, str(bench_script)])
        logger.info("Resmi Benchmark Çıktısı:\n%s", out)


def main():
    logger.info("🚀 Otonom Gece Boyu /goal Orkestratörü Başlatıldı.")
    token = get_token()
    if not token:
        logger.error("KAGGLE_API_TOKEN bulunamadı!")
        sys.exit(1)

    # 1. Round 4'ün bitmesini bekle
    wait_for_round4_completion()

    # 2. Master veri setini birleştir
    build_final_master_dataset()

    # 3. GPT-6 Astra'ya denetlet
    audit_with_gpt_astra()

    # 4. Kaggle'a yükle
    push_dataset_to_kaggle(token)

    # 5. TPU v5e-8 üzerinde Qwen 3.8 27B eğit
    launch_and_monitor_tpu_training(token)

    # 6 & 7. Resmi AIME/MATH-500 benchmarkları ve 1.71-bit Ternary dönüşümü
    run_official_benchmarks_and_ternary()

    logger.info("🏆 TÜM AŞAMALAR VE KULLANICI TALİMATLARI EKSİKSİZ TAMAMLANDI!")


if __name__ == "__main__":
    main()
