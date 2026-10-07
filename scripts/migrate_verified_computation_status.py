"""
scripts/migrate_verified_computation_status.py — Round 15 migration (R14-7 closure).

Referee condition 6: "R14-7: change OPEN to a verified-computation status."

Actions on data/knowledge_catalog.db:
  1. Backup via sqlite3 backup API (data/knowledge_catalog_pre_r15_backup.db, not committed).
  2. Rebuild `claims` CHECK to include VERIFIED_COMPUTATION (SQLite cannot ALTER a CHECK;
     documented rename-create-copy-drop-rename procedure, foreign_keys OFF inside txn).
  3. Rebuild the legacy `lemmas` compatibility table identically.
  4. Recreate ALL core triggers from the single source of truth (reinmann.catalog.schema_v12).
  5. Promote CLAIM_ROBIN_CRITERION_FINITE_5040_5041 -> VERIFIED_COMPUTATION in claims and the
     mirrored lemmas row (certified ORACLE_VERIFIED attempt + PASS artifact already exist).
  6. Probe the new guards inside a rolled-back savepoint:
       (a) direct INSERT of VERIFIED_COMPUTATION blocked;
       (b) promotion without a certified attempt blocked;
       (c) bogus enum value still rejected by CHECK;
       (d) REFUTED attempt against a VERIFIED_COMPUTATION claim blocked.
  7. Verify PRAGMA foreign_key_check + integrity_check, print BEFORE/AFTER state and raw DDL.

Run:  PYTHONPATH=src .venv/Scripts/python.exe scripts/migrate_verified_computation_status.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

import sqlite3

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from reinmann.catalog.schema_v12 import TABLES, TRIGGERS, apply_core_schema  # noqa: E402

DB_PATH = ROOT / "data" / "knowledge_catalog.db"
BACKUP_PATH = ROOT / "data" / "knowledge_catalog_pre_r15_backup.db"
ROBIN_CLAIM = "CLAIM_ROBIN_CRITERION_FINITE_5040_5041"
ROBIN_LEMMA_ROW = "ATTEMPT_ARB_ROBIN_CRITERION_FINITE_CHECK"
OLD_ENUM = "('KNOWN_THEOREM', 'KNOWN_CONDITIONAL', 'OPEN', 'FALSE_KNOWN')"
NEW_ENUM = "('KNOWN_THEOREM', 'KNOWN_CONDITIONAL', 'VERIFIED_COMPUTATION', 'OPEN', 'FALSE_KNOWN')"


def table_ddl(conn: sqlite3.Connection, name: str) -> str:
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?;", (name,)).fetchone()
    if row is None:
        raise RuntimeError(f"table {name} missing")
    return row[0]


def rebuild_table_with_enum(conn: sqlite3.Connection, name: str, new_name: str) -> None:
    """Rename-create-copy-drop-rename; replaces OLD_ENUM with NEW_ENUM in the DDL."""
    ddl = table_ddl(conn, name)
    if OLD_ENUM not in ddl:
        if NEW_ENUM in ddl:
            print(f"  [{name}] enum already extended; skipping rebuild")
            return
        raise RuntimeError(f"enum pattern not found in {name} DDL:\n{ddl}")
    new_ddl = ddl.replace(f"CREATE TABLE {name} ", f"CREATE TABLE {new_name} ", 1).replace(OLD_ENUM, NEW_ENUM)
    conn.execute(new_ddl + ";")
    cols = [r[1] for r in conn.execute(f"PRAGMA table_info({name});")]
    col_list = ", ".join(cols)
    conn.execute(f"INSERT INTO {new_name} ({col_list}) SELECT {col_list} FROM {name};")
    n_old = conn.execute(f"SELECT COUNT(*) FROM {name};").fetchone()[0]
    n_new = conn.execute(f"SELECT COUNT(*) FROM {new_name};").fetchone()[0]
    assert n_old == n_new, f"row-count mismatch {name}: {n_old} -> {n_new}"
    conn.execute(f"DROP TABLE {name};")
    conn.execute(f"ALTER TABLE {new_name} RENAME TO {name};")
    print(f"  [{name}] rebuilt with extended CHECK ({n_new} rows preserved)")


def probe(conn: sqlite3.Connection, label: str, fn, expect_abort: bool) -> None:
    """Run fn inside a rolled-back savepoint; record whether it raised as expected."""
    sp = f"sp_probe_{label}"
    conn.execute(f"SAVEPOINT {sp};")
    try:
        fn()
        raised = None
    except sqlite3.Error as e:
        raised = str(e)
    finally:
        conn.execute(f"ROLLBACK TO {sp};")
        conn.execute(f"RELEASE {sp};")
    if expect_abort:
        assert raised is not None, f"probe {label}: expected an error, none raised"
        print(f"  probe {label}: BLOCKED as expected -> {raised}")
    else:
        assert raised is None, f"probe {label}: unexpected error: {raised}"
        print(f"  probe {label}: executed as expected")
    return raised


def main() -> int:
    t0 = time.time()
    conn = sqlite3.connect(str(DB_PATH), timeout=60.0, isolation_level=None)
    conn.row_factory = sqlite3.Row

    print("=" * 78)
    print("ROUND 15 MIGRATION: VERIFIED_COMPUTATION claim status (R14-7 closure)")
    print("=" * 78)

    # 0. Backup (single-file consistent copy via the backup API)
    bck = sqlite3.connect(str(BACKUP_PATH))
    with bck:
        conn.backup(bck)
    bck.close()
    print(f"[0] backup written: {BACKUP_PATH.name} ({BACKUP_PATH.stat().st_size} bytes)")

    # BEFORE state
    print("[1] BEFORE:")
    for tbl in ("claims", "lemmas", "attempts", "oracle_artifacts"):
        print(f"    {tbl}: {conn.execute(f'SELECT COUNT(*) FROM {tbl};').fetchone()[0]} rows")
    r = conn.execute("SELECT claim_id, claim_status FROM claims WHERE claim_id=?;", (ROBIN_CLAIM,)).fetchone()
    print(f"    claims[{ROBIN_CLAIM}] = {r['claim_status']}")
    r = conn.execute("SELECT id, claim_status FROM lemmas WHERE id=?;", (ROBIN_LEMMA_ROW,)).fetchone()
    print(f"    lemmas[{ROBIN_LEMMA_ROW}] = {r['claim_status']}")
    n_trig = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='trigger';").fetchone()[0]
    print(f"    triggers: {n_trig}")

    # 2-4. Rebuild within one transaction
    conn.execute("PRAGMA foreign_keys = OFF;")
    conn.execute("BEGIN;")
    # DROP+RENAME dance: lemmas_view references claims, so the rename must skip
    # dependent-object resolution while the old name is briefly absent.
    conn.execute("PRAGMA legacy_alter_table = ON;")
    try:
        print("[2] rebuilding claims CHECK enum ...")
        rebuild_table_with_enum(conn, "claims", "claims_r15_new")
        print("[3] rebuilding lemmas CHECK enum ...")
        rebuild_table_with_enum(conn, "lemmas", "lemmas_r15_new")
        print("[4] recreating all triggers from schema_v12 source of truth ...")
        apply_core_schema(conn)
        n_trig2 = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='trigger';").fetchone()[0]
        print(f"    triggers now: {n_trig2}")

        # 5. Promotion (must satisfy the new guard: certified attempt present, no REFUTED)
        now = time.time()
        conn.execute("UPDATE claims SET claim_status='VERIFIED_COMPUTATION', updated_at=? WHERE claim_id=?;", (now, ROBIN_CLAIM))
        conn.execute("UPDATE lemmas SET claim_status='VERIFIED_COMPUTATION', updated_at=? WHERE id=?;", (now, ROBIN_LEMMA_ROW))
        print(f"[5] promoted {ROBIN_CLAIM} + lemmas[{ROBIN_LEMMA_ROW}] to VERIFIED_COMPUTATION")

        # 6. Guard probes (rolled back)
        print("[6] guard probes (rolled back):")
        sp = "sp_full_probe"
        conn.execute(f"SAVEPOINT {sp};")
        try:
            probe(conn, "direct_insert", lambda: conn.execute(
                "INSERT INTO claims (claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at) "
                "VALUES ('TEST_VC_DIRECT_INSERT', 'x', 'thash_vc_direct', 'STANDARD', 'VERIFIED_COMPUTATION', 0, 0);"
            ), expect_abort=True)
            conn.execute("INSERT INTO claims (claim_id, canonical_statement, text_hash, convention_id, claim_status, created_at, updated_at) "
                         "VALUES ('TEST_VC_TMP', 'temp', 'thash_vc_tmp', 'STANDARD', 'OPEN', 0, 0);")
            probe(conn, "promote_without_attempt", lambda: conn.execute(
                "UPDATE claims SET claim_status='VERIFIED_COMPUTATION' WHERE claim_id='TEST_VC_TMP';"
            ), expect_abort=True)
            probe(conn, "bogus_enum_value", lambda: conn.execute(
                "UPDATE claims SET claim_status='BOGUS_STATUS' WHERE claim_id='TEST_VC_TMP';"
            ), expect_abort=True)
            conn.execute(
                "INSERT INTO oracle_artifacts (artifact_hash, claim_id, convention_id, verification_scope, "
                "engine_1_name, engine_1_family, engine_1_role, engine_1_verdict, "
                "engine_2_name, engine_2_family, engine_2_role, engine_2_verdict, input_payload, output_payload, created_at) "
                "VALUES ('art_vc_probe_pass', 'TEST_VC_TMP', 'STANDARD', 'EXACT_ARITHMETIC', "
                "'FLINT_ARB', 'FLINT_ARB_C', 'CERTIFYING', 'PASS', 'MPMATH', 'MPMATH_PYTHON', 'NUMERICAL_CROSSCHECK', 'PASS', '{}', '{}', 0);"
            )
            conn.execute(
                "INSERT INTO attempts (attempt_id, claim_id, run_id, round_idx, attempt_status, verification_scope, "
                "oracle_artifact_hash, lean4_proof_hash, refutation_reason, refutation_kind, derivation_text, timestamp) "
                "VALUES ('ATT_VC_PROBE', 'TEST_VC_TMP', 'run', 1, 'ORACLE_VERIFIED', 'EXACT_ARITHMETIC', 'art_vc_probe_pass', NULL, NULL, NULL, 'd', 0);"
            )
            # Success case: promotion must persist inside the outer savepoint so the
            # refute probe below sees a VERIFIED_COMPUTATION claim.
            conn.execute("UPDATE claims SET claim_status='VERIFIED_COMPUTATION' WHERE claim_id='TEST_VC_TMP';")
            st = conn.execute("SELECT claim_status FROM claims WHERE claim_id='TEST_VC_TMP';").fetchone()[0]
            assert st == "VERIFIED_COMPUTATION"
            print("  probe promote_with_certified_attempt: executed as expected (status now VERIFIED_COMPUTATION)")
            conn.execute(
                "INSERT INTO oracle_artifacts (artifact_hash, claim_id, convention_id, verification_scope, "
                "engine_1_name, engine_1_family, engine_1_role, engine_1_verdict, "
                "engine_2_name, engine_2_family, engine_2_role, engine_2_verdict, input_payload, output_payload, created_at) "
                "VALUES ('art_vc_probe_fail', 'TEST_VC_TMP', 'STANDARD', 'EXACT_ARITHMETIC', "
                "'FLINT_ARB', 'FLINT_ARB_C', 'CERTIFYING', 'FAIL', 'MPMATH', 'MPMATH_PYTHON', 'NUMERICAL_CROSSCHECK', 'FAIL', '{}', '{}', 0);"
            )
            probe(conn, "refuted_against_verified_computation", lambda: conn.execute(
                "INSERT INTO attempts (attempt_id, claim_id, run_id, round_idx, attempt_status, verification_scope, "
                "oracle_artifact_hash, lean4_proof_hash, refutation_reason, refutation_kind, derivation_text, timestamp) "
                "VALUES ('ATT_VC_PROBE_REFUTE', 'TEST_VC_TMP', 'run', 1, 'REFUTED', 'EXACT_ARITHMETIC', 'art_vc_probe_fail', NULL, 'r', 'COUNTEREXAMPLE_WITNESS', 'd', 0);"
            ), expect_abort=True)
        finally:
            conn.execute(f"ROLLBACK TO {sp};")
            conn.execute(f"RELEASE {sp};")

        # 7. Integrity
        fk = conn.execute("PRAGMA foreign_key_check;").fetchall()
        print(f"[7] foreign_key_check: {len(fk)} violations")
        assert len(fk) == 0
        ic = conn.execute("PRAGMA integrity_check;").fetchone()[0]
        print(f"    integrity_check: {ic}")
        assert ic == "ok"

        conn.execute("COMMIT;")
    except Exception:
        conn.execute("ROLLBACK;")
        raise
    finally:
        conn.execute("PRAGMA legacy_alter_table = OFF;")
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")

    # AFTER state
    print("[8] AFTER:")
    r = conn.execute("SELECT claim_id, claim_status FROM claims WHERE claim_id=?;", (ROBIN_CLAIM,)).fetchone()
    print(f"    claims[{ROBIN_CLAIM}] = {r['claim_status']}")
    r = conn.execute("SELECT id, claim_status FROM lemmas WHERE id=?;", (ROBIN_LEMMA_ROW,)).fetchone()
    print(f"    lemmas[{ROBIN_LEMMA_ROW}] = {r['claim_status']}")
    for tbl in ("claims", "lemmas", "attempts", "oracle_artifacts", "claim_citations"):
        print(f"    {tbl}: {conn.execute(f'SELECT COUNT(*) FROM {tbl};').fetchone()[0]} rows")
    print("    claims status distribution:")
    for row in conn.execute("SELECT claim_status, COUNT(*) c FROM claims GROUP BY claim_status ORDER BY claim_status;"):
        print(f"      {row['claim_status']}: {row['c']}")
    print("    trigger inventory:")
    for row in conn.execute("SELECT name FROM sqlite_master WHERE type='trigger' ORDER BY name;"):
        print(f"      {row['name']}")

    print("[9] raw DDL evidence:")
    print("    claims CHECK line:")
    for line in table_ddl(conn, "claims").splitlines():
        if "claim_status" in line:
            print("      " + line.strip())
    print("    lemmas CHECK line:")
    for line in table_ddl(conn, "lemmas").splitlines():
        if "claim_status" in line:
            print("      " + line.strip())
    print("    new trigger DDLs (live):")
    for name in ("trg_prevent_verified_computation_claim_insert", "trg_prevent_verified_computation_without_certified_attempt"):
        ddl = conn.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND name=?;", (name,)).fetchone()[0]
        print(f"      --- {name} ---")
        for line in ddl.splitlines():
            print("      " + line.strip())

    conn.close()
    print(f"[10] migration complete in {time.time() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
