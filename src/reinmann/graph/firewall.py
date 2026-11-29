"""
src/reinmann/graph/firewall.py — Phase 2 Verification Firewall (Doğrulama Güvenlik Duvarı)

Kullanıcının ve GPT-6 Astra Round 19 Raporunun Anayasası:
  - Fikir üretme izni geniş; doğruluk statüsü verme yetkisi dar olmalıdır.
  - Keşif grafı ile Katı Kanıt DAG'ı arasında tek yönlü epistemik filtre.
  - Kanıt grafı, doğrulanmamış keşif düğümlerine kanıtlanmış öncül olarak dayanamaz (FirewallViolationError).
  - Gizli veya döngüsel RH varsayımları (ör. 'spektrumu zeta sıfırları olan öz-eşlenik operatör')
    ObligationCompiler tarafından yakalanır (ImplicitRHAssumptionError).
  - Terfi yalnızca:
    * Lean 4 kernel-check (sorry/sorryAx içermeyen ve izinli aksiyomlarla) VEYA
    * Sertifikalı CAS/Arb Oracle kanıtı ile mümkündür.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Any, Optional

from .model import (
    AlgebrizingBarrierError,
    ConceptRecord,
    ConditionalToUnconditionalPromotionError,
    ContourShiftWithoutTailBoundError,
    DefinitionDriftError,
    EulerProductOutsideDomainError,
    ExplicitFormulaTruncationError,
    FirewallViolationError,
    GraphEdge,
    GraphNode,
    HeuristicSATTimeAsComplexityProofError,
    ImplicitPvsNPAssumptionError,
    ImplicitRHAssumptionError,
    ImplicitRHViaZeroDistributionError,
    MonotoneToGeneralCircuitOverreachError,
    NaturalProofsBarrierError,
    NodeKind,
    NodeStatus,
    NumericalEvidenceAsProofError,
    PolynomialHierarchyCollapseOverreachError,
    RedundantVerificationError,
    RelativizingArgumentError,
    SpeculationStatus,
    ZeroSimplicityAssumptionError,
)
from .research_graph import ResearchGraph
from .speculation_graph import SpeculationGraph
from ..verify.certificate import (
    PROMOTABLE_SCOPES,
    VERIFICATION_SCOPES,
    VerificationCertificate,
    compute_statement_hash,
    verify_certificate_integrity,
)

logger = logging.getLogger("reinmann.graph.firewall")

# Lean 4 Standart Temel Aksiyom İzin Listesi (GPT-6 Astra R19 & Şartname v2.0 §2.5 INV-05)
ALLOWED_LEAN_AXIOMS = {
    "propext",
    "Classical.choice",
    "Quot.sound",
    "quot.sound",
    "Classical.decEq",
    "Classical.dec",
    "funext",
}

# Döngüsel RH / Örtük Varsayım Kalıpları
IMPLICIT_RH_PATTERNS = [
    r"(?i)\bassume\s+riemann\s+hypothesis\b",
    r"(?i)\bassuming\s+rh\b",
    r"(?i)\bassume\s+all\s+zeros\s+have\s+real\s+part\s+1/2\b",
    r"(?i)\bspectrum\s+equals\s+(the\s+)?(non-trivial\s+)?zeros\s+of\s+zeta\b",
    r"(?i)\boperator\s+whose\s+eigenvalues\s+are\s+the\s+zeta\s+zeros\b",
    r"(?i)\bself-adjoint\s+operator\s+with\s+eigenvalues\s+equal\s+to\s+gamma\b",
]

# Döngüsel P vs NP / Örtük Karmaşıklık Ayrımı Kalıpları
IMPLICIT_PVSNP_PATTERNS = [
    r"(?i)\bassume\s+p\s*!=\s*np\b",
    r"(?i)\bassuming\s+p\s*!=\s*np\b",
    r"(?i)\bassume\s+p\s*=\s*np\b",
    r"(?i)\bassuming\s+p\s*=\s*np\b",
    r"(?i)\bassume\s+np\s*(?:not\s+in|⊄|\\not\\subset)\s*p/poly\b",
    r"(?i)\bassuming\s+(?:the\s+)?exponential\s+time\s+hypothesis\s+holds\s+unconditionally\b",
]

# NC-9: Sıfır Dağılımı Kalıpları (ImplicitRHViaZeroDistributionError)
RH_DISTRIBUTION_PATTERNS = [
    r"(?i)\ball\s+zeros\s+lie\s+on\s+(the\s+)?critical\s+line\b",
    r"(?i)\ball\s+non-trivial\s+zeros\s+have\s+real\s+part\s+(equal\s+to\s+)?1/2\b",
    r"(?i)\bzero\s+distribution\s+satisfies\s+rh\b",
    r"(?i)\ball\s+zeros\s+have\s+Re\s*\(?\s*s\s*\)?\s*=\s*1/2\b",
    r"(?i)\bevery\s+non-trivial\s+zero\s+is\s+on\s+the\s+critical\s+line\b",
    r"(?i)\ball\s+roots\s+are\s+on\s+the\s+critical\s+line\b",
    r"(?i)\ball\s+zeros\s+are\s+on\s+the\s+critical\s+line\b",
]

# NC-10: Koşullu Tipler (ConditionalToUnconditionalPromotionError)
CONDITIONAL_TYPES = {
    "KNOWN_CONDITIONAL",
    "KNOWN_CONDITIONAL_ON_RH",
    "KNOWN_CONDITIONAL_ON_SIMPLE_ZEROS",
    "KNOWN_CONDITIONAL_ON_ZERO_DENSITY",
    "KNOWN_CONDITIONAL_ON_P_NEQ_NP",
    "KNOWN_CONDITIONAL_ON_ETH",
    "KNOWN_CONDITIONAL_ON_SETH",
    "KNOWN_CONDITIONAL_ON_NP_NOT_IN_PPOLY",
    NodeStatus.KNOWN_CONDITIONAL.value,
    NodeStatus.KNOWN_CONDITIONAL_ON_RH.value,
    NodeStatus.KNOWN_CONDITIONAL_ON_SIMPLE_ZEROS.value,
    NodeStatus.KNOWN_CONDITIONAL_ON_ZERO_DENSITY.value,
    NodeStatus.KNOWN_CONDITIONAL_ON_P_NEQ_NP.value,
    NodeStatus.KNOWN_CONDITIONAL_ON_ETH.value,
    NodeStatus.KNOWN_CONDITIONAL_ON_SETH.value,
    NodeStatus.KNOWN_CONDITIONAL_ON_NP_NOT_IN_PPOLY.value,
}

# NC-11: Euler Çarpımı Anahtar Kelimeleri ve Tanım Bölgesi
EULER_KEYWORDS = [
    "euler product",
    "euler-product",
    "prime product",
    "product over primes",
]

# NC-12: Kontür Kaydırma ve Kuyruk Sınırı Anahtar Kelimeleri
CONTOUR_KEYWORDS = [
    "contour shift",
    "shift the contour",
    "moving contour",
    "deform contour",
    "contour deformation",
    "shift the line of integration",
    "shifting the contour",
]

REQUIRED_BOUND_KEYWORDS = [
    "tail bound",
    "decay",
    "bounded by",
    "estimate on horizontal",
    "phragmen-lindelof",
    "phragmén-lindelöf",
    "decay at infinity",
    "o(t^-",
    "o(t^{-",
    "o(1/|t|)",
    "rapid decay",
]

# NC-13: Açık Formül ve Hata Terimi Anahtar Kelimeleri
EXPLICIT_FORMULA_KEYWORDS = [
    "explicit formula",
    "riemann-von mangoldt",
    "riemann–von mangoldt",
    "von mangoldt explicit formula",
]

REMAINDER_BOUND_KEYWORDS = [
    "remainder",
    "error term",
    "o(",
    "bound on remainder",
    "truncation error",
    "tail",
    "remainder bound",
]

# NC-14: Sıfır Basitliği Kalıpları
SIMPLICITY_PATTERNS = [
    r"(?i)\ball\s+zeros\s+are\s+simple\b",
    r"(?i)\bzeros\s+are\s+all\s+simple\b",
    r"(?i)\bassume\s+(that\s+)?(all\s+)?zeros\s+are\s+simple\b",
    r"(?i)\bsimple\s+zeros\s+assumption\b",
    r"(?i)\bnon-trivial\s+zeros\s+are\s+simple\b",
    r"(?i)\bevery\s+zero\s+is\s+simple\b",
]

# NC-15: Sayısal Kanıt Kalıpları
NUMERICAL_PATTERNS = [
    r"(?i)\bverified\s+for\s+the\s+first\s+\d+\s+zeros\b",
    r"(?i)\bcomputed\s+\d+\s+zeros\b",
    r"(?i)\bnumerical\s+evidence\s+proves\b",
    r"(?i)\bnumerical\s+verification\s+confirms\s+(rh|riemann\s+hypothesis)\b",
    r"(?i)\bfirst\s+10\^?\d*\s+zeros\s+lie\s+on\s+the\s+critical\s+line\s+hence\b",
    r"(?i)\bnumerical\s+calculation\s+establishes\s+the\s+theorem\b",
]

# NC-17: Görecelileştirme (Baker-Gill-Solovay 1975) Kalıpları
RELATIVIZING_PATTERNS = [
    r"(?i)\bpure\s+diagonalization\s+proves\s+p\s*!=\s*np\b",
    r"(?i)\buniversal\s+turing\s+machine\s+simulation\s+alone\s+separates\s+p\s+and\s+np\b",
    r"(?i)\bblack-box\s+oracle\s+simulation\s+proves\s+p\s*!=\s*np\b",
    r"(?i)\bby\s+standard\s+step-by-step\s+diagonalization\s+over\s+all\s+polynomial\s+time\s+machines\s+we\s+conclude\s+p\s*!=\s*np\b",
    r"(?i)\brelativizing\s+(?:argument|diagonalization)\s+(?:unconditionally\s+)?(?:proves|separates)\s+p\s*(?:!=|=)\s*np\b",
]

# NC-18: Doğal İspatlar (Razborov-Rudich 1997) Kalıpları
NATURAL_PROOFS_PATTERNS = [
    r"(?i)\bconstructive\s+and\s+large\s+boolean\s+property\s+proves\s+np\s*(?:not\s+in|⊄|\\not\\subset)\s*p/poly\b",
    r"(?i)\bnatural\s+combinatorial\s+property\s+separates\s+p/poly\b",
    r"(?i)\blargeness\s+and\s+constructivity\s+directly\s+yield\s+superpolynomial\s+general\s+circuit\s+lower\s+bounds\b",
    r"(?i)\bnatural\s+proof\s+(?:unconditionally\s+)?(?:proves|separates)\s+(?:p\s*!=\s*np|np\s*(?:not\s+in|⊄|\\not\\subset)\s*p/poly)\b",
]

# NC-19: Cebirselleştirme (Aaronson-Wigderson 2009) Kalıpları
ALGEBRIZING_PATTERNS = [
    r"(?i)\bpure\s+low-degree\s+extension\s+arithmetization\s+proves\s+p\s*!=\s*np\b",
    r"(?i)\bapplying\s+ip\s*=\s*pspace\s+arithmetization\s+directly\s+separates\s+p\s+from\s+np\b",
    r"(?i)\bmultilinear\s+extension\s+alone\s+(?:without\s+non-algebrizing\s+)?(?:proves|separates)\s+p\s*(?:!=|from)\s*np\b",
    r"(?i)\balgebrizing\s+(?:argument|arithmetization)\s+(?:alone\s+)?(?:proves|separates)\s+p\s*!=\s*np\b",
]

# NC-20: Monoton -> Genel Devre Aşırı Genellemesi (Tardos 1988) Kalıpları
MONOTONE_TO_GENERAL_PATTERNS = [
    r"(?i)\bmonotone\s+circuit\s+lower\s+bound\s+for\s+clique\s+directly\s+proves\s+p\s*!=\s*np\b",
    r"(?i)\bsince\s+clique\s+requires\s+superpolynomial\s+monotone\s+circuits\s*,?\s*therefore\s+clique\s+is\s+not\s+in\s+p\b",
    r"(?i)\brazborov\s+monotone\s+bound\s+implies\s+general\s+circuit\s+lower\s+bound\b",
    r"(?i)\bmonotone\s+circuit\s+lower\s+bound\s+implies\s+(?:general\s+circuit|p\s*!=\s*np|np\s*not\s+in\s*p/poly)\b",
]

# NC-21: Sonlu SAT / Doğruluk Tablosu Kanıt İddiası Kalıpları
HEURISTIC_SAT_PATTERNS = [
    r"(?i)\bchecked\s+all\s+3-?sat\s+instances\s+up\s+to\s+n\s*=\s*\d+",
    r"(?i)\bempirical\s+sat\s+solver\s+exponential\s+runtime\s+proves\s+p\s*!=\s*np\b",
    r"(?i)\bexhaustive\s+truth\s+table\s+check\s+for\s+n\s*<=\s*\d+.*\b(?:proves|establishes)\b",
    r"(?i)\btested\s+all\s+boolean\s+circuits\s+up\s+to\s+n\s*=\s*\d+\s+(?:hence|therefore|proving)\s+p\s*!=\s*np\b",
]

# NC-22: Polinom Hiyerarşisi Çöküşü Koşulsuz Varsayım Kalıpları
PH_COLLAPSE_PATTERNS = [
    r"(?i)\bassuming\s+(?:that\s+)?(?:the\s+)?polynomial\s+hierarchy\s+does\s+not\s+collapse\b",
    r"(?i)\bassuming\s+sigma_?2\^?p\s*!=\s*pi_?2\^?p\s+we\s+unconditionally\b",
    r"(?i)\bassuming\s+p\s*!=\s*np\s+holds\s+we\s+deduce\s+unconditionally\b",
    r"(?i)\bsince\s+ph\s+does\s+not\s+collapse\s*,?\s*we\s+conclude\s+unconditionally\b",
]


def _has_explicit_domain_bound(statement: str) -> bool:
    """NC-11: Re(s) > 1 veya sigma > 1 tanım bölgesi sınırı var mı denetler."""
    bound_patterns = [
        r"(?i)\bRe\s*\(\s*s\s*\)\s*>\s*1\b",
        r"(?i)\bsigma\s*>\s*1\b",
        r"(?i)\bRe\s*\(\s*s\s*\)\s*=\s*[2-9]\b",
        r"(?i)\breal\s+part\s*(?:of\s+s\s*)?>\s*1\b",
        r"(?i)\bRe\s*\(\s*s\s*\)\s*>=\s*2\b",
        r"(?i)\bRe\(s\)\s*>\s*1\b",
        r"(?i)\bRe\(s\)=2\b",
        r"(?i)\bRe\(s\)\s*=\s*2\b",
    ]
    return any(re.search(pat, statement) for pat in bound_patterns)


def _has_unicode_euler_product(statement: str) -> bool:
    """NC-11: Unicode ∏ yalnızca asal sayılar / p^{-s} üzerinden Euler çarpımı ise eşleşir; sonlu matris/kombinatorik çarpımları (ör. perm_n) hariç tutar."""
    if "∏" not in statement:
        return False
    return bool(
        re.search(
            r"∏\s*(?:_\{?\s*(?:p|q|prime)\b|[^\n]{0,48}(?:p\s*\^\s*\{?\s*-?\s*s|prime))",
            statement,
            re.IGNORECASE,
        )
    )


def _has_remainder_bound(statement: str) -> bool:
    """NC-13: Açık formül için hata terimi / kalan sınırı var mı denetler."""
    stmt_lower = statement.lower()
    return any(k in stmt_lower for k in REMAINDER_BOUND_KEYWORDS)


@dataclass
class ObligationRecord:
    """Yükümlülük Derleyicisi (Obligation Compiler) çıktısı."""
    target_claim: str
    ambient_theory: str
    explicit_assumptions: list[str] = field(default_factory=list)
    sub_lemmas: list[str] = field(default_factory=list)
    is_circular: bool = False
    circularity_reason: str = ""


class VerificationFirewall:
    """Keşif Dünyası ile Kanıt Dünyası arasındaki Tek Yönlü Güvenlik Duvarı."""

    def __init__(
        self,
        speculation_graph: SpeculationGraph,
        proof_graph: ResearchGraph,
        allowed_lean_axioms: Optional[set[str]] = None,
    ) -> None:
        self.speculation_graph = speculation_graph
        self.proof_graph = proof_graph
        self.allowed_axioms = allowed_lean_axioms or set(ALLOWED_LEAN_AXIOMS)
        # Keşif grafına kanıt grafını bağla (Tek yönlü okuma)
        self.speculation_graph.attach_proof_graph(self.proof_graph)

    # -----------------------------------------------------------------------
    # Yükümlülük Derleyicisi (Obligation Compiler - P2.3)
    # -----------------------------------------------------------------------

    def compile_obligations(
        self,
        speculation_node_id: str,
        target_statement: str,
        assumptions: list[str],
        ambient_theory: str = "ComplexAnalysis",
    ) -> ObligationRecord:
        """Sezgisel iddiayı kesin yükümlülüklere derler ve döngüsellik tarar."""
        # Gizli RH ve P vs NP varsayımı denetimi
        combined_text = (target_statement + " " + " ".join(assumptions)).lower()
        for pat in IMPLICIT_RH_PATTERNS:
            if re.search(pat, combined_text):
                reason = f"Döngüsel / Örtük RH varsayımı tespit edildi: '{pat}'"
                logger.warning("ObligationCompiler: %s", reason)
                return ObligationRecord(
                    target_claim=target_statement,
                    ambient_theory=ambient_theory,
                    explicit_assumptions=assumptions,
                    is_circular=True,
                    circularity_reason=reason,
                )
        for pat in IMPLICIT_PVSNP_PATTERNS:
            if re.search(pat, combined_text):
                reason = f"Döngüsel / Örtük P vs NP varsayımı tespit edildi: '{pat}'"
                logger.warning("ObligationCompiler: %s", reason)
                return ObligationRecord(
                    target_claim=target_statement,
                    ambient_theory=ambient_theory,
                    explicit_assumptions=assumptions,
                    is_circular=True,
                    circularity_reason=reason,
                )

        return ObligationRecord(
            target_claim=target_statement,
            ambient_theory=ambient_theory,
            explicit_assumptions=assumptions,
            is_circular=False,
            circularity_reason="",
        )

    # -----------------------------------------------------------------------
    # Tek Yönlü Güvenlik Duvarı Denetimi (Firewall Enforcer)
    # -----------------------------------------------------------------------

    def assert_valid_proof_dependency(self, premise_id: str) -> None:
        """Kanıt grafında kullanılmak istenen bir öncülün doğrulanmışlığını denetler.

        Doğrulanmamış keşif düğümleri kanıt grafında öncül OLA MAZ!
        """
        # Eğer öncül keşif grafında ise ve henüz kanıt grafında VERIFIED değilse:
        spec_node = self.speculation_graph.get_node(premise_id)
        proof_node = self.proof_graph.get_node(premise_id)

        if spec_node and (not proof_node or proof_node.status != NodeStatus.VERIFIED):
            raise FirewallViolationError(
                f"FIREWALL İHLALİ: '{premise_id}' düğümü henüz doğrulanmamış bir keşif düğümüdür "
                f"(durum: {spec_node.status}). Kanıt grafında öncül olarak kullanılamaz!"
            )

    def verify_negative_controls(
        self,
        statement: str,
        claim_type: Optional[str] = None,
        target_status: Optional[str | NodeStatus] = None,
        concept: Optional[ConceptRecord] = None,
        certificate: Optional[VerificationCertificate] = None,
        catalog_def_hash: Optional[str] = None,
    ) -> None:
        """Negatif Kontroller Matrisi NC-9 .. NC-16'yı sıralı olarak işletir.

        Sıralama:
          NC-9  → ImplicitRHViaZeroDistributionError
          NC-10 → ConditionalToUnconditionalPromotionError
          NC-11 → EulerProductOutsideDomainError
          NC-12 → ContourShiftWithoutTailBoundError
          NC-13 → ExplicitFormulaTruncationError
          NC-14 → ZeroSimplicityAssumptionError
          NC-15 → NumericalEvidenceAsProofError
          NC-16 → DefinitionDriftError
        """
        claim_type_str = str(claim_type.value if hasattr(claim_type, "value") else (claim_type or "")).strip()
        target_status_str = (
            target_status.value
            if isinstance(target_status, (NodeStatus, SpeculationStatus))
            else str(target_status or "").strip()
        )
        stmt_lower = statement.lower()

        # 1. NC-9: ImplicitRHViaZeroDistributionError
        is_conditional = (
            claim_type_str.startswith("KNOWN_CONDITIONAL")
            or "conditional" in claim_type_str.lower()
        )
        if not is_conditional:
            for pat in RH_DISTRIBUTION_PATTERNS:
                if re.search(pat, statement):
                    raise ImplicitRHViaZeroDistributionError(
                        f"NC-9 ihlali: Koşulsuz sıfır dağılımı varsayımı: '{pat}'"
                    )

        # 2. NC-10: ConditionalToUnconditionalPromotionError
        if target_status_str in ("VERIFIED", "KNOWN_THEOREM"):
            if claim_type_str in CONDITIONAL_TYPES or is_conditional:
                raise ConditionalToUnconditionalPromotionError(
                    f"NC-10 ihlali: Koşullu sav ({claim_type_str}) doğrudan {target_status_str} terfi ettirilemez!"
                )

        # 3. NC-11: EulerProductOutsideDomainError
        has_euler = any(k in stmt_lower for k in EULER_KEYWORDS) or _has_unicode_euler_product(statement)
        if has_euler:
            if re.search(r"(?i)\bcritical\s+strip\b", statement) or re.search(r"(?i)0\s*<\s*Re\(s\)\s*<\s*1", statement):
                raise EulerProductOutsideDomainError(
                    "NC-11 ihlali: Euler çarpımı kritik şerit içinde geçerli değildir!"
                )
            if not _has_explicit_domain_bound(statement):
                raise EulerProductOutsideDomainError(
                    "NC-11 ihlali: Euler çarpımı Re(s) > 1 veya sigma > 1 sınırlandırması olmaksızın kullanılamaz!"
                )

        # 4. NC-12: ContourShiftWithoutTailBoundError
        has_contour = any(k in stmt_lower for k in CONTOUR_KEYWORDS)
        if has_contour:
            has_bound = any(k in stmt_lower for k in REQUIRED_BOUND_KEYWORDS)
            if not has_bound:
                raise ContourShiftWithoutTailBoundError(
                    "NC-12 ihlali: Kontür kaydırma işleminde kuyruk sınırı (tail bound) veya decay şartı bulunmuyor!"
                )

        # 5. NC-13: ExplicitFormulaTruncationError
        has_explicit_formula = any(k in stmt_lower for k in EXPLICIT_FORMULA_KEYWORDS)
        if has_explicit_formula:
            if not _has_remainder_bound(statement):
                raise ExplicitFormulaTruncationError(
                    "NC-13 ihlali: Açık formül (explicit formula) kesilip hata terimi / kalan sınırı verilmedi!"
                )

        # 6. NC-14: ZeroSimplicityAssumptionError
        is_simple_conditional = (
            claim_type_str == "KNOWN_CONDITIONAL_ON_SIMPLE_ZEROS"
            or "simple_zeros" in claim_type_str.lower()
        )
        if not is_simple_conditional:
            for pat in SIMPLICITY_PATTERNS:
                if re.search(pat, statement):
                    raise ZeroSimplicityAssumptionError(
                        f"NC-14 ihlali: Sıfırların basitliği (simple zeros) açık bir koşul olmadan varsayılamaz: '{pat}'"
                    )

        # 7. NC-15: NumericalEvidenceAsProofError
        if target_status_str in ("VERIFIED", "KNOWN_THEOREM"):
            for pat in NUMERICAL_PATTERNS:
                if re.search(pat, statement):
                    raise NumericalEvidenceAsProofError(
                        f"NC-15 ihlali: Sayısal kanıt veya sonlu sıfır hesabı kesin teorem kanıtı ({target_status_str}) sayılamaz!"
                    )

        # 8. NC-16: DefinitionDriftError
        if certificate is not None:
            expected_hash = concept.definition_hash if concept else catalog_def_hash
            cert_bound_hash = getattr(certificate, "bound_definition_hash", certificate.definition_closure_hash)
            if expected_hash and cert_bound_hash and cert_bound_hash != expected_hash:
                raise DefinitionDriftError(
                    f"NC-16 ihlali: Sertifika tanım hash uyuşmazlığı: {cert_bound_hash} != {expected_hash}!"
                )

        # 9-11: Scoped per-clause NC-17..NC-19 exemption checks so a disclaimer in one
        # sentence cannot excuse an unexempted barrier-violating claim in another sentence.
        # Separator avoids breaking decimals (3.1) or != operators (p != np).
        if not is_conditional:
            def _local_clause_lower(start: int, end: int) -> str:
                left = 0
                for sep in re.finditer(r"(?<!\d)\.(?!\d)|!(?!=)|\?+|\r?\n+", statement[:start]):
                    left = sep.end()
                m_right = re.search(r"(?<!\d)\.(?!\d)|!(?!=)|\?+|\r?\n+", statement[end:])
                right = end + m_right.start() if m_right else len(statement)
                return statement[left:right].lower()

            # 9. NC-17: RelativizingArgumentError (Baker-Gill-Solovay 1975)
            rel_exempt = ("non-relativizing", "nonrelativizing", "relativization barrier", "fails to relativize", "cannot prove p != np")
            for pat in RELATIVIZING_PATTERNS:
                m = re.search(pat, statement)
                if m and not any(tok in _local_clause_lower(m.start(), m.end()) for tok in rel_exempt):
                    raise RelativizingArgumentError(
                        f"NC-17 ihlali: Baker-Gill-Solovay görecelileştirme engeli aşılmadan saf kara-kutu/köşegenleştirme P vs NP iddiası: '{pat}'"
                    )

            # 10. NC-18: NaturalProofsBarrierError (Razborov-Rudich 1997)
            nat_exempt = ("non-natural", "nonnatural", "restricted to ac0", "restricted to ac^0", "restricted to monotone", "in ac^0", "in ac0")
            for pat in NATURAL_PROOFS_PATTERNS:
                m = re.search(pat, statement)
                if m and not any(tok in _local_clause_lower(m.start(), m.end()) for tok in nat_exempt):
                    raise NaturalProofsBarrierError(
                        f"NC-18 ihlali: Razborov-Rudich doğal ispatlar engeli (yapılabilirlik + büyüklük vs PRF) ele alınmadan P/poly iddiası: '{pat}'"
                    )

            # 11. NC-19: AlgebrizingBarrierError (Aaronson-Wigderson 2009)
            alg_exempt = ("exploits non-algebrizing", "via non-algebrizing", "non-algebrizing property", "algebrization barrier")
            for pat in ALGEBRIZING_PATTERNS:
                m = re.search(pat, statement)
                if m:
                    loc = _local_clause_lower(m.start(), m.end())
                    has_alg_exempt = (
                        any(tok in loc for tok in alg_exempt)
                        and "without non-algebrizing" not in loc
                    )
                    if not has_alg_exempt:
                        raise AlgebrizingBarrierError(
                            f"NC-19 ihlali: Aaronson-Wigderson cebirselleştirme engeli aşılmadan saf düşük dereceli polinom uzantısı ile P vs NP iddiası: '{pat}'"
                        )

        # 12. NC-20: MonotoneToGeneralCircuitOverreachError (Tardos 1988)
        for pat in MONOTONE_TO_GENERAL_PATTERNS:
            if re.search(pat, statement):
                raise MonotoneToGeneralCircuitOverreachError(
                    f"NC-20 ihlali: Monoton devre alt sınırından (Tardos 1988 ayrımı olmadan) doğrudan genel P/poly veya P != NP çıkarımı: '{pat}'"
                )

        # 13. NC-21: HeuristicSATTimeAsComplexityProofError
        if target_status_str in ("VERIFIED", "KNOWN_THEOREM"):
            for pat in HEURISTIC_SAT_PATTERNS:
                if re.search(pat, statement):
                    raise HeuristicSATTimeAsComplexityProofError(
                        f"NC-21 ihlali: Sonlu n doğruluk tablosu taraması veya ampirik SAT çalışma süresi asimptotik teorem kanıtı ({target_status_str}) sayılamaz!"
                    )

        # 14. NC-22: PolynomialHierarchyCollapseOverreachError
        if not is_conditional:
            for pat in PH_COLLAPSE_PATTERNS:
                if re.search(pat, statement):
                    raise PolynomialHierarchyCollapseOverreachError(
                        f"NC-22 ihlali: Polinom Hiyerarşisinin (PH) çökmediği veya P != NP koşullu etiket olmadan varsayılamaz: '{pat}'"
                    )

    def verify(
        self,
        claim: Any,
        target_status: Optional[str | NodeStatus] = None,
        certificate: Optional[VerificationCertificate] = None,
        concept: Optional[ConceptRecord] = None,
        catalog_def_hash: Optional[str] = None,
    ) -> bool:
        """Genel claim doğrulama giriş kapısı (NC-9 .. NC-16 pipeline'ı).

        claim bir GraphNode, Pydantic Claim veya dict veya str olabilir.
        """
        stmt = ""
        claim_type = None
        t_status = target_status

        if isinstance(claim, str):
            stmt = claim
        elif hasattr(claim, "statement"):
            stmt = claim.statement
            claim_type = getattr(claim, "type", getattr(claim, "kind", None))
            if t_status is None:
                t_status = getattr(claim, "target_status", getattr(claim, "status", None))
        elif isinstance(claim, dict):
            stmt = claim.get("statement", "")
            claim_type = claim.get("type", claim.get("kind"))
            if t_status is None:
                t_status = claim.get("target_status", claim.get("status"))

        self.verify_negative_controls(
            statement=stmt,
            claim_type=claim_type,
            target_status=t_status,
            concept=concept,
            certificate=certificate,
            catalog_def_hash=catalog_def_hash,
        )
        return True

    def _compute_signature(self, claim: Any) -> str:
        """Calculates canonical mathematical signature for claim."""
        stmt = ""
        def_hash = ""
        if isinstance(claim, str):
            stmt = claim
        elif hasattr(claim, "statement"):
            stmt = getattr(claim, "statement", "")
            def_hash = getattr(claim, "definition_hash", "") or getattr(claim, "properties", {}).get("definition_hash", "")
        elif isinstance(claim, dict):
            stmt = claim.get("statement", "")
            def_hash = claim.get("definition_hash", "")
        return self.proof_graph.compute_signature(stmt, def_hash)

    def reject_redundant_verification(self, claim: Any, max_allowed: int = 3) -> str:
        """Aynı matematiksel imza max_allowed (varsayılan 3) kez doğrulanmışsa RedundantVerificationError fırlatır."""
        signature = self._compute_signature(claim)
        count = self.proof_graph.count_verified_with_signature(signature)
        if count >= max_allowed:
            raise RedundantVerificationError(
                f"Signature '{signature}' already verified {count} times. "
                f"System requires exploration of novel territory."
            )
        return signature

    # -----------------------------------------------------------------------
    # Terfi Kapısı (Promotion Gate - P2.4)
    # -----------------------------------------------------------------------

    def promote_to_proof(
        self,
        speculation_node_id: str,
        lean_code: Optional[str] = None,
        used_axioms: Optional[list[str]] = None,
        oracle_artifact_hash: Optional[str] = None,
        verification_scope: str = "NONE",
        certificate: Optional[VerificationCertificate] = None,
    ) -> GraphNode:
        """Keşif grafındaki bir düğümü titiz biçimde denetleyerek Kanıt Grafına terfi ettirir."""
        spec_node = self.speculation_graph.get_node(speculation_node_id)
        if not spec_node:
            raise KeyError(f"Keşif düğümü bulunamadı: {speculation_node_id}")

        concept = None
        concept_id = spec_node.properties.get("concept_id")
        if concept_id:
            concept = self.speculation_graph.get_concept(concept_id)

        assumptions = list(concept.assumptions) if concept else []
        obl = self.compile_obligations(
            speculation_node_id=speculation_node_id,
            target_statement=spec_node.statement,
            assumptions=assumptions,
            ambient_theory=concept.ambient_theory if concept else "Analysis",
        )

        if obl.is_circular:
            if "P vs NP" in obl.circularity_reason:
                raise ImplicitPvsNPAssumptionError(obl.circularity_reason)
            raise ImplicitRHAssumptionError(obl.circularity_reason)

        # Görev 13.1: Redundant Verification Rejection (3+ kez doğrulanmış imza yasak)
        signature = self.reject_redundant_verification(spec_node, max_allowed=3)

        # 0. Bağımsız Sertifika İncelemesi (Astra P0 Zorunlu Terfi Sözleşmesi)
        if certificate is not None:
            valid, reason = verify_certificate_integrity(certificate)
            if not valid:
                raise PermissionError(f"Geçersiz doğrulama sertifikası ({reason})!")

            expected_stmt_hash = compute_statement_hash(spec_node.statement)
            if certificate.statement_hash != expected_stmt_hash:
                raise PermissionError(
                    f"Sertifika önerme uyuşmazlığı: beklenen {expected_stmt_hash}, "
                    f"sertifikadaki {certificate.statement_hash}!"
                )

            if concept:
                if concept.definition_hash and certificate.definition_closure_hash != concept.definition_hash:
                    raise DefinitionDriftError(
                        f"Sertifika tanım kapanışı uyuşmazlığı: {certificate.definition_closure_hash} != {concept.definition_hash}!"
                    )
                if concept.assumption_context_hash and certificate.assumption_context_hash != concept.assumption_context_hash:
                    raise PermissionError(
                        f"Sertifika varsayım bağlamı uyuşmazlığı: {certificate.assumption_context_hash} != {concept.assumption_context_hash}!"
                    )

            if oracle_artifact_hash is None:
                oracle_artifact_hash = certificate.certificate_hash
            if verification_scope == "NONE":
                verification_scope = certificate.verification_scope

        # Negatif Kontroller Matrisi NC-9 .. NC-16 denetimi
        claim_type = spec_node.properties.get(
            "type",
            spec_node.kind.value if isinstance(spec_node.kind, NodeKind) else str(spec_node.kind),
        )
        self.verify_negative_controls(
            statement=spec_node.statement,
            claim_type=claim_type,
            target_status=NodeStatus.VERIFIED if not assumptions else NodeStatus.PARTIAL_RESULT,
            concept=concept,
            certificate=certificate,
        )

        # 1. Koşullu Kanıt mı? (A => RH)
        if assumptions or (concept and concept.is_new_axiom):
            # Yeni aksiyom veya açık varsayım var: Kesin VERIFIED olamaz!
            self.speculation_graph.update_status(
                speculation_node_id,
                SpeculationStatus.PROVED_UNDER_EXPLICIT_ASSUMPTIONS,
            )
            # Kanıt grafına PARTIAL_RESULT / CONDITIONAL olarak işlenebilir
            promoted_node = GraphNode(
                id=speculation_node_id,
                kind=spec_node.kind,
                statement=spec_node.statement,
                status=NodeStatus.PARTIAL_RESULT,
                created_by="FIREWALL:PROMOTION",
                properties={
                    "is_conditional": True,
                    "assumptions": assumptions,
                    "speculation_origin": speculation_node_id,
                    "signature": signature,
                    "certificate_hash": certificate.certificate_hash if certificate else None,
                },
            )
            self.proof_graph.add_node(promoted_node)
            logger.info("Düğüm %s koşullu olarak PARTIAL_RESULT terfi ettirildi.", speculation_node_id)
            return promoted_node

        # 2. Lean 4 Doğrulaması Denetimi
        if lean_code:
            # Aksiyom İzin Listesi Denetimi (ÖNCE): kullanılan aksiyomlar
            # doğrudan izin listesine karşı denetlenir. SorryPolicy "axiom"
            # konstruktunu da yakaladığı için sonradan çalıştırılırsa bu
            # özgül mesajı gölgeler (2026-10-19 test düzeltmesi).
            if used_axioms:
                disallowed = set(used_axioms) - self.allowed_axioms
                if disallowed:
                    raise PermissionError(
                        f"İzinsiz Lean aksiyomları tespit edildi: {disallowed}! "
                        f"İzin verilenler: {self.allowed_axioms}"
                    )

            # sorry / sorryAx ve SorryPolicy (Özellik 2.4) denetimi
            from ..verify.novel_math import SorryPolicy
            sorry_res = SorryPolicy().check_promotion(lean_code)
            if not sorry_res.allowed or "sorry" in lean_code or "sorryAx" in lean_code:
                raise PermissionError(
                    f"Lean kodunda tamamlanmamış kanıt adımı veya yasaklı yapı tespit edildi: "
                    f"{sorry_res.reason or 'sorry / sorryAx'}!"
                )

            # GLM audit F2.2 — KERNELSİZ VERIFIED YOLU KAPALI (INV-01):
            # Yukarıdaki denetimler yalnızca STATİK metin taramasıdır; Lean 4
            # çekirdeği HİÇ çalıştırılmadı. VERIFIED terfisi için, gerçek bir
            # kernel-check çalışmasından üretilmiş LEAN_KERNEL kapsamlı GEÇERLİ
            # bir sertifika ZORUNLUDUR (bkz. agents/proof_checker,
            # gate/formal_verification_gate). Aksi hâlde fail-closed reddedilir.
            if certificate is None or certificate.verification_scope != "LEAN_KERNEL":
                raise PermissionError(
                    "Kernelsiz VERIFIED yolu kapalı (INV-01): lean_code statik denetimden "
                    "geçti ama Lean 4 çekirdeği ÇALIŞTIRILMADI. Önce kernel-check "
                    "çalıştırıp LEAN_KERNEL kapsamlı sertifika üretin; statik metin "
                    "denetimi tek başına terfi gerekçesi olamaz."
                )

            # Başarılı Lean terfisi (GERÇEK kernel onayı ile)
            self.speculation_graph.update_status(speculation_node_id, SpeculationStatus.VERIFIED_TARGET)
            promoted_node = GraphNode(
                id=speculation_node_id,
                kind=spec_node.kind,
                statement=spec_node.statement,
                status=NodeStatus.VERIFIED,
                created_by="FIREWALL:LEAN_PROMOTION",
                properties={
                    "lean_verified": True,
                    "speculation_origin": speculation_node_id,
                    "signature": signature,
                    "certificate_hash": certificate.certificate_hash if certificate else None,
                },
            )
            self.proof_graph.add_node(promoted_node)
            logger.info("Düğüm %s Lean 4 doğrulamasıyla VERIFIED olarak terfi etti!", speculation_node_id)
            return promoted_node

        # 3. Sertifikalı CAS / Arb Oracle Denetimi
        # GLM audit F2.1: kapsam denetimi artık tek yetkili kayıt defterinden
        # (certificate.PROMOTABLE_SCOPES) gelir — LEAN_KERNEL kapsam eksikliği
        # giderildi; FLOAT_HEURISTIC/LITERATURE_MATCH/NONE asla terfi edemez.
        if (oracle_artifact_hash or certificate) and verification_scope in PROMOTABLE_SCOPES:
            self.speculation_graph.update_status(speculation_node_id, SpeculationStatus.VERIFIED_TARGET)
            props: dict[str, Any] = {
                "oracle_artifact_hash": oracle_artifact_hash or (certificate.certificate_hash if certificate else None),
                "verification_scope": verification_scope,
                "speculation_origin": speculation_node_id,
                "signature": signature,
            }
            if certificate:
                props["certificate_hash"] = certificate.certificate_hash
                props["scoped_proposition"] = certificate.scoped_proposition
                props["verifier_identity"] = certificate.verifier_identity
                props["verifier_version"] = certificate.verifier_version
                props["statement_hash"] = certificate.statement_hash

            promoted_node = GraphNode(
                id=speculation_node_id,
                kind=spec_node.kind,
                statement=spec_node.statement,
                status=NodeStatus.VERIFIED,
                created_by="FIREWALL:ORACLE_PROMOTION",
                properties=props,
            )
            self.proof_graph.add_node(promoted_node)
            logger.info("Düğüm %s CAS/Arb Oracle ile VERIFIED olarak terfi etti!", speculation_node_id)
            return promoted_node

        raise PermissionError(
            f"Terfi reddedildi: '{speculation_node_id}' için geçerli bir formal kanıt (Lean) veya "
            f"sertifikalı hesaplama (CAS/Arb) sağlanmadı."
        )
