"""
tools/decontam_eval_sets.py — Eval setlerinin eğitim verisine sızmasını denetler/temizler.

GLM audit F1.2 (Aimeville sızıntısı + MATH-500 + ProofNet gömmesi).

NE OLUYOR:
  Eval (değerlendirme) setleri ile eğitim setleri AYNI dosyalara gömülmüştü:
  - AIME 1983-2024 (933 problem) + ProofNet (185 problem) -> master setlerin ilk 1118 satırı
  - MATH-500 resmi benchmark (500 problem) -> qwen_max_1000 + downstream kopyalar
  Bu araç, eval parmak izleriyle eşleşen eğitim kayıtlarını çıkarır.

PARMAK İZİ KAYNAKLARI (eval — bunlar ASLA eğitim dosyasına yazılmamalı):
  data/real_aime_1983_2024.jsonl, data/real_proofnet_lean4.jsonl,
  data/aime_2024_official_30.json, data/aime_2024_2025_2026_benchmark.json,
  data/official_benchmarks/math_500_official.jsonl

EŞLEŞTİRME (katı, yanlış-pozitife kapalı olacak biçimde):
  1) problem_id birebir eşleşmesi (AIME_2024_II_1, Rudin|exercise_1_1a, ...)
  2) kaynak etiketi: AIME_OFFICIAL_1983_2024 / PROOFNET_LEAN4
  3) subject alanı "MATH-500" öneki (qwen_max kaynak etiketi)
  4) normalize metin birebir eşleşmesi (yalnız alfanumerik, küçük harf;
     "$900$" vs "900" gibi LaTeX boşluk farkları böylece eşitlenir)

KULLANIM:
  python tools/decontam_eval_sets.py --check     # denetle; kirlilik varsa exit 1 (pipeline kapısı)
  python tools/decontam_eval_sets.py --apply     # temizle; silinen satırlar <dosya>.contam_removed.jsonl'e yazılır

GÜVENLİK:
  --apply yerinde (in-place) yazar ama atomiktir: önce <dosya>.tmp, sonra os.replace.
  Silinen her satır <dosya>.contam_removed.jsonl yedeğinde korunur — veri kaybı yok.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"

# --- Eval (parmak izi) kaynakları — bunların kendisi eğitimden ÇIKARILAMAZ, korunur ---
EVAL_FILES: list[Path] = [
    DATA / "real_aime_1983_2024.jsonl",
    DATA / "real_proofnet_lean4.jsonl",
    DATA / "aime_2024_official_30.json",
    DATA / "aime_2024_2025_2026_benchmark.json",
    DATA / "official_benchmarks" / "math_500_official.jsonl",
]

# Eğitim tarafında taranacak dosyalar: data/*.jsonl (eval kaynakları hariç)
# + Kaggle dağıtım kopyaları (GLM audit: aynı sızıntıyı taşıyor).
EXTRA_TARGET_DIRS = [ROOT / "ops" / "kaggle" / "dataset_math_omega"]

# Kaynak etiketiyle eşleşen her satır kirli sayılır (şema alanı: "source")
CONTAMINATING_SOURCES = {"AIME_OFFICIAL_1983_2024", "PROOFNET_LEAN4"}

# Metin adayları — farklı şema varyantlarını kapsar
TEXT_FIELDS = ("question", "problem", "input", "nl_statement", "formal_statement",
               "statement", "prompt", "text")
ID_FIELD = "problem_id"


def norm(text: str) -> str:
    """Normalize: NFKC + küçük harf + yalnız alfanumerik. '$900$' == '900'."""
    text = unicodedata.normalize("NFKC", str(text)).lower()
    return "".join(ch for ch in text if ch.isalnum())


def iter_jsonl(path: Path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                yield lineno, json.loads(line)
            except json.JSONDecodeError:
                continue


def collect_from_json(obj, out_texts: set[str], out_ids: set[str]) -> None:
    """JSON içindeki tüm 'problem'/'question' metinlerini ve harf-başlangıçlı id'leri toplar."""
    if isinstance(obj, dict):
        for key, val in obj.items():
            if key in ("problem", "question", "nl_statement") and isinstance(val, str) and len(val) > 20:
                out_texts.add(norm(val))
            elif key == ID_FIELD and isinstance(val, str) and re.match(r"^[A-Za-z]", val):
                out_ids.add(val)
            elif key == "subject" and isinstance(val, str) and val.upper().startswith("MATH-500"):
                pass  # MATH-500 etiketi eğitim satırında subject olarak aranır
            else:
                collect_from_json(val, out_texts, out_ids)
    elif isinstance(obj, list):
        for item in obj:
            collect_from_json(item, out_texts, out_ids)


def build_fingerprints() -> tuple[set[str], set[str]]:
    texts: set[str] = set()
    ids: set[str] = set()
    for eval_path in EVAL_FILES:
        if not eval_path.exists():
            print(f"UYARI: eval kaynagi yok: {eval_path}")
            continue
        if eval_path.suffix == ".jsonl":
            for _, row in iter_jsonl(eval_path):
                for f in ("question", "problem", "nl_statement"):
                    v = row.get(f)
                    if isinstance(v, str) and len(v) > 20:
                        texts.add(norm(v))
                v = row.get(ID_FIELD)
                if isinstance(v, str) and re.match(r"^[A-Za-z]", v):
                    ids.add(v)
                src = str(row.get("source", "")).upper()
                if src in CONTAMINATING_SOURCES:
                    # eval satırının kendisi zaten parmak izi; kaynak etiketi de taranir
                    pass
        else:
            with open(eval_path, "r", encoding="utf-8", errors="replace") as f:
                collect_from_json(json.load(f), texts, ids)
    return texts, ids


def row_candidates(row: dict) -> tuple[list[str], str]:
    """Eğitim satırından metin adayları + kaynak etiketi çıkarır."""
    texts: list[str] = []
    for f in TEXT_FIELDS:
        v = row.get(f)
        if isinstance(v, str) and len(v) > 20:
            texts.append(v)
    msgs = row.get("messages")
    if isinstance(msgs, list):
        for msg in msgs:
            if isinstance(msg, dict) and msg.get("role") == "user":
                c = msg.get("content")
                if isinstance(c, str) and len(c) > 20:
                    texts.append(c)
    subject = str(row.get("subject", ""))
    source = str(row.get("source", "")).upper()
    return texts, source + "|" + subject


def is_contaminated(row: dict, fp_texts: set[str], fp_ids: set[str]) -> bool:
    if ID_FIELD in row and row[ID_FIELD] in fp_ids:
        return True
    src = str(row.get("source", "")).upper()
    if src in CONTAMINATING_SOURCES:
        return True
    if str(row.get("subject", "")).upper().startswith("MATH-500"):
        return True
    texts, _ = row_candidates(row)
    for t in texts:
        if norm(t) in fp_texts:
            return True
    return False


def target_files() -> list[Path]:
    eval_set = {p.resolve() for p in EVAL_FILES if p.exists()}
    targets: list[Path] = []

    def _accept(p: Path) -> bool:
        if p.resolve() in eval_set:
            return False
        if p.name.endswith(".contam_removed.jsonl"):
            return False  # kasıtlı karantina dosyası (çıkarılmış kirli kayıtların yedeği)
        if p.name.endswith(".tmp"):
            return False
        return True

    for p in sorted(DATA.glob("*.jsonl")):
        if _accept(p):
            targets.append(p)
    for d in EXTRA_TARGET_DIRS:
        if d.exists():
            for p in sorted(d.glob("*.jsonl")):
                if _accept(p):
                    targets.append(p)
    return targets


def check_or_apply(apply: bool) -> int:
    fp_texts, fp_ids = build_fingerprints()
    print(f"Parmak izleri: {len(fp_texts)} metin, {len(fp_ids)} problem_id")
    report: dict = {"fingerprints": {"texts": len(fp_texts), "problem_ids": len(fp_ids)},
                    "files": {}, "contamination_found": False}
    dirty_total = 0
    for path in target_files():
        tmp = path.with_suffix(".jsonl.tmp")
        removed_path = path.with_name(path.name + ".contam_removed.jsonl")
        kept_f = open(tmp, "w", encoding="utf-8") if apply else None
        removed_f = None
        total = removed = broken = 0
        for _, row in iter_jsonl(path):
            total += 1
            if is_contaminated(row, fp_texts, fp_ids):
                removed += 1
                if apply and removed_f is None:
                    removed_f = open(removed_path, "w", encoding="utf-8")
                if apply and removed_f is not None:
                    removed_f.write(json.dumps(row, ensure_ascii=False) + "\n")
            elif kept_f is not None:
                kept_f.write(json.dumps(row, ensure_ascii=False) + "\n")
        if kept_f is not None:
            kept_f.close()
        if removed_f is not None:
            removed_f.close()
        if apply and removed > 0:
            import os
            os.replace(tmp, path)
        elif apply:
            tmp.unlink(missing_ok=True)
        elif not apply and removed == 0:
            tmp.unlink(missing_ok=True)
        flag = "TEMMIZ" if removed == 0 else f"KIRLI: {removed} kayit"
        print(f"  {path.relative_to(ROOT)}: {total} satir -> {flag}")
        report["files"][str(path.relative_to(ROOT))] = {
            "total": total, "removed": removed, "kept": total - removed}
        dirty_total += removed
        if removed > 0:
            report["contamination_found"] = True
    report["total_removed"] = dirty_total
    out = ROOT / "reports" / "decontam_report.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(f"Rapor: {out.relative_to(ROOT)} — toplam cikarilan: {dirty_total}")
    return 1 if dirty_total > 0 else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    ap.add_argument("--check", action="store_true", help="yalnız denetle (dosya değiştirmez)")
    ap.add_argument("--apply", action="store_true", help="temizle (in-place + sidecar yedek)")
    args = ap.parse_args()
    if not args.check and not args.apply:
        args.check = True
    return check_or_apply(apply=args.apply)


if __name__ == "__main__":
    sys.exit(main())
