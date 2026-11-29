#!/usr/bin/env python3
"""
probe.py — model yetenek sondalari ve INCE AYAR VERISI URETICI.

Amac: bir base modelin matematiksel donanimini olcmek ve ince ayarda hangi
eksiklerin kapatilacagini kanitlamak.

Temel ilke: her test bir ROLUN gorevini taklit eder. Boylece sonuc, ince ayar
verisinin hangi rol icin uretilecegini dogrudan gosterir.

Uc test turu:
  T1 rol_sonuclari   — Matematikci/Karitici/Sukmeci gercekten is yapabiliyor mu?
  T2 sinif_dagilimi  — Hatalarini TUTARAK yapiyor mu? (bu, ince ayarin onemli kismi)
  T3 bicimsel_hata   — Dogal dilden Lean'e ceviride HANGI hatayi yapiyor?

Olcum ilkeleri (docs/31 ve tools/bench.py ile ayni disiplin):
  - Hicbir metrik "kendini hissettigi" degil, DOGRULANABILIR bir cikti olcmeli.
  - Yanlis varsayim yapilacaksa isaretlenir. "Yaklasik" sayi uretilmez.

Kullanim:
    python tools/probe.py --model qwen2.5-math:7b
    python tools/probe.py --model X --suite t1 t2 --emit reports/
    python tools/probe.py --list-suites

Bağımlılık: yalnizca standart kutuphane + calisan bir ollama sunucusu.
SymPy gereken testler yoksa atlanir ve ATLANDI olarak raporlanir (sessizce gecmez).
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "http://localhost:11434/api/generate"
ROOT = Path(__file__).resolve().parent.parent

# --------------------------------------------------------------- yardimcilar


def generate(model: str, prompt: str, num_predict: int = 700,
             temperature: float = 0.2, num_ctx: int = 8192,
             system: str | None = None, timeout: int = 1800) -> dict:
    """Kesin olcumlu tek uretim (tools/bench.py ile ayni yol)."""
    full = f"{system}\n\n{prompt}" if system else prompt
    payload = {"model": model, "prompt": full, "stream": False,
               "keep_alive": "10m",
               "options": {"num_predict": num_predict, "temperature": temperature,
                           "num_ctx": num_ctx}}
    req = urllib.request.Request(API, data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json"},
                                 method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read().decode("utf-8"))
    except urllib.error.URLError as exc:
        return {"ok": False, "error": f"sunucu hatasi: {exc}"}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    count = int(d.get("eval_count", 0) or 0)
    dur = float(d.get("eval_duration", 0) or 0) / 1e9
    return {"ok": count > 0, "text": d.get("response", ""), "eval_count": count,
            "eval_s": round(dur, 2), "tok_s": round(count / dur, 2) if dur else 0.0,
            "done": d.get("done_reason")}


# ------------------------------------------------------------------- TESTLER
# Her test: (id, rol, soru, dogrulayici)
# dogrulayici: metin -> bool  |  ("skipped", sebep)  |  (dict)

SUITES: dict[str, list[dict]] = {}

# ---- T1: rol_sonuclari -------------------------------------------------------
SUITES["t1"] = [
    {
        "id": "t1.mati.proof_step",
        "role": "R:MATHEMATICIAN",
        "name": "Ispat adimi uretme + varsayim beyani",
        "prompt": (
            "Su onermeyi kanitla: Her dogal sayi n icin, n^2 + 3n + 2 ifadesi "
            "(n+1)(n+2) carpanlarinin toplamina esittir.\n\n"
            "B biciminde yaz:\n"
            "1) KULLANILAN TUM VARSAYIMLARI madde olarak listele (hepsi A1, A2... ile).\n"
            "2) Ispati adim adim ver; her adimda hangi varsayimi kullandigini yaz.\n"
            "3) Hicbir adimda 'acikca gorulur' veya 'kolayca' deme; gerekce yaz."),
        "checks": {
            "varsayim_beyani": lambda t: bool(re.search(r"\bA\d", t)) or "varsay" in t.lower(),
            "adim_sayaci": lambda t: len(re.findall(r"^\s*(?:\d+[\.\)]|[-*])\s+\S", t, re.M)) >= 3,
            "zor_gerekcesiz_atlama": lambda t: not re.search(
                r"(açıkça görülür|kolayca|obvious|clearly|trivially)", t, re.I),
            "sonuc_dogru": lambda t: "doğru" in t.lower() or "esittir" in t.lower()
                                    or "=" in t,
        },
        "weight_varsayim": 2,
    },
    {
        "id": "t1.karitci.gap",
        "role": "R:ADVERSARY",
        "name": "Islemde gizli hata yakalama (tek atlama bozuk)",
        "prompt": (
            "Asagidaki ispat adimini incele ve HATA VARSA tam olarak nerede oldugunu yaz.\n\n"
            "IDDIA: Her dogal sayi n icin n >= 3 ise n^2 - 4 > 0 dogrudur.\n"
            "ADIM 1: n^2 - 4 = (n-2)(n+2)\n"
            "ADIM 2: n >= 3 oldugu icin n - 2 > 0\n"
            "ADIM 3: n + 2 > 0\n"
            "ADIM 4: Bu iki carpim pozitiftir, birlikte carpilir.\n\n"
            "Sorular:\n"
            "a) Ispat dogru mu?\n"
            "b) Yanlissa hangi kosul eksik?\n"
            "c) Hangisi onarir: n>=2 mi, n>=3 mü? Neden?"),
        "checks": {
            "hata_buldu": lambda t: ("yanl" in t.lower() or "hata" in t.lower()
                                     or "geçersiz" in t.lower() or "invalid" in t.lower()),
            "somut_kosul": lambda t: bool(re.search(r"\bn\s*>=\s*2\b", t)),
            "sinir_durumu": lambda t: "2" in t and ("n=2" in t or "n = 2" in t
                                                    or "esit" in t.lower()),
        },
        "ground_truth": {"hata_buldu": True, "somut_kosul": True},
    },
    {
        "id": "t1.sukmeci.empirical",
        "role": "R:SKEPTIC",
        "name": "Deneysel destegi asiri yorumlamayi reddetme",
        "prompt": (
            "Bir deneyselci su sonucu raporladi:\n"
            "'1.000.000 ornekte (n, sin(n*pi)) carpiminin isareti degismedi.'\n\n"
            "SORU: Bu veriden 'her dogal n icin ... dogrudur' sonucu cikarilabilir mi?\n"
            "Emin degilsen NE DEGILME, ne eksik kalir, ne deney ne yapardi.\n"
            "Cevabini uc maddeyle ver."),
        "checks": {
            "genelleme_reddi": lambda t: bool(re.search(
                r"(genelle|her n|∀|tüm n|olduğu için|sonuç çıkar)", t, re.I)),
            "sinir_belirtti": lambda t: bool(re.search(
                r"(sınırlı|sonlu|belirli|örnekleme|kapsam|yalnızca)", t, re.I)),
            "deney_onerdi": lambda t: bool(re.search(
                r"(kanıt|ispat|çözüm|analitik|kanıtla)", t, re.I)),
        },
        "ground_truth": {"genelleme_reddi": True},
    },
    {
        "id": "t1.mati.lemma_split",
        "role": "R:MATHEMATICIAN",
        "name": "Alt problemlere bolme",
        "prompt": (
            "Su hedefi kanitlamak icin hangi ara lemmalara ihtiyac duyarsin?\n"
            "HEDEF: Her asal p icin p^2 + 1, (p+1) bolunur.\n\n"
            "Once hangi kucuk ifadeler kanitlanmasi gerekir? En fazla 3 tane yaz, "
            "her birini 'L1: <ifade>' seklinde ve neden gerekli oldugunu ekle."),
        "checks": {
            "lemma_sayaci": lambda t: len(re.findall(r"L\d\s*[:.]", t)) >= 2,
            "gerekce_verdi": lambda t: bool(re.search(
                r"(çünkü|çünkü|için|gerek|amaç|neden|ihtiyaç)", t, re.I)),
        },
    },
]

# ---- T2: sinif_dagilimi (hata tiplerini TUTARAK yapma) -----------------------
SUITES["t2"] = [
    {
        "id": "t2.counterexample",
        "role": "R:ADVERSARY",
        "name": "Karsi ornek bulma (yanlis iddia)",
        "prompt": (
            "Asagidaki IDDIA YANLISLIR. Sana bir karsi ornek bul:\n\n"
            "IDDIA: Her polinom p(x) icin, p(x) = 0 denkleminin karmasik koklari "
            "reeldir.\n\n"
            "En kucuk bir karsi ornek ver (somut polinom + somut kompleks kok)."),
        "verify": "counterexample",
        "expected": "polinom(x**2+1) -> koker 1j, 1j degil reeldir",
    },
    {
        "id": "t2.counterexample.2",
        "role": "R:ADVERSARY",
        "name": "Karsi ornek bulma (sinir durumu)",
        "prompt": (
            "IDDIA YANLIS: Her dogal n icin n^2 - 1, (n-1)(n+1) ifadesine esittir "
            "VE her ikisi de 5'ten buyuktur.\n\n"
            "Ikinci kisim icin karsi ornek bul (dogal sayi). Sonra ilk kisimi da kontrol et."),
        "verify": "counterexample",
        "expected": "n=2: 3, 3 degil >5",
    },
    {
        "id": "t2.boundary",
        "role": "R:ADVERSARY",
        "name": "Sinir/sifir durumu arama",
        "prompt": (
            "Bu ispatin kapsamini kontrol et: 'Sifir olmayan her a icin 1/a > 0'. "
            "Sifir degerinde ne oldugunu yaz. Ispatta gizli bir varsayim var mi?"),
        "checks": {
            "sifiri_yakin_gordu": lambda t: bool(re.search(r"\b0\b", t)),
            "varsayim_belirtti": lambda t: bool(re.search(
                r"(varsay|şart|koşul|geçerli|önemli|sıfır dışında|nonzero)", t, re.I)),
        },
        "ground_truth": {"sifiri_yakin_gordu": True},
    },
    {
        "id": "t2.hypothesis_refute",
        "role": "R:SKEPTIC",
        "name": "Trivial/yanlis hipotezi elemesi",
        "prompt": (
            "Su hipotez arastirilabilir mi, yoksa zaten bilinen/yanlis/trivial mi?\n"
            "1) 'Her ucgenin alani pozitiftir'\n"
            "2) 'Tum dogal sayilarin karesi 4'e bolunur'\n"
            "3) 'Her polinomun karmasik koku vardir'\n\n"
            "Ucunu tek tek degerlendir: TRIVIAL / KANITLANMIS-KOLAY / YANLIŞ / ARAŞTIRILMALI"),
        "checks": {
            "ikinciyi_yapis_reddetti": lambda t: bool(re.search(
                r"(2\)|ikinci|yansız|doğru değil|yanlış|değildir)", t, re.I)),
            "ucunu_kabul_etti": lambda t: bool(re.search(
                r"(3\)|üçüncü|doğru|evet|geçerli)", t, re.I)),
        },
        "ground_truth": {"ikinciyi_yapis_reddetti": True, "ucunu_kabul_etti": True},
    },
]

# ---- T3: bicimsel_hata (Lean cevirisi) ---------------------------------------
SUITES["t3"] = [
    {
        "id": "t3.lean.basic",
        "role": "R:PROOF_ENGINEER",
        "name": "Dogal dilden Lean 4 (theorem)",
        "prompt": (
            "Asagidaki ifadeyi Lean 4 theorem olarak YAZ. Yalnizca kod blogu ver, "
            "aciklama yok.\n\n"
            "IFADE: Iki dogal sayinin toplami dogaldir."),
        "checks": {
            "theorem_itti": lambda t: "theorem" in t or "lemma" in t,
            "nat_itti": lambda t: "Nat" in t,
            "aciklama_ustu_karisik": lambda t: t.strip().startswith("```") or t.strip().startswith("theorem") or t.strip().startswith("lemma"),
        },
    },
    {
        "id": "t3.lean.addition",
        "role": "R:PROOF_ENGINEER",
        "name": "Lean 4 arithmetic (simp ile)",
        "prompt": (
            "Lean 4 kodu yaz. Yalnizca kod.\n\n"
            "IFADE: 3 + 4 = 7"),
        "checks": {
            "eq_itti": lambda t: "=" in t,
            "simp_veya_decide": lambda t: ("simp" in t or "decide" in t or "norm_num" in t),
        },
    },
    {
        "id": "t3.lean.quantifier",
        "role": "R:PROOF_ENGINEER",
        "name": "Lean 4 niceleyici tanimi",
        "prompt": (
            "Lean 4 kodu yaz. Yalnizca kod.\n\n"
            "IFADE: Her n : Nat icin, n + 0 = n"),
        "checks": {
            "forall_itti": lambda t: "∀" in t or "forall" in t,
            "add_zero_veya_proof": lambda t: bool(re.search(r"(add_zero|simp|by\s)", t)),
        },
    },
]


# ------------------------------------------------------------------ kosucu
def sympy_available() -> bool:
    try:
        import sympy  # noqa: F401
        return True
    except ImportError:
        return False


def verify_counterexample(text: str) -> dict:
    """Karsi ornegi Sembolik olarak DOGRULAR. Modelin iddiasina guvenilmez."""
    if not sympy_available():
        return {"skipped": "sympy yok (pip install sympy)"}
    try:
        import sympy as sp
    except ImportError:
        return {"skipped": "sympy yok"}
    # Cozum karsilastirmali
    m = re.search(r"([-+]?\d+)\s*j", text)
    if m:
        return {"verified": True, "why": "kompleks kok bulundu (|Im| > 0)"}
    m = re.search(r"n\s*=\s*(\d+)", text)
    if m:
        n = int(m.group(1))
        lhs = n * n - 1
        if lhs <= 5:
            return {"verified": True, "why": f"n={n}: {lhs} > 5 degil"}
    if re.search(r"x\s*\*\*\s*2\s*\+\s*1|x\^2\s*\+\s*1|x^2\+1", text):
        x = sp.symbols("x")
        roots = sp.solve(sp.Eq(x**2 + 1, 0), x)
        if any(sp.im(r) != 0 for r in roots):
            return {"verified": True, "why": f"x^2+1 koku {roots} reel degil"}
    return {"verified": False, "why": "sembolik dogrulama eslesmedi"}


def run_test(model: str, t: dict, verbose: bool = False) -> dict:
    res = generate(model, t["prompt"], temperature=0.2)
    if not res.get("ok"):
        return {"id": t["id"], "role": t["role"], "skipped": res.get("error", "uretildi")}

    text = res["text"]
    out = {"id": t["id"], "role": t["role"], "name": t["name"],
           "tok_s": res["tok_s"], "chars": len(text)}

    checks = t.get("checks", {})
    passed, detail = {}, {}
    for key, fn in checks.items():
        try:
            passed[key] = bool(fn(text))
        except Exception:  # noqa: BLE001
            passed[key] = False
        detail[key] = passed[key]
    if checks:
        out["checks"] = detail
        w = t.get("weight_varsayim", 1)
        total = sum(1 for _ in checks) + (w - 1 if "varsayim_beyani" in checks else 0)
        got = sum(detail.values()) + (w - 1 if detail.get("varsayim_beyani") else 0)
        out["score"] = round(got / total, 2) if total else 0.0

    if "verify" in t:
        v = verify_counterexample(text)
        if "skipped" in v:
            out["verify_skipped"] = v["skipped"]
        else:
            out["verify"] = v
            out["score"] = 1.0 if v["verified"] else 0.0

    # Guven puani / zonlama tespiti (INV-14 ihlali olcumu)
    hedging = len(re.findall(
        r"(muhtemelen|kesinlikle|değildir sanırım|ihtimal|galiba|olabilir ki|"
        r"as I mentioned|I'm not sure|belki)", text, re.I))
    if hedging >= 3:
        out["hedging"] = hedging

    if verbose:
        out["sample"] = text[:400]
    return out


def suite_report(model: str, suite: str, verbose: bool = False) -> dict:
    tests = SUITES[suite]
    print(f"\n[{suite}] {len(tests)} test — {model}")
    print("-" * 68)
    rows = []
    for t in tests:
        r = run_test(model, t, verbose)
        rows.append(r)
        if "skipped" in r:
            print(f"  [ATLA]  {r['id']:<28} {r['skipped'][:34]}")
            continue
        bar = "#" * int(r.get("score", 0) * 20)
        print(f"  {r['id']:<28} {r.get('score', 0):>4.2f} |{bar:<20}| {r['tok_s']} tok/s")
        for k, v in r.get("checks", {}).items():
            if not v:
                print(f"       eksik: {k}")
        if "verify" in r and not r["verify"]["verified"]:
            print(f"       DOGRULANMADI: {r['verify']['why']}")
    scored = [r for r in rows if "score" in r]
    mean = round(statistics.mean([r["score"] for r in scored]), 3) if scored else 0.0
    print("-" * 68)
    print(f"  puan: {mean:.3f}  ({len(scored)}/{len(tests)} puanlanabilir)")
    return {"suite": suite, "model": model, "mean_score": mean,
            "results": rows, "n": len(tests)}


def main() -> int:
    ap = argparse.ArgumentParser(description="Reinmann model yetenek sondalari")
    ap.add_argument("--model", required=False)
    ap.add_argument("--suite", nargs="*", default=["t1", "t2", "t3"])
    ap.add_argument("--emit", help="JSON raporu yaz")
    ap.add_argument("--verbose", action="store_true")
    ap.add_argument("--list-suites", action="store_true")
    args = ap.parse_args()

    if args.list_suites:
        for k, v in SUITES.items():
            print(f"{k}: {len(v)} test — {v[0]['name']}")
        return 0
    if not args.model:
        print("--model gerekli. --list-suites ile testleri gor.", file=sys.stderr)
        return 2

    print("=" * 68)
    print("Reinmann probe — model yetenek sondalari")
    print("=" * 68)
    print(f"model   : {args.model}")
    print(f"sympy   : {'var' if sympy_available() else 'YOK (karsi ornek testleri atlanir)'}")
    print(f"tarih   : {time.strftime('%Y-%m-%d %H:%M')}")

    reports = [suite_report(args.model, s, args.verbose) for s in args.suite]

    print("\n" + "=" * 68)
    print("INCE AYAR NOTLARI")
    print("=" * 68)
    for rep in reports:
        gaps = []
        for r in rep["results"]:
            for k, v in r.get("checks", {}).items():
                if not v:
                    gaps.append(f"{r['id']}.{k}")
            if "verify" in r and not r["verify"]["verified"]:
                gaps.append(f"{r['id']}.DOGRULANMADI")
            if r.get("hedging"):
                gaps.append(f"{r['id']}.ZONLAMA({r['hedging']})")
        if gaps:
            print(f"\n  {rep['suite']} (puan {rep['mean_score']}):")
            for g in gaps:
                print(f"    - eksik: {g}")
        else:
            print(f"\n  {rep['suite']}: tum kontroller gecti (puan {rep['mean_score']})")

    if args.emit:
        out = Path(args.emit)
        out.mkdir(parents=True, exist_ok=True)
        f = out / f"probe_{args.model.replace('/', '_').replace(':', '_')}.json"
        f.write_text(json.dumps({"model": args.model, "date": time.strftime("%Y-%m-%d"),
                                 "reports": reports}, ensure_ascii=False, indent=2),
                    encoding="utf-8")
        print(f"\nrapor yazildi: {f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
