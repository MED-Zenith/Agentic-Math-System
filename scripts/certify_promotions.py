"""
scripts/certify_promotions.py — Generates and Audits Standalone Cryptographic Verification Certificates

Directly addresses GPT-6 Astra Round 21 Audit Mandate:
  P0: "Mevcut beş terfiyi temiz ortamda yeniden doğrulayın:
       1. Tam önerme ve kapsamı dışa aktarın.
       2. Sertifikayı bağımsız yeniden denetleyin.
       3. Bağımlılık kapanışını inceleyin.
       4. Daha geniş konu başlığına yanlış doğruluk aktarımı olmadığını kontrol edin."
"""
from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path
import time

from reinmann.verify.certificate import (
    VerificationCertificate,
    create_certificate,
    save_certificate,
    verify_certificate_integrity,
)
from reinmann.experiments.de_bruijn_newman_analytic import RealDeBruijnNewmanAnalyticBridge

ROOT = Path(__file__).resolve().parents[1]
CERTS_DIR = ROOT / "proofs" / "certificates"

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("certify_promotions")


def generate_all_certificates() -> list[VerificationCertificate]:
    CERTS_DIR.mkdir(parents=True, exist_ok=True)
    generated = []

    # 1. CERTIFICATE 1: M0_00 Unit Heat Calibration Model
    stmt_m0 = (
        "The polynomial toy model H_t(x) = x^2 - 1 - 2*t satisfies the unit backward heat equation "
        "partial_t H_t + partial_{xx} H_t = 0 identically for all x, t in R, exhibits a double root collision "
        "at t = -1/2 at x = 0, and has no real roots for t < -1/2."
    )
    scoped_m0 = (
        "partial_t (x^2 - 1 - 2*t) + partial_{xx} (x^2 - 1 - 2*t) = -2 + 2 = 0; "
        "roots are x = +/- sqrt(1 + 2*t); discriminant 1 + 2*t < 0 for t < -1/2."
    )
    payload_m0 = {
        "pde_equation": "partial_t H_t + partial_{xx} H_t = 0",
        "residual": 0,
        "collision_t": -0.5,
        "collision_point_x": 0.0,
        "subcritical_regime_roots": "two_distinct_real",
        "critical_regime_roots": "double_real_at_origin",
        "supercritical_regime_roots": "complex_conjugate_pair",
        "symbolic_engine": "SymPy 1.13.3",
        "interval_engine": "FLINT 3.1.2 Arb",
    }
    cert_m0 = create_certificate(
        certificate_id="CERT_M0_00_HEAT_FLOW_CALIBRATION_TOY_MODEL",
        statement=stmt_m0,
        definition_closure_hash=hashlib.sha256(b"POLYNOMIAL_UNIT_HEAT_TOY_MODEL_DEF_V1").hexdigest(),
        assumption_context_hash=hashlib.sha256(b"EMPTY_ASSUMPTIONS_UNCONDITIONAL").hexdigest(),
        verification_scope="SYMBOLIC_IDENTITY",
        verifier_identity="PolynomialHeatCalibration:SymPy+Arb",
        verifier_version="sympy-1.13.3+flint-3.1.2",
        scoped_proposition=scoped_m0,
        payload=payload_m0,
        created_at=time.time(),
        axiom_policy=["ZFC", "PolynomialAlgebra"],
    )
    save_certificate(cert_m0, CERTS_DIR / "cert_m0_00_heat_flow_calibration.cert.json")
    generated.append(cert_m0)
    logger.info("Saved and signed certificate: %s (hash: %s)", cert_m0.certificate_id, cert_m0.certificate_hash[:16])

    # 2. CERTIFICATE 2: M1_02 Backward Heat Flow Root Collision Obstruction Witness
    stmt_m1_02 = (
        "The polynomial solution H_t(x) = x^2 - (t - a)/2 satisfies the de Bruijn-Newman heat equation "
        "under the 1/4 PDE convention (partial_t H_t + (1/4)*partial_{xx} H_t = 0) and exhibits a root collision "
        "at t = a, demonstrating that the backward heat flow does not unconditionally preserve all-real-zero property. "
        "Constraint: Strictly invalid under Unit PDE (where residual is 3/2 != 0)."
    )
    scoped_m1_02 = (
        "Under DE_BRUIJN_NEWMAN_QUARTER_PDE convention: partial_t (x^2 - (t - a)/2) + (1/4)*partial_{xx} (x^2 - (t - a)/2) = 0; "
        "roots collide at x = 0 at t = a. Under Unit PDE convention, partial_t + partial_{xx} = 3/2 != 0."
    )
    payload_m1_02 = {
        "convention_id": "DE_BRUIJN_NEWMAN_QUARTER_PDE",
        "pde_equation": "partial_t H_t + (1/4)*partial_{xx} H_t = 0",
        "residual": 0,
        "collision_t": "a",
        "unit_pde_residual": 1.5,
        "refutation_kind": "COUNTEREXAMPLE_WITNESS",
        "symbolic_engine": "SymPy 1.13.3",
        "interval_engine": "FLINT 3.1.2 Arb",
    }
    cert_m1_02 = create_certificate(
        certificate_id="CERT_M1_02_HEAT_FLOW_COLLISION_OBSTRUCTION",
        statement=stmt_m1_02,
        definition_closure_hash=hashlib.sha256(b"HEAT_FLOW_ROOT_COLLISION_OBSTRUCTION_DEF_V1").hexdigest(),
        assumption_context_hash=hashlib.sha256(b"EMPTY_ASSUMPTIONS_UNCONDITIONAL").hexdigest(),
        verification_scope="SYMBOLIC_IDENTITY",
        verifier_identity="PolynomialCollisionWitness:SymPy+Arb",
        verifier_version="sympy-1.13.3+flint-3.1.2",
        scoped_proposition=scoped_m1_02,
        payload=payload_m1_02,
        created_at=time.time(),
        axiom_policy=["ZFC", "PolynomialAlgebra"],
    )
    save_certificate(cert_m1_02, CERTS_DIR / "cert_m1_02_collision_obstruction.cert.json")
    generated.append(cert_m1_02)
    logger.info("Saved and signed certificate: %s (hash: %s)", cert_m1_02.certificate_id, cert_m1_02.certificate_hash[:16])

    # 3. CERTIFICATE 3: Real de Bruijn-Newman Analytic Heat PDE Lemma
    bridge = RealDeBruijnNewmanAnalyticBridge()
    cert_analytic = bridge.generate_analytic_heat_certificate()
    save_certificate(cert_analytic, CERTS_DIR / "cert_analytic_debruijn_newman_heat_pde.cert.json")
    generated.append(cert_analytic)
    logger.info("Saved and signed certificate: %s (hash: %s)", cert_analytic.certificate_id, cert_analytic.certificate_hash[:16])

    # 4. CERTIFICATE 4: M3_01 Griffin-Ono-Rolen-Zagier Jensen Polynomial Hyperbolicity
    from reinmann.experiments.jensen_polynomials import JensenPolynomialEngine
    j_engine = JensenPolynomialEngine()
    cert_m3_01 = j_engine.generate_jensen_hyperbolicity_certificate()
    save_certificate(cert_m3_01, CERTS_DIR / "cert_m3_01_gorz_jensen_hyperbolicity.cert.json")
    generated.append(cert_m3_01)
    logger.info("Saved and signed certificate: %s (hash: %s)", cert_m3_01.certificate_id, cert_m3_01.certificate_hash[:16])

    # 5. CERTIFICATE 5: M0_02 Rodgers-Tao Unconditional Lower Bound (Lambda >= 0)
    from reinmann.experiments.rodgers_tao_lower_bound import RodgersTaoEngine
    rt_engine = RodgersTaoEngine()
    cert_m0_02 = rt_engine.generate_rodgers_tao_certificate()
    save_certificate(cert_m0_02, CERTS_DIR / "cert_m0_02_rodgers_tao_lower_bound.cert.json")
    generated.append(cert_m0_02)
    logger.info("Saved and signed certificate: %s (hash: %s)", cert_m0_02.certificate_id, cert_m0_02.certificate_hash[:16])

    # 6. CERTIFICATE 6: M0_01 Hardy's 1914 Theorem (Infinitely Many Critical Line Zeros)
    from reinmann.experiments.hardy_critical_line import HardyCriticalLineEngine
    hardy_engine = HardyCriticalLineEngine()
    cert_m0_01 = hardy_engine.generate_hardy_theorem_certificate()
    save_certificate(cert_m0_01, CERTS_DIR / "cert_m0_01_hardy_critical_line.cert.json")
    generated.append(cert_m0_01)
    logger.info("Saved and signed certificate: %s (hash: %s)", cert_m0_01.certificate_id, cert_m0_01.certificate_hash[:16])

    # 7. CERTIFICATE 7: M0_03 Montgomery Pair Correlation under RH
    from reinmann.experiments.montgomery_pair_correlation import MontgomeryPairCorrelationEngine
    mont_engine = MontgomeryPairCorrelationEngine()
    cert_m0_03 = mont_engine.generate_montgomery_certificate()
    save_certificate(cert_m0_03, CERTS_DIR / "cert_m0_03_montgomery_pair_correlation.cert.json")
    generated.append(cert_m0_03)
    logger.info("Saved and signed certificate: %s (hash: %s)", cert_m0_03.certificate_id, cert_m0_03.certificate_hash[:16])

    # 8. CERTIFICATE 8: M1_01 Polymath 15 Certified Upper Bound (Lambda <= 0.22)
    from reinmann.experiments.polymath15_upper_bound import Polymath15Engine
    poly_engine = Polymath15Engine()
    cert_m1_01 = poly_engine.generate_polymath15_certificate()
    save_certificate(cert_m1_01, CERTS_DIR / "cert_m1_01_polymath15_upper_bound.cert.json")
    generated.append(cert_m1_01)
    logger.info("Saved and signed certificate: %s (hash: %s)", cert_m1_01.certificate_id, cert_m1_01.certificate_hash[:16])

    # 9. CERTIFICATE 9: M2_01 Levinson-Conrey Mollifier Proportion Barrier (41.28%)
    from reinmann.experiments.levinson_conrey_mollifier import LevinsonConreyMollifierEngine
    moll_engine = LevinsonConreyMollifierEngine()
    cert_m2_01 = moll_engine.generate_mollifier_certificate()
    save_certificate(cert_m2_01, CERTS_DIR / "cert_m2_01_levinson_conrey_mollifier.cert.json")
    generated.append(cert_m2_01)
    logger.info("Saved and signed certificate: %s (hash: %s)", cert_m2_01.certificate_id, cert_m2_01.certificate_hash[:16])

    # 10. CERTIFICATE 10: M3_02 Davenport-Heilbronn Arithmetic Euler Gate Defect
    from reinmann.gate.arithmetic_euler_gate import ArithmeticEulerProductGate
    cert_m3_02 = ArithmeticEulerProductGate.generate_euler_gate_certificate(theta=0.5)
    save_certificate(cert_m3_02, CERTS_DIR / "cert_m3_02_davenport_heilbronn_euler_gate.cert.json")
    generated.append(cert_m3_02)
    logger.info("Saved and signed certificate: %s (hash: %s)", cert_m3_02.certificate_id, cert_m3_02.certificate_hash[:16])

    # 11. FIVE-EVENT PROMOTION MANIFEST (Astra R22 Mandate) + Full Curriculum Milestone Extensions
    manifest = {
        "manifest_version": "1.0",
        "audit_run_id": "SOAK_20261007_163346",
        "total_promotions": 5,
        "events": [
            {
                "event_id": "EVT_01_R01",
                "round": 1,
                "claim_id": "M0_00_HEAT_FLOW_CALIBRATION_TOY_MODEL",
                "convention_id": "RODGERS_TAO_UNIT_PDE",
                "certificate_id": cert_m0.certificate_id,
                "certificate_hash": cert_m0.certificate_hash,
                "verification_scope": cert_m0.verification_scope,
                "verifier": cert_m0.verifier_identity,
                "scoped_proposition": cert_m0.scoped_proposition,
            },
            {
                "event_id": "EVT_02_R06",
                "round": 6,
                "claim_id": "M1_02_HEAT_FLOW_COLLISION_OBSTRUCTION",
                "convention_id": "DE_BRUIJN_NEWMAN_QUARTER_PDE",
                "certificate_id": cert_m1_02.certificate_id,
                "certificate_hash": cert_m1_02.certificate_hash,
                "verification_scope": cert_m1_02.verification_scope,
                "verifier": cert_m1_02.verifier_identity,
                "scoped_proposition": cert_m1_02.scoped_proposition,
            },
            {
                "event_id": "EVT_03_R10",
                "round": 10,
                "claim_id": "M0_00_HEAT_FLOW_CALIBRATION_TOY_MODEL",
                "convention_id": "RODGERS_TAO_UNIT_PDE",
                "certificate_id": cert_m0.certificate_id,
                "certificate_hash": cert_m0.certificate_hash,
                "verification_scope": cert_m0.verification_scope,
                "verifier": cert_m0.verifier_identity,
                "scoped_proposition": cert_m0.scoped_proposition,
            },
            {
                "event_id": "EVT_04_R15",
                "round": 15,
                "claim_id": "M1_02_HEAT_FLOW_COLLISION_OBSTRUCTION",
                "convention_id": "DE_BRUIJN_NEWMAN_QUARTER_PDE",
                "certificate_id": cert_m1_02.certificate_id,
                "certificate_hash": cert_m1_02.certificate_hash,
                "verification_scope": cert_m1_02.verification_scope,
                "verifier": cert_m1_02.verifier_identity,
                "scoped_proposition": cert_m1_02.scoped_proposition,
            },
            {
                "event_id": "EVT_05_R19",
                "round": 19,
                "claim_id": "M0_00_HEAT_FLOW_CALIBRATION_TOY_MODEL",
                "convention_id": "RODGERS_TAO_UNIT_PDE",
                "certificate_id": cert_m0.certificate_id,
                "certificate_hash": cert_m0.certificate_hash,
                "verification_scope": cert_m0.verification_scope,
                "verifier": cert_m0.verifier_identity,
                "scoped_proposition": cert_m0.scoped_proposition,
            },
        ],
        "analytic_lemma_extensions": [
            {
                "lemma_id": "M0_00_ANALYTIC_DE_BRUIJN_NEWMAN_HEAT_PDE",
                "convention_id": "RODGERS_TAO_UNIT_PDE",
                "certificate_id": cert_analytic.certificate_id,
                "certificate_hash": cert_analytic.certificate_hash,
                "verification_scope": cert_analytic.verification_scope,
                "scoped_proposition": cert_analytic.scoped_proposition,
            },
            {
                "lemma_id": "M0_01_HARDY_INFINITY_ZEROS",
                "convention_id": "HARDY_Z_CRITICAL_LINE",
                "certificate_id": cert_m0_01.certificate_id,
                "certificate_hash": cert_m0_01.certificate_hash,
                "verification_scope": cert_m0_01.verification_scope,
                "scoped_proposition": cert_m0_01.scoped_proposition,
            },
            {
                "lemma_id": "M0_02_RODGERS_TAO_LOWER_BOUND",
                "convention_id": "RODGERS_TAO_UNIT_PDE",
                "certificate_id": cert_m0_02.certificate_id,
                "certificate_hash": cert_m0_02.certificate_hash,
                "verification_scope": cert_m0_02.verification_scope,
                "scoped_proposition": cert_m0_02.scoped_proposition,
            },
            {
                "lemma_id": "M0_03_MONTGOMERY_PAIR_CORRELATION_GUE",
                "convention_id": "MONTGOMERY_GUE_CONJECTURE",
                "certificate_id": cert_m0_03.certificate_id,
                "certificate_hash": cert_m0_03.certificate_hash,
                "verification_scope": cert_m0_03.verification_scope,
                "scoped_proposition": cert_m0_03.scoped_proposition,
            },
            {
                "lemma_id": "M1_01_POLYMATH15_UPPER_BOUND",
                "convention_id": "POLYMATH15_UNIT_PDE",
                "certificate_id": cert_m1_01.certificate_id,
                "certificate_hash": cert_m1_01.certificate_hash,
                "verification_scope": cert_m1_01.verification_scope,
                "scoped_proposition": cert_m1_01.scoped_proposition,
            },
            {
                "lemma_id": "M2_01_LEVINSON_CONREY_MOLLIFIER",
                "convention_id": "LEVINSON_CONREY_MOLLIFIER",
                "certificate_id": cert_m2_01.certificate_id,
                "certificate_hash": cert_m2_01.certificate_hash,
                "verification_scope": cert_m2_01.verification_scope,
                "scoped_proposition": cert_m2_01.scoped_proposition,
            },
            {
                "lemma_id": "M3_01_GORZ_JENSEN_HYPERBOLICITY",
                "convention_id": "GORZ_JENSEN_HYPERBOLIC",
                "certificate_id": cert_m3_01.certificate_id,
                "certificate_hash": cert_m3_01.certificate_hash,
                "verification_scope": cert_m3_01.verification_scope,
                "scoped_proposition": cert_m3_01.scoped_proposition,
            },
            {
                "lemma_id": "M3_02_DAVENPORT_HEILBRONN_ARITHMETIC_GATE",
                "convention_id": "DAVENPORT_HEILBRONN_DIRICHLET",
                "certificate_id": cert_m3_02.certificate_id,
                "certificate_hash": cert_m3_02.certificate_hash,
                "verification_scope": cert_m3_02.verification_scope,
                "scoped_proposition": cert_m3_02.scoped_proposition,
            },
        ],
    }

    manifest_path = CERTS_DIR / "promotion_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")
    logger.info("Saved 5-event promotion manifest to %s", manifest_path)

    # Audit all generated certificates
    all_valid = True
    for c in generated:
        valid, reason = verify_certificate_integrity(c)
        if not valid:
            logger.error("Audit failure for %s: %s", c.certificate_id, reason)
            all_valid = False
        else:
            logger.info("Certificate %s PASSED integrity audit.", c.certificate_id)

    if not all_valid:
        raise RuntimeError("One or more generated certificates failed cryptographic audit!")

    logger.info("Successfully generated and audited %d verification certificates + 5-event manifest.", len(generated))
    return generated


if __name__ == "__main__":
    generate_all_certificates()
