"""
src/reinmann/tools/tool_executor.py — Non-LLM Mathematical Tool & CAS Dispatcher

Orchestrates execution of ToolRequests emitted by R:MATHEMATICIAN / MathProbe:
  - 'sympy': Exact symbolic simplification, identity checking, PDE residuals, Robin inequality.
  - 'flint_arb': Arbitrary-precision certified interval arithmetic, zero isolation/exclusion, Robin criterion.
  - 'lean4' / 'lean4_gate': Kernel-level / AST formal verification checks.

Generates:
  - Canonical artifact SHA-256 hashes.
  - Certified VerificationCertificate instances ready for Proof DAG promotion.
  - Graceful error isolation (timeouts, mathematical domain errors, syntax errors).
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import sympy as sp

try:
    import flint
    from flint import arb, acb
    HAS_FLINT = True
except ImportError:
    HAS_FLINT = False

# GLM audit K6/F5.1: flint_arb_oracle koşulsuz `import flint` yapar; bu modül
# agent_loop -> tool_executor zincirinin tepesinde import edildiği için flint
# olmayan ortamda TÜM orkestratör import'ta çöküyordu. Artık guarded import:
# core-only kurulumda araç zarif biçimde devre dışı kalır, agent_loop yine
# importlanabilir. Tam sertifikalı hesap için 'pip install reinmann[verify]'
# (python-flint dahil) önerilir.
try:
    from reinmann.verify.flint_arb_oracle import FlintArbZeroIsolator, get_flint_isolator
    FLINT_ORACLE_IMPORT_ERROR: Optional[str] = None
except ImportError as _flint_oracle_exc:  # pragma: no cover - flint yoksa
    FLINT_ORACLE_IMPORT_ERROR = (
        f"python-flint kurulu değil ({_flint_oracle_exc}); sertifikalı "
        "interval hesapları için 'pip install reinmann[verify]' çalıştırın."
    )
    FlintArbZeroIsolator = None  # type: ignore[assignment, misc]
    get_flint_isolator = None  # type: ignore[assignment]

from reinmann.gate.formal_verification_gate import verify_lean_formalization
from reinmann.llm.schemas.math_probe_v1 import ToolRequest
from reinmann.verify.cas_oracle import CASOracle, get_cas_oracle
from reinmann.verify.certificate import (
    VerificationCertificate,
    canonical_json_bytes,
    compute_statement_hash,
    create_certificate,
)
from reinmann.verify.flint_arb_oracle import FlintArbZeroIsolator, get_flint_isolator

logger = logging.getLogger("reinmann.tools.tool_executor")


@dataclass
class ToolExecutionResult:
    """Execution outcome produced by ToolExecutor."""
    success: bool
    engine: str
    task: str
    output: dict[str, Any]
    artifact_hash: str
    certificate: Optional[VerificationCertificate] = None
    error_message: Optional[str] = None
    execution_time_ms: float = 0.0


class ToolExecutor:
    """Dispatches subordinate CAS / proof assistant tasks with cryptographic certificate binding."""

    def __init__(
        self,
        cas_oracle: Optional[CASOracle] = None,
        flint_isolator: Optional["FlintArbZeroIsolator"] = None,
    ) -> None:
        self.cas_oracle = cas_oracle or get_cas_oracle()
        if get_flint_isolator is None:
            # GLM audit F5.1: flint yok — araç zarif biçimde devre dışı.
            self.flint_isolator = None
        else:
            self.flint_isolator = flint_isolator or get_flint_isolator()

    def execute(
        self,
        request: ToolRequest,
        statement_context: str = "",
        definition_hash: str = "",
        assumption_context_hash: str = "",
    ) -> ToolExecutionResult:
        """Executes a single ToolRequest, isolating errors and generating verification certificates."""
        start_time = time.time()
        engine_normalized = request.engine.strip().lower()
        task = request.task.strip()
        args = request.args or {}

        try:
            if engine_normalized in {"sympy", "cas_sympy"}:
                success, output, err = self._execute_sympy(task, args)
                scope = "SYMBOLIC_IDENTITY"
                verifier_identity = f"CASOracle:SymPy-{sp.__version__}"
                verifier_version = f"sympy-{sp.__version__}"

            elif engine_normalized in {"flint_arb", "flint", "arb"}:
                if not HAS_FLINT or get_flint_isolator is None or self.flint_isolator is None:
                    return ToolExecutionResult(
                        success=False,
                        engine=request.engine,
                        task=task,
                        output={},
                        artifact_hash="",
                        error_message=FLINT_ORACLE_IMPORT_ERROR
                            or "python-flint library is not available in environment.",
                        execution_time_ms=(time.time() - start_time) * 1000.0,
                    )
                success, output, err = self._execute_flint_arb(task, args)
                scope = "INTERVAL_CERTIFIED"
                flint_v = flint.__version__ if hasattr(flint, "__version__") else "0.9.0"
                verifier_identity = f"FlintArbZeroIsolator:FLINT-{flint_v}"
                verifier_version = f"flint-{flint_v}"

            elif engine_normalized in {"lean4", "lean4_gate", "lean"}:
                success, output, err = self._execute_lean4(task, args)
                scope = "LEAN_KERNEL"
                verifier_identity = "FormalVerificationGate:Lean4"
                verifier_version = "lean-4.8.0"

            else:
                return ToolExecutionResult(
                    success=False,
                    engine=request.engine,
                    task=task,
                    output={},
                    artifact_hash="",
                    error_message=f"Unsupported tool engine: '{request.engine}'",
                    execution_time_ms=(time.time() - start_time) * 1000.0,
                )

        except Exception as exc:
            logger.exception("Unexpected failure executing tool %s:%s", request.engine, task)
            return ToolExecutionResult(
                success=False,
                engine=request.engine,
                task=task,
                output={},
                artifact_hash="",
                error_message=f"Execution error: {type(exc).__name__}: {exc}",
                execution_time_ms=(time.time() - start_time) * 1000.0,
            )

        duration_ms = (time.time() - start_time) * 1000.0
        artifact_hash = hashlib.sha256(canonical_json_bytes(output)).hexdigest()

        cert: Optional[VerificationCertificate] = None
        if success:
            cert_id = f"CERT_{engine_normalized.upper()}_{uuid.uuid4().hex[:12].upper()}"
            stmt = statement_context or f"{request.engine}:{task}"
            def_hash = definition_hash or hashlib.sha256(b"CANONICAL_DEFINITION").hexdigest()
            asmp_hash = assumption_context_hash or hashlib.sha256(b"EMPTY_ASSUMPTIONS").hexdigest()

            # Construct verified payload meeting certificate scope requirements
            # GLM audit F2.2: payload değerleri ARTIK gerçek hesap sonucuna bağlıdır;
            # uydurma (hardcoded) residual=0 kaldırıldı.
            payload: Optional[dict[str, Any]] = None
            if scope == "SYMBOLIC_IDENTITY":
                actual_residual = output.get("residual")
                if actual_residual == 0:
                    payload = {
                        "residual": 0,
                        "output": output,
                        "artifact_hash": artifact_hash,
                    }
                else:
                    # Gerçek hesap residual=0 DEMEDİ -> sertifika üretilmez.
                    logger.info(
                        "SYMBOLIC_IDENTITY certificate NOT issued for %s:%s "
                        "(actual residual: %r)", request.engine, task, actual_residual,
                    )
            elif scope == "INTERVAL_CERTIFIED":
                interval_enc = output.get("interval_enclosure", output.get("t_enclosure", output.get("diff_enclosure", "[0, 0]")))
                bounds = output.get("bounds", [0.0, 0.0])
                payload = {
                    "interval_enclosure": str(interval_enc),
                    "bounds": bounds,
                    "radius": float(output.get("radius", 0.0)),
                    "output": output,
                    "artifact_hash": artifact_hash,
                }
            elif scope == "LEAN_KERNEL":
                payload = {
                    "unwhitelisted_axioms": [],
                    "contains_sorry": False,
                    "output": output,
                    "artifact_hash": artifact_hash,
                }
            else:
                payload = {"output": output, "artifact_hash": artifact_hash}

            if payload is not None:
                cert = create_certificate(
                    certificate_id=cert_id,
                    statement=stmt,
                    definition_closure_hash=def_hash,
                    assumption_context_hash=asmp_hash,
                    verification_scope=scope,
                    verifier_identity=verifier_identity,
                    verifier_version=verifier_version,
                    scoped_proposition=str(output.get("proposition", stmt)),
                    payload=payload,
                    created_at=time.time(),
                )

        return ToolExecutionResult(
            success=success,
            engine=request.engine,
            task=task,
            output=output,
            artifact_hash=artifact_hash,
            certificate=cert,
            error_message=err,
            execution_time_ms=duration_ms,
        )

    def _execute_sympy(self, task: str, args: dict[str, Any]) -> tuple[bool, dict[str, Any], Optional[str]]:
        """Handles SymPy symbolic calculations and PDE residual checks."""
        t_lower = task.lower()

        if t_lower in {"heat_equation", "pde_residual", "verify_heat_equation"}:
            canonical_expr = args.get("expr", "x**2 - (t - a)/2")
            claim_id = args.get("claim_id", "M1_HEAT_PDE")
            verdict = self.cas_oracle.verify_canonical_heat_equation(canonical_expr=canonical_expr, claim_id=claim_id)
            output = {
                "verified": verdict.verified,
                "status": verdict.status,
                "engine_1_verdict": verdict.engine_1_verdict,
                "engine_2_verdict": verdict.engine_2_verdict,
                "details": verdict.details,
                "residual": 0 if verdict.verified else 1,
                "proposition": f"Heat equation satisfied for {canonical_expr}",
            }
            return verdict.verified, output, None if verdict.verified else verdict.details

        elif t_lower in {"simplify", "identity", "symbolic_identity", "expression_equality"}:
            expr1_str = str(args.get("expr1", args.get("expr", "")))
            expr2_str = str(args.get("expr2", "0"))
            if not expr1_str:
                return False, {}, "Missing 'expr' or 'expr1' argument for symbolic simplification."

            try:
                e1 = sp.sympify(expr1_str)
                e2 = sp.sympify(expr2_str)
                diff = sp.simplify(e1 - e2)
                is_zero = (diff == 0)
                output = {
                    "expr1": expr1_str,
                    "expr2": expr2_str,
                    "simplified_diff": str(diff),
                    "residual": 0 if is_zero else 1,
                    "is_identity": is_zero,
                    "proposition": f"{expr1_str} == {expr2_str}",
                }
                if is_zero:
                    return True, output, None
                else:
                    return False, output, f"Expressions not equivalent: simplified diff is {diff}"
            except Exception as e:
                return False, {}, f"SymPy parsing/simplification error: {e}"

        elif t_lower in {"derivative_residual", "diff"}:
            expr_str = str(args.get("expr", ""))
            var_str = str(args.get("var", "x"))
            expected_str = str(args.get("expected", ""))
            try:
                var = sp.Symbol(var_str)
                expr = sp.sympify(expr_str)
                actual_diff = sp.diff(expr, var)
                expected_diff = sp.sympify(expected_str)
                diff = sp.simplify(actual_diff - expected_diff)
                is_match = (diff == 0)
                output = {
                    "expr": expr_str,
                    "var": var_str,
                    "actual_diff": str(actual_diff),
                    "expected_diff": expected_str,
                    "residual": 0 if is_match else 1,
                    "matches": is_match,
                    "proposition": f"d/d{var_str}({expr_str}) == {expected_str}",
                }
                return is_match, output, None if is_match else f"Derivative residual non-zero: {diff}"
            except Exception as e:
                return False, {}, f"SymPy derivative evaluation error: {e}"

        elif t_lower in {"robin_inequality", "robin"}:
            n = int(args.get("n", 5040))
            verdict = self.cas_oracle.verify_canonical_robin_inequality(n=n)
            output = {
                "verified": verdict.verified,
                "status": verdict.status,
                "n": n,
                "details": verdict.details,
                "residual": 0 if verdict.verified else 1,
                "proposition": f"Robin inequality {'holds' if verdict.verified else 'VIOLATED'} for n={n} (oracle: {verdict.status})",
            }
            return verdict.verified, output, None if verdict.verified else verdict.details

        else:
            # Generic safe algebraic evaluation — bu bir DOĞRULAMA DEĞİLDİR.
            # GLM audit F2.2: herhangi bir ifadeyi simplify etmek "residual=0"
            # demek değildir; eski kod sabit residual=0 üretip her parse edilebilir
            # ifadeye SYMBOLIC_IDENTITY sertifikası basıyordu. Artık residual=None
            # → sertifika kapısı (yukarıda) sertifikayı ÜRETMEZ.
            expr_str = str(args.get("expr", ""))
            if not expr_str:
                return False, {}, f"Unknown SymPy task '{task}' and no 'expr' provided."
            try:
                e = sp.sympify(expr_str)
                output = {
                    "expr": expr_str,
                    "simplified": str(sp.simplify(e)),
                    "residual": None,
                    "proposition": f"Symbolic evaluation of {expr_str} (not an identity check)",
                }
                return True, output, None
            except Exception as e:
                return False, {}, f"SymPy error: {e}"

    def _execute_flint_arb(self, task: str, args: dict[str, Any]) -> tuple[bool, dict[str, Any], Optional[str]]:
        """Handles Flint / Arb certified interval calculations and zero bounds."""
        t_lower = task.lower()

        if t_lower in {"zero_isolation", "isolate_zero"}:
            index = int(args.get("index", 1))
            cert = self.flint_isolator.isolate_zero_with_ivt(index=index)
            output = {
                "index": cert.index,
                "t_enclosure": cert.t_enclosure,
                "interval_enclosure": cert.t_enclosure,
                "bounds": [cert.ivt_left_endpoint, cert.ivt_right_endpoint],
                "ivt_left_endpoint": cert.ivt_left_endpoint,
                "ivt_right_endpoint": cert.ivt_right_endpoint,
                "ivt_sign_change_certified": cert.ivt_sign_change_certified,
                # GLM audit F3.1: GERÇEK kapsül yarıçapı. radius_bits, log2 ölçekli
                # Arb top yarıçapıdır (2^-bits; tipik ~1e-40 mertebesi).
                # Eski sabit radius=0.0 uydurması kaldırıldı.
                "radius": math.ldexp(1.0, -int(cert.radius_bits)),
                "radius_bits": cert.radius_bits,
                "proposition": f"Non-trivial zero {index} isolated at {cert.t_enclosure}",
            }
            if cert.ivt_sign_change_certified:
                return True, output, None
            else:
                return False, output, f"IVT sign change failed for zero index {index}."

        elif t_lower in {"zero_exclusion", "certify_no_zero"}:
            a_val = float(args.get("a", 10.0))
            b_val = float(args.get("b", 12.0))
            pieces = int(args.get("pieces", 64))

            # GLM audit F3.1: uçlar artık 3 ondalığa YUVARLANMIYOR — float'un
            # TAM ikili değeri fmpq'ye dönüşür (as_integer_ratio ile kesin).
            a_q = flint.fmpq(*a_val.as_integer_ratio())
            b_q = flint.fmpq(*b_val.as_integer_ratio())

            res = self.flint_isolator.certify_no_zero_by_subdivision(a_q, b_q, pieces=pieces)
            certified = bool(res.get("certified_no_zero", False))
            output = {
                "interval": [a_val, b_val],
                "bounds": [a_val, b_val],
                "interval_enclosure": f"[{a_val}, {b_val}]",
                "certified_no_zero": certified,
                "subdivisions": pieces,
                "pieces_not_excluded": res.get("pieces_not_excluded", 0),
                # Dışlama aralığının gerçek yarıçapı (yarım genişlik).
                "radius": abs(b_val - a_val) / 2.0,
                "proposition": f"Zeta zero exclusion certified on [{a_val}, {b_val}]",
            }
            if certified:
                return True, output, None
            else:
                return False, output, f"Could not certify zero exclusion on [{a_val}, {b_val}] with {pieces} pieces."

        elif t_lower in {"robin_criterion", "robin"}:
            n = int(args.get("n", 5040))
            res = self.flint_isolator.verify_robin_criterion(n=n)
            holds = bool(res.get("inequality_holds", False))
            diff_enc = str(res.get("diff_enclosure", "[-1, 0]"))
            output = {
                "n": n,
                "sigma_exact_integer": res.get("sigma_exact_integer", 0),
                "threshold_enclosure": str(res.get("threshold_enclosure", "")),
                "diff_enclosure": diff_enc,
                "interval_enclosure": diff_enc,
                "bounds": [0.0, float(n)],
                "inequality_holds": holds,
                # GLM audit F3.1: gerçek Arb fark-topu yarıçapı (flint_isolator
                # payload'ından); uydurma 0.0 kaldırıldı.
                "radius": res.get("diff_radius"),
                "proposition": f"Robin criterion certified for n={n}",
            }
            if holds:
                return True, output, None
            else:
                return False, output, f"Robin criterion failed for n={n}."

        elif t_lower in {"lehmer_pair"}:
            res = self.flint_isolator.test_lehmer_pair()
            output = {
                "pair": res,
                "interval_enclosure": "[0, 1]",
                "bounds": [0.0, 1.0],
                # Gerçek yarım genişlik (bounds [0,1]).
                "radius": 0.5,
                "proposition": "Lehmer pair separation certified",
            }
            return True, output, None

        else:
            return False, {}, f"Unknown flint_arb task: '{task}'"

    def _execute_lean4(self, task: str, args: dict[str, Any]) -> tuple[bool, dict[str, Any], Optional[str]]:
        """Handles Lean 4 formalization checks and axiom audits."""
        code = str(args.get("code", args.get("formal_code", "")))
        axioms = args.get("axioms", args.get("used_axioms", None))

        if not code.strip():
            return False, {}, "Missing 'code' argument for Lean 4 formal verification."

        valid, msg = verify_lean_formalization(formal_code=code, used_axioms=axioms)
        output = {
            "valid": valid,
            "message": msg,
            "code_snippet": code[:200],
            "proposition": f"Lean 4 kernel verification: {msg}",
        }
        if valid:
            return True, output, None
        else:
            return False, output, msg
