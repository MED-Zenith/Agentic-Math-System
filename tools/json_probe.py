#!/usr/bin/env python3
"""
json_probe.py — modelin YAPISAL CIKTI yetenegini olcer.

NEDEN VARSAYILDI
  probe.py'deki `adim_sayaci` markdown numarali listeyi, `lemma_sayaci` ise
  `L1:` onekini olcer. NE JSON olcer. Buna ragmen "model JSON uretmiyor"
  denildi. Bu bir mantik hatasidir: markdown hatasi JSON hatasi degildir.
  Bu dosya o iddiayi gercekten olcer.

NE OLcer
  1) duz JSON (code fence'siz)
  2) ```json code fence
  3) fence icinde + sonrasi aciklama metni (en zor, gercek sistemde beklenen)
  4) sema uyumu: istenen alanlarin TAMAMI ve dogru tipte mi
  5) tekrar deneme: ayni istem 3 kez, deterministiklik (T=0.2)

KRITIK: "JSON gibi gorunuyor" ile "parse ediliyor" ayni sey degildir.
Sema denetimi (4) olmadan puan verilmez.
"""
from __future__ import annotations

import json
import re
import sys
import urllib.request
from pathlib import Path

API = "http://localhost:11434/api/generate"

FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.S)

# Qwen3.5 (ve Qwen3/thinking modelleri) akil yurutme icin <think>...</think>
# uretir. JSON cevap BU ETIKETTEN SONRA gelir. Ilk arac bunu bilmiyordu ve
# "model JSON uretmiyor" sonucu cikardi — oysa model uretiyordu, biz etiketi
# gostermiyorduk. Sistem bu etiketi soymek ZORUNDADIR.
THINK = re.compile(r"<think>.*?</think>", re.S | re.I)
THINK_OPEN = re.compile(r"<think>", re.I)

SCHEMA = {
    "type": "object",
    "required": ["type", "role", "claim", "assumptions", "steps"],
    "properties": {
        "type": "string",
        "role": "string",
        "claim": "string",
        "assumptions": "array",
        "steps": "array",
    },
}


def gen(model: str, prompt: str, num_predict: int = 600,
        temperature: float = 0.2) -> str:
    payload = {"model": model, "prompt": prompt, "stream": False,
               "keep_alive": "10m",
               "options": {"num_predict": num_predict, "temperature": temperature,
                           "num_ctx": 8192}}
    req = urllib.request.Request(
        API, data=json.dumps(payload).encode(), method="POST",
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=1800) as r:
        return json.loads(r.read().decode()).get("response", "")


def extract(raw: str) -> tuple[str, str]:
    """(json_metni, temizleme_yontemi)

    ONEMLI SIRALAMA:
      1. <think>...</think> tamamini soy  (akis yurutma)
      2. ```json fence ara             (yaygin sarmalama)
      3. ilk { ile son } arasini al     (duz JSON)

    Once dusunce soyulur; aksi halde akil yurutma metni icindeki '{'ler
    JSON'un basinda sanilir.
    """
    had_think = bool(THINK.search(raw))
    body = THINK.sub("", raw)
    if THINK_OPEN.search(body):
        # kapanmayan etiket: son etiketten sonrasini al
        i = body.rfind("<think>")
        if i >= 0:
            body = body[i:].split(">", 1)[-1]

    m = FENCE.search(body)
    if m:
        how = "fence" + ("+think" if had_think else "")
        return m.group(1), how

    s = body.strip()
    i = s.find("{")
    if i >= 0:
        j = s.rfind("}")
        if j > i:
            how = "duz" if not had_think else "duz+think"
            return s[i:j + 1], how
    return "", "yok"


def validate(obj) -> tuple[bool, list[str]]:
    missing = [k for k in SCHEMA["required"] if k not in obj]
    wrong = []
    for k, t in SCHEMA["properties"].items():
        if k not in obj:
            continue
        v = obj[k]
        if t == "string" and not isinstance(v, str):
            wrong.append(f"{k} string değil ({type(v).__name__})")
        if t == "array" and not isinstance(v, list):
            wrong.append(f"{k} array değil ({type(v).__name__})")
    return not missing and not wrong, missing + wrong


PROMPT = """You are the MATHEMATICIAN agent in an automated research system.
You must reply with ONLY a JSON object. No prose before or after. No markdown.

Required schema:
{
  "type": "proof_attempt",
  "role": "R:MATHEMATICIAN",
  "claim": "<the statement you are proving>",
  "assumptions": ["A1", "A2"],
  "steps": [
    {"n": 1, "text": "<step>", "justification": "<why this follows>", "uses": ["A1"]}
  ]
}

Task: Prove that for every natural number n, n^2 + 3n + 2 equals (n+1)(n+2).

Rules:
- Declare every assumption you use as A1, A2, ... in "assumptions".
- Every step must cite which assumption it uses in "uses".
- Never write "obviously" or "clearly" without justification.
- Reply with the JSON object only."""


def main() -> int:
    model = sys.argv[1] if len(sys.argv) > 1 else "math-v3"
    print("=" * 70)
    print(f"JSON yetenek sondasi — {model}")
    print("=" * 70)

    runs = []
    for i in range(3):
        raw = gen(model, PROMPT)
        js, how = extract(raw)
        parsed, err = None, None
        try:
            parsed = json.loads(js)
        except Exception as exc:  # noqa: BLE001
            err = str(exc)[:70]
        ok, problems = (False, ["parse edilemedi"]) if parsed is None \
            else validate(parsed)
        runs.append({"i": i, "how": how, "parse": parsed is not None,
                     "schema_ok": ok, "problems": problems,
                     "err": err, "len": len(js), "think": "<think>" in raw,
                     "think_len": len(THINK.sub("", raw)) and 0 or 0,
                     "raw_head": raw[:110].replace("\n", " ")})
        print(f"\n--- kosu {i + 1} ---")
        print(f"  akil yurutma   : {'VAR (soyuldu)' if '<think>' in raw else 'yok'}")
        print(f"  temizleme      : {how}")
        print(f"  JSON uzunluk   : {len(js)} bayt")
        print(f"  JSON parse     : {'GECTI' if parsed is not None else 'KALDI — ' + str(err)}")
        if parsed is not None:
            print(f"  sema uyumu     : {'GECTI' if ok else 'KALDI — ' + ', '.join(problems)}")
            print(f"  adim sayisi    : {len(parsed.get('steps', []))}")
            print(f"  varsayim       : {parsed.get('assumptions')}")
            st = parsed.get("steps", [])
            if st:
                print(f"  step anahtarlari: {sorted(st[0].keys())}")
        else:
            print(f"  ham baslangic  : {raw[:150]!r}")

    n = len(runs)
    parsed_n = sum(r["parse"] for r in runs)
    schema_n = sum(r["schema_ok"] for r in runs)
    fence_n = sum(r["how"] == "fence" for r in runs)
    determ = len({r["len"] for r in runs}) == 1

    print("\n" + "=" * 70)
    print("SONUC")
    print("=" * 70)
    print(f"  JSON parse     : {parsed_n}/{n}")
    print(f"  sema uyumu     : {schema_n}/{n}")
    print(f"  ```json fence  : {fence_n}/{n}  "
          f"{'(fence SORUN - sistem kirar)' if fence_n else '(temiz)'}")
    print(f"  deterministik  : {'evet' if determ else 'hayir (3 kosum farkli)'}")

    verdict = []
    if schema_n == n:
        verdict.append("JSON YETENEGI VAR. Ince ayar hedefi #1 OLMAZ — "
                       "bu bir bicim sorunu degil, benchmark'in olcum hatasi.")
    elif parsed_n == n:
        verdict.append("JSON uretebiliyor ama sema tutmuyor. "
                       "Ince ayar hedefi: sema uyumu (kayip alanlar belirtilmeli).")
    else:
        verdict.append("JSON parse edilemiyor. Ince ayar hedefi #1: yapisal cikti.")
    if fence_n:
        verdict.append(f"Dikkat: {fence_n}/{n} cevapta ```json fence var. "
                       "Sistem fence soyulmadan parse etmezse her sey cokmez.")
    print()
    for v in verdict:
        print(f"  * {v}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
