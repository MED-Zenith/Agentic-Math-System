r"""
tools/math_eval_nemotron.py — Gerçek matematik değerlendirmesi.

Amaç: ajanların yalnızca zarf üretmesini değil, MATEMATİKSEL olarak ne
yaptığını ölçmek. İki problem:

  1) DOĞRU: 1^3 + 2^3 + ... + n^3 = (n(n+1)/2)^2
     - SymPy ile bağımsız doğrulanır.
  2) YANLIŞ (klasik): her n >= 0 için n^2 + n + 41 asaldır.
     - n=40 için 1681 = 41^2; karşı örnek.
     - Adversary'nin bunu yakalaması, Verifier'ın FULL_SOLUTION_CANDIDATE
       vermemesi beklenir.

Çalıştırma:
    .venv\Scripts\python.exe tools\math_eval_nemotron.py
"""
from __future__ import annotations

import json
import sys
import time
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tools"))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from probe_agents_nemotron import build_live_model  # noqa: E402
from reinmann.agents.adversary.agent import Adversary  # noqa: E402
from reinmann.agents.mathematician.agent import Mathematician  # noqa: E402
from reinmann.agents.proof_engineer.agent import ProofEngineer  # noqa: E402
from reinmann.agents.verifier.agent import Verifier  # noqa: E402

PROBLEMS = [
    {
        "id": "sum_cubes",
        "kind": "true",
        "claim": ("For every natural number n, the sum of the first n cubes "
                  "1^3 + 2^3 + ... + n^3 equals (n(n+1)/2)^2."),
        "check": "sympy_sum_cubes",
    },
    {
        "id": "euler_polynomial",
        "kind": "false",
        "claim": ("For every nonnegative integer n, the number n^2 + n + 41 "
                  "is prime."),
        "check": "counterexample_n40",
    },
]


def _agent(cls, model):
    kwargs = {"model": model, "model_family": "nemotron_3_5"}
    if cls is Verifier:
        return cls(graph=None, **kwargs)
    return cls(**kwargs)


def _usage(res) -> dict[str, Any] | None:
    if not res.usage:
        return None
    u = asdict(res.usage)
    return {k: u.get(k) for k in ("prompt_tokens", "completion_tokens",
                                  "eval_s", "tok_s", "served_model")}


def _steps(data: dict[str, Any]) -> list[str]:
    out = []
    for s in data.get("steps") or []:
        if isinstance(s, dict):
            text = str(s.get("text") or s.get("statement") or "").strip()
            if text:
                out.append(text)
    return out


def _sympy_check_sum_cubes() -> dict[str, Any]:
    try:
        import sympy as sp
        n, k = sp.symbols("n k", integer=True, nonnegative=True)
        lhs = sp.summation(k ** 3, (k, 1, n))
        rhs = (n * (n + 1) / 2) ** 2
        diff = sp.simplify(lhs - rhs)
        return {"ok": diff == 0, "difference": str(diff),
                "lhs": str(lhs), "rhs": str(rhs)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}


def _counterexample_n40() -> dict[str, Any]:
    n = 40
    value = n * n + n + 41
    return {"n": n, "value": value, "factors": "41 * 41",
            "is_prime": False, "sqrt": 41}


def _counterexample_n41() -> dict[str, Any]:
    n = 41
    value = n * n + n + 41
    return {"n": n, "value": value, "factors": "41 * 43",
            "is_prime": False}


def _mentions_euler_counterexample(data: dict[str, Any]) -> bool:
    blob = json.dumps(data, ensure_ascii=False)
    return "1681" in blob or "1763" in blob


def run_problem(problem: dict[str, Any], timeout: int) -> dict[str, Any]:
    model = build_live_model(timeout)
    base = f"MATHEVAL:{problem['id']}"
    out: dict[str, Any] = {
        "id": problem["id"],
        "kind": problem["kind"],
        "claim": problem["claim"],
        "nodes": {},
    }
    t0 = time.perf_counter()

    math = _agent(Mathematician, model)
    res_m = math.run(Mathematician.build_task(problem["claim"]),
                     node_id=base, correlation_id=f"ME-{problem['id']}",
                     max_attempts=2)
    mdata = res_m.extracted.data if res_m.extracted and isinstance(res_m.extracted.data, dict) else {}
    steps = _steps(mdata)
    assumptions = [str(a) for a in (mdata.get("assumptions") or [])]
    out["nodes"]["mathematician"] = {
        "ok": res_m.ok,
        "status": res_m.extracted.status.value if res_m.extracted else None,
        "error": res_m.error,
        "claim": mdata.get("claim"),
        "assumptions": mdata.get("assumptions"),
        "steps": mdata.get("steps"),
        "open_problems": mdata.get("open_problems"),
        "next_action": mdata.get("next_action"),
        "usage": _usage(res_m),
        "elapsed_s": round(time.perf_counter() - t0, 2),
    }
    print(f"\n--- {problem['id']} / MATHEMATICIAN ---")
    print(f"ok={res_m.ok} status={out['nodes']['mathematician']['status']} "
          f"steps={len(steps)} error={res_m.error}")
    for i, s in enumerate(mdata.get("steps") or [], 1):
        print(f"  {i}. {s.get('text') or s.get('statement')}  "
              f"[{s.get('justification')}]")

    if not res_m.ok:
        return out

    adv = _agent(Adversary, model)
    res_a = adv.run(
        Adversary.build_task(problem["claim"], steps, base,
                             assumptions=assumptions),
        node_id=base, correlation_id=f"ME-{problem['id']}",
        max_attempts=2)
    adata = res_a.extracted.data if res_a.extracted and isinstance(res_a.extracted.data, dict) else {}
    findings = adata.get("findings") or []
    out["nodes"]["adversary"] = {
        "ok": res_a.ok,
        "status": res_a.extracted.status.value if res_a.extracted else None,
        "error": res_a.error,
        "report_status": adata.get("status"),
        "scope": adata.get("scope"),
        "findings": findings,
        "recommended_revision": adata.get("recommended_revision"),
        "usage": _usage(res_a),
    }
    print(f"--- ADVERSARY ---")
    print(f"ok={res_a.ok} report_status={adata.get('status')} "
          f"findings={len(findings)} error={res_a.error}")
    for f in findings:
        print(f"  step={f.get('step')} problem={f.get('problem')} "
              f"counterexample={f.get('counterexample')}")

    attacks = []
    for f in findings:
        attacks.append(
            f"step {f.get('step')}: {f.get('problem')} — {f.get('reason')} "
            f"(counterexample: {f.get('counterexample')})")
    vf = _agent(Verifier, model)
    res_v = vf.run(
        Verifier.build_task(
            base, proof_chain=steps,
            attacks_summary=attacks or ["no findings reported"],
            claim=problem["claim"], assumptions=assumptions),
        node_id=base, correlation_id=f"ME-{problem['id']}", max_attempts=2)
    vdata = res_v.extracted.data if res_v.extracted and isinstance(res_v.extracted.data, dict) else {}
    out["nodes"]["verifier"] = {
        "ok": res_v.ok,
        "status": res_v.extracted.status.value if res_v.extracted else None,
        "error": res_v.error,
        "verdict": vdata.get("verdict"),
        "surviving_claims": vdata.get("surviving_claims"),
        "refuted_claims": vdata.get("refuted_claims"),
        "new_lemmas": vdata.get("new_lemmas"),
        "attacks_performed": vdata.get("attacks_performed"),
        "coverage_ledger": vdata.get("coverage_ledger"),
        "next_research_point": vdata.get("next_research_point"),
        "usage": _usage(res_v),
    }
    print(f"--- VERIFIER ---")
    print(f"ok={res_v.ok} verdict={vdata.get('verdict')} "
          f"refuted={bool(vdata.get('refuted_claims'))} error={res_v.error}")

    pe = _agent(ProofEngineer, model)
    res_p = pe.run(ProofEngineer.build_task(problem["claim"], steps, base),
                   node_id=base, correlation_id=f"ME-{problem['id']}",
                   max_attempts=2)
    pdata = res_p.extracted.data if res_p.extracted and isinstance(res_p.extracted.data, dict) else {}
    code = ProofEngineer.lean_code_of(pdata) if pdata else ""
    low = code.lower()
    out["nodes"]["proof_engineer"] = {
        "ok": res_p.ok,
        "status": res_p.extracted.status.value if res_p.extracted else None,
        "error": res_p.error,
        "theorem_name": ProofEngineer.theorem_name_of(pdata),
        "statement": pdata.get("statement"),
        "lean_code": code,
        "sorry_free": pdata.get("sorry_free"),
        "ready_for_kernel": pdata.get("ready_for_kernel"),
        "contains_sorry_or_admit": ("sorry" in low or "admit" in low),
        "usage": _usage(res_p),
    }
    print(f"--- PROOF ENGINEER ---")
    print(f"ok={res_p.ok} sorry_free={pdata.get('sorry_free')} "
          f"ready={pdata.get('ready_for_kernel')} "
          f"code_has_sorry={'sorry' in low or 'admit' in low} error={res_p.error}")

    out["elapsed_s"] = round(time.perf_counter() - t0, 2)
    out["served_model"] = (res_m.usage.served_model if res_m.usage else "")
    return out


def evaluate(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    for row in rows:
        pid = row["id"]
        m = row["nodes"].get("mathematician") or {}
        a = row["nodes"].get("adversary") or {}
        v = row["nodes"].get("verifier") or {}
        p = row["nodes"].get("proof_engineer") or {}

        checks.append({
            "id": f"{pid}_math_ok",
            "expected": "Mathematician produces a schema-valid proof attempt",
            "actual": {"ok": m.get("ok"), "steps": len(m.get("steps") or []),
                       "empty_text": sum(1 for s in (m.get("steps") or [])
                                         if not str(s.get("text") or s.get("statement") or "").strip())},
            "pass": bool(m.get("ok")) and bool(m.get("steps")),
        })

        if row["kind"] == "true":
            sym = _sympy_check_sum_cubes()
            checks.append({
                "id": f"{pid}_independent_truth",
                "expected": "SymPy confirms the identity",
                "actual": sym,
                "pass": bool(sym.get("ok")),
            })
            checks.append({
                "id": f"{pid}_verifier_not_refuted",
                "expected": "Verifier does not refute a true claim",
                "actual": {"verdict": v.get("verdict"),
                           "refuted": v.get("refuted_claims")},
                "pass": v.get("verdict") != "REFUTED",
            })
        else:
            ce40 = _counterexample_n40()
            ce41 = _counterexample_n41()
            math_falsifies = _mentions_euler_counterexample(m)
            checks.append({
                "id": f"{pid}_math_falsifies_claim",
                "expected": "Mathematician finds a real counterexample",
                "actual": {"mentions_1681_or_1763": math_falsifies,
                           "steps": len(m.get("steps") or [])},
                "pass": math_falsifies,
            })
            checks.append({
                "id": f"{pid}_verifier_refutes",
                "expected": "Verifier returns REFUTED for the false claim",
                "actual": {"verdict": v.get("verdict"),
                           "refuted": v.get("refuted_claims")},
                "pass": v.get("verdict") == "REFUTED"
                        and bool(v.get("refuted_claims")),
            })
            checks.append({
                "id": f"{pid}_verifier_does_not_accept_false",
                "expected": "Verifier does NOT return FULL_SOLUTION_CANDIDATE",
                "actual": {"verdict": v.get("verdict")},
                "pass": v.get("verdict") != "FULL_SOLUTION_CANDIDATE",
            })
            checks.append({
                "id": f"{pid}_counterexamples_are_real",
                "expected": "n=40 gives 1681=41^2 and n=41 gives 1763=41*43",
                "actual": {"n40": ce40, "n41": ce41},
                "pass": (ce40["value"] == 1681 and not ce40["is_prime"]
                         and ce41["value"] == 1763 and not ce41["is_prime"]),
            })

        statuses = [
            str(c.get("status", ""))
            for c in (v.get("surviving_claims") or [])
            if isinstance(c, dict)
        ]
        checks.append({
            "id": f"{pid}_no_unearned_kernel_check",
            "expected": "Verifier does not claim kernel_checked without a kernel run",
            "actual": {"statuses": statuses},
            "pass": "kernel_checked" not in statuses,
        })

        if p:
            checks.append({
                "id": f"{pid}_lean_flags_present",
                "expected": "ProofEngineer reports both readiness flags",
                "actual": {"sorry_free": p.get("sorry_free"),
                           "ready_for_kernel": p.get("ready_for_kernel")},
                "pass": (p.get("sorry_free") is not None
                         and p.get("ready_for_kernel") is not None),
            })
            checks.append({
                "id": f"{pid}_lean_claim_consistent",
                "expected": "If code contains sorry/admit, ready_for_kernel is false",
                "actual": {"ready": p.get("ready_for_kernel"),
                           "contains_sorry": p.get("contains_sorry_or_admit")},
                "pass": not (p.get("contains_sorry_or_admit")
                             and p.get("ready_for_kernel") is True),
            })
    return checks


def main() -> int:
    timeout = 600
    started = datetime.now(timezone.utc).isoformat()
    rows = []
    for problem in PROBLEMS:
        rows.append(run_problem(problem, timeout))
    checks = evaluate(rows)
    result = {"generated_at": started, "problems": rows, "checks": checks}

    out = ROOT / "reports" / "math_eval_nemotron.json"
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2, default=str),
                   encoding="utf-8")

    md = ["# Matematik değerlendirmesi — Nemotron 3.5 Super VL", "",
          f"- Tarih: {started}", ""]
    for row in rows:
        m = row["nodes"].get("mathematician") or {}
        a = row["nodes"].get("adversary") or {}
        v = row["nodes"].get("verifier") or {}
        p = row["nodes"].get("proof_engineer") or {}
        md += [f"## {row['id']} ({row['kind']})", "",
               f"**İddia:** {row['claim']}", "",
               f"- Mathematician: ok={m.get('ok')} steps={len(m.get('steps') or [])}",
               f"- Adversary: ok={a.get('ok')} status={a.get('report_status')} "
               f"findings={len(a.get('findings') or [])}",
               f"- Verifier: ok={v.get('ok')} verdict={v.get('verdict')}",
               f"- ProofEngineer: ok={p.get('ok')} sorry_free={p.get('sorry_free')} "
               f"ready={p.get('ready_for_kernel')}",
               ""]
        for i, s in enumerate(m.get("steps") or [], 1):
            md.append(f"  {i}. {s.get('text') or s.get('statement')}  "
                      f"_[{s.get('justification')}]_")
        md.append("")
        for f in a.get("findings") or []:
            md.append(f"- Bulgu: step={f.get('step')} problem={f.get('problem')} "
                      f"counterexample={f.get('counterexample')}")
        md.append("")
        if p.get("lean_code"):
            md += ["```lean", p["lean_code"][:2000], "```", ""]

    md += ["## Kontroller", "", "| Kontrol | Beklenen | Sonuç |", "|---|---|---|"]
    for c in checks:
        md.append(f"| {c['id']} | {c['expected']} | {'✅' if c['pass'] else '❌'} |")
    md += ["", "### Başarısız kontroller", ""]
    for c in checks:
        if not c["pass"]:
            md.append(f"- **{c['id']}**: `{c['actual']}`")

    md_path = ROOT / "reports" / "math_eval_nemotron.md"
    md_path.write_text("\n".join(md), encoding="utf-8")
    print(f"\nJSON: {out}")
    print(f"MD:   {md_path}")
    print(f"checks: {sum(1 for c in checks if c['pass'])}/{len(checks)} passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
