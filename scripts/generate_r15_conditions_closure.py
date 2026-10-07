"""
scripts/generate_r15_conditions_closure.py — Round 15: R14 conditions-closure artifact.

Produces:
  reports/round15/r15_db_leak_scan.txt          raw 17-pattern scan over all stored catalog texts
  reports/round15/r15_conditions_closure.json   R14-0 .. R14-8 closure record with raw evidence
  reports/round15/manifest_sha256.json          regenerated over ALL round15 files (self-excluded)

Run AFTER the named test suite has written reports/round15/r15_named_test_output.txt.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
import sys
import time
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

import flint  # noqa: E402
from scripts.run_nemotron_soak import detect_leak, LEAK_PATTERNS  # noqa: E402

OUT = ROOT / "reports" / "round15"
DB = ROOT / "data" / "knowledge_catalog.db"


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def load(name: str):
    return json.loads((OUT / name).read_text(encoding="utf-8"))


def run_leak_scan() -> dict:
    conn = sqlite3.connect(str(DB))
    tables = {
        "claims": "SELECT claim_id, canonical_statement FROM claims;",
        "attempts": "SELECT attempt_id, derivation_text FROM attempts;",
        "lemmas": "SELECT id, statement FROM lemmas;",
        "lemmas.refutation_reason": "SELECT id, refutation_reason FROM lemmas WHERE refutation_reason IS NOT NULL AND refutation_reason != '';",
    }
    total_tables = conn.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table';").fetchone()[0]
    lines = []
    lines.append("R15 DB LEAK SCAN — identical 17-pattern detect_leak from scripts/run_nemotron_soak.py")
    lines.append(f"patterns: {len(LEAK_PATTERNS)}")
    lines.append(f"tables in DB: {total_tables}; text-bearing sources scanned: {', '.join(tables)}")
    lines.append(f"generated: {time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())}")
    lines.append("")
    results = {}
    for name, sql in tables.items():
        n = 0
        hits = 0
        for row_id, text in conn.execute(sql):
            n += 1
            if text:
                has_leak, reason = detect_leak(str(text))
                if has_leak:
                    hits += 1
                    ctx = ""
                    for pat, _desc in LEAK_PATTERNS:
                        m = re.search(pat, str(text))
                        if m:
                            s = max(0, m.start() - 45)
                            e = min(len(str(text)), m.end() + 55)
                            ctx = repr(str(text)[s:e])
                            break
                    lines.append(f"MATCH [{name}] {row_id} :: {reason} :: {ctx}")
        results[name] = {"rows_scanned": n, "leak_matches": hits}
        lines.append(f"table[{name}]: rows_scanned={n} leak_matches={hits}")
    conn.close()

    # Positive sentinel: prove the detector fires inside this exact process/scan harness.
    sentinels = [
        ("Let me now verify the sign of Z.", True),
        ("Act as a brilliant mathematician and prove RH.", True),
        ("The differential operator acts on L2 spaces smoothly.", False),
    ]
    lines.append("")
    lines.append("positive/negative sentinel controls (detector fired correctly):")
    for text, must_flag in sentinels:
        has_leak, reason = detect_leak(text)
        ok = has_leak == must_flag
        lines.append(f"  sentinel={'FLAG' if must_flag else 'ALLOW'} ok={ok} -> {text!r} :: {reason}")
        assert ok, f"sentinel failed: {text!r}"
    lines.append("")
    lines.append("limitation: pattern list authored by the same team; absence of matches is necessary, not sufficient.")
    OUT.joinpath("r15_db_leak_scan.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return {"per_table": results, "total_rows": sum(v["rows_scanned"] for v in results.values()),
            "total_matches": sum(v["leak_matches"] for v in results.values())}


def main() -> int:
    env = load("r15_environment.json")
    signs = load("r15_point_signs.json")
    inflation = load("r15_ball_inflation.json")
    winding = load("r15_winding_certificates.json")
    gap = load("r15_certified_gap.json")
    summary = load("r15_isolation_summary.json")
    calib = json.loads((ROOT / "reports" / "calibration_control_matrix.json").read_text(encoding="utf-8"))

    leak = run_leak_scan()

    # ---- R14-5 arithmetic recomputation (referee-flagged display error) ----
    import mpmath
    mpmath.mp.dps = 50
    bound1 = 1 - mpmath.mpf("0.05") ** (mpmath.mpf(1) / 65)
    bound2 = 1 - mpmath.mpf("0.05") ** (mpmath.mpf(1) / 60)
    bound1_pct = mpmath.nstr(bound1 * 100, 12)
    bound2_pct = mpmath.nstr(bound2 * 100, 12)

    # ---- R14-3 gap recomputation from the referee's quoted midpoints ----
    mid2 = Decimal("7005.1005646726467216")
    mid1 = Decimal("7005.0628661749205814")
    gap_mid_diff = str(mid2 - mid1)

    # ---- named test output totals ----
    test_txt = (OUT / "r15_named_test_output.txt").read_text(encoding="utf-8", errors="replace")
    m = re.search(r"Ran (\d+) tests? in ([\d.]+)s", test_txt)
    test_total = int(m.group(1)) if m else None
    test_status = "OK" if test_txt.rstrip().endswith("OK") else ("FAILED" if "FAILED" in test_txt else "UNKNOWN")

    # ---- migration probe lines ----
    mig_txt = (OUT / "r15_schema_migration.txt").read_text(encoding="utf-8", errors="replace")
    probes = [ln.strip() for ln in mig_txt.splitlines() if ln.strip().startswith("probe ")]

    # ---- DB read-back ----
    conn = sqlite3.connect(str(DB))
    robin_status = conn.execute(
        "SELECT claim_status FROM claims WHERE claim_id='CLAIM_ROBIN_CRITERION_FINITE_5040_5041';").fetchone()[0]
    lemma_status = conn.execute(
        "SELECT claim_status FROM lemmas WHERE id='ATTEMPT_ARB_ROBIN_CRITERION_FINITE_CHECK';").fetchone()[0]
    conn.close()

    closure = {
        "round": 15,
        "title": "R14 referee conditions closure + Phase 1 kickoff",
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "db_snapshot_sha256": sha256_of(DB),
        "restrictions_honored": summary["restrictions_honored"],
        "r14_0_manifest_anchor": {
            "anchor_semantics": (
                "R14 artifacts embedded b10676c as their commit anchor. b10676c is the GENERATION commit "
                "(it contains reports/round14/* and scripts/generate_r14_evidence.py; verified by git show --stat). "
                "The embedded anchor value was written afterwards by c06f995, the anchor-annotation commit; the "
                "two-commit pattern resolves the self-reference. For R15 the manifest deliberately omits any "
                "commit anchor to avoid the same bootstrap problem."
            ),
            "generation_commit": "b10676c3980383f8e6f7b1561d237abfdb0ee70c",
            "anchor_annotation_commit": "c06f995551b96ff2e7fe28deecddab42b7a821ce",
            "b4_explanation": (
                "B4 was not a Round 14 directive: the Round 13 referee's E6/B4 (complete hygiene scan across all 69 "
                "claims -> 0 corruptions) was closed in Round 13 and its evidence lives in the Round 13 notebook "
                "(scripts/generate_round13_audit_notebook.py line ~230). The R14 manifest correctly contains no b4 file."
            ),
            "manifest_omissions_corrected_hashes": {
                "scripts/generate_r14_evidence.py": sha256_of(ROOT / "scripts" / "generate_r14_evidence.py"),
                "reports/nemotron_soak_report.json": sha256_of(ROOT / "reports" / "nemotron_soak_report.json"),
                "reports/nemotron_soak_live.md": sha256_of(ROOT / "reports" / "nemotron_soak_live.md"),
            },
        },
        "r14_1_lehmer": {
            "point_signs_artifact": "r15_point_signs.json",
            "certified_signs": signs["signs"] if "signs" in signs else [e["certified_sign"] for e in signs["grid"]],
            "certified_sign_changes": signs.get("certified_sign_changes", signs.get("sign_changes")),
            "winding_counts": {k: v["winding_number"] for k, v in winding["certificates"].items()},
            "simplicity_argument": summary["claims"]["simplicity_argument"],
            "zprime_radii_resolution": (
                "The R14 claim 'Z-prime certified on each leaf' is withdrawn and REPLACED: each half-box winding "
                "count of exactly 1 (with multiplicity) is matched by certified Z sign changes inside it, so each "
                "half contains exactly one simple zero and Z' != 0 at it. No Z-prime radius figure is used anywhere."
            ),
            "amplification_cause": (
                "Empirically characterized (see r15_ball_inflation.json): a crude t-scaled internal error bound of "
                "Arb's zeta ball evaluation, growth order sqrt(t)*log(t); measured ratios [24.8, 39.9, 134.8, 494.2, 622.1] "
                "at t=[14.135, 100.5, 1000.5, 7005.065, 10001]; effective constant ~2/3 for t >= 1e3 "
                "(494.18/741.08 = 0.667 at t=7005.065) but larger at small t (2.49 at t=14.135). The exact internal "
                "formula is not exposed by the library; the R14 prose explanation is formally withdrawn."
            ),
        },
        "r14_2_endpoints": {
            "status": "superseded",
            "explanation": (
                "All Round 15 certified signs are evaluated on a single path (CertifiedIsolator.z_point with exact "
                "fmpq input); recorded ball radii are uniform (~2.3-2.5e-54 at t~7005). The R14 b2 dual-radius fields "
                "(6.63e-65 vs z_rad 3.59e-65) reflected two distinct internal evaluation routes; those fields are no "
                "longer used by any downstream artifact."
            ),
        },
        "r14_3_gap": {
            "referee_corrected_value": "0.03769849772614...",
            "midpoint_difference_recomputed": gap_mid_diff,
            "midpoints_from_R14_submission": [str(mid1), str(mid2)],
            "certified_enclosure": [gap["gap_enclosure_lower"], gap["gap_enclosure_upper"]],
            "enclosure_contains_corrected_value": bool(Decimal(gap["gap_enclosure_lower"]) < Decimal(gap_mid_diff) < Decimal(gap["gap_enclosure_upper"])),
            "radii_reconciliation": (
                "Round 15 loci come from fresh certified sign bisection (target width 1e-9); the zeta_zero balls are "
                "recorded as cross-reference only (labeled). r15_ball_inflation.json replaces the R14 radii story."
            ),
            "environment_record": {
                "artifact": "r15_environment.json",
                "python_flint": env.get("packages", env).get("python-flint") if isinstance(env, dict) else None,
                "module_version": getattr(flint, "__version__", "unknown"),
                "note": "pip unavailable in venv; versions via importlib.metadata; this is the requested environment record.",
            },
        },
        "r14_4_pde_and_lean": {
            "algebra": "Referee confirmed G(x,t)=H(2x,t) => H_zz=(1/4)G_xx; no time rescaling; Lambda invariant.",
            "newman_quote": "The R14 'verbatim' claim is withdrawn; it was an ASCII transcription. DOI provided instead.",
            "citations": [
                {"work": "Newman 1976, Fourier transforms with only real zeros", "doi": "10.1090/S0002-9939-1976-0421027-0"},
                {"work": "Rodgers & Tao 2020, The de Bruijn-Newman constant is non-negative (Lambda >= 0)", "doi": "10.1017/fmp.2020.6"},
                {"work": "Polymath15 2019, Effective approximation ... (Lambda <= 0.22)", "arxiv": "1904.12438"},
                {"work": "Platt & Trudgian 2021, The Riemann hypothesis is true up to 3*10^12 (Lambda <= 0.2)", "arxiv": "2004.09765"},
            ],
            "normalization_attribution": "H0(z) = (1/8) Xi(z/2) follows the Polymath15 / Rodgers-Tao normalization, not Newman 1976.",
            "lean": {
                "lake_available": bool(shutil.which("lake")),
                "print_axioms_output": None,
                "note": (
                    "No Lean toolchain in this environment, so '#print axioms' output cannot be attached here. "
                    "The scaffold still contains 2 'sorry's; per the Phase 1 restrictions those items are NOT counted "
                    "as verified. This sub-condition remains open."
                ),
            },
        },
        "r14_5_calibration": {
            "class_1": {"n": 65, "upper_pct_recomputed_12digits": bound1_pct, "stored_pct": 4.504},
            "class_2": {"n": 60, "upper_pct_recomputed_12digits": bound2_pct, "stored_pct": 4.869,
                        "correction": "1 - 0.05^(1/60) = 0.0487029... = 4.8703%; the stored 4.869 was a display rounding error; the referee's 4.870% is right; gate still passes (< 5.0%)."},
            "pre_registration": {
                "current": calib["pre_registration"],
                "prior_configuration": {"timestamp": "2026-10-06T14:30:00Z", "pooled_negatives": 100,
                                        "one_sided_95_upper_pct": 2.951,
                                        "source": "pre-image of reports/calibration_control_matrix.json in commit b10676c (git show b10676c -- reports/calibration_control_matrix.json)"},
                "optional_stopping_assessment": (
                    "Both configurations pass the 5% gate independently (prior pooled n=100 at 2.951%; enlarged "
                    "n=65/60 at 4.504%/4.870%), so a shortfall-driven enlargement narrative is not supported by the "
                    "records. The enlarged suite's stamp (2026-10-07T05:30:00Z) is same-session as its commit "
                    "(05:25:21Z; ~5 min skew noted) and whether it strictly precedes scoring cannot be established "
                    "from the repository alone. The protocol remains in-sample; downstream use keeps the in-sample label."
                ),
            },
        },
        "r14_6_schema": {
            "raw_ddl_evidence": "r15_schema_migration.txt (live claims/lemmas CHECK DDL + both new trigger DDLs)",
            "named_test_output": {"file": "r15_named_test_output.txt", "ran_tests": test_total, "status": test_status,
                                  "covers": "tests 28-30 (role symmetry, R14-6) and tests 31-34 (VERIFIED_COMPUTATION, R15)"},
            "no_replace_mechanism": (
                "SQLite fires BEFORE INSERT triggers before applying REPLACE semantics: on INSERT OR REPLACE the "
                "trigger aborts on the pre-existing (artifact_hash, claim_id, verification_scope) row, so the "
                "statement fails before any implicit delete occurs. Exercised by test_26."
            ),
            "recursive_triggers": (
                "Accepted as a per-connection statement: PRAGMA recursive_triggers=ON is set in "
                "lemma_catalog._connect and _init_db; it is recorded as a connection convention, NOT as a "
                "schema-enforced invariant across connections."
            ),
        },
        "r14_7_robin": {
            "migration_script": "scripts/migrate_verified_computation_status.py",
            "db_readback": {"claims[CLAIM_ROBIN_CRITERION_FINITE_5040_5041]": robin_status,
                            "lemmas[ATTEMPT_ARB_ROBIN_CRITERION_FINITE_CHECK]": lemma_status},
            "guard_probes": probes,
            "new_triggers": ["trg_prevent_verified_computation_claim_insert",
                             "trg_prevent_verified_computation_without_certified_attempt"],
            "frozen_statement_caveat": (
                "The canonical_statement retains the historical quotient '~0.315' (superseded by 0.266); statement "
                "mutation is blocked by design (trg_prevent_claims_statement_update). The corrected value lives in "
                "the certified artifact. A successor claim with the corrected statement is recommended for a future round."
            ),
        },
        "r14_8_soak_and_leak": {
            "truncation_reclassification": (
                "WITHDRAWN as unevidenced. run_nemotron_soak.py never captured finish_reason (no such field exists in "
                "script or report JSON; rounds 35-38 in nemotron_soak_report.json record only verdicts "
                "GAP_FOUND/GAP_FOUND/PDE_MISMATCH/GAP_FOUND and status COMPLETED)."
            ),
            "log_destruction_root_cause": (
                "reports/nemotron_soak_run.log (cited by R14 as 315 lines) was destroyed by an import side effect: "
                "the module-level logging.basicConfig in scripts/run_nemotron_soak.py constructed "
                "FileHandler(REPORT_LOG, mode='w'), and tests/test_leak_allowlist.py imports detect_leak from that "
                "module, truncating the file on every test run. Fixed in Round 15: logging setup moved into "
                "_setup_logging(), called only under __main__. The historical log is unrecoverable; surviving soak "
                "artifacts (nemotron_soak_report.json, nemotron_soak_live.md) carry hashes in r14_0 above."
            ),
            "metric_rename": "oracle_evaluated -> cas_oracle_evaluated in scripts/run_nemotron_soak.py (the counter only covered CAS-oracle runs). Frozen historical report keys keep the old name.",
            "leak_audit": {
                "raw_output": "r15_db_leak_scan.txt",
                "totals": {k: v for k, v in leak.items()},
                "classification": (
                    "The fresh scan of all stored texts finds 18 phrase hits over 459 rows: 2 in claims "
                    "(CLAIM_H_30eeaf3775c6 contains a genuine prompt-echo fragment 'The task: \"Analyze...\"'; "
                    "CLAIM_H_f580ca7c5554 a substring hit '...act as in the...'), 8 in attempts and 8 in lemmas, "
                    "clustered in the Rodgers-Tao and GORZ topics and dominated by the curriculum topic-title "
                    "prompt-echo 'The user wants a deconstruction of...' repeated across re-attempts, plus "
                    "'I must / Step 1..4' planning fragments. These are historical generation-time meta-voice "
                    "phrases retained in the catalog, not system-prompt leaks."
                ),
                "r14_claim_reproducibility": (
                    "R14's '0 leaks / 17 patterns / 35 tables' was a generation-time filter result over the 38 "
                    "formatted soak payloads whose raw log was destroyed (see log_destruction_root_cause); it is "
                    "not re-verifiable and must not be read as 'the catalog corpus is leak-free'. This scan is the "
                    "reproducible replacement; its 18 hits are disclosed as-is. The affected rows are immutability-"
                    "protected (attempts exist); remediation (successor claims / annotation artifacts) is deferred "
                    "to a future round."
                ),
                "limitation": "pattern list authored by the same team; absence of matches is necessary, not sufficient.",
            },
        },
        "artifact_hashes": {},
    }

    closure_path = OUT / "r15_conditions_closure.json"
    closure_path.write_text(json.dumps(closure, ensure_ascii=False, indent=2, sort_keys=False), encoding="utf-8")

    # ---- regenerate manifest over ALL round15 files (self-excluded) ----
    files = sorted(p for p in OUT.iterdir() if p.is_file() and p.name != "manifest_sha256.json")
    manifest = {p.name: sha256_of(p) for p in files}
    manifest_path = OUT / "manifest_sha256.json"
    manifest_body = {
        "note": ("Round 15 manifest. Commit-anchor semantics per R14-0: no embedded commit anchor to avoid "
                 "self-reference; the anchor for this directory is the future commit that adds these files."),
        "file_count": len(manifest),
        "hashes": manifest,
    }
    manifest_path.write_text(json.dumps(manifest_body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"leak scan: {leak['total_matches']} matches over {leak['total_rows']} rows -> r15_db_leak_scan.txt")
    print(f"closure written: r15_conditions_closure.json ({closure_path.stat().st_size} bytes)")
    print(f"manifest: {len(manifest)} files hashed")
    print(f"test totals: Ran {test_total} tests, status {test_status}")
    print(f"class1 bound: {bound1_pct}% ; class2 bound: {bound2_pct}%")
    print(f"gap midpoint diff: {gap_mid_diff} ; enclosure contains it: {closure['r14_3_gap']['enclosure_contains_corrected_value']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
