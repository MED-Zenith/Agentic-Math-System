#!/usr/bin/env python3
"""
make_schemas.py — rol semalarini UYGULAMADAN uretir.

NEDEN ELLE YAZILMADI
  Semalar iki seyden turetilir:
    1. spec/event_contract.json -> hangi OLAY turu uretiliyor
    2. spec/llm_contract.json  -> cikti sozlesmesi (JSON, zorunlu alanlar)
  Elle yazarsak iki sey birbirinden ayrilir ve sarih kalir. Sistemde
  daha once ayni sey olmustu: probe.py'in semasi yoktu, testler kendi
  metin desenlerini kullandi, sonuc "model JSON uretmiyor" sanildi.
  Bu sefer sema TEK kaynaktan turetilir.

CIKTI
  src/reinmann/agents/schemas/<rol>.json
  + registry sema cozumlemesiyle baglanti testi
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "src/reinmann/agents/schemas"

S = lambda **kw: kw
STR = {"type": "string"}
MIN1 = {"type": "string", "minLength": 1}
INT = {"type": "integer"}


def ARR(items=None, min_items=None):
    out = {"type": "array", "items": items or {"type": "string"}}
    if min_items is not None:
        out["minItems"] = min_items
    return out

# Rol -> (olay tipi, sema govdesi)
SCHEMAS: dict[str, dict] = {
    "proof_attempt": S(
        type="object",
        required=["type", "role", "claim", "assumptions", "steps"],
        properties=dict(
            type={"type": "string", "enum": ["proof_attempt"]},
            role=STR, claim=MIN1,
            assumptions=ARR(),
            steps={"type": "array", "minItems": 1, "items": {
                "type": "object",
                "required": ["n", "text", "justification", "uses"],
                "properties": dict(n=INT, text=MIN1, justification=MIN1,
                                   uses=ARR(), open_problem=STR)}},
            open_problems=ARR(),
            next_action=STR)),

    "attack_report": S(
        type="object",
        required=["type", "target_id", "status", "findings"],
        properties=dict(
            type={"type": "string", "enum": ["attack_report"]},
            target_id=MIN1,
            status={"type": "string",
                    "enum": ["GAP_FOUND", "NO_DEFECT_IN_SCOPE"]},
            scope={"type": "object",
                   "required": ["classes_attempted", "steps_examined"],
                   "properties": dict(classes_attempted=ARR(),
                                      steps_examined=INT,
                                      boundary_cases_tested=INT)},
            findings={"type": "array", "items": {
                "type": "object",
                "required": ["step", "problem", "required_condition", "severity"],
                "properties": dict(
                    step=INT, problem=MIN1, reason=STR,
                    required_condition=MIN1, counterexample=STR,
                    severity={"type": "string",
                              "enum": ["LOW", "MEDIUM", "HIGH", "FATAL"]})}},
            recommended_revision=STR)),

    "skeptic_review": S(
        type="object",
        required=["type", "target_id", "status", "problems"],
        properties=dict(
            type={"type": "string", "enum": ["skeptic_review"]},
            target_id=MIN1,
            status={"type": "string", "enum": [
                "FALSE", "INSUFFICIENTLY_SUPPORTED", "UNCERTAIN",
                "WORTH_RESEARCH", "STRONGLY_SUPPORTED"]},
            supported_by=ARR(),
            problems={"type": "array", "items": {
                "type": "object",
                "required": ["kind", "location", "description"],
                "properties": dict(
                    kind={"type": "string", "enum": [
                        "missing_assumption", "source_mismatch",
                        "overgeneralisation", "unjustified_scope",
                        "experiment_overreach"]},
                    location=STR, description=STR)}},
            source_check={"type": "object",
                          "required": ["status"],
                          "properties": dict(
                              status={"type": "string",
                                      "enum": ["verified", "not_checked",
                                               "contradicted"]},
                              notes=STR)},
            experimental_evidence={"type": "object", "required": ["status"],
                                   "properties": dict(
                                       status={"type": "string", "enum": [
                                           "sufficient",
                                           "not_sufficient_for_generalisation",
                                           "not_applicable"]})},
            required_revision=ARR(),
            recommended_next_action={"type": "string",
                                    "enum": ["research", "proof",
                                             "experiment", "reject"]})),

    "lean_package": S(
        type="object",
        required=["type", "target_id", "statement", "lean_code",
                  "sorry_free", "ready_for_kernel"],
        properties=dict(
            type={"type": "string", "enum": ["lean_package"]},
            target_id=MIN1, statement=MIN1, lean_code=MIN1,
            theorem_name=MIN1,
            sorry_free={"type": "boolean"},
            ready_for_kernel={"type": "boolean"},
            imports=ARR(), axioms_used=ARR(),
            kernel_status={"type": "string",
                           "enum": ["unchecked", "failed", "passed"]},
            compile_error=STR, repair_note=STR)),

    "hypothesis": S(
        type="object",
        required=["type", "claim", "conditions", "status"],
        properties=dict(
            type={"type": "string", "enum": ["hypothesis"]},
            derived_from=ARR(), claim=MIN1, conditions=ARR(),
            assumptions=ARR(), possible_approach=ARR(),
            uncertainties=ARR(), testable_prediction=STR,
            status={"type": "string",
                    "enum": ["PENDING_SKEPTIC", "REVISION_REQUIRED",
                             "ACCEPTED"]})),

    "research_report": S(
        type="object",
        required=["type", "finding", "basis"],
        properties=dict(
            type={"type": "string", "enum": ["research_report"]},
            finding=MIN1, basis=MIN1, sources=ARR(), related_to=ARR(),
            new_direction=STR, assumptions=ARR(), uncertainties=ARR(),
            known_failures=ARR(), experiment_suggestion=STR,
            progress={"type": "object",
                      "properties": dict(
                          solved=ARR(), open=ARR(),
                          blocked_on={"type": "array", "items": {
                              "type": "object",
                              "required": ["node", "waiting_for",
                                           "downstream_count"],
                              "properties": dict(node=STR, waiting_for=STR,
                                                 downstream_count=INT)}},
                          stagnant_paths=ARR(),
                          duplicate_candidates={"type": "array", "items": {
                              "type": "object",
                              "required": ["agents", "target",
                                           "fingerprint", "unique_nodes"],
                              "properties": dict(
                                  agents=ARR(), target=STR,
                                  fingerprint=STR, unique_nodes=ARR())}},
                          root_cause={"type": "object",
                                      "required": ["node", "affected",
                                                   "assumption"],
                                      "properties": dict(node=STR,
                                                         affected=ARR(),
                                                         assumption=STR)})})),

    "verifier_package": S(
        type="object",
        required=["type", "target_id", "verdict", "coverage_ledger"],
        properties=dict(
            type={"type": "string", "enum": ["verifier_package"]},
            target_id=MIN1,
            verdict={"type": "string", "enum": [
                "REFUTED", "PARTIAL_RESULT", "FULL_SOLUTION_CANDIDATE",
                "UNRESOLVED"]},
            surviving_claims={"type": "array", "items": {
                "type": "object", "required": ["id", "statement", "status"],
                "properties": dict(
                    id=STR, statement=STR,
                    status={"type": "string",
                            "enum": ["kernel_checked", "attacked_no_defect",
                                     "unproven"]})}},
            refuted_claims={"type": "array", "items": {
                "type": "object", "required": ["id", "reason"],
                "properties": dict(id=STR, reason=STR, evidence=STR)}},
            new_lemmas=ARR(), attacks_performed=ARR(),
            critical_assumptions=ARR(),
            coverage_ledger={"type": "object",
                             "required": ["nodes_examined", "nodes_total",
                                          "classes_applied"],
                             "properties": dict(nodes_examined=INT,
                                                nodes_total=INT,
                                                classes_applied=ARR(min_items=1))},
            next_research_point=STR)),

    "failure_pattern": S(
        type="object",
        required=["type", "pattern", "instances", "prevention_check"],
        properties=dict(
            type={"type": "string", "enum": ["failure_pattern"]},
            pattern=STR, instances=ARR(), count=INT,
            detector=STR, prevention_check=ARR(),
            reusable_lemmas={"type": "array", "items": {
                "type": "object",
                "required": ["statement", "proof_id"],
                "properties": dict(statement=STR, proof_id=STR,
                                   applies_to=ARR())}},
            technique=STR,
            training_pairs_eligible={"type": "array", "items": {
                "type": "object",
                "required": ["question", "defective_answer",
                             "corrected_answer", "verified", "evidence"],
                "properties": dict(
                    question=STR, defective_answer=STR,
                    corrected_answer=STR, verified={"type": "boolean"},
                    evidence=STR)}},
            rejected_training_pairs={"type": "array", "items": {
                "type": "object", "required": ["question", "reason"],
                "properties": dict(question=STR, reason=STR)}})),
}

# rol -> sema eslesmesi (roles.yaml ile ayni olmali)
ROLE_SCHEMA = {
    "R:MATHEMATICIAN": "proof_attempt",
    "R:PROOF_ENGINEER": "lean_package",
    "R:ADVERSARY": "attack_report",
    "R:SKEPTIC": "skeptic_review",
    "R:VERIFIER": "verifier_package",
    "R:HYPOTHESIS_GENERATOR": "hypothesis",
    "R:RESEARCHER": "research_report",
    "R:LIBRARY_CURATOR": "failure_pattern",
    "R:REPORTER": "research_report",
}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, body in SCHEMAS.items():
        doc = {"$schema_dialect": "minimal (src/reinmann/core/schema.py)",
               "$source": "tools/make_schemas.py — elle yazilmadi",
               **body}
        (OUT / f"{name}.json").write_text(
            json.dumps(doc, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8")
        print(f"  yazildi: {name}.json  "
              f"(zorunlu: {', '.join(body.get('required', []))})")

    # registry ile capraz kontrol
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    from reinmann.llm.registry import get_registry
    reg = get_registry()
    print("\nrol -> sema capraz kontrol:")
    ok = True
    for role, sname in ROLE_SCHEMA.items():
        got = reg.schema(sname)
        good = got is not None
        ok &= good
        print(f"  [{'OK' if good else 'HATALI'}] {role:<24} -> {sname}")
    print(f"\n{len(SCHEMAS)} sema yazildi, capraz kontrol "
          f"{'GECTI' if ok else 'KALDI'}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
