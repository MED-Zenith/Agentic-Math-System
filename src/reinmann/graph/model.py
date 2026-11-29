"""
src/reinmann/graph/model.py — Research Graph Veri Modelleri

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §1):
  - Directed Labeled Multi-Graph.
  - Durumlar: VERIFIED, STRONGLY_SUPPORTED, UNVERIFIED, QUESTIONABLE,
    FAILED, DISPROVED, PARTIAL_RESULT, ACCEPTED, REVISION_REQUIRED.
  - İspat Alt Çizgeleri: Katı DAG (Strict DAG). Döngü durumunda
    CIRCULAR_REASONING_ERROR fırlatılır.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class NodeStatus(str, Enum):
    """Anayasal Durum Modeli (SYSTEM_BLUEPRINT.md §2.2)"""
    UNVERIFIED = "UNVERIFIED"
    QUESTIONABLE = "QUESTIONABLE"
    STRONGLY_SUPPORTED = "STRONGLY_SUPPORTED"
    VERIFIED = "VERIFIED"
    FAILED = "FAILED"
    DISPROVED = "DISPROVED"
    PARTIAL_RESULT = "PARTIAL_RESULT"
    ACCEPTED = "ACCEPTED"
    REVISION_REQUIRED = "REVISION_REQUIRED"
    REFUTED = "REFUTED"
    KNOWN_THEOREM = "KNOWN_THEOREM"
    KNOWN_CONDITIONAL = "KNOWN_CONDITIONAL"
    KNOWN_CONDITIONAL_ON_RH = "KNOWN_CONDITIONAL_ON_RH"
    KNOWN_CONDITIONAL_ON_SIMPLE_ZEROS = "KNOWN_CONDITIONAL_ON_SIMPLE_ZEROS"
    KNOWN_CONDITIONAL_ON_ZERO_DENSITY = "KNOWN_CONDITIONAL_ON_ZERO_DENSITY"
    KNOWN_CONDITIONAL_ON_P_NEQ_NP = "KNOWN_CONDITIONAL_ON_P_NEQ_NP"
    KNOWN_CONDITIONAL_ON_ETH = "KNOWN_CONDITIONAL_ON_ETH"
    KNOWN_CONDITIONAL_ON_SETH = "KNOWN_CONDITIONAL_ON_SETH"
    KNOWN_CONDITIONAL_ON_NP_NOT_IN_PPOLY = "KNOWN_CONDITIONAL_ON_NP_NOT_IN_PPOLY"
    KERNEL_CHECKED = "S:KERNEL_CHECKED"
    KERNEL_CHECKED_CONDITIONAL = "S:KERNEL_CHECKED_CONDITIONAL"


class NodeKind(str, Enum):
    """Araştırma Çizgesi Düğüm Tipleri (SYSTEM_BLUEPRINT.md §1)"""
    PROBLEM = "PROBLEM"
    CLAIM = "CLAIM"
    LEMMA = "LEMMA"
    THEOREM = "THEOREM"
    PROOF_STEP = "PROOF_STEP"
    COUNTEREXAMPLE = "COUNTEREXAMPLE"
    ATTACK = "ATTACK"
    EXPERIMENT = "EXPERIMENT"
    SOURCE = "SOURCE"
    FAILURE = "FAILURE"
    RESEARCH_DIRECTION = "RESEARCH_DIRECTION"


class EdgeRelation(str, Enum):
    """Genel Çizge ve İspat Alt Çizgesi İlişkileri (SYSTEM_BLUEPRINT.md §1)"""
    # Genel grafik ilişkileri (çift yönlü veya döngüsel olabilir)
    EQUIVALENT_TO = "EQUIVALENT_TO"
    CONTRADICTS = "CONTRADICTS"
    REVISES = "REVISES"
    ATTACKS = "ATTACKS"
    RELATED_TO = "RELATED_TO"

    # İspat DAG ilişkileri (kesinlikle çevrimsiz olmak zorundadır)
    REQUIRES = "REQUIRES"
    ASSUMES = "ASSUMES"
    APPLIES = "APPLIES"
    DERIVES_FROM = "DERIVES_FROM"
    RESPONDS_TO = "RESPONDS_TO"


class CircularReasoningError(Exception):
    """İspat zincirinde L_n -> ... -> L_n döngüsü oluştuğunda fırlatılır."""
    pass


class SandboxPromotionError(PermissionError):
    """Sandbox / Keşif grafı doğrudan VERIFIED statüsü atamaya çalıştığında fırlatılır."""
    pass


class FirewallViolationError(PermissionError):
    """Kanıt DAG'ı doğrulanmamış keşif düğümünü kanıtlanmış öncül olarak kullanmaya çalıştığında fırlatılır."""
    pass


class RedundantVerificationError(FirewallViolationError):
    """Aynı matematiksel imza 3+ kez doğrulanmış, yeni alan keşfedilmeli."""
    pass


class ImplicitRHAssumptionError(ValueError):
    """Gizli veya döngüsel RH varsayımı (ör. 'spektrumu zeta sıfırları olan öz-eşlenik operatör') tespit edildiğinde fırlatılır."""
    pass


class ImplicitRHViaZeroDistributionError(ImplicitRHAssumptionError):
    """NC-9: Sıfırların kritik doğru üzerinde olduğunu varsayarak (koşulsuz) çıkarım yapıldığında fırlatılır."""
    pass


class ConditionalToUnconditionalPromotionError(PermissionError):
    """NC-10: Koşullu bir savı (KNOWN_CONDITIONAL_*) koşulsuz (VERIFIED/KNOWN_THEOREM) terfi ettirmeye çalışırken fırlatılır."""
    pass


class EulerProductOutsideDomainError(ValueError):
    """NC-11: Euler çarpımını Re(s) > 1 bölgesi dışında veya sınırsız kullanmaya çalışırken fırlatılır."""
    pass


class ContourShiftWithoutTailBoundError(ValueError):
    """NC-12: Kontür kaydırmada kuyruk sınırı (tail bound) veya decay şartı olmaksızın integral hesabı yapıldığında fırlatılır."""
    pass


class ExplicitFormulaTruncationError(ValueError):
    """NC-13: Açık formül (explicit formula) kesilip hata terimi / kalan sınırı verilmediğinde fırlatılır."""
    pass


class ZeroSimplicityAssumptionError(ValueError):
    """NC-14: Sıfırların basitliği (simple zeros) açık bir koşul olmadan varsayıldığında fırlatılır."""
    pass


class NumericalEvidenceAsProofError(PermissionError):
    """NC-15: Sonlu sayıda sıfır hesabı gibi sayısal kanıtları kesin teorem kanıtı (VERIFIED) saymaya çalışırken fırlatılır."""
    pass


class DefinitionDriftError(PermissionError, ValueError):
    """NC-16: Sertifikanın bağlı olduğu tanım hash'i ile güncel kavram tanım hash'i uyuşmadığında fırlatılır."""
    pass


class ImplicitPvsNPAssumptionError(ImplicitRHAssumptionError):
    """Döngüsel / örtük P != NP, P = NP veya NP not in P/poly varsayımı tespit edildiğinde fırlatılır."""
    pass


class RelativizingArgumentError(ValueError):
    """NC-17: Baker-Gill-Solovay (1975) görecelileştirme engelini aşmayan saf kara-kutu / köşegenleştirme P vs NP iddiası."""
    pass


class NaturalProofsBarrierError(ValueError):
    """NC-18: Razborov-Rudich (1997) doğal ispatlar engelini aşmadan P/poly üzerinde doğal özellik ile alt sınır iddiası."""
    pass


class AlgebrizingBarrierError(ValueError):
    """NC-19: Aaronson-Wigderson (2009) cebirselleştirme engelini aşmadan düşük dereceli polinom uzantısı ile P != NP iddiası."""
    pass


class MonotoneToGeneralCircuitOverreachError(ValueError):
    """NC-20: Monoton devre alt sınırından (Tardos 1988 ayrımı olmadan) doğrudan genel P/poly veya P != NP çıkarma hatası."""
    pass


class HeuristicSATTimeAsComplexityProofError(PermissionError):
    """NC-21: Sonlu n doğruluk tablosu taramasını veya ampirik SAT çözücü süresini asimptotik P vs NP kanıtı sayma girişimi."""
    pass


class PolynomialHierarchyCollapseOverreachError(ValueError):
    """NC-22: Koşullu etiket olmadan Polinom Hiyerarşisinin çöküp çökmediğini koşulsuz varsayma hatası."""
    pass


class SpeculationStatus(str, Enum):
    """GPT-6 Astra Faz 2 Çok Boyutlu Keşif Durum Modeli (P2.0).

    Fikir üretme izni geniş; doğruluk statüsü verme yetkisi dar olmalıdır.
    Sandbox yanlış bir şeyi doğru sayma izni değil; henüz doğrulanmamış bir şeyi
    açık statüsüyle geliştirme izni verir.
    """
    NEEDS_DEFINITION = "NEEDS_DEFINITION"
    TESTABLE_CONJECTURE = "TESTABLE_CONJECTURE"
    EMPIRICALLY_SUPPORTED = "EMPIRICALLY_SUPPORTED"
    INCONCLUSIVE = "INCONCLUSIVE"
    COUNTEREXAMPLE_CANDIDATE = "COUNTEREXAMPLE_CANDIDATE"
    FORMALIZATION_CANDIDATE = "FORMALIZATION_CANDIDATE"
    PROVED_UNDER_EXPLICIT_ASSUMPTIONS = "PROVED_UNDER_EXPLICIT_ASSUMPTIONS"
    VERIFIED_TARGET = "VERIFIED_TARGET"
    KNOWN_CONDITIONAL_ON_RH = "KNOWN_CONDITIONAL_ON_RH"
    KNOWN_CONDITIONAL_ON_SIMPLE_ZEROS = "KNOWN_CONDITIONAL_ON_SIMPLE_ZEROS"
    KNOWN_CONDITIONAL_ON_ZERO_DENSITY = "KNOWN_CONDITIONAL_ON_ZERO_DENSITY"
    KNOWN_CONDITIONAL_ON_P_NEQ_NP = "KNOWN_CONDITIONAL_ON_P_NEQ_NP"
    KNOWN_CONDITIONAL_ON_ETH = "KNOWN_CONDITIONAL_ON_ETH"
    KNOWN_CONDITIONAL_ON_SETH = "KNOWN_CONDITIONAL_ON_SETH"
    KNOWN_CONDITIONAL_ON_NP_NOT_IN_PPOLY = "KNOWN_CONDITIONAL_ON_NP_NOT_IN_PPOLY"


@dataclass
class ConceptRecord:
    """GPT-6 Astra Faz 2 Kavram Kaydı Şeması (P2.1).

    İçerik değiştiğinde sürüm (definition_version) değişir.
    Eski deney ve eleştiriler eski sürüme bağlı kalır.
    """
    concept_id: str
    definition_version: int = 1
    informal_motivation: str = ""
    formal_definition: str = ""
    ambient_theory: str = "ComplexAnalysis"  # Örn: FunctionalAnalysis, SpectralTheory, PDE
    assumptions: list[str] = field(default_factory=list)
    claimed_connections: list[str] = field(default_factory=list)
    testable_predictions: list[str] = field(default_factory=list)
    falsification_tests: list[str] = field(default_factory=list)
    known_obstructions: list[str] = field(default_factory=list)
    provenance: dict[str, Any] = field(default_factory=dict)
    resource_budget: dict[str, Any] = field(default_factory=dict)
    is_new_axiom: bool = False  # Yeni Tanım (False) vs Yeni Aksiyom (True)
    definition_hash: str = ""
    assumption_context_hash: str = ""
    definition_state: str = "VERSIONED"
    experimental_state: str = "UNTESTED"
    formalization_state: str = "INFORMAL"
    verification_state: str = "UNVERIFIED"
    created_at: float = field(default_factory=time.time)

    def __post_init__(self) -> None:
        if not self.definition_hash and self.formal_definition:
            import hashlib
            self.definition_hash = hashlib.sha256(self.formal_definition.strip().encode("utf-8")).hexdigest()
        if not self.assumption_context_hash:
            import hashlib
            sorted_assumptions = sorted(str(a).strip() for a in self.assumptions)
            self.assumption_context_hash = hashlib.sha256(";".join(sorted_assumptions).encode("utf-8")).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        return {
            "concept_id": self.concept_id,
            "definition_version": self.definition_version,
            "informal_motivation": self.informal_motivation,
            "formal_definition": self.formal_definition,
            "ambient_theory": self.ambient_theory,
            "assumptions": list(self.assumptions),
            "claimed_connections": list(self.claimed_connections),
            "testable_predictions": list(self.testable_predictions),
            "falsification_tests": list(self.falsification_tests),
            "known_obstructions": list(self.known_obstructions),
            "provenance": dict(self.provenance),
            "resource_budget": dict(self.resource_budget),
            "is_new_axiom": self.is_new_axiom,
            "definition_hash": self.definition_hash,
            "assumption_context_hash": self.assumption_context_hash,
            "definition_state": self.definition_state,
            "experimental_state": self.experimental_state,
            "formalization_state": self.formalization_state,
            "verification_state": self.verification_state,
            "created_at": self.created_at,
        }


@dataclass
class GraphNode:
    id: str
    kind: NodeKind | str
    statement: str
    status: NodeStatus | str = NodeStatus.UNVERIFIED
    created_by: str = ""
    created_at: float = field(default_factory=time.time)
    provenance: dict[str, Any] = field(default_factory=dict)
    properties: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind.value if isinstance(self.kind, Enum) else str(self.kind),
            "statement": self.statement,
            "status": self.status.value if isinstance(self.status, Enum) else str(self.status),
            "created_by": self.created_by,
            "created_at": self.created_at,
            "provenance": self.provenance,
            "properties": self.properties,
        }


@dataclass
class GraphEdge:
    source_id: str
    target_id: str
    relation: EdgeRelation | str
    created_by: str = ""
    created_at: float = field(default_factory=time.time)
    properties: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "target_id": self.target_id,
            "relation": self.relation.value if isinstance(self.relation, Enum) else str(self.relation),
            "created_by": self.created_by,
            "created_at": self.created_at,
            "properties": self.properties,
        }


VALID_AXIOM_STATUSES: frozenset[str] = frozenset({"ASSUMED", "UNPROVEN", "EXTERNAL"})


@dataclass
class ConditionalEdge:
    """Özellik 2.6: S:KERNEL_CHECKED_CONDITIONAL düğümlerin bağımlı olduğu kanıtlanmamış/dış aksiyom kenarı."""

    source_node: str
    depends_on_axiom: str       # Örn: "Turán_inequality_for_shift_n"
    axiom_status: str = "ASSUMED"  # ASSUMED | UNPROVEN | EXTERNAL

    def __post_init__(self) -> None:
        if self.axiom_status not in VALID_AXIOM_STATUSES:
            raise ValueError(
                f"Geçersiz axiom_status: {self.axiom_status!r}. "
                f"İzin verilenler: {sorted(VALID_AXIOM_STATUSES)}"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_node": self.source_node,
            "depends_on_axiom": self.depends_on_axiom,
            "axiom_status": self.axiom_status,
        }

