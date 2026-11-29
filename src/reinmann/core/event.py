"""
event.py — olay zarfı üretimi (spec/event_contract.json uygulaması).

NEDEN AYRI KATMAN
  Ajanlar cikti uretir; bu katman onu OLaya cevirir. Boylece:
    - provenance (INV-13) merkezde ve zorunlu olur
    - aggregate_version siralamasi tek yerde yonetilir (INV-09)
    - hicbir ajan zarf kurmak zorunda kalmaz, hata yapamaz

DEGISMEZLER
  INV-09  ayni aggregate_version'a farkli payload -> celiski, sessiz son olma YOK
  INV-13  provenance eksikse olay OLUSMAZ
  INV-01  E:KernelCheckPassed yalnizca PROOF_CHECKER rolunden uretilebilir
          (bkz. ALLOWED_EMITTERS)

BAGIMLILIK: yalnizca stdlib.
"""
from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from typing import Any

__all__ = ["Event", "emit_error", "ALLOWED_EMITTERS", "PROVENANCE_FIELDS"]

# spec/event_contract.json -> catalog "emits" alanindan turetildi.
# Sadece model kullanan roller burada; servisler kendi olaylarini uretir.
# --- BEGIN GENERATED: ALLOWED_EMITTERS (tools/make_events.py) ---
# spec/event_contract.json -> catalog "emits" alanindan TURETILDI.
# ELLE YAZILMAZ: tools/make_events.py --write ile guncellenir.
#
# NEDEN URETILIYOR (olculen hata, 2026-10-02)
#   ELLE yazilmis bir kopya spec'ten koydu: 68 olaydan 25'i vardi.
#   43 olay reddediliyordu; aralarinda E:FormalizationFailed ve
#   E:TaskCreated. PROOF_ENGINEER yazilirken ortaya cikti.
#   Elle tutulan ikinci kopya KAYAR; bu yuzden uretilir.
#
# Bu tablo IZIN veren rolleri tutar, UYGULANMIS oldugunu degil.
# Bir olayin burada olmasi, kodun onu uretebildigi anlamina gelmez.
#
# INV-01: E:KernelCheckPassed yalnizca PROOF_CHECKER. Bu bir izin
# kisitidir; ikinci kapı graph/fold.py'deki KERNEL_ACTORS'tur.

ALLOWED_EMITTERS: dict[str, set[str]] = {
    "E:AssumptionDeclared":           {"R:MATHEMATICIAN"},
    "E:AttackCoverageRecorded":       {"R:ADVERSARY", "R:VERIFIER"},
    "E:AttackExecuted":               {"R:ADVERSARY", "R:VERIFIER"},
    "E:AttackPlanned":                {"R:ADVERSARY", "R:VERIFIER"},
    "E:BranchResumed":                {"R:ORCHESTRATOR"},
    "E:BranchThrottled":              {"R:ORCHESTRATOR"},
    "E:CanaryClaimInjected":          {"FLYWHEEL_PIPELINE"},
    "E:CanaryVerdictRecorded":        {"R:*"},
    "E:CircuitBreakerOpened":         {"POLICY_ENGINE"},
    "E:CircularReasoningDetected":    {"PROOF_AUDITOR"},
    "E:ContextCreated":               {"R:MATHEMATICIAN", "R:PROOF_ENGINEER"},
    "E:CounterexampleCandidateFound": {"R:EXPERIMENTALIST"},
    "E:CounterexampleCertified":      {"PROOF_CHECKER"},
    "E:CounterexampleProduced":       {"R:ADVERSARY", "R:EXPERIMENTALIST"},
    "E:DeadlockDetected":             {"PROOF_AUDITOR"},
    "E:DefectReported":               {"R:ADVERSARY", "R:PROOF_ENGINEER", "R:VERIFIER"},
    "E:DuplicateLaneDetected":        {"PROOF_AUDITOR"},
    "E:EscalationTriggered":          {"POLICY_ENGINE"},
    "E:EventConflictDetected":        {"GRAPH_WRITER"},
    "E:EventDeadLettered":            {"GRAPH_WRITER"},
    "E:ExperimentCompleted":          {"R:EXPERIMENTALIST"},
    "E:ExperimentRequested":          {"R:ADVERSARY", "R:MATHEMATICIAN", "R:RESEARCHER", "R:SKEPTIC", "R:VERIFIER"},
    "E:FailurePatternDerived":        {"R:LIBRARY_CURATOR"},
    "E:FailurePatternRecorded":       {"R:LIBRARY_CURATOR", "R:REPORTER", "R:RESEARCHER"},
    "E:FormalizationFailed":          {"R:PROOF_ENGINEER"},
    "E:FormalizationRequested":       {"R:PROOF_ENGINEER"},
    "E:HealthIncidentRaised":         {"METRICS_COLLECTOR"},
    "E:HypothesisProposed":           {"R:HYPOTHESIS_GENERATOR"},
    "E:HypothesisRevised":            {"R:HYPOTHESIS_GENERATOR"},
    "E:HypothesisWithdrawn":          {"R:HYPOTHESIS_GENERATOR"},
    "E:InvalidationPropagated":       {"GRAPH_WRITER"},
    "E:KernelCheckFailed":            {"PROOF_CHECKER"},
    "E:KernelCheckPassed":            {"PROOF_CHECKER"},
    "E:KernelCheckRequested":         {"R:PROOF_ENGINEER"},
    "E:LaneAssigned":                 {"POLICY_ENGINE"},
    "E:LeadDiscovered":               {"R:RESEARCHER"},
    "E:LemmaIndexed":                 {"R:LIBRARY_CURATOR"},
    "E:LibraryEntryCreated":          {"R:LIBRARY_CURATOR"},
    "E:MergePackageAcknowledged":     {"R:*"},
    "E:MergePackageCreated":          {"POLICY_ENGINE", "R:REPORTER"},
    "E:MetricSampleRecorded":         {"METRICS_COLLECTOR"},
    "E:ModelCandidateRegistered":     {"FLYWHEEL_PIPELINE"},
    "E:ModelPromoted":                {"FLYWHEEL_PIPELINE"},
    "E:ModelRejected":                {"FLYWHEEL_PIPELINE"},
    "E:NodeStatusChanged":            {"GRAPH_WRITER"},
    "E:PartialResultPackaged":        {"R:REPORTER"},
    "E:PartialResultPublished":       {"R:MATHEMATICIAN", "R:PROOF_ENGINEER", "R:VERIFIER"},
    "E:PolicyDecisionRecorded":       {"POLICY_ENGINE"},
    "E:PolicyViolationDetected":      {"PROOF_AUDITOR"},
    "E:PriorityChanged":              {"R:ORCHESTRATOR"},
    "E:ProgressSummarized":           {"R:REPORTER", "R:RESEARCHER"},
    "E:PromotionGateEvaluated":       {"FLYWHEEL_PIPELINE"},
    "E:ProofAttemptOpened":           {"R:MATHEMATICIAN"},
    "E:ProofClosed":                  {"R:MATHEMATICIAN"},
    "E:ProofStepPublished":           {"R:MATHEMATICIAN"},
    "E:ProofStepRevised":             {"R:MATHEMATICIAN"},
    "E:ProofSuperseded":              {"R:MATHEMATICIAN", "R:PROOF_ENGINEER"},
    "E:ResearchReportPublished":      {"R:RESEARCHER"},
    "E:SkepticAppealFiled":           {"R:HYPOTHESIS_GENERATOR"},
    "E:SkepticVerdictIssued":         {"R:SKEPTIC"},
    "E:SourceAccessDecided":          {"SOURCE_GATE"},
    "E:SourceAccessRequested":        {"R:RESEARCHER", "R:SKEPTIC"},
    "E:SourceAccessed":               {"R:RESEARCHER", "R:SKEPTIC"},
    "E:SubproofsMerged":              {"R:REPORTER"},
    "E:TaskAllocated":                {"R:ORCHESTRATOR"},
    "E:TaskCancelled":                {"POLICY_ENGINE"},
    "E:TaskClaimed":                  {"RESOURCE_SCHEDULER"},
    "E:TaskCompleted":                {"R:*"},
    "E:TaskCreated":                  {"POLICY_ENGINE", "R:ORCHESTRATOR", "R:REPORTER"},
    "E:TaskFailed":                   {"R:*"},
    "E:TaskRequeued":                 {"RESOURCE_SCHEDULER"},
    "E:TechniqueExtracted":           {"R:LIBRARY_CURATOR"},
    "E:TheoremUseDeclared":           {"R:MATHEMATICIAN", "R:PROOF_ENGINEER"},
    "E:Tier0AuditCompleted":          {"PROOF_AUDITOR"},
    "E:TrainingExamplePromoted":      {"R:LIBRARY_CURATOR"},
    "E:TrainingPairQueued":           {"R:LIBRARY_CURATOR"},
    "E:TrainingPairRejected":         {"R:LIBRARY_CURATOR"},
    "E:VerdictIssued":                {"R:VERIFIER"},
    "E:VerifierPhaseClosed":          {"R:VERIFIER"},
    "E:VerifierPhaseOpened":          {"POLICY_ENGINE"},
    "E:VerifierTriggered":            {"R:ORCHESTRATOR"},
    "E:WorkerLost":                   {"RESOURCE_SCHEDULER"},
    "E:WorkerRegistered":             {"RESOURCE_SCHEDULER"},
}
# --- END GENERATED ---

# spec/provenance.json -> required_on_every_event
#
# DIKKAT: bu liste zarfin KARSIT (dict) anahtarlariyla eslesir, dataclass
# alan adlariyla DEGIL. Ilk yazimda dataclass adlarini ("actor.role")
# kullandi ve dict ciktisina bakinca hicbiri eslesmedi -> her olay
# "provenance eksik" ile reddedildi. Tek kaynak: to_dict() ciktisinin
# anahtarlari. Ikisi DEGISMELIDIR.
PROVENANCE_FIELDS = (
    "event_id", "event_type", "event_version", "aggregate_id",
    "aggregate_version", "actor.role", "actor.agent_id",
    "actor.model.family", "actor.sampling.seed",
    "actor.sampling.temperature", "actor.prompt_hash", "actor.toolchain",
    "correlation_id", "occurred_at", "recorded_at",
)
# causation_id ilk olayda None olabilir; zorunlu degildir.
OPTIONAL_FIELDS = ("causation_id",)


class EventError(ValueError):
    """Zarf kurulamadı. Mesaj nedeni belirtir; sessizce düzeltilmez."""


@dataclass
class Event:
    """spec/event_contract.json -> envelope ile birebir uyumlu."""

    event_type: str
    aggregate_id: str
    aggregate_version: int
    actor_role: str
    actor_agent_id: str
    model_family: str
    sampling_seed: int
    sampling_temperature: float
    prompt_hash: str
    toolchain: str
    correlation_id: str
    causation_id: str | None = None
    event_id: str = field(default_factory=lambda: f"evt_{uuid.uuid4().hex[:16]}")
    event_version: int = 1
    payload: dict[str, Any] = field(default_factory=dict)
    occurred_at: str = ""

    def __post_init__(self) -> None:
        self.validate()

    # ------------------------------------------------------------- dogrulama
    def validate(self) -> None:
        """Zorunlu alanlar ve izin kontrolleri. Hata = olay OLUSMAZ."""
        if self.event_type not in ALLOWED_EMITTERS:
            raise EventError(f"tanimsiz olay tipi: {self.event_type}")

        allowed = ALLOWED_EMITTERS[self.event_type]
        if "*" not in allowed and self.actor_role not in allowed:
            raise EventError(
                f"{self.event_type} yalnizca {sorted(allowed)} tarafindan "
                f"uretilebilir; gelen: {self.actor_role}  (INV-01)")

        # Provenance, zarfin KARSIT bicimine gore denetlenir (to_dict).
        # occurred_at/recorded_at uretim aninda dolar.
        if not self.occurred_at:
            self.occurred_at = _now()
        check = self.to_dict()
        missing = [f for f in PROVENANCE_FIELDS
                   if f not in OPTIONAL_FIELDS and _get(check, f) in (None, "")]
        if missing:
            raise EventError(f"provenance eksik (INV-13): {missing}")

    # --------------------------------------------------------------- cikti
    def to_dict(self) -> dict:
        return {
            "event_id": self.event_id,
            "event_type": self.event_type,
            "event_version": self.event_version,
            "aggregate_id": self.aggregate_id,
            "aggregate_version": self.aggregate_version,
            "causation_id": self.causation_id,
            "correlation_id": self.correlation_id,
            "actor": {
                "role": self.actor_role,
                "agent_id": self.actor_agent_id,
                "model": {"family": self.model_family},
                "sampling": {"seed": self.sampling_seed,
                             "temperature": self.sampling_temperature},
                "prompt_hash": self.prompt_hash,
                "toolchain": self.toolchain,
            },
            "occurred_at": self.occurred_at,
            "recorded_at": _now(),
            "payload": self.payload,
        }

    def content_hash(self) -> str:
        """Payload'in icerik hash'i. Ayni aggregate_version'da celiski
        tespiti icin kullanilir (INV-09)."""
        blob = json.dumps(self.payload, sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def emit_error(event_type: str, actor_role: str) -> str | None:
    """Bu rol bu olayi uretebilir mi? Uretemiyorsa sebebi doner."""
    allowed = ALLOWED_EMITTERS.get(event_type)
    if allowed is None:
        return f"tanimsiz olay tipi: {event_type}"
    if "*" in allowed or actor_role in allowed:
        return None
    return (f"{actor_role} '{event_type}' uretemez; izin {sorted(allowed)}")


def prompt_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _get(obj, dotted: str):
    """'actor.role' gibi noktali alan yolunu cozer.

    dataclass'ta alanlar duz ozellik; dict'te ic ice. Ikisini de destekler.
    ONEMLI: yalnizca getattr kullanmak dataclass uzerinde calisir ve
    dict uzerinde sessizce None donerdi — provenance kontrolu ancak bu
    duzeltmeyle gercekten calisti.
    """
    cur = obj
    for part in dotted.split("."):
        if cur is None:
            return None
        if isinstance(cur, dict):
            cur = cur.get(part)
        else:
            cur = getattr(cur, part, None)
    return cur


def _now() -> str:
    import datetime
    return datetime.datetime.now(datetime.timezone.utc).isoformat()
