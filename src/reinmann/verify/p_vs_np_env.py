"""
src/reinmann/verify/p_vs_np_env.py — P vs NP Research Environment Diagnostics ("Doctor")

Verifies every required layer of the P vs NP & Computational Complexity environment:
  1. Python runtime & core/verify packages (sympy, mpmath, flint, numpy, networkx, pydantic, yaml, pytest)
  2. P vs NP solver stack (z3-solver, python-sat/Cadical195, scipy/HiGHS, galois, numba) + live micro-checks
  3. Lean 4.34.1 + Mathlib4 cache & real kernel compilation of proofs/lean/PvsNP.lean
  4. OpenRouter zero-cost lock (`:free` allowlist + optional live API availability check)
  5. ComplexityBarrierGate & NC-17..NC-22 negative controls defense matrix (8/8)
  6. PvsNPKnowledgeBase (JSON) & SQLite catalogs (knowledge_catalog.db, open_gaps.db)
  7. Workspace advisories (large legacy dynamic conjectures, roles.yaml default slot)
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import os
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any, Optional


def _root_dir() -> Path:
    return Path(__file__).resolve().parents[3]


def _check_module(mod_name: str) -> dict[str, Any]:
    spec = importlib.util.find_spec(mod_name)
    if spec is None:
        return {"ok": False, "version": None, "error": "not installed"}
    try:
        mod = importlib.import_module(mod_name)
        ver = getattr(mod, "__version__", None)
        if ver is None and mod_name == "z3":
            ver = mod.get_version_string()
        return {"ok": True, "version": str(ver or "?")}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "version": None, "error": f"{type(exc).__name__}: {exc}"}


def run_pvsnp_env_doctor(
    *,
    skip_network: bool = False,
    root: Optional[Path] = None,
) -> dict[str, Any]:
    """Runs full diagnostic checks for the P vs NP research environment."""
    repo = Path(root) if root is not None else _root_dir()
    try:
        from dotenv import load_dotenv
        load_dotenv(repo / ".env")
    except ImportError:
        pass

    critical_failures: list[str] = []
    advisories: list[str] = []

    # 1. Core & Verify Python packages
    core_pkgs = {}
    for pkg in ("sympy", "mpmath", "flint", "numpy", "networkx", "pydantic", "yaml", "pytest"):
        info = _check_module(pkg)
        core_pkgs[pkg] = info
        if not info["ok"]:
            critical_failures.append(f"core_pkg:{pkg}")

    # 2. P vs NP Solver stack + live micro checks
    solver_pkgs = {}
    for pkg in ("z3", "pysat", "scipy", "galois", "numba"):
        info = _check_module(pkg)
        solver_pkgs[pkg] = info
        if not info["ok"]:
            critical_failures.append(f"solver_pkg:{pkg}")

    solver_micro: dict[str, Any] = {}
    try:
        import numpy as np
        import galois
        import z3
        from pysat.solvers import Cadical195
        from scipy.optimize import linprog

        s = z3.Solver()
        x = z3.Int("x")
        s.add(x * x == 16, x > 0)
        z3_ok = (s.check() == z3.sat and s.model()[x].as_long() == 4)

        with Cadical195(bootstrap_with=[[1, 2], [-1], [-2]], with_proof=True) as sat:
            sat_res = sat.solve()
            proof = sat.get_proof() or []
        pysat_ok = (not sat_res) and (len(proof) > 0)

        lp = linprog([1.0], A_ub=[[-1.0]], b_ub=[-2.0], method="highs")
        scipy_ok = bool(lp.success and abs(float(lp.fun) - 2.0) < 1e-9)

        GF2 = galois.GF(2)
        gf_rank = int(np.linalg.matrix_rank(GF2([[1, 1], [1, 0]])))
        galois_ok = (gf_rank == 2)

        solver_micro = {
            "z3_ok": z3_ok,
            "pysat_cadical195_drat_ok": pysat_ok,
            "scipy_highs_lp_ok": scipy_ok,
            "galois_gf2_rank_ok": galois_ok,
        }
        if not all(solver_micro.values()):
            critical_failures.append("solver_micro_checks")
    except Exception as exc:  # noqa: BLE001
        solver_micro = {"error": f"{type(exc).__name__}: {exc}"}
        critical_failures.append("solver_micro_checks")

    # 3. Lean 4 + Mathlib4 + proofs/lean/PvsNP.lean kernel compilation
    from reinmann.experiments.p_vs_np_workbench import _resolve_lean_binary, verify_lean_file_kernel

    lean_bin = _resolve_lean_binary()
    mathlib_dir = Path(os.environ.get("MATHLIB_DIR", r"F:\mathlib4"))
    pvsnp_lean = repo / "proofs" / "lean" / "PvsNP.lean"
    lean_info: dict[str, Any] = {
        "lean_binary": str(lean_bin) if lean_bin else None,
        "mathlib_dir_exists": mathlib_dir.is_dir(),
        "pvsnp_lean_exists": pvsnp_lean.exists(),
        "kernel_verified": False,
        "exit_code": -1,
    }
    if lean_bin is None or not pvsnp_lean.exists():
        critical_failures.append("lean4_or_PvsNP_lean_missing")
    else:
        try:
            k_cert = verify_lean_file_kernel(pvsnp_lean)
            lean_info.update({
                "lean_version": k_cert.lean_version,
                "kernel_verified": k_cert.kernel_verified,
                "exit_code": k_cert.exit_code,
                "contains_sorry": k_cert.contains_sorry,
                "source_sha256": k_cert.source_sha256[:16],
                "elapsed_ms": k_cert.elapsed_ms,
                "output": k_cert.output,
            })
            if not k_cert.kernel_verified:
                critical_failures.append("lean4_pvsnp_kernel_failed")
        except Exception as exc:  # noqa: BLE001
            lean_info["error"] = f"{type(exc).__name__}: {exc}"
            critical_failures.append("lean4_pvsnp_kernel_failed")
    if not lean_info["mathlib_dir_exists"]:
        advisories.append("MATHLIB_DIR (F:\\mathlib4) not found; Mathlib-based Lean imports will be unavailable.")

    # 4. OpenRouter zero-cost guard & optional live model list check
    from reinmann.llm.providers.openrouter import OpenRouterModel, is_free_openrouter_model
    from reinmann.llm.registry import Registry

    paid_blocked = False
    try:
        OpenRouterModel(model_id="openai/gpt-4o")
    except ValueError:
        paid_blocked = True

    reg = Registry()
    active_or = [
        s for s in reg.active_slots()
        if str(s.get("provider", "")).lower() in ("openrouter", "open_router")
    ]
    all_active_free = bool(active_or) and all(
        is_free_openrouter_model(str(s.get("served_name") or "")) for s in active_or
    )
    has_or_key = bool(os.environ.get("OPENROUTER_API_KEY"))
    has_nv_key = bool(os.environ.get("NVIDIA_API_KEY"))

    or_info: dict[str, Any] = {
        "paid_model_blocked_in_code": paid_blocked,
        "active_openrouter_slots": len(active_or),
        "all_active_openrouter_slots_free": all_active_free,
        "openrouter_api_key_set": has_or_key,
        "nvidia_api_key_set": has_nv_key,
        "network_checked": not skip_network,
        "slot_availability": {},
    }
    if not (paid_blocked and all_active_free):
        critical_failures.append("openrouter_free_guard")

    if not skip_network:
        if not has_or_key:
            critical_failures.append("openrouter_api_key_missing")
        else:
            try:
                first_slot = active_or[0]["id"]
                m0 = reg._create_from_slot(first_slot)
                client = m0._get_client()
                model_ids = {m.id for m in client.models.list().data}
                avail_map = {}
                for s in active_or:
                    sn = str(s.get("served_name") or "")
                    avail_map[s["id"]] = (sn == "openrouter/free" or sn in model_ids)
                or_info["slot_availability"] = avail_map
                or_info["total_catalog_models"] = len(model_ids)
                or_info["live_free_models_count"] = sum(1 for mid in model_ids if mid.endswith(":free"))
                if not any(avail_map.values()):
                    critical_failures.append("openrouter_no_free_slot_available")
            except Exception as exc:  # noqa: BLE001
                or_info["network_error"] = f"{type(exc).__name__}: {exc}"
                critical_failures.append("openrouter_network_check")

    # 5. ComplexityBarrierGate + NC-17..NC-22 defense matrix
    from reinmann.experiments.p_vs_np_barriers import PvsNPNegativeControlsSuite
    from reinmann.gate.complexity_barrier_gate import ComplexityBarrierGate
    from reinmann.verify.certificate import verify_certificate_integrity

    barrier_cert = ComplexityBarrierGate.generate_barrier_gate_certificate(n_vars=4)
    barrier_valid, barrier_reason = verify_certificate_integrity(barrier_cert)
    nc_report = PvsNPNegativeControlsSuite().run_all_negative_controls()
    gate_info = {
        "barrier_certificate_valid": barrier_valid,
        "barrier_certificate_reason": barrier_reason,
        "nc_passed": nc_report["passed_rejections"],
        "nc_total": nc_report["total_negative_controls"],
        "all_defenses_intact": nc_report["all_defenses_intact"],
        "is_sufficient_for_p_neq_np": False,
    }
    if not (barrier_valid and nc_report["all_defenses_intact"]):
        critical_failures.append("barrier_gate_or_negative_controls")

    # 6. Knowledge Base & SQLite databases
    from reinmann.knowledge.p_vs_np_kb import get_p_vs_np_kb

    kb = get_p_vs_np_kb()
    kb_stats = kb.stats()
    db_info: dict[str, Any] = {"knowledge_catalog_exists": False, "open_gaps_exists": False}
    cat_db = repo / "data" / "knowledge_catalog.db"
    if cat_db.exists():
        db_info["knowledge_catalog_exists"] = True
        conn = sqlite3.connect(cat_db)
        try:
            cur = conn.cursor()
            db_info["pvsnp_claims"] = cur.execute(
                "SELECT COUNT(*) FROM claims WHERE claim_id LIKE 'PVSNP%'"
            ).fetchone()[0]
            db_info["pvsnp_verified_attempts"] = cur.execute(
                "SELECT COUNT(*) FROM attempts WHERE claim_id LIKE 'PVSNP%' AND attempt_status='ORACLE_VERIFIED'"
            ).fetchone()[0]
        finally:
            conn.close()
    gaps_db = repo / "data" / "open_gaps.db"
    if gaps_db.exists():
        db_info["open_gaps_exists"] = True
        gconn = sqlite3.connect(gaps_db)
        try:
            db_info["open_gaps_rows"] = gconn.execute("SELECT COUNT(*) FROM open_gaps").fetchone()[0]
        finally:
            gconn.close()

    # 7. Workspace advisories (non-blocking transparent telemetry)
    dyn_path = repo / "data" / "dynamic_conjectures.json"
    if dyn_path.exists():
        try:
            dyn_items = json.loads(dyn_path.read_text(encoding="utf-8"))
            oversized = []
            for item in dyn_items:
                pid = str(item.get("id", ""))
                if not pid.startswith("PVSNP"):
                    continue
                ttl = str(item.get("title", ""))
                m_q = re.search(r"Q_(\d+)", ttl)
                m_d = re.search(r"DISJ_(\d+)", ttl)
                if (m_q and int(m_q.group(1)) > 6) or (m_d and int(m_d.group(1)) > 6):
                    oversized.append(pid)
            if oversized:
                advisories.append(
                    f"data/dynamic_conjectures.json contains {len(oversized)} legacy high-dimension PVSNP seeds "
                    f"(e.g. {oversized[-1]} with dim>6) that may trigger 12s SymPy dense-matrix timeouts if run densely; "
                    f"new dynamic syntheses are capped at <=64x64."
                )
        except Exception:  # noqa: BLE001
            pass

    math_role = reg.role("R:MATHEMATICIAN")
    if math_role and not str(math_role.slot).startswith("or-"):
        advisories.append(
            f"roles.yaml R:MATHEMATICIAN primary slot is '{math_role.slot}' (NVIDIA NIM). "
            "Use `--free-openrouter-only` or set `$env:REINMANN_DEFAULT_SLOT = 'or-ernie-5.5-flash-free'` "
            "for zero-cost OpenRouter execution."
        )

    ok = len(critical_failures) == 0
    return {
        "status": "READY" if ok else "DEGRADED",
        "ok": ok,
        "python": sys.version.split()[0],
        "critical_failures": critical_failures,
        "advisories": advisories,
        "core_packages": core_pkgs,
        "solver_packages": solver_pkgs,
        "solver_micro_checks": solver_micro,
        "lean4": lean_info,
        "openrouter": or_info,
        "barrier_gate": gate_info,
        "knowledge_base": {
            "total_entries": kb_stats["total_entries"],
            "by_source": kb_stats["by_source"],
            "by_status": kb_stats["by_status"],
        },
        "databases": db_info,
    }
