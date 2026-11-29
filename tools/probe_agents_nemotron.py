r"""
tools/probe_agents_nemotron.py — Ajan katmani baseline probe'u.

Amac: ajan zarfini, olay sozlesmesini ve sema dogrulamasini MODELDEN BAGIMSIZ
olarak (fake model) ve CANLI olarak (NVIDIA Nemotron 3.5 Super VL) sinamak.

Kullanim:
    .venv\Scripts\python.exe tools\probe_agents_nemotron.py --mode all
    .venv\Scripts\python.exe tools\probe_agents_nemotron.py --mode fake
    .venv\Scripts\python.exe tools\probe_agents_nemotron.py --mode live --roles R:MATHEMATICIAN,R:VERIFIER

Cikti:
    reports/agent_probe_nemotron.json
    reports/agent_probe_nemotron.md
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

from reinmann.agents.adversary.agent import Adversary
from reinmann.agents.hypothesis_generator.agent import HypothesisGenerator
from reinmann.agents.mathematician.agent import Mathematician
from reinmann.agents.proof_engineer.agent import ProofEngineer
from reinmann.agents.skeptic.agent import Skeptic
from reinmann.agents.verifier.agent import Verifier
from reinmann.core.event import ALLOWED_EMITTERS
from reinmann.core.response import Extracted, ParseStatus, extract
from reinmann.core.schema import validate
from reinmann.llm.base import Request, Usage
from reinmann.llm.providers.fallback import FallbackModel
from reinmann.llm.providers.nvidia_nim import NvidiaNimModel
from reinmann.llm.registry import get_registry

MODEL_ID = "nvidia/nemotron-3.5-super-vl-120b-a12b"
SLOT_ID = "nemotron-3.5-super-vl"
REPORTS = ROOT / "reports"

CLAIM = "For every natural number n, n^2 + 3n + 2 = (n + 1)(n + 2)."
STEPS = [
    "Expand the right-hand side: (n+1)(n+2) = n^2 + 3n + 2.",
    "Both sides are identical polynomials, so equality holds for all n.",
]

ROLE_CLASSES: dict[str, type] = {
    "R:HYPOTHESIS_GENERATOR": HypothesisGenerator,
    "R:MATHEMATICIAN": Mathematician,
    "R:ADVERSARY": Adversary,
    "R:SKEPTIC": Skeptic,
    "R:VERIFIER": Verifier,
    "R:PROOF_ENGINEER": ProofEngineer,
}


# --------------------------------------------------------------------- modeller
class FakeModel:
    """Sema-gecerli JSON donduren deterministik model."""

    family = "fake"
    model_id = "fake/deterministic"
    max_context = 65536
    max_num_predict = 16384

    def __init__(self, payload: dict[str, Any], label: str = "") -> None:
        self.payload = payload
        self.label = label

    def health(self) -> dict[str, Any]:
        return {"ok": True, "available": True, "model_id": self.model_id}

    def generate(self, req: Request) -> tuple[Extracted, Usage]:
        raw = json.dumps(self.payload, ensure_ascii=False)
        ex = extract(raw, schema=req.schema)
        usage = Usage(
            prompt_tokens=len((req.system or "") + req.prompt) // 4,
            completion_tokens=len(raw) // 4,
        )
        return ex, usage


class RecordingNvidiaModel(NvidiaNimModel):
    """NVIDIA modeli + gercekte yanit veren `chunk.model` kaydi."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.served_models: set[str] = set()

    def _create(self, client, kwargs, cancel_event=None):  # type: ignore[override]
        return super()._create(_ClientProxy(client, self.served_models), kwargs, cancel_event=cancel_event)


class _StreamProxy:
    def __init__(self, stream, sink: set[str]) -> None:
        self._stream = iter(stream)
        self._sink = sink

    def __iter__(self):
        return self

    def __next__(self):
        chunk = next(self._stream)
        served = getattr(chunk, "model", None)
        if served:
            self._sink.add(str(served))
        return chunk


class _CompletionsProxy:
    def __init__(self, real, sink: set[str]) -> None:
        self._real = real
        self._sink = sink

    def create(self, **kwargs):
        return _StreamProxy(self._real.create(**kwargs), self._sink)


class _ChatProxy:
    def __init__(self, real, sink: set[str]) -> None:
        self.completions = _CompletionsProxy(real.completions, sink)


class _ClientProxy:
    def __init__(self, real, sink: set[str]) -> None:
        self.chat = _ChatProxy(real.chat, sink)


class CaptureModel(NvidiaNimModel):
    """Ag cagrisi yapmadan `max_tokens` hesabini yakalar."""

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.captured_max_tokens: int | None = None

    def _create(self, client, kwargs, cancel_event=None):  # type: ignore[override]
        self.captured_max_tokens = kwargs.get("max_tokens")
        raise RuntimeError("capture-stop")


def build_live_model(timeout: int = 1200) -> RecordingNvidiaModel:
    reg = get_registry()
    slot = reg.slot(SLOT_ID) or {}
    return RecordingNvidiaModel(
        model_id=str(slot.get("served_name") or MODEL_ID),
        family=str(slot.get("family") or "nemotron_3_5"),
        max_context=int(slot.get("context_tokens") or 65536),
        max_num_predict=int(slot.get("max_num_predict") or 32768),
        max_concurrency=int(slot.get("max_concurrency") or 8),
        timeout=int(timeout or slot.get("timeout") or 1200),
    )


# ------------------------------------------------------------------ gorev metni
def task_for(role: str) -> str:
    if role == "R:HYPOTHESIS_GENERATOR":
        return HypothesisGenerator.build_task(
            "Prime gaps: every even number appears as a difference of consecutive primes."
        )
    if role == "R:MATHEMATICIAN":
        return Mathematician.build_task(CLAIM)
    if role == "R:ADVERSARY":
        return Adversary.build_task(CLAIM, STEPS, "N:PROBE")
    if role == "R:SKEPTIC":
        return Skeptic.build_task("HYP:PROBE", CLAIM, ["n is a natural number"])
    if role == "R:VERIFIER":
        return Verifier.build_task(
            "N:PROBE",
            proof_chain=STEPS,
            attacks_summary=["A:BOUNDARY_CASE tested n=0", "A:SCOPE_MISMATCH checked"],
            claim=CLAIM,
        )
    if role == "R:PROOF_ENGINEER":
        return ProofEngineer.build_task(CLAIM, STEPS, "N:PROBE")
    raise KeyError(role)


def make_agent(role: str, model) -> Any:
    cls = ROLE_CLASSES[role]
    kwargs: dict[str, Any] = {"model": model, "model_family": "nemotron_3_5"}
    if role == "R:VERIFIER":
        return cls(graph=None, **kwargs)
    return cls(**kwargs)


# ---------------------------------------------------------------- fake payloads
def fake_payload(role: str) -> dict[str, Any]:
    if role == "R:HYPOTHESIS_GENERATOR":
        return {
            "type": "hypothesis",
            "derived_from": ["LEAD:PROBE"],
            "claim": CLAIM,
            "conditions": ["n is a natural number"],
            "assumptions": ["Standard arithmetic"],
            "possible_approach": ["Algebraic expansion"],
            "uncertainties": [],
            "testable_prediction": "n=7 gives 72 = 8*9",
            "status": "PENDING_SKEPTIC",
        }
    if role == "R:MATHEMATICIAN":
        return {
            "type": "proof_attempt",
            "role": "R:MATHEMATICIAN",
            "claim": CLAIM,
            "assumptions": ["n is a natural number"],
            "steps": [
                {"n": 1, "text": STEPS[0], "justification": "ring", "uses": []},
                {"n": 2, "text": STEPS[1], "justification": "polynomial identity", "uses": ["1"]},
            ],
            "open_problems": [],
            "next_action": "adversary",
        }
    if role == "R:ADVERSARY":
        # KASITLI OLARAK HICBIR SINIF DENENMEDI: eski kod bu durumda bile
        # deterministic_successes=["A:BOUNDARY_CASE"] uyduruyordu.
        return {
            "type": "attack_report",
            "target_id": "N:PROBE",
            "status": "NO_DEFECT_IN_SCOPE",
            "scope": {
                "classes_attempted": [],
                "steps_examined": 0,
                "boundary_cases_tested": 0,
            },
            "findings": [],
            "recommended_revision": "",
        }
    if role == "R:SKEPTIC":
        return {
            "type": "skeptic_review",
            "target_id": "HYP:PROBE",
            "status": "INSUFFICIENTLY_SUPPORTED",
            "supported_by": [],
            "problems": [],
            "source_check": {"status": "not_checked", "notes": "no source supplied"},
            "experimental_evidence": {"status": "not_applicable"},
            "required_revision": ["supply a source"],
            "recommended_next_action": "research",
        }
    if role == "R:VERIFIER":
        return {
            "type": "verifier_package",
            "target_id": "N:PROBE",
            "verdict": "UNRESOLVED",
            "surviving_claims": [],
            "refuted_claims": [],
            "new_lemmas": [],
            "attacks_performed": ["A:BOUNDARY_CASE"],
            "critical_assumptions": ["n is a natural number"],
            "coverage_ledger": {
                "nodes_examined": 2,
                "nodes_total": 2,
                "classes_applied": ["A:BOUNDARY_CASE"],
            },
            "next_research_point": "",
        }
    if role == "R:PROOF_ENGINEER":
        return {
            "type": "lean_package",
            "target_id": "N:PROBE",
            "theorem_name": "probe",
            "statement": CLAIM,
            "lean_code": "import Mathlib\n\ntheorem probe (n : Nat) : n^2 + 3*n + 2 = (n+1)*(n+2) := by ring\n",
            "imports": ["Mathlib"],
            "axioms_used": [],
            "kernel_status": "unchecked",
            "sorry_free": True,
            "ready_for_kernel": True,
        }
    raise KeyError(role)


# ------------------------------------------------------------------- calistirma
def run_agent(role: str, model, *, live: bool) -> dict[str, Any]:
    started = time.perf_counter()
    out: dict[str, Any] = {"role": role, "live": live}
    try:
        agent = make_agent(role, model)
        out["slot"] = getattr(agent, "slot", "")
        out["schema"] = agent.role_spec.schema_name if agent.role_spec else None
        out["declared_outputs"] = list(agent.OUTPUT_EVENTS)
        out["undeclared_outputs"] = [
            e for e in agent.OUTPUT_EVENTS if e not in ALLOWED_EMITTERS
        ]
        res = agent.run(
            task_for(role),
            node_id="N:PROBE",
            correlation_id="PROBE",
            max_attempts=1 if not live else 3,
        )
        out.update(
            {
                "ok": bool(res.ok),
                "error": res.error,
                "status": res.extracted.status.value if res.extracted else None,
                "parse_error": res.extracted.error if res.extracted else None,
                "notes": list(res.extracted.notes) if res.extracted else [],
                "events": list(res.event_types),
                "trace": [asdict(t) for t in res.trace],
                "usage": asdict(res.usage) if res.usage else None,
                "raw_chars": len(res.raw_text or ""),
            }
        )
        if res.extracted and isinstance(res.extracted.data, dict):
            out["data_keys"] = sorted(res.extracted.data.keys())
        if res.events:
            out["payloads"] = [
                {"event_type": ev.event_type, "payload": ev.payload}
                for ev in res.events
            ]
            out["families"] = sorted({ev.model_family for ev in res.events})
    except Exception as exc:  # noqa: BLE001
        out.update(
            {
                "ok": False,
                "error": f"{type(exc).__name__}: {exc}",
                "traceback": traceback.format_exc(limit=6),
            }
        )
    out["elapsed_s"] = round(time.perf_counter() - started, 2)
    out["served_models"] = sorted(getattr(model, "served_models", set()))
    return out


# ------------------------------------------------------------------- testler
def smoke(model, timeout: int) -> dict[str, Any]:
    out: dict[str, Any] = {"model": MODEL_ID, "slot": SLOT_ID}
    t0 = time.perf_counter()
    out["health"] = model.health()
    out["health_elapsed_s"] = round(time.perf_counter() - t0, 2)
    out["health_strict_pass"] = bool(
        out["health"].get("ok") and out["health"].get("available")
    )

    schema = {
        "type": "object",
        "required": ["pong"],
        "properties": {"pong": {"type": "string"}},
    }
    t0 = time.perf_counter()
    ex, usage = model.generate(
        Request(
            prompt='Return this exact JSON object and nothing else: {"pong":"PONG"}',
            num_predict=32,
            temperature=0.0,
            schema=schema,
        )
    )
    out["short"] = {
        "status": ex.status.value,
        "ok": ex.ok,
        "raw": (ex.raw or "")[:200],
        "data": ex.data,
        "error": ex.error,
        "usage": asdict(usage),
        "elapsed_s": round(time.perf_counter() - t0, 2),
        "served_models": sorted(getattr(model, "served_models", set())),
    }

    t0 = time.perf_counter()
    ex2, usage2 = model.generate(
        Request(
            prompt='Return exactly this JSON object and nothing else: {"pong":"PONG"}',
            num_predict=64,
            temperature=0.0,
            schema=schema,
        )
    )
    out["json"] = {
        "status": ex2.status.value,
        "ok": ex2.ok,
        "data": ex2.data,
        "error": ex2.error,
        "usage": asdict(usage2),
        "elapsed_s": round(time.perf_counter() - t0, 2),
        "served_models": sorted(getattr(model, "served_models", set())),
    }

    # Var olmayan model: health() ok=True donmemeli.
    bogus = NvidiaNimModel(
        model_id="nvidia/nemotron-9.9-does-not-exist", timeout=30
    )
    bogus_health = bogus.health()
    out["bogus_health"] = bogus_health
    out["bogus_health_pass"] = not bogus_health.get("ok")

    # Butce: 32K baglam + 16K istek + ~35K istem -> max_tokens 1024'e dusuyor mu?
    cap = CaptureModel(
        model_id="nvidia/nemotron-3.5-super-vl-120b-a12b",
        max_context=32768,
        max_num_predict=16384,
        timeout=10,
    )
    cap._generate_once(
        Request(prompt="x" * 140_000, num_predict=16384, temperature=0.0)
    )
    out["budget"] = {
        "max_context": cap.max_context,
        "max_num_predict": cap.max_num_predict,
        "captured_max_tokens": cap.captured_max_tokens,
        "budget_error": cap.last_budget_error,
        "clamped": cap.last_budget_clamped,
        # Gecerli davranis: ya acik hata, ya da >=2048 tokenlik anlamli butce.
        "pass": bool(cap.last_budget_error)
        or (cap.captured_max_tokens or 0) >= 2048,
    }
    return out


def first_payload(row: dict[str, Any], event_type: str) -> dict[str, Any]:
    for item in row.get("payloads") or []:
        if item.get("event_type") == event_type:
            return item.get("payload") or {}
    return {}


def fake_negative(model) -> list[dict[str, Any]]:
    """Sema + ajan zarf negatif testleri. Model cagrisi yok."""
    tests: list[dict[str, Any]] = []

    math = run_agent("R:MATHEMATICIAN", FakeModel(fake_payload("R:MATHEMATICIAN")), live=False)
    step = first_payload(math, "E:ProofStepPublished")
    tests.append(
        {
            "id": "math_step_text_lost",
            "expected": "E:ProofStepPublished.payload.statement == input step text",
            "actual": step.get("statement"),
            "pass": bool(step.get("statement")),
            "bug": "Mathematician.to_events reads st['statement']; schema field is 'text'",
        }
    )

    adv = run_agent("R:ADVERSARY", FakeModel(fake_payload("R:ADVERSARY")), live=False)
    cov = first_payload(adv, "E:AttackCoverageRecorded").get("coverage") or {}
    tests.append(
        {
            "id": "adversary_fabricated_coverage",
            "expected": "deterministic_successes == [] when no findings and none supplied",
            "actual": cov.get("deterministic_successes"),
            "pass": cov.get("deterministic_successes") in ([], None),
            "bug": "Adversary.to_events injects ['A:BOUNDARY_CASE'] from any nonzero scope count",
        }
    )

    sk = run_agent("R:SKEPTIC", FakeModel(fake_payload("R:SKEPTIC")), live=False)
    tests.append(
        {
            "id": "skeptic_undefined_event",
            "expected": "Skeptic emits only contract event types",
            "actual": {"ok": sk.get("ok"), "error": sk.get("error"), "events": sk.get("events")},
            "pass": bool(sk.get("ok")),
            "bug": "E:SourceCheckRequested is not in event_contract / ALLOWED_EMITTERS",
        }
    )

    vf = run_agent("R:VERIFIER", FakeModel(fake_payload("R:VERIFIER")), live=False)
    tests.append(
        {
            "id": "verifier_undefined_event",
            "expected": "Verifier emits only contract event types",
            "actual": {"ok": vf.get("ok"), "error": vf.get("error"), "events": vf.get("events")},
            "pass": bool(vf.get("ok")),
            "bug": "E:VerifierAuditCompleted is not in event_contract / ALLOWED_EMITTERS",
        }
    )

    hyp_schema = json.loads(
        (ROOT / "src/reinmann/agents/schemas/hypothesis.json").read_text(encoding="utf-8")
    )
    proof_schema = json.loads(
        (ROOT / "src/reinmann/agents/schemas/proof_attempt.json").read_text(encoding="utf-8")
    )
    proof_ok = {
        "type": "proof_attempt",
        "role": "R:MATHEMATICIAN",
        "claim": CLAIM,
        "assumptions": ["n natural"],
        "steps": [{"n": 1, "text": STEPS[0], "justification": "ring", "uses": []}],
    }
    cases = [
        (
            "schema_empty_string",
            {"type": "hypothesis", "claim": "", "conditions": [], "status": "PENDING_SKEPTIC"},
            hyp_schema,
            True,
            False,
        ),
        (
            "schema_empty_array",
            {**proof_ok, "steps": []},
            proof_schema,
            True,
            False,
        ),
        (
            "schema_extra_field",
            {
                "type": "hypothesis",
                "claim": CLAIM,
                "conditions": ["n natural"],
                "status": "PENDING_SKEPTIC",
                "extra": "allowed but must be recorded",
            },
            hyp_schema,
            False,
            True,
        ),
        (
            "schema_missing_required",
            {"type": "hypothesis", "claim": CLAIM},
            hyp_schema,
            True,
            False,
        ),
        (
            "schema_wrong_type",
            {"type": "hypothesis", "claim": 42, "conditions": [], "status": "PENDING_SKEPTIC"},
            hyp_schema,
            True,
            False,
        ),
    ]
    for name, payload, schema, should_reject, expect_warn in cases:
        from reinmann.core.schema import SchemaWarning
        warns = SchemaWarning()
        errors = validate(payload, schema, warn=warns)
        ok = bool(errors) == should_reject and (bool(warns) == expect_warn)
        tests.append(
            {
                "id": name,
                "expected": (
                    "rejected" if should_reject else "accepted"
                ) + (" + recorded warning" if expect_warn else ""),
                "actual": {"errors": errors, "warnings": list(warns)},
                "pass": ok,
                "bug": "validator must enforce minLength/minItems and record unknown fields",
            }
        )

    class _UnreachablePrimary:
        family = "primary"
        model_id = "primary"
        max_context = 8192

        def health(self):
            return {"ok": False}

        def generate(self, req):
            return Extracted(ParseStatus.REFUSED, error="connection refused"), Usage()

    class _Secondary:
        family = "secondary_family"
        model_id = "secondary/model"
        max_context = 8192

        def health(self):
            return {"ok": True}

        def generate(self, req):
            return FakeModel(fake_payload("R:HYPOTHESIS_GENERATOR"), "secondary").generate(req)

    fb = FallbackModel(
        _UnreachablePrimary(), _Secondary(), "primary_slot", "secondary_slot"
    )
    ex, _ = fb.generate(Request(prompt="x", num_predict=32))
    tests.append(
        {
            "id": "fallback_provenance",
            "expected": "family/model_id switch to secondary and note is attached",
            "actual": {
                "family": fb.family,
                "model_id": fb.model_id,
                "notes": ex.notes,
            },
            "pass": fb.family == "secondary_family"
            and fb.model_id == "secondary/model"
            and any("FALLBACK" in n for n in ex.notes),
            "bug": "control: this path is expected to work",
        }
    )

    for role in ROLE_CLASSES:
        agent = make_agent(role, FakeModel(fake_payload(role)))
        missing = [e for e in agent.OUTPUT_EVENTS if e not in ALLOWED_EMITTERS]
        if missing:
            tests.append(
                {
                    "id": f"contract_{role.split(':')[1].lower()}",
                    "expected": "declared OUTPUT_EVENTS all exist in contract",
                    "actual": missing,
                    "pass": False,
                    "bug": "declared event types missing from spec/event_contract.json",
                }
            )
    return tests


def live_checks(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Canli kosunun zarf/sozlesme kontrolleri."""
    checks: list[dict[str, Any]] = []
    for r in rows:
        if not r.get("live"):
            continue
        role = r["role"]
        slug = role.split(":")[1].lower()

        checks.append(
            {
                "id": f"live_ok_{slug}",
                "expected": "agent.run ok=True",
                "actual": {"ok": r.get("ok"), "error": r.get("error")},
                "pass": bool(r.get("ok")),
                "bug": "agent envelope failed on the live model",
            }
        )

        events = r.get("events") or []
        bad = [e for e in events if e not in ALLOWED_EMITTERS]
        checks.append(
            {
                "id": f"live_contract_{slug}",
                "expected": "all emitted event types are in the contract",
                "actual": bad,
                "pass": not bad,
                "bug": "emitted event type missing from event_contract",
            }
        )

        fams = r.get("families") or []
        checks.append(
            {
                "id": f"live_family_{slug}",
                "expected": "envelope family reflects the injected nemotron model",
                "actual": fams,
                "pass": bool(fams) and all("nemotron" in f.lower() for f in fams),
                "bug": "envelope family does not reflect the serving model",
            }
        )

        served = set(r.get("served_models") or [])
        usage_served = (r.get("usage") or {}).get("served_model") or ""
        if usage_served:
            served.add(usage_served)
        checks.append(
            {
                "id": f"live_served_{slug}",
                "expected": "provider reports the serving model id",
                "actual": sorted(served),
                "pass": bool(served),
                "alias_mismatch": MODEL_ID not in served,
                "bug": "provider returns a private alias; exact identity is not in the envelope",
            }
        )

        if role == "R:MATHEMATICIAN":
            steps = [
                item["payload"]
                for item in (r.get("payloads") or [])
                if item["event_type"] == "E:ProofStepPublished"
            ]
            empty = [s.get("n") for s in steps if not str(s.get("statement") or "").strip()]
            checks.append(
                {
                    "id": "live_math_step_text",
                    "expected": "every published step has non-empty statement text",
                    "actual": {"steps": len(steps), "empty_n": empty},
                    "pass": bool(steps) and not empty,
                    "bug": "Mathematician.to_events reads st['statement'] but schema uses 'text'",
                }
            )

        if role == "R:ADVERSARY":
            seen = [
                item["payload"]
                for item in (r.get("payloads") or [])
                if item["event_type"] == "E:AttackCoverageRecorded"
            ]
            cov = (seen[0].get("coverage") if seen else {}) or {}
            findings = [
                item["payload"]
                for item in (r.get("payloads") or [])
                if item["event_type"] == "E:DefectReported"
            ]
            attempted = cov.get("classes_attempted") or []
            det = cov.get("deterministic_successes") or []
            fabricated = bool(det) and not attempted
            checks.append(
                {
                    "id": "live_adversary_coverage",
                    "expected": "no deterministic_successes unless a class was attempted",
                    "actual": {
                        "findings": len(findings),
                        "classes_attempted": attempted,
                        "deterministic_successes": det,
                        "status": (seen[0].get("status") if seen else None),
                    },
                    "pass": not fabricated,
                    "bug": "Adversary fabricates ['A:BOUNDARY_CASE'] coverage",
                }
            )

        if role == "R:HYPOTHESIS_GENERATOR":
            claim = ""
            for item in r.get("payloads") or []:
                if item["event_type"] == "E:HypothesisProposed":
                    claim = str(item["payload"].get("claim") or "")
            checks.append(
                {
                    "id": "live_hypothesis_claim",
                    "expected": "HypothesisProposed.claim non-empty",
                    "actual": claim,
                    "pass": bool(claim.strip()),
                    "bug": "hypothesis claim is empty",
                }
            )
    return checks


def summarize(rows: list[dict[str, Any]]) -> str:
    lines = [
        "| Rol | Mod | ok | parse | olaylar | hata | süre | served |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        events = ", ".join(r.get("events") or []) or "—"
        err = (r.get("error") or "—").replace("|", "/")[:90]
        lines.append(
            f"| {r['role']} | {'canlı' if r.get('live') else 'fake'} | "
            f"{'✅' if r.get('ok') else '❌'} | {r.get('status') or '—'} | "
            f"{events} | {err} | {r.get('elapsed_s')}s | "
            f"{', '.join(r.get('served_models') or []) or '—'} |"
        )
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["smoke", "fake", "live", "all"], default="all")
    ap.add_argument("--roles", default="")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--timeout", type=int, default=1200)
    ap.add_argument("--json-out", default=str(REPORTS / "agent_probe_nemotron.json"))
    ap.add_argument("--md-out", default=str(REPORTS / "agent_probe_nemotron.md"))
    args = ap.parse_args()

    roles = [r.strip() for r in args.roles.split(",") if r.strip()] or list(ROLE_CLASSES)
    unknown = [r for r in roles if r not in ROLE_CLASSES]
    if unknown:
        print(f"bilinmeyen rol: {unknown}")
        return 2

    started = datetime.now(timezone.utc).isoformat()
    result: dict[str, Any] = {
        "generated_at": started,
        "requested_model": MODEL_ID,
        "slot": SLOT_ID,
        "roles": roles,
        "smoke": None,
        "negative": [],
        "live_checks": [],
        "agents": [],
    }

    model = build_live_model(args.timeout)
    if args.mode in ("smoke", "all"):
        print("\n=== ASAMA 0: smoke ===")
        result["smoke"] = smoke(model, args.timeout)
        s = result["smoke"]
        print(f"health={s['health']}")
        print(f"short={s['short']['status']} served={s['short']['served_models']} {s['short']['elapsed_s']}s")
        print(f"json={s['json']['status']} data={s['json']['data']} {s['json']['elapsed_s']}s")
        print(f"bogus_health={s['bogus_health']} pass={s['bogus_health_pass']}")
        print(f"budget={s['budget']}")

    if args.mode in ("fake", "all"):
        print("\n=== ASAMA 1a: fake model (deterministik) ===")
        for role in roles:
            row = run_agent(role, FakeModel(fake_payload(role)), live=False)
            result["agents"].append(row)
            print(f"  {role}: ok={row['ok']} events={row.get('events')} err={row.get('error')}")
        print("\n=== ASAMA 2: negatif testler ===")
        result["negative"] = fake_negative(model)
        for t in result["negative"]:
            print(f"  [{'GECTI' if t['pass'] else 'KALDI'}] {t['id']}: {t['actual']}")

    if args.mode in ("live", "all"):
        print("\n=== ASAMA 1b: canli Nemotron ===")
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futs = {
                pool.submit(run_agent, role, build_live_model(args.timeout), live=True): role
                for role in roles
            }
            for fut in as_completed(futs):
                role = futs[fut]
                try:
                    row = fut.result()
                except Exception as exc:  # noqa: BLE001
                    row = {"role": role, "live": True, "ok": False, "error": repr(exc)}
                result["agents"].append(row)
                print(
                    f"  {role}: ok={row.get('ok')} status={row.get('status')} "
                    f"events={row.get('events')} err={row.get('error')}"
                )
        result["live_checks"] = live_checks(result["agents"])
        for c in result["live_checks"]:
            print(f"  [{'GECTI' if c['pass'] else 'KALDI'}] {c['id']}: {c['actual']}")

    # ayni rolde fake+live varsa ikisini de tut; rapor icin sonuncuyu ozetle
    Path(args.json_out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.json_out).write_text(
        json.dumps(result, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )

    md = [
        "# Ajan probe — Nemotron 3.5 Super VL",
        "",
        f"- Tarih: {started}",
        f"- İstenen model: `{MODEL_ID}`",
        f"- Slot: `{SLOT_ID}`",
        "",
        "## Ajan sonuçları",
        "",
        summarize(result["agents"]),
        "",
    ]
    if result["smoke"]:
        s = result["smoke"]
        md += [
            "## Smoke",
            "",
            f"- health: `{s['health']}`",
            f"- strict health pass: **{s['health_strict_pass']}**",
            f"- kısa çağrı: `{s['short']['status']}` / `{s['short']['raw']!r}` / "
            f"{s['short']['elapsed_s']} sn / served `{s['short']['served_models']}`",
            f"- JSON çağrısı: `{s['json']['status']}` / `{s['json']['data']}` / "
            f"{s['json']['elapsed_s']} sn",
            f"- var olmayan model health: `{s['bogus_health']}` → pass **{s['bogus_health_pass']}**",
            f"- bütçe: `{s['budget']}`",
            "",
        ]
    if result["negative"]:
        md += ["## Negatif testler", "", "| Test | Beklenen | Gerçek | Sonuç |", "|---|---|---|---|"]
        for t in result["negative"]:
            md.append(
                f"| {t['id']} | {t['expected']} | `{t['actual']}` | "
                f"{'✅' if t['pass'] else '❌'} |"
            )
        md += ["", "### Notlar", ""]
        for t in result["negative"]:
            if not t["pass"]:
                md.append(f"- **{t['id']}**: {t['bug']}")
        md += [""]
    if result["live_checks"]:
        md += ["## Canlı zarf kontrolleri", "", "| Kontrol | Beklenen | Gerçek | Sonuç |", "|---|---|---|---|"]
        for c in result["live_checks"]:
            md.append(
                f"| {c['id']} | {c['expected']} | `{c['actual']}` | "
                f"{'✅' if c['pass'] else '❌'} |"
            )
        md += [""]
        aliases = [c for c in result["live_checks"] if c.get("alias_mismatch")]
        if aliases:
            md += [
                "### Sağlayıcı takma adı (uyarı)",
                "",
                f"İstenen `{MODEL_ID}` için sağlayıcı "
                f"`{aliases[0]['actual']}` döndürdü. Ajan zarfı yalnızca "
                "`model.family` taşıyor; tam kimlik artık `usage.served_model` "
                "alanında kayıt altına alınıyor.",
                "",
            ]
    Path(args.md_out).write_text("\n".join(md), encoding="utf-8")
    print(f"\nJSON: {args.json_out}")
    print(f"MD:   {args.md_out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
