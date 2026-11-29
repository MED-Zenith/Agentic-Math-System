r"""
tools/soak_agents_nemotron.py — 3 turluk, DB'siz (in-memory) ajan soak'u.

NEDEN AYRI
    scripts/run_glm_soak.py ajanlari ATLAR: model ciktisini regex ile ayristirir,
    model kimligini sabitler ve uretim DB'sine yazar. Bu kosu ise tam olarak
    `Agent.run` yolunu kullanir; olaylari `graph.fold.Graph` ile (in-memory)
    katlar. Hicbir uretim DB'sine yazmaz.

Kullanim:
    .venv\Scripts\python.exe tools\soak_agents_nemotron.py --rounds 3
"""
from __future__ import annotations

import argparse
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

from probe_agents_nemotron import MODEL_ID, SLOT_ID, build_live_model  # noqa: E402
from reinmann.agents.adversary.agent import Adversary  # noqa: E402
from reinmann.agents.mathematician.agent import Mathematician  # noqa: E402
from reinmann.agents.proof_engineer.agent import ProofEngineer  # noqa: E402
from reinmann.agents.skeptic.agent import Skeptic  # noqa: E402
from reinmann.agents.verifier.agent import Verifier  # noqa: E402
from reinmann.graph.fold import Graph  # noqa: E402

CLAIM = ("For every natural number n, the sum of the first n odd numbers "
         "1 + 3 + ... + (2n-1) equals n^2.")


def _agent(cls, model):
    kwargs = {"model": model, "model_family": "nemotron_3_5"}
    if cls is Verifier:
        return cls(graph=None, **kwargs)
    return cls(**kwargs)


def _fold(graph: Graph, events, label: str) -> dict[str, Any]:
    before_status = dict(graph.status)
    before_dead = len(graph.dead_letters)
    for ev in events:
        graph.apply(ev.to_dict())
    new_dead = graph.dead_letters[before_dead:]
    return {
        "label": label,
        "events": len(events),
        "dead_letters": new_dead,
        "status_delta": {
            k: v for k, v in graph.status.items() if before_status.get(k) != v
        },
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--json-out", default=str(ROOT / "reports" / "agent_soak_nemotron.json"))
    ap.add_argument("--md-out", default=str(ROOT / "reports" / "agent_soak_nemotron.md"))
    args = ap.parse_args()

    model = build_live_model(args.timeout)
    graph = Graph()
    rounds: list[dict[str, Any]] = []
    started = datetime.now(timezone.utc).isoformat()

    for r in range(1, args.rounds + 1):
        print(f"\n=== TUR {r}/{args.rounds} ===")
        base = f"N:SOAK:R{r}"
        round_out: dict[str, Any] = {"round": r, "base": base, "steps": []}

        math = _agent(Mathematician, model)
        math.sync_version(base, graph.version.get(base, 0))
        res = math.run(Mathematician.build_task(CLAIM), node_id=base,
                       correlation_id=f"SOAK-{r}", max_attempts=2)
        data = res.extracted.data if res.extracted and isinstance(res.extracted.data, dict) else {}
        steps = [str(s.get("text") or s.get("statement") or "")
                 for s in (data.get("steps") or []) if isinstance(s, dict)]
        steps = [s for s in steps if s.strip()]
        round_out["steps"].append({
            "role": "R:MATHEMATICIAN", "ok": res.ok, "error": res.error,
            "status": res.extracted.status.value if res.extracted else None,
            "events": len(res.events), "usage": asdict(res.usage) if res.usage else None,
        })
        if res.events:
            round_out["steps"].append(_fold(graph, res.events, "math"))
        print(f"  math ok={res.ok} steps={len(steps)} events={len(res.events)} err={res.error}")

        if not res.ok:
            rounds.append(round_out)
            continue

        claim = str(data.get("claim") or CLAIM)
        assumptions = [str(a) for a in (data.get("assumptions") or [])]
        adv = _agent(Adversary, model)
        adv.sync_version(base, graph.version.get(base, 0))
        res_adv = adv.run(
            Adversary.build_task(claim, steps or ["(no steps)"], base,
                                 assumptions=assumptions),
            node_id=base, correlation_id=f"SOAK-{r}", max_attempts=2)
        round_out["steps"].append({
            "role": "R:ADVERSARY", "ok": res_adv.ok, "error": res_adv.error,
            "status": res_adv.extracted.status.value if res_adv.extracted else None,
            "events": len(res_adv.events),
            "usage": asdict(res_adv.usage) if res_adv.usage else None,
        })
        if res_adv.events:
            round_out["steps"].append(_fold(graph, res_adv.events, "adversary"))
        print(f"  adversary ok={res_adv.ok} events={len(res_adv.events)} err={res_adv.error}")

        sk = _agent(Skeptic, model)
        sk.sync_version(f"H:SOAK:R{r}", graph.version.get(f"H:SOAK:R{r}", 0))
        res_sk = sk.run(Skeptic.build_task(f"H:SOAK:R{r}", claim, ["n is a natural number"]),
                        node_id=f"H:SOAK:R{r}", correlation_id=f"SOAK-{r}", max_attempts=2)
        round_out["steps"].append({
            "role": "R:SKEPTIC", "ok": res_sk.ok, "error": res_sk.error,
            "status": res_sk.extracted.status.value if res_sk.extracted else None,
            "events": len(res_sk.events),
            "usage": asdict(res_sk.usage) if res_sk.usage else None,
        })
        if res_sk.events:
            round_out["steps"].append(_fold(graph, res_sk.events, "skeptic"))
        print(f"  skeptic ok={res_sk.ok} events={len(res_sk.events)} err={res_sk.error}")

        attack_findings = []
        if res_adv.ok and res_adv.events:
            for ev in res_adv.events:
                if ev.event_type == "E:DefectReported":
                    attack_findings.append(str(ev.payload.get("problem") or "defect"))
        vf = _agent(Verifier, model)
        vf.sync_version(base, graph.version.get(base, 0))
        res_vf = vf.run(
            Verifier.build_task(
                base, proof_chain=steps,
                attacks_summary=attack_findings or ["A:BOUNDARY_CASE checked"],
                claim=claim, assumptions=assumptions),
            node_id=base, correlation_id=f"SOAK-{r}", max_attempts=2,
        )
        round_out["steps"].append({
            "role": "R:VERIFIER", "ok": res_vf.ok, "error": res_vf.error,
            "status": res_vf.extracted.status.value if res_vf.extracted else None,
            "events": len(res_vf.events),
            "usage": asdict(res_vf.usage) if res_vf.usage else None,
        })
        if res_vf.events:
            round_out["steps"].append(_fold(graph, res_vf.events, "verifier"))
        print(f"  verifier ok={res_vf.ok} events={len(res_vf.events)} err={res_vf.error}")

        pe = _agent(ProofEngineer, model)
        pe.sync_version(base, graph.version.get(base, 0))
        pe.sync_version(f"{base}#LEAN", graph.version.get(f"{base}#LEAN", 0))
        res_pe = pe.run(ProofEngineer.build_task(claim, steps, base),
                        node_id=base, correlation_id=f"SOAK-{r}", max_attempts=2)
        round_out["steps"].append({
            "role": "R:PROOF_ENGINEER", "ok": res_pe.ok, "error": res_pe.error,
            "status": res_pe.extracted.status.value if res_pe.extracted else None,
            "events": len(res_pe.events),
            "usage": asdict(res_pe.usage) if res_pe.usage else None,
        })
        if res_pe.events:
            round_out["steps"].append(_fold(graph, res_pe.events, "proof_engineer"))
        print(f"  proof_engineer ok={res_pe.ok} events={len(res_pe.events)} err={res_pe.error}")

        rounds.append(round_out)

    result = {
        "generated_at": started,
        "requested_model": MODEL_ID,
        "slot": SLOT_ID,
        "rounds": rounds,
        "graph": {
            "nodes": len(graph.status),
            "status_counts": {
                s: sum(1 for v in graph.status.values() if v == s)
                for s in sorted(set(graph.status.values()))
            },
            "dead_letters": graph.dead_letters,
            "conflicts": graph.conflicts,
        },
    }

    Path(args.json_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.json_out).write_text(
        json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8")

    md = [
        "# Ajan soak — Nemotron 3.5 Super VL (DB'siz, 3 tur)",
        "",
        f"- Tarih: {started}",
        f"- Model: `{MODEL_ID}` / slot `{SLOT_ID}`",
        f"- Tur: {args.rounds}",
        "",
        "| Tur | Rol | ok | parse | olay | hata |",
        "|---|---|---|---|---|---|",
    ]
    for rr in rounds:
        for st in rr["steps"]:
            if "role" not in st:
                continue
            md.append(
                f"| {rr['round']} | {st['role']} | {'✅' if st['ok'] else '❌'} | "
                f"{st.get('status') or '—'} | {st.get('events')} | "
                f"{(st.get('error') or '—')[:80]} |"
            )
    md += [
        "",
        "## Grafik",
        "",
        f"- Düğüm: {result['graph']['nodes']}",
        f"- Durumlar: `{result['graph']['status_counts']}`",
        f"- Dead-letter: {len(result['graph']['dead_letters'])}",
        f"- Çelişki: {len(result['graph']['conflicts'])}",
        "",
    ]
    if result["graph"]["dead_letters"]:
        md += ["### Dead-letter ayrıntısı", ""]
        for eid, why in result["graph"]["dead_letters"]:
            md.append(f"- `{eid}`: {why}")
        md += [""]

    Path(args.md_out).write_text("\n".join(md), encoding="utf-8")
    print(f"\nJSON: {args.json_out}")
    print(f"MD:   {args.md_out}")
    print(f"graph: nodes={result['graph']['nodes']} "
          f"dead_letters={len(result['graph']['dead_letters'])} "
          f"conflicts={len(result['graph']['conflicts'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
