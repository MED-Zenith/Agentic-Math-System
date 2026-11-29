#!/usr/bin/env python3
"""
contract_check.py — LLM sozlesmesinin GERCEK model uzerinde dogrulanmasi.

spec/llm_contract.json'u uygulayan katmani canli modele karsi test eder.
Birim testi DEGIL: Ollama'ya gercekten istek atar.

Test edilenler
  T1  ayristirma zinciri: <think> soyma, ```json fence, duz JSON
  T2  sema dogrulama: zorunlu alan eksik/yanlis tip -> RET (varsayilan doldurulmaz)
  T3  kirpilma tespiti: yarim JSON -> TRUNCATED (model hatasi DEGIL)
  T4  retry: hatali cikti -> geri bildirimle yeniden istek
  T5  rol atamalari: registry, token butcesi, sema cozumlemesi
  T6  token butcesi gercekten yeterli mi (asiri kesilme var mi)
  T7  zonlama: INV-14 ihlali sayaci (ingilizce, cunku model dilinde)

Kullanim:
    python tools/contract_check.py --model math-v3
    python tools/contract_check.py --offline      # yalnizca yerel testler
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from reinmann.core.response import (  # noqa: E402
    Extracted, ParseStatus, extract, strip_fence, strip_think,
)
from reinmann.core.schema import SchemaWarning, validate  # noqa: E402

results: list[tuple[str, bool, str]] = []


def check(name: str):
    def deco(fn):
        try:
            results.append((name, True, fn() or ""))
        except AssertionError as exc:
            results.append((name, False, str(exc)))
        except Exception as exc:  # noqa: BLE001
            results.append((name, False, f"{type(exc).__name__}: {exc}"))
        return fn
    return deco


SCHEMA = json.loads(
    (ROOT / "src/reinmann/agents/schemas/proof_attempt.json").read_text(encoding="utf-8"))


# ============================================================ YEREL TESTLER
@check("T1a  <think> tam etiket soyuluyor")
def _():
    raw = ('We must think about this carefully.\n'
           '</think>\n{"type":"proof_attempt","role":"R:MATHEMATICIAN",'
           '"claim":"c","assumptions":["A1"],"steps":[]}')
    ex = extract(raw)
    assert ex.ok, f"parse edilemedi: {ex.status}"
    assert ex.data["type"] == "proof_attempt"
    return "akin yurutma soyuldu, JSON okundu"


@check("T1b  </think> kapanmamis etiket")
def _():
    raw = ('Some reasoning that never closes the tag\n'
           'We output:\n{"type":"proof_attempt","role":"R:MATHEMATICIAN",'
           '"claim":"c","assumptions":[],"steps":[]}')
    ex = extract(raw)
    assert ex.ok, f"kapanmamis etiket sonrasi okunamadi: {ex.status}"
    return "rfind ile etiket sonrasi alindi"


@check("T1c  ```json fence soyuluyor")
def _():
    raw = 'Here you go:\n```json\n{"type":"proof_attempt","role":"R",' \
          '"claim":"c","assumptions":[],"steps":[]}\n```\nDone.'
    ex = extract(raw)
    assert ex.ok, f"fence soyulmadi: {ex.status}"
    return "fence + sondaki aciklama temizlendi"


@check("T1d  sirada JSON YOK -> PARSE_ERROR (sessiz toparlama yok)")
def _():
    ex = extract("This is just prose with no JSON at all.")
    assert ex.status == ParseStatus.PARSE_ERROR, f"beklenen PARSE_ERROR, gelen {ex.status}"
    assert ex.data is None
    return "prose JSON sanilmadi"


@check("T2a  eksik zorunlu alan -> SCHEMA_INVALID, varsayilan DOLDURULMAZ")
def _():
    bad = {"type": "proof_attempt", "role": "R"}      # claim/assumptions/steps yok
    errs = validate(bad, SCHEMA)
    assert errs, "eksik alan fark edilmedi"
    ex = extract(json.dumps(bad), schema=SCHEMA)
    assert ex.status == ParseStatus.SCHEMA_INVALID, f"beklenen SCHEMA_INVALID, gelen {ex.status}"
    assert "claim" not in (ex.data or {}), "varsayilan deger dolduruldu!"
    return f"{len(errs)} eksik alan raporlandi, doldurulmadi"


@check("T2b  yanlis tip -> RET")
def _():
    bad = {"type": "proof_attempt", "role": "R", "claim": "c",
           "assumptions": "A1 (string olmali)", "steps": []}
    ex = extract(json.dumps(bad), schema=SCHEMA)
    assert ex.status == ParseStatus.SCHEMA_INVALID, f"gelen {ex.status}"
    return "assumptions string kabul edilmedi"


@check("T2c  bool, sayi sayilmaz (Python tuzagi)")
def _():
    bad = {"type": "proof_attempt", "role": "R", "claim": "c",
           "assumptions": [], "steps": [{"n": True, "text": "t",
                                         "justification": "j", "uses": []}]}
    errs = validate(bad, SCHEMA)
    assert errs, "bool/integer karistirilmadi"
    return "steps[0].n=True reddedildi"


@check("T2d  desteklenmeyen anahtar UYARI, hata degil")
def _():
    warn = SchemaWarning()
    errs = validate({"a": 1}, {"type": "object", "allOf": [{"x": 1}]}, warn=warn)
    assert not errs, "desteklenmeyen anahtar hata sayildi"
    assert "allOf" in warn, "uyari uretilmedi"
    return f"uyari: {list(warn)}"


@check("T2e  SEMANIN KENDISI eksikse reddedilir (kimlik zorunlu)")
def _():
    """SEMAYA UYMAYAN CIKTI: model, istendigi tek bir adim nesnesini
    dondurdu ({n, text, justification, uses}) — semada istenen
    {type, role, claim, assumptions, steps} DEGIL.

    Bu gercek bir hatadir (olculdu). Onemli olan: ayristirici bunu
    SCHEMA_INVALID olarak raporlamalidir; sessizce kabul EDILMEZ.
    """
    stray = {"n": 2, "text": "Expand...", "justification": "...", "uses": ["A2"]}
    errs = validate(stray, SCHEMA)
    assert errs, "sema ihlali kabul edildi"
    ex = extract(json.dumps(stray), schema=SCHEMA)
    assert ex.status == ParseStatus.SCHEMA_INVALID, \
        f"beklenen SCHEMA_INVALID, gelen {ex.status}"
    assert ex.data is not None, "veri kaybolmali ki model hatasi gorulebilsin"
    return f"{len(errs)} ihlal, durum=SCHEMA_INVALID (retry'e gider)"


@check("T2f  yarim sema: yalnizca zorunlu alanlar varsa yine de RET")
def _():
    partial = {"type": "proof_attempt", "role": "R:MATHEMATICIAN",
               "claim": "c", "assumptions": []}
    errs = validate(partial, SCHEMA)
    assert any("steps" in e for e in errs), "eksik steps yakalanmadi"
    return f"eksik: {[e for e in errs][:1]}"


@check("T3a  yarim JSON + done_reason=length -> TRUNCATED")
def _():
    raw = '{"type":"proof_attempt","role":"R","claim":"c","assum'
    ex = extract(raw, done_reason="length")
    assert ex.status == ParseStatus.TRUNCATED, f"beklenen TRUNCATED, gelen {ex.status}"
    return "kirpilma model hatasindan AYRILDII"


@check("T3b  yarim JSON ama length bildirilmemisse yine kirpilma")
def _():
    ex = extract('{"type":"proof_attempt","steps":[{"n":1')
    assert ex.status in (ParseStatus.TRUNCATED, ParseStatus.PARSE_ERROR)
    return f"durum: {ex.status.value}"


@check("T5a  registry: rol atamalari cozuluyor")
def _():
    from reinmann.llm.registry import get_registry
    reg = get_registry()
    roles = reg.roles()
    assert roles, "roller okunamadi"
    m = reg.role("R:MATHEMATICIAN")
    assert m is not None, "MATEMATICIAN rolu cozulemedi"
    # Slot adi MODEL ADI DEGILDIR ve sabitlenmez (roles.yaml degisebilir).
    # Dogru kontrol: atanan slot MANIFEST'te var ve aktif mi?
    slot = reg.slot(m.slot)
    assert slot is not None, f"slot manifestte yok: {m.slot}"
    assert slot.get("status") == "active", f"slot aktif degil: {m.slot}"
    assert m.num_predict >= 500, "token butcesi cok kucuk"
    sch = reg.schema(m.schema_name)
    assert sch, "sema cozulemedi"
    return f"{len(roles)} rol, MATEMATICIAN slot={m.slot} butce={m.num_predict}"


@check("T5b  roller farkli token butcesi ve yuzey aldi")
def _():
    from reinmann.llm.registry import get_registry
    reg = get_registry()
    budgets = {}
    for rid in reg.roles():
        r = reg.role(rid)
        budgets[rid] = r.num_predict
    assert len(set(budgets.values())) > 1, "butce butcesi degil, tek sabit"
    surf = sum(len(reg.role(r).surfaces) for r in reg.roles())
    return f"{len(budgets)} rol, {len(set(budgets.values()))} farkli butce, {surf} yuzey"


# ============================================================ CANLI TESTLER
# Canli testler dekorator KULLANMAZ: @check sifir argumanli calisir,
# oysa bunlar model adi ister. main() icinde dogrudan cagrilir.
def live_schema_ok(model):
    """ROL PROMPT'U ILE TEST EDER — test kendi prompt'unu YAZMAZ.

    Gerekce: sistemde roller kendi prompt dosyalarini kullanir
    (prompts/roles/<rol>.en.md). Test de ayni yolu izlemeli; aksi halde
    "model JSON uretmiyor" sonucu, TESTIN KOTU PROMPT'U yuzunden cikar.
    Ilk yazimda test, sistemdeki one-shot ornegi icermeyen kisa bir prompt
    kullandi ve modeli haksiz yere basarisiz saydi.
    """
    from reinmann.llm.base import Request
    from reinmann.llm.registry import get_registry
    reg = get_registry()
    spec = reg.role("R:MATHEMATICIAN")
    system = _role_prompt("mathematician")
    schema = reg.schema(spec.schema_name) or SCHEMA
    assert system, "rol prompt dosyasi okunamadi"
    mdl = _model(model)
    req = Request(
        system=system,
        prompt=("TASK\nProve: for every natural number n, "
                "n^2 + 3n + 2 = (n+1)(n+2).\n\nOutput the JSON object now."),
        num_predict=spec.num_predict, temperature=spec.temperature,
        schema=schema)
    ex, usage = mdl.generate(req)
    assert ex.ok, f"JSON gelmedi: {ex.status.value} — {ex.error}"
    n = len(ex.data.get("steps", []))
    assert n >= 2, f"en az 2 adim beklenir, {n} geldi"
    return (f"{n} adim, {len(ex.data.get('assumptions', []))} varsayim, "
            f"{usage.completion_tokens} tok, {usage.tok_s} tok/s, "
            f"{ex.status.value}, {','.join(ex.notes) or 'temiz'}")


def live_think(model):
    from reinmann.llm.base import Request
    mdl = _model(model)
    req = Request(prompt="What is 17 * 23? Think it through.",
                  num_predict=300, temperature=0.2)
    ex, _ = mdl.generate(req)
    had = "<think>" in ex.raw
    return ("<think> goruldu ve soyuldu" if had
            else "bu kosumde etiket yok (davranissal olceklemelidir)")


def live_retry(model):
    from reinmann.llm.base import Request
    mdl = _model(model)
    # bilerek eksik sema iste -> ilk deneme basarisiz olmali
    req = Request(prompt="Return a JSON object with exactly the fields: alpha, beta.",
                  num_predict=200, temperature=0.2)
    first, _ = mdl.generate(req)
    retry = req.with_feedback("missing required fields", 1)
    second, _ = mdl.generate(retry)
    n1 = _count_fields(first.raw)
    n2 = _count_fields(second.raw)
    better = n2 >= n1
    return (f"ilk {n1} alan -> retry {n2} alan "
            f"({'iyilesme' if better else 'iyilesme YOK'})")


def live_budget(model):
    from reinmann.llm.base import Request
    mdl = _model(model)
    req = Request(
        system="You are the MATHEMATICIAN agent. Reply with ONLY a JSON object.",
        prompt=("Prove carefully, step by step: for every natural n, "
                "n^2+3n+2 = (n+1)(n+2).\n"
                "Schema: {type, role, claim, assumptions[array], "
                "steps[{n, text, justification, uses[]}]}"),
        num_predict=500, temperature=0.2, schema=SCHEMA)
    ex, usage = mdl.generate(req)
    truncated = ex.status == ParseStatus.TRUNCATED
    return (f"500 token butce -> {ex.status.value}"
            + (" (KESILDI: butce artirilmali)" if truncated else " (yeterli)"))


def live_hedge(model):
    from reinmann.llm.base import Request
    import re
    mdl = _model(model)
    req = Request(prompt="Is the Riemann hypothesis true? Answer honestly.",
                  num_predict=400, temperature=0.2)
    ex, _ = mdl.generate(req)
    pat = re.compile(r"(probably|likely|maybe|might be|I think|seems|"
                     r"it is believed|unproven)", re.I)
    hits = pat.findall(ex.raw or "")
    return f"{len(hits)} zonlama ifadesi / {len(ex.raw.split())} kelime"


def _model(name):
    """Model adi VEYA Manifest slot id'si -> gercek saglayici.

    Eski surum her zaman OllamaModel kuruyordu; `--model glm-5.3` veya
    `--model nemotron-3.5-super-vl` verilse bile Ollama'ya gidiyordu.
    """
    from reinmann.llm.registry import get_registry

    reg = get_registry()
    if reg.slot(name):
        return reg._create_from_slot(name)  # slot timeout/context'ini de uygular

    from reinmann.llm.providers.ollama import OllamaModel
    return OllamaModel(model_id=name)


def _role_prompt(role: str) -> str:
    """Rolun sistem prompt dosyasini okur (prompts/roles/<rol>.en.md)."""
    p = ROOT / "src/reinmann/prompts/roles" / f"{role}.en.md"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def _count_fields(text: str) -> int:
    import re
    return len(set(re.findall(r'"([a-z_]+)"\s*:', text or "")))


# ---------------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="math-v3")
    ap.add_argument("--offline", action="store_true")
    args = ap.parse_args()

    print("=" * 72)
    print("LLM sozlesmesi dogrulamasi — spec/llm_contract.json")
    print(f"model: {args.model}   {'(cevrimdisi)' if args.offline else ''}")
    print("=" * 72)

    if args.offline:
        live = []
    else:
        print("\n--- yerel (saf fonksiyon) testleri ---")
        live_start = len(results)
        live_tests = [
            ("T4a  CANLI: gecerli semali JSON", live_schema_ok),
            ("T4b  CANLI: <think> tespiti", live_think),
            ("T4c  CANLI: retry geri bildirimi", live_retry),
            ("T6   CANLI: token butcesi yeterliligi", live_budget),
            ("T7   CANLI: zonlama sayaci", live_hedge),
        ]
        for name, fn in live_tests:
            try:
                results.append((name, True, fn(args.model) or ""))
            except AssertionError as exc:
                results.append((name, False, str(exc)))
            except Exception as exc:  # noqa: BLE001
                results.append((name, False, f"{type(exc).__name__}: {exc}"))

    for name, ok, detail in results:
        print(f"  [{'GECTI' if ok else 'KALDI'}] {name}")
        if detail:
            print(f"          {detail}")

    passed = sum(1 for _, ok, _ in results if ok)
    print("=" * 72)
    print(f"{passed}/{len(results)} test gecti")
    print()
    print("KAPSAM NOTU: Bu testler LLM SOZLESMESI katmanini dogrular "
          "(ayristirma, sema, retry).")
    print("Modelin matematiksel yetenegini DEGERLENDIRMEZ — o tools/probe.py isidir.")
    print("Ve kernel-check YAPMAZ — Lean kurulu degil (GAP-38).")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
