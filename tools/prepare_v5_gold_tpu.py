"""
tools/prepare_v5_gold_tpu.py — v5-Gold TPU/Qwen3.8-27B eğitim hazırlayıcı.

Rehber (reinmann_tpu_kurulum_ve_oncelik_rehberi.md) §1'deki 4 dönüşümü uygular:

  1. FORMAT BİRLEŞTİRME (INV-29 uyumu):
     - Alpaca biçimi (input/output, 4.516 satır) -> ChatML (messages)
     - Chat biçimi (messages, 1.766 satır) olduğu gibi normalize edilir
     - Alpaca çıktısındaki <scratchpad> gövdesi Qwen3.8'in yerel
       <think>...</think> + final cevap biçimine çevrilir.
  2. GSM8K FİLTRESİ: QWEN_MAX_1000 bloğundaki 210 'GSM8K Multi-Step
     Arithmetic' satırı çıkarılır (analitik sayılar derinliğini seyreltmemek için).
  3. ŞEMA SARICI: Alpaca örneklerinin her 4.'sünden 1'i (~1/4) ayrıca
     proof_attempt.v1 JSON şemasına (KANITLANAN / KANITLANMAYAN /
     ARASTIRMA_FIKRI) sarılmış bir VARYANT olarak eklenir (Module-6'nın 39
     satırlık zayıflığını telafi eder). Orijinal örnek korunur.
  4. KAÇAK TEMİZLİĞİ + XLA SIRALAMA: Final cevaplarındaki ilk-şahıs planlama
     kalıpları (I must, I need to, Let me, ...) temizlenir; örnekler yaklaşık
     token uzunluğuna (chars/4) göre SIRALANIR — XLA yeniden derlemesini önler.
  5. UZUN THINK YOĞUNLAŞTIRMA (2026-10-14): toplamı ~8000 token aşan think'li
     satırlarda sistem istemi + kullanıcı sorusu + kapanış etiketi + final
     cevap AYNEN korunur; think gövdesi head+tail olarak yoğunlaştırılır ve
     ortasına "[intermediate derivation condensed]" işareti konur. Böylece
     MAX_LEN=8192 eğitiminde think kapanışı KESİLMEZ (100% tam kapanış).

Çıktılar (out-dir):
  reinmann_qwen38_train.jsonl   — sıralı eğitim seti
  reinmann_qwen38_val.jsonl     — her 40. örnek (stratify yok, deterministik)
  prepare_report.json           — dönüşüm sayaçları (provenance, INV-13)

Kullanım:
  python tools/prepare_v5_gold_tpu.py \
      --input data/real_math_master_dataset_v5_gold.jsonl \
      --out-dir data/tpu_qwen38_prepared
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

SYSTEM_PROMPT = (
    "You are REINMANN-MathOmega, a rigorous analytic number theory reasoning "
    "engine. Think deeply inside <think>...</think>. Never assume the Riemann "
    "Hypothesis circularly (NC-9/NC-10). Separate PROVED, UNPROVED and "
    "RESEARCH_IDEA layers. End with the final result in \\boxed{}."
)

# İlk-şahıs planlama kaçakları (soak runner'daki LEAK_PATTERNS ile uyumlu)
LEAK_PATTERNS = [
    r"(?i)\bi must\b", r"(?i)\bi need to\b", r"(?i)\bi will\b",
    r"(?i)\blet me\b", r"(?i)\bwait\s*,", r"(?i)\bhmm\b",
    r"(?i)\bactually\s*,", r"(?i)\bas an ai\b", r"(?i)\bmy role is\b",
]

PROOF_SCHEMA_SYSTEM = (
    "You are an automated proof-schema converter for REINMANN. "
    "Output ONLY the JSON object matching proof_attempt.v1 with keys: "
    "type, role, KANITLANAN (list of proved steps), KANITLANMAYAN (list), "
    "ARASTIRMA_FIKRI (list of research ideas)."
)


def clean_leaks(text: str) -> tuple[str, int]:
    """Final cevaptaki ilk-şahıs planlama kalıplarını satır bazında temizle."""
    removed = 0
    out_lines = []
    for line in text.splitlines():
        if any(re.search(p, line) for p in LEAK_PATTERNS):
            removed += 1
            continue
        out_lines.append(line)
    return "\n".join(out_lines).strip(), removed


def scratchpad_to_think(output: str) -> tuple[str, str]:
    """<scratchpad>...</scratchpad> gövdesini (think, final) olarak ayır.

    Çıktıda scratchpad yoksa tamamı final sayılır.
    """
    m = re.search(r"<scratchpad>(.*?)</scratchpad>(.*)", output, re.DOTALL | re.IGNORECASE)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    m2 = re.search(r"<scratchpad>(.*)", output, re.DOTALL | re.IGNORECASE)
    if m2 and output.strip().endswith("</scratchpad>"):
        return m2.group(1).rsplit("</scratchpad>", 1)[0].strip(), ""
    return "", output.strip()


def alpaca_to_chatml(row: dict) -> dict:
    think, final = scratchpad_to_think(row.get("output", ""))
    final, _ = clean_leaks(final) if final else ("", 0)
    parts = []
    if think:
        parts.append(f"<think>\n{think}\n</think>")
    if final:
        parts.append(final)
    elif think:
        parts.append("")  # final boş bile olsa think korunur
    assistant = "\n\n".join(p for p in parts if p)
    return {
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": row.get("input", "")},
            {"role": "assistant", "content": assistant},
        ],
        "source": row.get("source", "unknown"),
        "id": row.get("id", ""),
    }


def make_schema_variant(row: dict) -> dict:
    """Alpaca örneğini proof_attempt.v1 JSON şemasına sarılmış varyant yap."""
    think, final = scratchpad_to_think(row.get("output", ""))
    steps = [s.strip(" -*0123456789.") for s in re.split(r"\n\s*", think or final or "")
             if len(s.strip()) >= 25][:8]
    obj = {
        "type": "proof_attempt",
        "role": "R:MATHEMATICIAN",
        "KANITLANAN": steps[: max(1, len(steps) // 2)],
        "KANITLANMAYAN": steps[max(1, len(steps) // 2):] or ["No unresolved step recorded"],
        "ARASTIRMA_FIKRI": ["Extend the derivation to the unconditional full range"],
    }
    return {
        "messages": [
            {"role": "system", "content": PROOF_SCHEMA_SYSTEM},
            {"role": "user", "content": row.get("input", "")},
            {"role": "assistant", "content": json.dumps(obj, ensure_ascii=False, indent=1)},
        ],
        "source": (row.get("source", "unknown") + "+schema_wrap"),
        "id": (row.get("id", "") + "_schema"),
    }


def normalize_chat(row: dict) -> dict:
    msgs = row.get("messages") or []
    # assistant final cevabındaki kaçakları temizle (think bloğu SERBEST)
    out = []
    for m in msgs:
        m = dict(m)
        if m.get("role") == "assistant":
            content = m.get("content", "")
            m_th = re.search(r"</think>(.*)", content, re.DOTALL)
            if m_th:
                final, _ = clean_leaks(m_th.group(1))
                content = content[: m_th.start()] + "</think>\n\n" + final
            m["content"] = content
        out.append(m)
    return {
        "messages": out,
        "source": row.get("source", "unknown"),
        "id": row.get("id", "") or row.get("problem", "")[:40],
    }


# --- ADIM 5 (2026-10-14): uzun think bloklarini yogunlastir ----------------
# Olcum: MAX_LEN=8192'de 404 satir 8192'yi asiyordu; 382'sinin think KAPANISI
# egitimde kesiliyordu (acik think = egitim sinyali hasari). Bu adim:
#   - sistem istemini, kullanici sorusunu ve kapanis SONRASI final cevabi
#     oldugu gibi korur (final cevap ASLA kirpilmaz);
#   - think govdesini ilk yari (head) + son yari (tail) olarak yeniden kurar;
#     ortasina "[intermediate derivation condensed]" isareti koyar;
#   - boylece kapanis etiketi her satirda SAGLAM kalir.
# Etiketler chr() ile kurulur — kaynakta ham etiket TASINMAZ (transport
# bozulmalari 2026-10-14 olcumunde 2 scripti bos dize aramasina cevirmisti).

_TAG_OPEN = chr(60) + "think" + chr(62)
_TAG_CLOSE = chr(60) + chr(47) + "think" + chr(62)
_CONDENSE_MARKER = "... [intermediate derivation condensed] ..."
_TEMPLATE_PAD = 64            # chat sablonu + BPE birlesme etkisi payi

_TOK = None
_NTOK_CACHE: dict[str, int] = {}


def _ntok(text: str) -> int:
    """Gercek BPE token sayimi (tekrarlanan sistem istemleri onbellekli).

    Tokenizer: Qwen2.5-Math-7B — olcum adimlarinin da kullandigi vekil;
    hedef model Qwen3.8-27B ile ayni Qwen BPE ailesi.
    """
    if not text:
        return 0
    n = _NTOK_CACHE.get(text)
    if n is None:
        global _TOK
        if _TOK is None:
            from transformers import AutoTokenizer
            _TOK = AutoTokenizer.from_pretrained(
                "Qwen/Qwen2.5-Math-7B", trust_remote_code=True)
        n = len(_TOK(text, add_special_tokens=False)["input_ids"])
        _NTOK_CACHE[text] = n
    return n


def condense_record(rec: dict, target: int, stats: Counter) -> dict:
    """Toplami ~target tokeni asacak think'li satiri yogunlastir.

    KORUNAN: sistem, kullanici sorusu, kapanis etiketi, final cevabin TAMAMI.
    KIRPILAN: yalnizca think govdesi (head+tail, arada yogunlastirma isareti).
    """
    msgs = rec["messages"]
    system = msgs[0].get("content", "")
    user = msgs[1].get("content", "")
    asst = msgs[2].get("content", "")

    if _TAG_OPEN not in asst:
        stats["condense_no_think"] += 1      # sema/duz satirlar — dokunma
        return rec
    pre, _sep1, rest = asst.partition(_TAG_OPEN)
    think, sep2, final = rest.partition(_TAG_CLOSE)
    if not sep2:
        stats["condense_malformed"] += 1     # acik think (gercekte 0 ornek)
        return rec

    fixed = (_ntok(system) + _ntok(user) + _ntok(pre) + _ntok(final)
             + _ntok(_TAG_OPEN) + _ntok(_TAG_CLOSE) + _TEMPLATE_PAD)
    budget = target - fixed - _ntok(_CONDENSE_MARKER)
    n_think = _ntok(think)

    if n_think <= budget:
        stats["condense_untouched_fits"] += 1
        return rec
    if budget < 128:
        # Final cevap butceyi yedi; think'e dokunma (kapanis metinde saglam).
        stats["condense_untouched_tight"] += 1
        return rec

    ids = _TOK(think, add_special_tokens=False)["input_ids"]
    head_n = max(64, budget // 2)
    tail_n = max(64, budget - head_n)
    head_txt = _TOK.decode(ids[:head_n]).strip()
    tail_txt = _TOK.decode(ids[len(ids) - tail_n:]).strip()
    msgs[2]["content"] = (pre + _TAG_OPEN + "\n" + head_txt + "\n\n"
                         + _CONDENSE_MARKER + "\n\n" + tail_txt
                         + "\n" + _TAG_CLOSE + final)
    rec["condensed"] = True                   # denet izi (INV-13 mantigi)
    stats["condensed_rows"] += 1
    return rec


def approx_tokens(rec: dict) -> int:
    return sum(len(m.get("content", "")) for m in rec["messages"]) // 4


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", default="data/real_math_master_dataset_v5_gold.jsonl")
    ap.add_argument("--out-dir", default="data/tpu_qwen38_prepared")
    ap.add_argument("--val-every", type=int, default=40)
    ap.add_argument("--condense-target", type=int, default=8000,
                    help="ADIM 5 think yogunlastirma hedefi (toplam token)")
    ap.add_argument("--no-condense", action="store_true",
                    help="ADIM 5'i kapat (uzun think satirlari oldugu gibi kalir)")
    args = ap.parse_args()

    src = Path(args.input)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    stats = Counter()
    records: list[dict] = []
    schema_variants: list[dict] = []

    with src.open(encoding="utf-8") as f:
        for i, line in enumerate(f):
            if not line.strip():
                continue
            row = json.loads(line)
            stats["total_in"] += 1

            # 2. GSM8K filtresi
            subj = str(row.get("subject") or "")
            if "GSM8K" in subj:
                stats["filtered_gsm8k"] += 1
                continue

            if "messages" in row:
                records.append(normalize_chat(row))
                stats["chat_kept"] += 1
            elif "input" in row and "output" in row:
                records.append(alpaca_to_chatml(row))
                stats["alpaca_converted"] += 1
                # 3. Her 4. alpaca örneğinden şema varyantı
                if stats["alpaca_converted"] % 4 == 1:
                    schema_variants.append(make_schema_variant(row))
                    stats["schema_variants"] += 1
            else:
                stats["skipped_unknown"] += 1

    records.extend(schema_variants)

    # ADIM 5: uzun think bloklarini yogunlastir (kapanis + final KORUNUR).
    # Siralamanan ONCE calisir ki XLA uzunluk kovalari yogunlasmis uzunluklari gorsun.
    if not args.no_condense:
        for i, rec in enumerate(records):
            records[i] = condense_record(rec, args.condense_target, stats)

    # 4. XLA yeniden derlemesini önlemek için yaklaşık token uzunluğuna göre sırala
    records.sort(key=approx_tokens)

    digest = hashlib.sha256(
        json.dumps([r.get("id", "") for r in records], ensure_ascii=False).encode()
    ).hexdigest()

    train, val = [], []
    for i, rec in enumerate(records):
        (val if (i + 1) % args.val_every == 0 else train).append(rec)

    (out_dir / "reinmann_qwen38_train.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in train) + "\n", encoding="utf-8")
    (out_dir / "reinmann_qwen38_val.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in val) + "\n", encoding="utf-8")

    report = {
        "input_file": str(src),
        "stats": dict(stats),
        "kept_total": len(records),
        "train": len(train),
        "val": len(val),
        "sorted_by_approx_tokens": True,
        "condense_target_tokens": (None if args.no_condense
                                   else args.condense_target),
        "id_order_sha256": digest,
        "format": "ChatML (system/user/assistant), Qwen3.8 native <think> blocks",
    }
    (out_dir / "prepare_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    main()
