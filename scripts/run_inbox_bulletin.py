#!/usr/bin/env python3
"""
scripts/run_inbox_bulletin.py — Gelen kutusu -> inceleme -> bulten.

AKIS
    scan_pending_files()  -> her dosya icin inspect_file() -> publish_bulletin()
    JSON olarak ekrana basilir.

KULLANIM
    python scripts/run_inbox_bulletin.py
    python scripts/run_inbox_bulletin.py --use-llm
    python scripts/run_inbox_bulletin.py --inbox-dir F:/kutu --reports-dir rapor
    python scripts/run_inbox_bulletin.py --db data/knowledge_catalog.db

--use-llm
    Ozetleri reinmann.llm.registry uzerinden R:RESEARCHER yuvasindan uretir.
    Cevrimdisiysa / yuva cozulemezse / saglayici cokerse DETERMINISTIK
    ozete DUSER — dosya hicbir zaman incelenmeden gecmez (fail-open).

INV-01
    Bu betik hicbir ciktida "VERIFIED"/"PROVEN" yazmaz. uretilen her
    intake kaydi UNVERIFIED_INTAKE_NOTE + requires_oracle_check=True tasir.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:          # pytest disi dogrudan calistirma
    sys.path.insert(0, str(SRC))

# Windows konsolu cp1254 olabiliyor; Turkce karakter + BOM iceren JSON
# ciktisini yazarken UnicodeEncodeError firlatir. Stdout UTF-8'e cevirilir.
# Bazi ortamlarda (IPython OutStream, yonlendirilmis akis) reconfigure
# YOKTUR — o yuzden hasattr korumasi sart (repo'da ayni ders islenmistir).
try:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
except (AttributeError, ValueError):
    pass

from reinmann.intake.service import (  # noqa: E402
    DISCLAIMER,
    EPISTEMIC_STATUS,
    inspect_file,
    publish_bulletin,
    scan_pending_files,
)

# R:RESEARCHER yuvasi — roller roles.yaml'da "R:" prefiksiyle kayitlidir.
# Sirasiz deneme: once tam rol kimligi, sonra duz ad (registry.py'ye DOKUNULMAZ).
ROLE_CANDIDATES = ("R:RESEARCHER", "RESEARCHER")

SUMMARY_PROMPT = (
    "Asagidaki matematiksel/arastirma notunu 5 cumleyle ozetle. "
    "Yalnizca metinde GERCEKTEN Yazan seyleri yaz; hicbir seyi kanitlama, "
    "dogrulanmis/proven/kesin dogrulanan gibi sunma.\n\n"
    "--- NOT ---\n{body}\n--- SON ---"
)

MAX_PROMPT_CHARS = 6000


# ---------------------------------------------------------------------------
# LLM ozeti (istege bagli)
# ---------------------------------------------------------------------------

def _build_llm_fn():
    """R:RESEARCHER uzerinden ozetleyici dondurur; olmazsa None.

    registry.py bir dosya olarak DEGISTIRILMEZ; burada yalnizca okunur.
    """
    try:
        from reinmann.llm.base import Request
        from reinmann.llm.registry import get_registry
    except ImportError as exc:
        print(f"[uyari] LLM katmani yuklenemedi ({exc}); deterministik ozet.",
              file=sys.stderr)
        return None

    registry = get_registry()
    model = None
    for role_id in ROLE_CANDIDATES:
        try:
            model = registry.model(role_id)
        except Exception as exc:  # noqa: BLE001
            print(f"[uyari] '{role_id}' yuvasi cozulemedi ({exc}).", file=sys.stderr)
            model = None
        if model is not None:
            print(f"[bilgi] LLM ozeti etkin — rol: {role_id}", file=sys.stderr)
            break

    if model is None:
        print("[uyari] LLM yuvasi yok (cevrimdisi/kayit bulunamadi); "
              "deterministik ozet kullanilacak.", file=sys.stderr)
        return None

    def llm_fn(text: str) -> str:
        extracted, _usage = model.generate(
            Request(prompt=SUMMARY_PROMPT.format(body=text[:MAX_PROMPT_CHARS]),
                    num_predict=400, temperature=0.2)
        )
        cleaned = (getattr(extracted, "cleaned", "") or "").strip()
        return cleaned or None

    return llm_fn


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="run_inbox_bulletin",
        description="Gelen kutusu dosyalarini inceler ve bulten yayinlar.",
    )
    p.add_argument("--inbox-dir", default="inbox", type=Path,
                   help="gelen kutusu koku (varsayilan: inbox)")
    p.add_argument("--reports-dir", default="reports", type=Path,
                   help="rapor dizini (varsayilan: reports)")
    p.add_argument("--bulletins-dir", default="bulletins", type=Path,
                   help="bulten arsivi (varsayilan: bulletins)")
    p.add_argument("--db", default=None, type=Path,
                   help="salt-okunur sayim yapilacak SQLite (orn. "
                        "data/knowledge_catalog.db)")
    p.add_argument("--use-llm", action="store_true",
                   help="R:RESEARCHER uzerinden LLM ozeti (yoksa deterministik)")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)

    llm_fn = _build_llm_fn() if args.use_llm else None

    files = scan_pending_files(args.inbox_dir)
    inspections: list[dict] = []
    for f in files:
        inspections.append(inspect_file(f, args.inbox_dir, llm_fn=llm_fn))

    bulletin = publish_bulletin(
        inbox_dir=args.inbox_dir,
        reports_dir=args.reports_dir,
        bulletins_dir=args.bulletins_dir,
        db_path=args.db,
    )

    result = {
        "disclaimer": DISCLAIMER,
        "epistemic_status": EPISTEMIC_STATUS,
        "requires_oracle_check": True,
        "inbox_dir": str(args.inbox_dir),
        "scanned": len(files),
        "inspected": sum(1 for i in inspections if i["status"] == "INSPECTED"),
        "quarantined": sum(1 for i in inspections if i["status"] == "QUARANTINED"),
        "llm_used": bool(llm_fn),
        "inspections": inspections,
        "bulletin": str(bulletin),
        "live_markdown": str(Path(args.reports_dir) / "REINMANN_LIVE_BULLETIN.md"),
        "feed_json": str(Path(args.reports_dir) / "bulletin_feed.json"),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())