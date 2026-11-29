"""
tests/test_inbox_bulletin.py — inbox/ inceleme + bulletins/ yayini birim testleri.

Kapsam:
  - scan_pending_files: alfabetik, .gitkeep haric, yalnizca izinli uzantilar
  - inspect_file: sha256, processed/'e tasima, INV-01 epistemik alanlari,
                  LLM/deterministik ozet secimi
  - karantina: bos dosya ve UTF-8 cozulemeyen dosya
  - publish_bulletin: REINMANN_LIVE_BULLETIN.md + bulletin_feed.json + arsiv
  - ayni adli iki dosyanin birbirinin raporunu ezmemesi

Hicbir test GERCEK BIR DOGRULAMA YAPMAZ; hepsi kayit/arsivleme davranisini
denetler (INV-01: hicbir yerde "VERIFIED"/"PROVEN" yazilmaz).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from reinmann.intake.service import (  # noqa: E402
    ALLOWED_SUFFIXES,
    DISCLAIMER,
    EPISTEMIC_STATUS,
    inspect_file,
    publish_bulletin,
    scan_pending_files,
)

FORBIDDEN_STATUS_WORDS = ("VERIFIED", "PROVEN")


@pytest.fixture()
def inbox(tmp_path: Path) -> Path:
    """pending / processed / quarantine kurulmus gecici gelen kutusu."""
    root = tmp_path / "inbox"
    for sub in ("pending", "processed", "quarantine"):
        (root / sub).mkdir(parents=True)
    return root


# ---------------------------------------------------------------------------
# scan_pending_files
# ---------------------------------------------------------------------------

def test_scan_returns_sorted_allowed_suffixes_only(inbox: Path) -> None:
    pending = inbox / "pending"
    (pending / "zeta.md").write_text("# zeta", encoding="utf-8")
    (pending / "alpha.md").write_text("# alpha", encoding="utf-8")
    (pending / "beta.lean").write_text("theorem foo : True := by trivial", encoding="utf-8")
    (pending / "ignored.png").write_bytes(b"\x89PNG\r\n")
    (pending / ".gitkeep").write_text("", encoding="utf-8")
    (pending / ".hidden.md").write_text("gizli", encoding="utf-8")

    files = scan_pending_files(inbox)

    assert [f.name for f in files] == ["alpha.md", "beta.lean", "zeta.md"]
    assert all(f.suffix.lower() in ALLOWED_SUFFIXES for f in files)


def test_scan_missing_pending_dir_returns_empty(tmp_path: Path) -> None:
    assert scan_pending_files(tmp_path / "yok") == []


# ---------------------------------------------------------------------------
# inspect_file — mutlu dosya yolu
# ---------------------------------------------------------------------------

def test_inspect_md_and_lean_move_to_processed(inbox: Path) -> None:
    md = inbox / "pending" / "rho.md"
    md.write_text(
        "# Rho notu\n\nBir taslak.\n\nTheorem: her olcu h\n",
        encoding="utf-8",
    )
    lean = inbox / "pending" / "de_bruijn.lean"
    lean.write_text(
        "theorem heat_ok : True := by trivial\n",
        encoding="utf-8",
    )

    rep_md = inspect_file(md, inbox)
    rep_lean = inspect_file(lean, inbox)

    for rep in (rep_md, rep_lean):
        # --- sha256 uretildi mi?
        assert len(rep["sha256"]) == 64
        assert rep["sha256"] == rep["artifact_hash"]
        int(rep["sha256"], 16)  # gecerli hex

        # --- INV-01 epistemik alanlar
        assert rep["epistemic_status"] == "UNVERIFIED_INTAKE_NOTE"
        assert rep["requires_oracle_check"] is True

        # --- durum
        assert rep["status"] == "INSPECTED"
        assert rep["summary_mode"] == "deterministic"
        assert rep["summary"]

        # --- dosya pending'den tasindi, processed'te
        assert not (inbox / "pending" / rep["file"]).exists()
        assert (inbox / "processed" / rep["file"]).is_file()
        assert (inbox / "processed" / rep["file"]).read_text(encoding="utf-8")

    assert rep_md["file"] == "rho.md"
    assert rep_lean["file"] == "de_bruijn.lean"
    assert rep_md["headings"] == ["# Rho notu"]
    assert rep_md["theorem_line_count"] == 1


def test_report_json_is_written_next_to_processed_file(inbox: Path) -> None:
    src = inbox / "pending" / "not.md"
    src.write_text("# Baslik\n\nicerik", encoding="utf-8")

    rep = inspect_file(src, inbox)

    report_path = inbox / "processed" / "not.report.json"
    assert report_path.is_file()
    assert rep["report_path"] == str(report_path)

    on_disk = json.loads(report_path.read_text(encoding="utf-8"))
    assert on_disk["sha256"] == rep["sha256"]
    assert on_disk["epistemic_status"] == "UNVERIFIED_INTAKE_NOTE"
    assert on_disk["requires_oracle_check"] is True


def test_inspect_uses_llm_fn_when_given(inbox: Path) -> None:
    src = inbox / "pending" / "llm.md"
    src.write_text("# X\n\nTheorem: ornek", encoding="utf-8")

    rep = inspect_file(src, inbox, llm_fn=lambda t: "LLM ozeti: 5 cumle.")

    assert rep["summary_mode"] == "llm"
    assert rep["summary"] == "LLM ozeti: 5 cumle."
    assert rep["epistemic_status"] == "UNVERIFIED_INTAKE_NOTE"


def test_llm_failure_falls_back_to_deterministic(inbox: Path) -> None:
    src = inbox / "pending" / "fail.md"
    src.write_text("# Y\n\nicerik", encoding="utf-8")

    def boom(_text: str) -> str:
        raise ConnectionError("saglayici kapali")

    rep = inspect_file(src, inbox, llm_fn=boom)

    assert rep["status"] == "INSPECTED"
    assert rep["summary_mode"] == "deterministic"
    assert rep["epistemic_status"] == "UNVERIFIED_INTAKE_NOTE"


def test_deterministic_summary_includes_first_500_chars(inbox: Path) -> None:
    body = "A" * 600
    src = inbox / "pending" / "long.md"
    src.write_text(body, encoding="utf-8")

    rep = inspect_file(src, inbox)

    det = rep["deterministic_summary"]
    assert "Ilk 500 karakter:" in det
    assert ("A" * 500) in det
    assert ("A" * 501) not in det


def test_same_stem_does_not_overwrite_previous_report(inbox: Path) -> None:
    a = inbox / "pending" / "x.md"
    a.write_text("# birinci", encoding="utf-8")
    rep_a = inspect_file(a, inbox)

    b = inbox / "pending" / "x.txt"
    b.write_text("# ikinci, farkli icerik", encoding="utf-8")
    rep_b = inspect_file(b, inbox)

    assert rep_a["report_path"] != rep_b["report_path"]
    assert Path(rep_a["report_path"]).is_file()
    assert Path(rep_b["report_path"]).is_file()
    assert json.loads(Path(rep_a["report_path"]).read_text(encoding="utf-8"))[
        "sha256"] == rep_a["sha256"]


# ---------------------------------------------------------------------------
# Karantina
# ---------------------------------------------------------------------------

def test_empty_file_goes_to_quarantine(inbox: Path) -> None:
    empty = inbox / "pending" / "bos.md"
    empty.write_text("   \n\n  ", encoding="utf-8")

    rep = inspect_file(empty, inbox)

    assert rep["status"] == "QUARANTINED"
    assert rep["file"] == "bos.md"
    assert len(rep["sha256"]) == 64
    assert rep["requires_oracle_check"] is True
    assert rep["epistemic_status"] == "UNVERIFIED_INTAKE_NOTE"

    assert not (inbox / "pending" / "bos.md").exists()
    assert (inbox / "quarantine" / "bos.md").is_file()
    assert not (inbox / "processed" / "bos.md").exists()


def test_non_utf8_file_goes_to_quarantine(inbox: Path) -> None:
    bad = inbox / "pending" / "bozuk.txt"
    bad.write_bytes(b"\xff\xfe\x00\x81\x81 not utf-8")

    rep = inspect_file(bad, inbox)

    assert rep["status"] == "QUARANTINED"
    assert (inbox / "quarantine" / "bozuk.txt").is_file()


def test_quarantined_file_writes_report_but_not_content(inbox: Path) -> None:
    (inbox / "pending" / "b.md").write_text("", encoding="utf-8")
    inspect_file(inbox / "pending" / "b.md", inbox)

    # icerik processed/'e GIRMEZ, ama karantina kaydi yazilir
    assert not (inbox / "processed" / "b.md").exists()
    assert (inbox / "quarantine" / "b.md").is_file()
    rep = json.loads((inbox / "processed" / "b.report.json").read_text(encoding="utf-8"))
    assert rep["status"] == "QUARANTINED"


# ---------------------------------------------------------------------------
# publish_bulletin
# ---------------------------------------------------------------------------

def test_publish_bulletin_creates_all_three_artifacts(inbox: Path, tmp_path: Path) -> None:
    reports = tmp_path / "reports"
    bulletins = tmp_path / "bulletins"
    reports.mkdir()
    bulletins.mkdir()

    good = inbox / "pending" / "iyi.md"
    good.write_text("# Iyi\n\nTheorem: ornek", encoding="utf-8")
    inspect_file(good, inbox)
    bad = inbox / "pending" / "kotu.md"
    bad.write_text("", encoding="utf-8")
    inspect_file(bad, inbox)

    out = publish_bulletin(inbox, reports, bulletins)

    # a) arsiv
    assert out.is_file()
    assert out.name.startswith("bulletin_") and out.suffix == ".md"
    assert out.parent == bulletins

    # b) canli kopya
    live = reports / "REINMANN_LIVE_BULLETIN.md"
    assert live.is_file()
    assert live.read_text(encoding="utf-8") == out.read_text(encoding="utf-8")

    # c) makine-okunur akis
    feed_path = reports / "bulletin_feed.json"
    assert feed_path.is_file()
    feed = json.loads(feed_path.read_text(encoding="utf-8"))
    assert feed["intake"]["inspected_count"] == 1
    assert feed["intake"]["quarantined_count"] == 1
    assert feed["produces_new_claims"] is False
    assert feed["epistemic_status"] == "UNVERIFIED_INTAKE_NOTE"

    item = feed["intake"]["items"][0]
    assert item["file"] == "iyi.md"
    assert len(item["sha256"]) == 64
    assert item["requires_oracle_check"] is True

    md = out.read_text(encoding="utf-8")
    assert DISCLAIMER in md
    assert "iyi.md" in md
    assert "kotu.md" in md


def test_publish_bulletin_with_no_reports_still_writes(inbox: Path, tmp_path: Path) -> None:
    reports = tmp_path / "r"
    bulletins = tmp_path / "b"   # dizin henuz YOK -> olusturulmali

    out = publish_bulletin(inbox, reports, bulletins)

    assert out.is_file()
    assert (reports / "REINMANN_LIVE_BULLETIN.md").is_file()
    assert (reports / "bulletin_feed.json").is_file()


def test_publish_reads_soak_reports_read_only(inbox: Path, tmp_path: Path) -> None:
    reports = tmp_path / "reports"
    bulletins = tmp_path / "bulletins"
    reports.mkdir()
    (reports / "glm_soak_report.json").write_text(json.dumps({
        "run_id": "GLM_TEST", "status": "COMPLETED",
        "last_updated": "2026-10-14 02:55:15",
        "completed_rounds": 7,
        "catalog_stats": {"attempts_by_status": {"ORACLE_VERIFIED": 20}},
    }), encoding="utf-8")
    (reports / "nemotron_soak_report.json").write_text(json.dumps({
        "run_id": "NEMO_TEST", "status": "COMPLETED",
        "last_updated": "2026-10-13 10:00:00",
        "completed_rounds": 32,
        "catalog_stats": {"attempts_by_status": {"ORACLE_VERIFIED": 19}},
    }), encoding="utf-8")
    raw_before = (reports / "glm_soak_report.json").read_bytes()

    feed = json.loads(
        (publish_bulletin(inbox, reports, bulletins)
         and (reports / "bulletin_feed.json")).read_text(encoding="utf-8")
    )

    soak = feed["soak"]
    assert soak["runs_found"] == 2
    assert soak["oracle_verified"] == 39          # 20 + 19
    assert soak["last_round"] == 7                # en guncel: glm
    assert soak["latest_run_id"] == "GLM_TEST"

    # SALT-OKUNUR: kaynak dosya hic degismedi
    assert (reports / "glm_soak_report.json").read_bytes() == raw_before


def test_publish_counts_db_rows_read_only(inbox: Path, tmp_path: Path) -> None:
    import sqlite3

    db = tmp_path / "cat.db"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE claims (id INTEGER PRIMARY KEY)")
    conn.execute("CREATE TABLE attempts (id INTEGER PRIMARY KEY)")
    conn.executemany("INSERT INTO claims VALUES (?)", [(1,), (2,), (3,)])
    conn.executemany("INSERT INTO attempts VALUES (?)", [(1,), (2,)])
    conn.commit()
    conn.close()

    out = publish_bulletin(inbox, tmp_path / "reports", tmp_path / "bulletins",
                           db_path=db)
    feed = json.loads((tmp_path / "reports" / "bulletin_feed.json").read_text(encoding="utf-8"))

    assert feed["catalog_db"]["connected"] is True
    assert feed["catalog_db"]["claims_total"] == 3
    assert feed["catalog_db"]["attempts_total"] == 2
    assert "claims" in out.read_text(encoding="utf-8")


def test_publish_tolerates_missing_db(inbox: Path, tmp_path: Path) -> None:
    feed_path = tmp_path / "reports" / "bulletin_feed.json"
    out = publish_bulletin(inbox, tmp_path / "reports", tmp_path / "bulletins",
                           db_path=tmp_path / "yok.db")
    feed = json.loads(feed_path.read_text(encoding="utf-8"))

    assert out.is_file()
    assert feed["catalog_db"]["connected"] is False


# ---------------------------------------------------------------------------
# INV-01: hicbir yerde dogrulama dili sizmasin
# ---------------------------------------------------------------------------

def test_no_forbidden_verification_claims_in_outputs(inbox: Path, tmp_path: Path) -> None:
    reports = tmp_path / "reports"
    f = inbox / "pending" / "iddia.md"
    f.write_text("# Baslik\n\nTheorem: bu bir taslak iddia", encoding="utf-8")
    inspect_file(f, inbox)

    out = publish_bulletin(inbox, reports, tmp_path / "bulletins")
    feed = json.loads((reports / "bulletin_feed.json").read_text(encoding="utf-8"))

    # epistemik alanlar dogru
    assert feed["epistemic_status"] == "UNVERIFIED_INTAKE_NOTE"
    item = feed["intake"]["items"][0]
    assert item["epistemic_status"] == "UNVERIFIED_INTAKE_NOTE"
    assert item["requires_oracle_check"] is True

    # Markdown'da "ORACLE_VERIFIED" soak sutunu olabilir, ama epistemic
    # etiketi olarak VERIFIED/PROVEN yazilmamalidir.
    md = out.read_text(encoding="utf-8")
    assert "UNVERIFIED_INTAKE_NOTE" in md
    for word in FORBIDDEN_STATUS_WORDS:
        assert f": {word}" not in md
        assert f"**{word}**" not in md


def test_service_constants_are_single_sourced() -> None:
    assert EPISTEMIC_STATUS == "UNVERIFIED_INTAKE_NOTE"
    assert "YENI IDDIA URETMEZ" in DISCLAIMER