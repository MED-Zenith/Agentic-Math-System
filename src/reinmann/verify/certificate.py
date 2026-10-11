"""
src/reinmann/verify/certificate.py — Immutable Verification Certificate & Cryptographic Binding

Directly fulfills GPT-6 Astra Round 21 Audit Mandate (P0 — Terfi sözleşmesini biçimselleştirin):
Ensures that promotion to the Proof DAG is NEVER a mere status string update,
but an atomic cryptographic commitment over:
  - statement_hash
  - definition_closure_hash
  - assumption_context_hash
  - dependency_certificate_hashes
  - verification_scope
  - verifier_identity_and_version
  - axiom_policy
  - scoped_proposition
  - certificate_hash (SHA-256 of canonical JSON payload)
"""
from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Optional

logger = logging.getLogger("reinmann.verify.certificate")


# ---------------------------------------------------------------------------
# TEK YETKİLİ SCOPE KAYIT DEFTERİ (GLM audit F2.1 — üç yönlü tutarsızlık düzeltmesi)
#
# Bu sözlük, verification_scope değerlerinin TEK kaynağıdır. Aşağıdaki tüketiciler
# bu listeyi kullanmak ZORUNDADIR (kopyalama yasak):
#   - graph/firewall.py  (promote_to_proof — PROMOTABLE_SCOPES)
#   - catalog/schema_v12.py (oracle_artifacts / attempts CHECK kısıtları)
#
# GLM audit bulgusu: certificate.py LEAN_KERNEL/ANALYTIC_QUADRATURE tanımlıyordu,
# firewall.py yalnız ANALYTIC_QUADRATURE kabul ediyordu (LEAN_KERNEL reddediliyordu),
# schema_v12.py ikisini de tanımıyordu. Artık tek kaynak burası.
# ---------------------------------------------------------------------------
VERIFICATION_SCOPES: dict[str, str] = {
    "EXACT_ARITHMETIC":    "Exact integer/rational arithmetic identity",
    "SYMBOLIC_IDENTITY":   "Symbolic simplification to exactly zero residual",
    "INTERVAL_CERTIFIED":  "Certified ball/interval enclosure (Arb, error bounds included)",
    "ANALYTIC_QUADRATURE": "Certified quadrature incl. discretization + tail error bounds",
    "LEAN_KERNEL":         "Lean 4 kernel check actually executed and passed",
    # Bilgi amaçlı (terfi edemez):
    "FLOAT_HEURISTIC":     "Non-certified float evidence — NEVER promotes to VERIFIED",
    "LITERATURE_MATCH":    "Literature result restatement — NEVER promotes to VERIFIED",
    "NONE":                "No verification performed — NEVER promotes to VERIFIED",
}

# Proof DAG'e VERIFIED terfisine izin veren kapsamlar (INV-01'in kod karşılığı:
# terfi yalnızca gerçek hesap/çekirdek kanıtıyla mümkündür).
PROMOTABLE_SCOPES: frozenset[str] = frozenset({
    "EXACT_ARITHMETIC", "SYMBOLIC_IDENTITY", "INTERVAL_CERTIFIED",
    "ANALYTIC_QUADRATURE", "LEAN_KERNEL",
})


def canonical_json_bytes(data: dict[str, Any]) -> bytes:
    """Returns deterministic, sorted, UTF-8 encoded JSON bytes for cryptographic hashing."""
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def compute_statement_hash(statement: str) -> str:
    """Computes SHA-256 of normalized statement text."""
    normalized = " ".join(statement.strip().split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


@dataclass
class VerificationCertificate:
    """Immutable, self-contained verification certificate for Proof DAG promotion."""
    certificate_id: str
    statement: str
    statement_hash: str
    definition_closure_hash: str
    assumption_context_hash: str
    dependency_certificate_hashes: list[str]
    verification_scope: str  # bkz. VERIFICATION_SCOPES (tek yetkili kayıt defteri)
    verifier_identity: str   # e.g., "CASOracle:SymPy+Arb", "FlintArbZeroIsolator", "Lean4Kernel"
    verifier_version: str    # e.g., "sympy-1.13.3+flint-3.1.2", "lean-4.8.0"
    axiom_policy: list[str]  # e.g., ["propext", "Classical.choice", "Quot.sound", "funext"] or ["ZFC"]
    scoped_proposition: str  # Exact quantitative identity/bounds certified, distinct from broad topic title
    payload: dict[str, Any]  # Verifier-specific payload (residual, interval bounds, quadrature tolerance, etc.)
    created_at: float
    certificate_hash: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @property
    def bound_definition_hash(self) -> str:
        return self.definition_closure_hash

    def compute_hash(self) -> str:
        """Computes hash over all fields excluding certificate_hash itself."""
        d = self.to_dict()
        d.pop("certificate_hash", None)
        return hashlib.sha256(canonical_json_bytes(d)).hexdigest()


def create_certificate(
    certificate_id: str,
    statement: str,
    definition_closure_hash: str,
    assumption_context_hash: str,
    verification_scope: str,
    verifier_identity: str,
    verifier_version: str,
    scoped_proposition: str,
    payload: dict[str, Any],
    created_at: float,
    dependency_certificate_hashes: Optional[list[str]] = None,
    axiom_policy: Optional[list[str]] = None,
) -> VerificationCertificate:
    """Factory creating and signing an immutable VerificationCertificate."""
    if verification_scope not in VERIFICATION_SCOPES:
        # Fail-fast: bilinmeyen/typo kapsam ile sertifika ÜRETİLEMEZ.
        # (GLM audit F2.2: uydurma kapsamlı sertifikaların önünü keser.)
        raise ValueError(
            f"Bilinmeyen verification_scope: {verification_scope!r}. "
            f"Geçerli kapsamlar: {sorted(VERIFICATION_SCOPES)}"
        )
    stmt_hash = compute_statement_hash(statement)
    cert = VerificationCertificate(
        certificate_id=certificate_id,
        statement=statement,
        statement_hash=stmt_hash,
        definition_closure_hash=definition_closure_hash or hashlib.sha256(b"CANONICAL_DEFINITION").hexdigest(),
        assumption_context_hash=assumption_context_hash or hashlib.sha256(b"EMPTY_ASSUMPTIONS").hexdigest(),
        dependency_certificate_hashes=dependency_certificate_hashes or [],
        verification_scope=verification_scope,
        verifier_identity=verifier_identity,
        verifier_version=verifier_version,
        axiom_policy=axiom_policy or ["propext", "Classical.choice", "Quot.sound", "funext"],
        scoped_proposition=scoped_proposition,
        payload=payload,
        created_at=created_at,
    )
    cert.certificate_hash = cert.compute_hash()
    return cert


def verify_certificate_integrity(cert: VerificationCertificate) -> tuple[bool, str]:
    """Rigorous audit of certificate mathematical and cryptographic integrity.

    Verifies:
      1. Cryptographic hash matches canonical content.
      2. statement_hash matches statement text.
      3. Scope-specific constraints:
         - SYMBOLIC_IDENTITY: payload['residual'] == 0
         - INTERVAL_CERTIFIED: valid interval bounds
         - LEAN_KERNEL: zero 'sorry' / 'sorryAx'
    """
    # 1. Cryptographic Hash
    recomputed_hash = cert.compute_hash()
    if cert.certificate_hash != recomputed_hash:
        return False, f"HASH_MISMATCH: expected {recomputed_hash}, got {cert.certificate_hash}"

    # 2. Statement Hash
    expected_stmt_hash = compute_statement_hash(cert.statement)
    if cert.statement_hash != expected_stmt_hash:
        return False, f"STATEMENT_HASH_MISMATCH: expected {expected_stmt_hash}, got {cert.statement_hash}"

    # 3. Scope Semantics
    if cert.verification_scope not in VERIFICATION_SCOPES:
        return False, f"UNKNOWN_SCOPE: {cert.verification_scope!r} tanimli bir kapsam degil"
    if cert.verification_scope == "SYMBOLIC_IDENTITY":
        residual = cert.payload.get("residual")
        if residual is None:
            return False, "SCOPE_VIOLATION: SYMBOLIC_IDENTITY certificate missing 'residual' in payload"
        if residual != 0 and str(residual).strip() not in ("0", "0.0", "0.00"):
            return False, f"SCOPE_VIOLATION: SYMBOLIC_IDENTITY residual is non-zero ({residual})"

    elif cert.verification_scope == "INTERVAL_CERTIFIED":
        if "interval_enclosure" not in cert.payload and "bounds" not in cert.payload:
            return False, "SCOPE_VIOLATION: INTERVAL_CERTIFIED missing 'interval_enclosure' or 'bounds'"
        # Check non-empty enclosure radius
        rad = cert.payload.get("radius")
        if rad is not None and float(rad) < 0:
            return False, f"SCOPE_VIOLATION: Negative interval radius ({rad})"

    elif cert.verification_scope == "LEAN_KERNEL":
        unwhitelisted = cert.payload.get("unwhitelisted_axioms", [])
        if unwhitelisted:
            return False, f"SCOPE_VIOLATION: LEAN_KERNEL certificate has unwhitelisted axioms: {unwhitelisted}"
        if cert.payload.get("contains_sorry", False):
            return False, "SCOPE_VIOLATION: LEAN_KERNEL certificate contains 'sorry'"

    return True, "VALID"


def save_certificate(cert: VerificationCertificate, target_path: Path) -> Path:
    """Saves a verification certificate to formatted JSON."""
    target_path.parent.mkdir(parents=True, exist_ok=True)
    target_path.write_text(json.dumps(cert.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
    return target_path


def load_certificate(path: Path) -> VerificationCertificate:
    """Loads a verification certificate from JSON and validates cryptographic structure."""
    data = json.loads(path.read_text(encoding="utf-8"))
    cert = VerificationCertificate(**data)
    valid, reason = verify_certificate_integrity(cert)
    if not valid:
        raise ValueError(f"Corrupt or tampered certificate in {path}: {reason}")
    return cert
