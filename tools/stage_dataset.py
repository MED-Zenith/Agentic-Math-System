"""Kaggle dataset icin Reinmann kaynagini hazirlar.

NEDEN VAR
  Sistem notebook'u kaynagi notebook'a GOMER (make_notebook.py ->
  build_src_cell). Bu, `ops/kaggle/ds` dizinindeki dosyalari okur.
  Dizin elle kurulup unutulursa notebook uretimi HATA verir.

  Ayrica dataset olarak yuklemek de mumkun (kaggle datasets create);
  ama API push'unda dataset_sources BAGLANMIYOR, yalnizca arayuzde
  "Add Input" ile kuruluyor. Bu yuzden gomerek daha guvenilir.

NE YUKLENIR
  src/    — ajan kodu, sema dogrulamasi, graph katlamasi, LLM
           saglayicilari, rol prompt'lari
  spec/   — semalar, status gecisleri, olay sozlesmesi, kaynaklar
  models/MANIFEST.yaml — model yuvasi tanimlari (registry bunu okur)

  Hicbir agirlik dosyasi GOMULMEZ; model HF'den indirilir.

Kullanim:  python tools/stage_dataset.py
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = Path(__file__).resolve().parent.parent
STAGE = ROOT / "ops" / "kaggle" / "ds"

# (glob, aciklama) — sira onemsiz
PATTERNS = [
    ("src/reinmann/**/*.py", "ajan kodu + cekirdek"),
    ("src/reinmann/llm/*.yaml", "rol -> yuva atamalari"),
    ("src/reinmann/prompts/roles/*.md", "rol prompt'lari (9 rol)"),
    ("src/reinmann/agents/schemas/*.json", "8 rol semasi"),
    ("spec/*.json", "sema + status + olay sozlesmesi"),
    ("models/MANIFEST.yaml", "model yuvasi tanimlari"),
    ("pyproject.toml", "paket metaverisi"),
]

# Kaggle'in gomede istenmeyecek dosyalar
SKIP = {"__pycache__", ".gitkeep", ".DS_Store", "dataset-metadata.json"}


def main() -> int:
    if STAGE.exists():
        shutil.rmtree(STAGE)
    STAGE.mkdir(parents=True)

    total = 0
    rows: list[tuple[str, int, str]] = []
    for pat, desc in PATTERNS:
        n = b = 0
        for p in sorted(ROOT.glob(pat)):
            if not p.is_file() or p.name in SKIP:
                continue
            if any(s in p.parts for s in SKIP):
                continue
            rel = p.relative_to(ROOT)
            dst = STAGE / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(p, dst)
            n += 1
            b += p.stat().st_size
        if n:
            rows.append((desc, n, f"{b / 1024:.1f} KB"))
            total += n

    meta = {"title": "Reinmann source",
            "id": "muhafz/reinmann-source",
            "licenses": [{"name": "other"}], "keywords": []}
    (STAGE / "dataset-metadata.json").write_text(
        json.dumps(meta, indent=2), encoding="utf-8")

    size = sum(f.stat().st_size for f in STAGE.rglob("*") if f.is_file())
    print("=" * 66)
    print(f"STAGE HAZIR: {STAGE.relative_to(ROOT)}")
    print("=" * 66)
    for desc, n, sz in rows:
        print(f"  {n:>3} dosya  {sz:>10}  {desc}")
    print(f"  {'-' * 40}")
    print(f"  {total:>3} dosya  {size / 1024:>10.1f} KB  TOPLAM")

    # --- zorunlu dosya denetimi -----------------------------------------
    # Notebook bu dosyalar olmadan sessizce bozulur (onceki kosudaki
    # gibi). Yoklari ADIYLA bildir.
    must = ["src/reinmann/agents/mathematician/agent.py",
            "src/reinmann/agents/adversary/agent.py",
            "src/reinmann/core/response.py",
            "src/reinmann/core/event.py",
            "src/reinmann/graph/fold.py",
            "src/reinmann/llm/registry.py",
            "src/reinmann/llm/roles.yaml",
            "src/reinmann/llm/providers/vllm_http.py",
            "src/reinmann/agents/schemas/proof_attempt.json",
            "src/reinmann/prompts/roles/mathematician.en.md",
            "models/MANIFEST.yaml",
            "spec/statuses.json",
            "spec/status_transitions.json",
            "spec/attack_taxonomy.json",
            "spec/event_contract.json"]
    print("\n  zorunlu dosyalar:")
    missing = []
    for m in must:
        ok = (STAGE / m).exists()
        if not ok:
            missing.append(m)
        print(f"    [{'OK ' if ok else 'EKSIK'}] {m}")
    if missing:
        print(f"\n  HATA: {len(missing)} zorunlu dosya eksik — "
              "notebook bozulur.")
        return 1
    print(f"\n  21 zorunlu dosya tamam. Notebook uretebilir.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
