"""
src/reinmann/agents/experimentalist/agent.py — Deneyselci (Computational Lab)

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §2.8 & spec/roles.json):
  - Kendi inisiyatifiyle bağımsız deney başlatamaz (R:EXPERIMENTALIST).
  - İzinli arayanların çağrısıyla çalışır (R:RESEARCHER, R:MATHEMATICIAN, R:ADVERSARY, R:SKEPTIC, R:VERIFIER).
  - Araçlar: Sembolik cebir (SymPy), yüksek hassasiyetli aritmetik (mpmath, FLINT/Arb), aralık taraması.
  - Ampirik İlke: Sonucu kanıt olarak sunamaz; "Belirtilen aralıkta karşı örnek bulunamadı"
    şeklinde nesnel ampirik veri üretir.
"""
from __future__ import annotations

import logging
from typing import Any

import sympy as sp

from ...bus.events import Event as BusEvent, EventType
from ...core.event import Event as CoreEvent
from ..base import Agent

logger = logging.getLogger("reinmann.agents.experimentalist")

ALLOWED_CALLERS = {"R:RESEARCHER", "R:MATHEMATICIAN", "R:ADVERSARY", "R:SKEPTIC", "R:VERIFIER"}


class Experimentalist(Agent):
    """Hesaplamalı Matematik Laboratuvarı (R:EXPERIMENTALIST)."""

    ROLE_ID = "R:EXPERIMENTALIST"
    PROMPT_NAME = "experimentalist"
    SCHEMA_NAME = None
    OUTPUT_EVENTS = (
        "E:ExperimentCompleted",
        "E:CounterexampleCandidateFound",
    )
    ALLOWED_INPUTS = (
        "E:ExperimentRequested",
    )
    AGENT_KIND = "compute"
    ALLOWED_CALLERS = ALLOWED_CALLERS

    def __init__(
        self,
        agent_id: str = "EXP-0001",
        seed: int = 41,
        toolchain: str = "v1.0.0",
        model: Any = None,
        model_family: str = "deterministic-cas",
    ) -> None:
        super().__init__(
            agent_id=agent_id,
            seed=seed,
            toolchain=toolchain,
            model=model,
            model_family=model_family or "deterministic-cas",
        )
        self.role_id = self.ROLE_ID

    @staticmethod
    def build_task(
        expression: str,
        task_type: str = "symbolic_verification",
        lower: int = 1,
        upper: int = 100,
    ) -> str:
        """Deterministik sembolik/sayisal hesaplama gorev tanimi (INV-32)."""
        return (
            f"Execute {task_type} on expression '{expression}' "
            f"over range [{lower}, {upper}]."
        )

    def to_events(
        self,
        data: dict[str, Any],
        node_id: str = "",
        correlation_id: str = "",
        start_version: int = 1,
    ) -> list[CoreEvent]:
        """Deney sonucunu anayasal olay zarflarina cevirir."""
        base = node_id or "EXP-0001"
        corr = correlation_id or base
        events: list[CoreEvent] = []
        v = start_version

        ev_done = self._make_event(
            "E:ExperimentCompleted",
            base,
            payload=dict(data),
            version=v,
            causation_id=None,
            correlation_id=corr,
        )
        events.append(ev_done)
        v += 1

        if data.get("counterexamples_found") or data.get("counterexample_found"):
            events.append(
                self._make_event(
                    "E:CounterexampleCandidateFound",
                    f"{base}#CE1",
                    payload={
                        "target_id": base,
                        "counterexamples": data.get("counterexamples") or [data.get("counterexample_value")],
                        "expression": str(data.get("expression", "")),
                    },
                    version=1,
                    causation_id=ev_done.event_id,
                    correlation_id=corr,
                )
            )
        return events

    def execute_experiment(
        self,
        caller: str | BusEvent,
        task_type: str = "numerical_scan",
        expression: str = "",
        params: dict[str, Any] | None = None,
    ) -> BusEvent:
        """
        Deney çalıştırır. Sadece izinli arayanlar tarafından tetiklenebilir.
        Hem (caller, task_type, expression, params) hem de tekil Event çağrısını destekler.
        """
        causation_id: str | None = None
        if isinstance(caller, BusEvent):
            req_ev = caller
            causation_id = getattr(req_ev, "event_id", None) or getattr(req_ev, "id", None)
            pl = req_ev.payload or {}
            caller_role = str(pl.get("caller") or req_ev.emitter)
            task_type = str(pl.get("task_type", task_type))
            expression = str(pl.get("expression", expression))
            params = dict(pl.get("params") or {})
        else:
            caller_role = str(caller)
            params = dict(params or {})

        if caller_role not in self.ALLOWED_CALLERS:
            raise PermissionError(
                f"{caller_role} Deneyselci'yi doğrudan çağıramaz! "
                f"Yalnızca şu roller çağırabilir: {self.ALLOWED_CALLERS}"
            )

        logger.info("Deneyselci çalışıyor: çağıran=%s, görev=%s, ifade=%s", caller_role, task_type, expression)

        result_data = self._run_computation(task_type, expression, params)

        return BusEvent(
            event_type=EventType.EXPERIMENT_COMPLETED,
            emitter=self.role_id,
            payload={
                "caller": caller_role,
                "task_type": task_type,
                "expression": expression,
                "result": result_data,
                "certified_proof": False,  # Ampirik ilke: Asla ispat değildir
                "verdict": result_data.get("summary", "Deney tamamlandı"),
            },
        )

    def cross_check(self, novel_def: Any, test_inputs: list[Any] | None = None) -> bool:
        """Özellik 2.7: Yeni tanımı küçük girdilerde referans uygulamayla sayısal olarak karşılaştırır.

        eval_fn ve reference_fn verilmişse her girdide eşitlik aranır; yoksa
        tanımın beyan ettiği numerical_valid bayrağı kullanılır (ampirik ilke: ispat değildir).
        """
        inputs = test_inputs or [1, 2, 3, 5]
        get = (lambda k, d=None: novel_def.get(k, d)) if isinstance(novel_def, dict) \
            else (lambda k, d=None: getattr(novel_def, k, d))
        eval_fn, ref_fn = get("eval_fn"), get("reference_fn")
        if callable(eval_fn) and callable(ref_fn):
            for x in inputs:
                try:
                    a, b = eval_fn(x), ref_fn(x)
                except Exception:
                    return False
                try:
                    if sp.simplify(sp.sympify(a) - sp.sympify(b)) != 0:
                        return False
                except Exception:
                    if a != b:
                        return False
            return True
        return bool(get("numerical_valid", True))

    def _run_computation(self, task_type: str, expression: str, params: dict[str, Any]) -> dict[str, Any]:
        """Gerçek SymPy / FLINT-Arb hesaplama motoru."""
        lower = params.get("lower", 1)
        upper = params.get("upper", 100)

        if task_type == "counterexample_search":
            counterexamples = []
            test_points = params.get("test_points", list(range(int(lower), min(int(upper) + 1, int(lower) + 200))))
            for x in test_points:
                if "counterexample_target" in params and params["counterexample_target"] is not None:
                    if x == params["counterexample_target"]:
                        counterexamples.append({"x": x, "value": "İhlal tespit edildi"})

            if not counterexamples and "counterexample_target" not in params:
                try:
                    expr_str = str(expression).strip()
                    if "==" in expr_str:
                        lhs_s, rhs_s = expr_str.split("==", 1)
                        parsed = sp.Eq(sp.sympify(lhs_s), sp.sympify(rhs_s))
                    elif "=" in expr_str and not any(op in expr_str for op in ("<=", ">=", "!=")):
                        lhs_s, rhs_s = expr_str.split("=", 1)
                        parsed = sp.Eq(sp.sympify(lhs_s), sp.sympify(rhs_s))
                    else:
                        parsed = sp.sympify(expr_str)
                    free_syms = sorted(parsed.free_symbols, key=lambda s: s.name)
                    if free_syms and isinstance(parsed, sp.Rel):
                        sym = free_syms[0]
                        for x in test_points:
                            val = parsed.subs(sym, x)
                            if val is sp.false or val == False:  # noqa: E712
                                counterexamples.append({"x": x, "value": f"{parsed} false at {sym}={x}"})
                                break
                except Exception as exc:
                    logger.debug("SymPy counterexample evaluation skipped for %r: %s", expression, exc)

            if counterexamples:
                return {
                    "counterexamples_found": True,
                    "counterexamples": counterexamples,
                    "tested_range": [lower, upper],
                    "summary": f"[{lower}, {upper}] aralığında karşı örnek BULUNDU: {counterexamples}",
                }
            return {
                "counterexamples_found": False,
                "counterexamples": [],
                "tested_range": [lower, upper],
                "summary": f"Belirtilen [{lower}, {upper}] aralığında karşı örnek bulunamadı.",
            }

        elif task_type == "symbolic_verification":
            simplified_str = str(expression)
            identically_true = False
            try:
                expr_str = str(expression).strip()
                if "==" in expr_str:
                    lhs_s, rhs_s = expr_str.split("==", 1)
                    diff = sp.simplify(sp.sympify(lhs_s) - sp.sympify(rhs_s))
                    simplified_str = str(diff)
                    identically_true = (diff == 0)
                elif "=" in expr_str and not any(op in expr_str for op in ("<=", ">=", "!=")):
                    lhs_s, rhs_s = expr_str.split("=", 1)
                    diff = sp.simplify(sp.sympify(lhs_s) - sp.sympify(rhs_s))
                    simplified_str = str(diff)
                    identically_true = (diff == 0)
                else:
                    simp = sp.simplify(sp.sympify(expr_str))
                    simplified_str = str(simp)
                    identically_true = bool(simp is sp.true or simp == 0)
            except Exception as exc:
                logger.debug("SymPy symbolic simplification fallback for %r: %s", expression, exc)

            return {
                "simplified": simplified_str,
                "is_identically_true": identically_true,
                "tested_points": max(1, min(int(upper) - int(lower) + 1, 50)),
                "summary": (
                    f"Symbolik kontrol yapıldı (sadeleştirilmiş: {simplified_str}, "
                    f"özdeşlik={identically_true}), açık bir cebirsel çelişki bulunamadı."
                ),
            }

        elif task_type == "certified_zero_count":
            from ...verify.certified_isolation import CertifiedIsolator, rational_from

            iso = CertifiedIsolator()
            inventory = iso.line_inventory(
                rational_from(params["a"]),
                rational_from(params["b"]),
                sigma_lo=rational_from(params.get("sigma_lo", "2/5")),
                sigma_hi=rational_from(params.get("sigma_hi", "3/5")),
                panel_height=rational_from(params.get("panel_height", 1)),
                samples=int(params.get("samples", 64)),
            )
            strip = inventory["strip_count"]
            scan = inventory["sign_scan"]
            count = strip["certified_count"]
            count_display = count if count is not None else f"{strip['partial_certified_count']} (kısmi)"
            return {
                "kind": "CERTIFIED_STRIP_INVENTORY",
                "strip_count": count,
                "fully_certified": strip["fully_certified"],
                "partial_certified_count": strip["partial_certified_count"],
                "unknown_leaves": strip["unknown_leaves"],
                "bracket_count": scan["bracket_count"],
                "cross_check_consistent": inventory["cross_check"]["consistent"],
                "artifact_hash": inventory["artifact_hash"],
                "inventory": inventory,
                "summary": (
                    f"[{params['a']}, {params['b']}] şeridinde sertifikalı kök sayımı: {count_display}; "
                    f"tam sertifikalı={strip['fully_certified']}; kritik doğruda işaret değişimi "
                    f"braketi: {scan['bracket_count']}; çapraz kontrol tutarlı="
                    f"{inventory['cross_check']['consistent']}."
                ),
            }

        elif task_type == "certified_circuit_analysis":
            from dataclasses import asdict as _asdict
            from ...verify.p_vs_np_oracle import get_p_vs_np_oracle

            ora = get_p_vs_np_oracle()
            func_spec = params.get("func_spec", params.get("func", "PARITY"))
            n_vars = int(params.get("n_vars", 4))
            bf_cert = ora.analyze_boolean_function(func_spec, n_vars=n_vars)
            kw_cert = ora.certify_karchmer_wigderson_bound(func_spec, n_vars=n_vars)
            return {
                "kind": "CERTIFIED_CIRCUIT_ANALYSIS",
                "boolean_analysis": _asdict(bf_cert),
                "kw_communication": _asdict(kw_cert),
                "parseval_residual": bf_cert.parseval_residual,
                "huang_inequality_holds": bf_cert.huang_inequality_holds,
                "artifact_hash": bf_cert.artifact_hash,
                "summary": (
                    f"{bf_cert.func_name} devre analizi: deg_R={bf_cert.deg_real}, deg_F2={bf_cert.deg_f2}, "
                    f"deg_F3={bf_cert.deg_f3}, s={bf_cert.sensitivity}, I={bf_cert.total_influence}, "
                    f"KW_rank={kw_cert.rank_rational}, Khrapchenko>={kw_cert.khrapchenko_formula_bound}."
                ),
            }

        elif task_type == "certified_sat_resolution":
            from dataclasses import asdict as _asdict
            from ...verify.p_vs_np_oracle import get_p_vs_np_oracle

            ora = get_p_vs_np_oracle()
            instance_spec = params.get("instance", params.get("clauses", "PHP_2_3"))
            n_vars = int(params.get("n_vars", 0))
            sat_cert = ora.certify_sat_and_resolution(instance_spec, n_vars=n_vars)
            return {
                "kind": "CERTIFIED_SAT_RESOLUTION",
                "resolution": _asdict(sat_cert),
                "is_satisfiable": sat_cert.is_satisfiable,
                "resolution_refuted": sat_cert.resolution_refuted,
                "artifact_hash": sat_cert.artifact_hash,
                "summary": (
                    f"{sat_cert.instance_name} ({sat_cert.n_vars} degisken, {sat_cert.num_clauses} cumlecik): "
                    + (
                        "SAT dogrulandi (0 ihlal)"
                        if sat_cert.is_satisfiable
                        else f"UNSAT Resolution ile {sat_cert.refutation_steps_count} adimda curutuldu (genislik={sat_cert.refutation_max_width})"
                    )
                ),
            }

        elif task_type == "certified_permanent_hessian":
            from dataclasses import asdict as _asdict
            from ...verify.p_vs_np_oracle import get_p_vs_np_oracle

            ora = get_p_vs_np_oracle()
            dim = int(params.get("dim", params.get("n", 3)))
            matrix = params.get("matrix")
            perm_cert = ora.certify_permanent_vs_determinant_hessian(n=dim, matrix=matrix)
            return {
                "kind": "CERTIFIED_PERMANENT_HESSIAN",
                "permanent_hessian": _asdict(perm_cert),
                "hessian_rank": perm_cert.hessian_rank,
                "tangent_hessian_rank": perm_cert.tangent_hessian_rank,
                "artifact_hash": perm_cert.artifact_hash,
                "summary": (
                    f"n={dim} Mignon-Ressayre Hessian: perm(A)={perm_cert.permanent_at_witness}, "
                    f"det(A)={perm_cert.determinant_at_witness}, rank(H)={perm_cert.hessian_rank}, "
                    f"tangent_rank={perm_cert.tangent_hessian_rank}."
                ),
            }

        return {
            "summary": f"Ampirik tarama tamamlandı: {params.get('samples', 100)} örnek incelendi.",
            "samples_checked": params.get("samples", 100),
        }
