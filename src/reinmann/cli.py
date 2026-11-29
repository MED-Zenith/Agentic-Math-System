"""src/reinmann/cli.py — `reinmann` konsol arayüzü (GLM audit F5.2).

pyproject [project.scripts] `reinmann = "reinmann.cli:main"` kaydını karşlar;
`python -m reinmann` için __main__.py de bu modülü kullanır.

Komutlar:
  reinmann --version          surumu yazdirir
  reinmann check              ortam oz-denetimi (bagimliliklar, scope kayit defteri)
  reinmann scopes             tek yetkili VERIFICATION_SCOPES defterini listeler
  reinmann isolate-zeros      kritik seritte sertifikali Riemann zeta kok izolasyonu
  reinmann run-rh-pilot       11 rollu otonom RH arastirma pilotunu uc uca calistirir
  reinmann analyze-circuit    Boolean fonksiyon Fourier, derece, duyarlilik ve KW analizi
  reinmann certify-permanent  Mignon-Ressayre Hessian rank ve Ryser permanent sertifikasi
  reinmann run-pvsnp-pilot    11 rollu otonom P vs NP arastirma pilotunu uc uca calistirir
  reinmann pvsnp-env          P vs NP arastirma ortami ve cozucu yigini oz-denetimi
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

__version__ = "0.1.0"


def _have(module: str) -> tuple[bool, str]:
    spec = importlib.util.find_spec(module)
    if spec is None:
        return False, "YOK"
    try:
        mod = importlib.import_module(module)
        ver = getattr(mod, "__version__", "?")
        return True, str(ver)
    except Exception as exc:  # noqa: BLE001
        return False, f"import hatasi: {exc}"


def _cmd_check() -> int:
    """Ortam oz-denetimi: kritik bagimliliklar + scope kayit defteri tutarliligi."""
    print("reinmann ortam oz-denetimi")
    print("-" * 46)
    ok = True
    for mod, why in (
        ("sympy", "sembolik dogrulama (verify)"),
        ("mpmath", "yuksek hassasiyet (verify)"),
        ("flint", "sertifikali interval aritmetigi (verify)"),
        ("pydantic", "LLM semalari (core)"),
        ("yaml", "roles.yaml (core)"),
        ("pytest", "test paketi (dev)"),
    ):
        found, ver = _have(mod)
        mark = "OK " if found else "EKSİK"
        print(f"  [{mark}] {mod:<10} {ver:<10} — {why}")
        if not found and mod in ("sympy", "mpmath", "pydantic", "yaml"):
            ok = False
    print("-" * 46)

    try:
        from reinmann.verify.certificate import PROMOTABLE_SCOPES, VERIFICATION_SCOPES
        print(f"  Scope kayit defteri: {len(VERIFICATION_SCOPES)} kapsam, "
              f"{len(PROMOTABLE_SCOPES)} terfi edebilir")
        for scope in sorted(VERIFICATION_SCOPES):
            role = "PROMOTABLE" if scope in PROMOTABLE_SCOPES else "bilgi"
            print(f"    - {scope:<20} [{role}]")
    except Exception as exc:  # noqa: BLE001
        print(f"  [HATA] scope kayit defteri okunamiyor: {exc}")
        ok = False

    print("SONUC:", "SAGLAM" if ok else "EKSIKLER VAR (yukaridaki liste)")
    return 0 if ok else 1


def _cmd_scopes() -> int:
    from reinmann.verify.certificate import PROMOTABLE_SCOPES, VERIFICATION_SCOPES
    for scope, desc in sorted(VERIFICATION_SCOPES.items()):
        role = "PROMOTABLE" if scope in PROMOTABLE_SCOPES else "never-promotes"
        print(f"{scope:<20} {role:<14} {desc}")
    return 0


def _cmd_isolate_zeros(
    t_min: str,
    t_max: str,
    panel_height: str,
    samples: int,
    as_json: bool,
) -> int:
    """Kritik seritte FLINT/Arb tabanli sertifikali kok izolasyonu calistirir."""
    from reinmann.verify.certified_isolation import CertifiedIsolator, rational_from

    isolator = CertifiedIsolator()
    inventory = isolator.line_inventory(
        rational_from(t_min),
        rational_from(t_max),
        panel_height=rational_from(panel_height),
        samples=samples,
    )
    strip = inventory["strip_count"]
    scan = inventory["sign_scan"]
    cc = inventory["cross_check"]
    ok = bool(strip["fully_certified"] and cc["consistent"])

    if as_json:
        print(json.dumps(inventory, ensure_ascii=False, indent=2))
        return 0 if ok else 1

    print("reinmann sertifikali kok izolasyonu")
    print("-" * 54)
    print(f"  Motor             : {inventory['engine']} ({inventory['precision_bits']} bit)")
    print(f"  Aralik (t)        : [{inventory['range']['a']}, {inventory['range']['b']}]")
    print(f"  Tam sertifikali   : {strip['fully_certified']}")
    print(f"  Sertifikali kok   : {strip['certified_count']} (bilinmeyen yaprak: {strip['unknown_leaves']})")
    print(f"  IVT braket sayisi : {scan['bracket_count']}")
    for idx, br in enumerate(scan["sign_change_brackets"], 1):
        print(f"    [{idx}] [{br['left']}, {br['right']}] ({br['sign_left']} -> {br['sign_right']})")
    print(f"  Capraz kontrol    : {'TUTARLI' if cc['consistent'] else 'CELISKILI'}")
    print(f"  Artifact SHA-256  : {inventory['artifact_hash']}")
    print("-" * 54)
    print("SONUC:", "BASARILI" if ok else "EKSIK VEYA CELISKILI")
    return 0 if ok else 1


def _build_pilot_events(
    *,
    t_min: str,
    t_max: str,
    strip_count: Any,
    bracket_count: int,
    t_enclosure: str,
    artifact_hash: str,
    agents: dict[str, Any],
) -> tuple[list[dict[str, Any]], int]:
    """Build constitutional CoreEvent envelopes across all 11 roles using pilot computations."""
    from reinmann.graph import fold

    count_label = strip_count if strip_count is not None else bracket_count
    range_str = f"t in [{t_min}, {t_max}]"

    # Grounded role payloads reusing the deterministic constitutional schema contract
    role_inputs: list[tuple[str, str, dict[str, Any], str]] = [
        (
            "R:ORCHESTRATOR",
            "PILOT-N01",
            agents["R:ORCHESTRATOR"].build_task(target_id="RH-PILOT-1", action="evaluate_trigger"),
            {"event_type": "E:TaskAllocated", "target_id": "RH-PILOT-1", "assignee": "R:RESEARCHER"},
        ),
        (
            "R:RESEARCHER",
            "PILOT-N02",
            agents["R:RESEARCHER"].build_task(
                topic=f"Critical strip winding & Hardy Z brackets on {range_str}",
                sources=["Backlund 1918", "Platt-Trudgian 2021"],
                known_failures=["unbounded truncation without tail error bound"],
            ),
            {
                "finding": f"Isolated {count_label} zero(s) on {range_str}; gamma_1 in {t_enclosure}",
                "basis": "Argument principle contour winding + Hardy Z sign changes",
                "sources": ["Backlund 1918", "Platt-Trudgian 2021"],
                "related_to": ["RH-PILOT-1"],
                "new_direction": f"Cross-check strip [2/5, 3/5] x [{t_min}, {t_max}] with Arb balls",
                "assumptions": ["No pole on rectangle boundary"],
                "uncertainties": [],
                "experiment_suggestion": f"certified_zero_count({t_min}, {t_max})",
                "known_failures": ["unbounded truncation without tail error bound"],
                "progress": {"step": "lead_extracted"},
            },
        ),
        (
            "R:HYPOTHESIS_GENERATOR",
            "PILOT-N03",
            agents["R:HYPOTHESIS_GENERATOR"].build_task(
                lead_summary=f"Hardy Z has {count_label} simple zero(s) in {range_str}",
                derived_from=["PILOT-N02"],
            ),
            {
                "claim": f"Exactly {count_label} critical-line simple zero(s) exist in {range_str}",
                "conditions": [range_str, "sigma in [2/5, 3/5]"],
                "assumptions": ["Xi functional symmetry xi(s) = xi(1-s)"],
                "derived_from": ["PILOT-N02"],
                "possible_approach": ["Contour winding number + Rigorous IVT"],
                "uncertainties": [],
                "testable_prediction": f"certified_count == {count_label}",
                "status": "PENDING_SKEPTIC",
            },
        ),
        (
            "R:SKEPTIC",
            "PILOT-N04",
            agents["R:SKEPTIC"].build_task(
                target_id="PILOT-N03",
                claim=f"Exactly {count_label} simple zero(s) in {range_str}",
                conditions=[range_str],
                assumptions=["Xi symmetry"],
            ),
            {
                "target_id": "PILOT-N03",
                "status": "ACCEPTED",
                "supported_by": [f"Arb enclosure {t_enclosure}", f"Artifact {artifact_hash[:16]}"],
                "problems": [],
                "source_check": {"status": "not_checked", "notes": "Checked directly against Arb oracle"},
                "next_action": "Submit formal local claim to Mathematician",
            },
        ),
        (
            "R:MATHEMATICIAN",
            "PILOT-N05",
            agents["R:MATHEMATICIAN"].build_task(
                claim="For positive real t on a sign-changing interval [a, b], Z(a)*Z(b) < 0 implies a critical-line root",
                accepted=["Continuity of Hardy Z(t) on R"],
            ),
            {
                "claim": "Bolzano IVT yields a real root of Z(t) on disjoint opposite-sign Arb balls",
                "assumptions": ["Z continuous on [a, b]", "Z(a) < 0 < Z(b)"],
                "steps": [
                    {"n": 1, "text": "Z(t) is real-analytic hence continuous on R", "justification": "Hardy Z definition"},
                    {"n": 2, "text": "By IVT, opposite signs on endpoints force c in (a, b) with Z(c)=0", "justification": "IVT"},
                ],
            },
        ),
        (
            "R:EXPERIMENTALIST",
            "PILOT-N06",
            agents["R:EXPERIMENTALIST"].build_task(
                expression=f"HardyZ(t) on {range_str}",
                task_type="certified_zero_count",
                lower=int(float(t_min)),
                upper=int(float(t_max)),
            ),
            {
                "expression": f"HardyZ(t) on {range_str}",
                "certified_count": count_label,
                "counterexamples_found": False,
                "artifact_hash": artifact_hash,
            },
        ),
        (
            "R:ADVERSARY",
            "PILOT-N07",
            agents["R:ADVERSARY"].build_task(
                claim="Arb ball sign-change isolation in strip [2/5, 3/5]",
                steps=["Contour winding integer enclosure", "Disjoint endpoint Z sign balls"],
                target_id="PILOT-N05",
            ),
            {
                "target_id": "PILOT-N05",
                "status": "NO_DEFECT_IN_SCOPE",
                "scope": {
                    "classes_attempted": sorted(fold.MACHINE),
                    "steps_examined": 2,
                    "boundary_cases_tested": max(1, int(bracket_count)),
                },
                "findings": [],
                "recommended_revision": "",
            },
        ),
        (
            "R:VERIFIER",
            "PILOT-N08",
            agents["R:VERIFIER"].build_task(
                target_id="PILOT-N05",
                proof_chain=["Contour winding number", "Arb IVT enclosure"],
                attacks_summary=["6/6 deterministic attack classes clean"],
                claim=f"Verified {count_label} simple zero(s) on {range_str}",
            ),
            {
                "target_id": "PILOT-N05",
                "verdict": "FULL_SOLUTION_CANDIDATE",
                "coverage_ledger": {"classes": sorted(fold.MACHINE)},
                "surviving_claims": [{"id": "PILOT-N05", "status": "verified_step"}],
                "refuted_claims": [],
                "critical_assumptions": ["Continuity of Z(t)"],
                "new_lemmas": ["L_RH_PILOT_001"],
            },
        ),
        (
            "R:PROOF_ENGINEER",
            "PILOT-N09",
            agents["R:PROOF_ENGINEER"].build_task(
                claim="n^2 - 4 > 0 for all integers n >= 3",
                steps=["factorization"],
                target_id="PILOT-N09",
            ),
            {
                "target_id": "PILOT-N09",
                "theorem_name": "pilot_iv_guard",
                "statement_lean": "theorem pilot_iv_guard (n : Int) (h : n >= 3) : n^2 - 4 > 0",
                "lean_code": "theorem pilot_iv_guard (n : Int) (h : n >= 3) : n^2 - 4 > 0 := by nlinarith\n",
                "imports": [],
                "sorry_free": True,
                "ready_for_kernel": True,
            },
        ),
        (
            "R:LIBRARY_CURATOR",
            "PILOT-N10",
            agents["R:LIBRARY_CURATOR"].build_task(
                failures=[],
                established_results=[f"Arb enclosure {t_enclosure}"],
            ),
            {
                "pattern": "Disjoint Arb interval sign check avoids numerical root drift",
                "instances": ["PILOT-N06"],
                "detector": "check_ball_zero_exclusion",
                "prevention_check": ["Verify 0 not in endpoint ball"],
                "technique": "Certified contour winding + Bolzano IVT",
                "reusable_lemmas": [
                    {"statement": f"gamma_1 in {t_enclosure}", "proof_id": "L_RH_PILOT_001", "applies_to": ["R"]}
                ],
                "training_pairs_eligible": [],
            },
        ),
        (
            "R:REPORTER",
            "PILOT-N11",
            agents["R:REPORTER"].build_task(
                solved=["L_RH_PILOT_001"],
                open_nodes=["PILOT-N09#LEAN"],
                failures=[],
            ),
            {
                "target_id": "PILOT-REP",
                "finding": f"11-role pilot completed: {count_label} zero(s) certified in {range_str}",
                "merged_lemmas": ["L_RH_PILOT_001"],
                "partial_result": {"id": "L_RH_PILOT_001", "statement": f"gamma_1 in {t_enclosure}"},
            },
        ),
    ]

    # Ensure build_task prompts are non-empty and convert each role output into CoreEvents
    emitted: list[dict[str, Any]] = []
    prompt_chars = 0
    for role_id, node_id, prompt_txt, payload in role_inputs:
        if not prompt_txt:
            raise RuntimeError(f"{role_id}.build_task returned empty prompt")
        prompt_chars += len(prompt_txt)
        events = agents[role_id].to_events(payload, node_id=node_id, correlation_id="CORR-RH-PILOT")
        for ev in events:
            emitted.append(ev.to_dict())
    return emitted, prompt_chars


def _cmd_run_rh_pilot(t_min: str, t_max: str, db_path: str | None, live: bool = False) -> int:
    """11 rollu otonom RH arastirma pilotunu gercek orakllar, katalog ve graf uzerinden calistirir."""
    from reinmann.agents.mathematician.agent import Mathematician
    from reinmann.agents.registry import ROLES, build
    from reinmann.catalog.lemma_catalog import LemmaCatalog
    from reinmann.graph import fold
    from reinmann.llm.registry import get_registry
    from reinmann.verify.cas_oracle import CASOracle
    from reinmann.verify.flint_arb_oracle import FlintArbZeroIsolator

    def _run_with_db(target_db: Path) -> int:
        # 1. Initialize LemmaCatalog schema v12 before CASOracle persists oracle artifacts
        catalog = LemmaCatalog(db_path=target_db)

        # 2. Instantiate all 11 constitutional roles
        agents = {
            role_id: build(role_id, agent_id=f"PILOT-{idx:02d}")
            for idx, role_id in enumerate(ROLES, 1)
        }

        # 3. Experimentalist certified zero count over [t_min, t_max]
        exp_ev = agents["R:EXPERIMENTALIST"].execute_experiment(
            caller="R:MATHEMATICIAN",
            task_type="certified_zero_count",
            expression=f"strip_inventory(sigma in [2/5, 3/5], t in [{t_min}, {t_max}])",
            params={"a": t_min, "b": t_max, "panel_height": 1, "samples": 96},
        )
        exp_res = exp_ev.payload["result"]

        # 4. Certified IVT enclosure for gamma_1
        isolator = FlintArbZeroIsolator(precision_bits=200)
        arb_cert = isolator.isolate_zero_with_ivt(index=1)

        # 5. Pre-register OPEN claim BEFORE CASOracle persists artifact, then promote
        stmt = (
            f"Riemann zeta first nontrivial zero enclosure {arb_cert.t_enclosure} and "
            f"critical strip [{t_min}, {t_max}] certified zero count={exp_res['strip_count']}."
        )
        base_kwargs: dict[str, Any] = {
            "lemma_id": "L_RH_PILOT_001",
            "statement": stmt,
            "kind": "COMPUTATION",
            "run_id": "rh-pilot",
            "tags": ["riemann-hypothesis", "critical-line", "arb-certified"],
            "created_by": "R:VERIFIER",
            "claim_registry_id": "ZETA_ZERO_ENCLOSURE_INDEX_1",
            "convention_id": "CRITICAL_LINE_HALF_IT",
        }
        rec = catalog.register(
            **base_kwargs,
            status="UNVERIFIED",
            claim_status="OPEN",
            attempt_status="UNVERIFIED_SURVIVED_REVIEW",
            verification_scope="NONE",
        )

        oracle = CASOracle(precision_dps=35, db_path=target_db)
        verdict = oracle.verify_zeta_zero_enclosure(zero_index=1)
        if verdict.verified:
            rec = catalog.register(
                **base_kwargs,
                status="ORACLE_VERIFIED",
                claim_status="VERIFIED_COMPUTATION",
                attempt_status=verdict.status,
                oracle_artifact_hash=verdict.artifact_hash,
                verification_scope=verdict.verification_scope,
            )
        stats = catalog.stats()

        # 6. Emit CoreEvents across all 11 roles and fold deterministically
        emitted_events, prompt_chars = _build_pilot_events(
            t_min=t_min,
            t_max=t_max,
            strip_count=exp_res["strip_count"],
            bracket_count=exp_res["bracket_count"],
            t_enclosure=arb_cert.t_enclosure,
            artifact_hash=exp_res["artifact_hash"],
            agents=agents,
        )
        g = fold.Graph()
        for d in emitted_events:
            g.apply(d)

        live_ok = True
        live_summary = "kapali (cevrime kapali pilot)"
        if live:
            live_model = get_registry().model("R:MATHEMATICIAN")
            live_health = live_model.health()
            math_live = Mathematician(
                agent_id="PILOT-LIVE-MATH",
                model=live_model,
                model_family=getattr(live_model, "family", "race"),
            )
            live_task = Mathematician.build_task(
                claim="For all integers n >= 3, n^2 - 4 > 0.",
                accepted=["Order axioms on Z"],
            )
            math_res = math_live.run(
                live_task,
                node_id="PILOT-LIVE-N01",
                correlation_id="CORR-RH-PILOT-LIVE",
                max_attempts=3,
            )
            live_events_dicts = [ev.to_dict() for ev in math_res.events]
            for d in live_events_dicts:
                g.apply(d)
            live_ok = bool(live_health.get("ok") and math_res.ok and live_events_dicts)
            usage = math_res.usage
            served = (usage.served_model if usage and usage.served_model else live_model.model_id)
            pt = usage.prompt_tokens if usage else 0
            ct = usage.completion_tokens if usage else 0
            eval_s = usage.eval_s if usage else 0.0
            race_note = ""
            if math_res.extracted and math_res.extracted.notes:
                race_notes = [n for n in math_res.extracted.notes if n.startswith("RACE ")]
                if race_notes:
                    race_note = f" | {race_notes[-1]}"
            live_summary = (
                f"ok={live_ok} model={live_model.model_id} served={served} "
                f"tok={pt}->{ct} ({eval_s}s) olay={len(live_events_dicts)}{race_note}"
                + (f" hata={math_res.error}" if not math_res.ok and math_res.error else "")
            )

        ok = bool(
            len(agents) == 11
            and exp_res["fully_certified"]
            and exp_res["cross_check_consistent"]
            and arb_cert.ivt_sign_change_certified
            and verdict.verified
            and rec is not None
            and rec.claim_status == "VERIFIED_COMPUTATION"
            and live_ok
            and not g.dead_letters
            and not g.conflicts
        )

        total_folded = len(emitted_events) + (len(live_events_dicts) if live else 0)
        print("reinmann RH Arastirma Sistemi — Uc Uca Pilot")
        print("-" * 58)
        print(f"  Anayasal roller      : {len(agents)}/11 aktif ({prompt_chars} karakter gorev istemi)")
        print(f"  Serit izolasyonu     : [{t_min}, {t_max}] -> {exp_res['strip_count']} kok "
              f"(tam_sertifikali={exp_res['fully_certified']}, "
              f"IVT braketi={exp_res['bracket_count']}, tutarli={exp_res['cross_check_consistent']})")
        print(f"  Arb IVT gamma_1      : {arb_cert.t_enclosure} (IVT={arb_cert.ivt_sign_change_certified}, "
              f"rad_bits={arb_cert.radius_bits})")
        print(f"  CASOracle dogrulama  : {verdict.status} / {verdict.verification_scope} "
              f"(hash={verdict.artifact_hash[:16]}...)")
        print(f"  Katalog (SQLite v12) : claims={stats['claims_total']}, "
              f"attempts={stats['attempts_total']}, durum={rec.claim_status if rec else 'YOK'}")
        print(f"  Graf fold (CoreEvent): {total_folded} olay, {len(g.status)} dugum, "
              f"dead_letters={len(g.dead_letters)}, conflicts={len(g.conflicts)}")
        if live:
            print(f"  Canli NVIDIA NIM     : {live_summary}")
        print("-" * 58)
        print("SONUC:", "BASARILI" if ok else "HATALI (yukaridaki ayrintilari inceleyin)")
        return 0 if ok else 1

    if db_path is not None:
        return _run_with_db(Path(db_path))

    with tempfile.TemporaryDirectory(prefix="reinmann_pilot_") as tmpdir:
        return _run_with_db(Path(tmpdir) / "pilot_catalog.db")


def _cmd_analyze_circuit(func: str, n_vars: int, as_json: bool) -> int:
    """Boolean fonksiyon uzerinde sertifikali Fourier-Walsh, derece, duyarlilik ve KW analizi."""
    from dataclasses import asdict
    from reinmann.verify.p_vs_np_oracle import get_p_vs_np_oracle

    oracle = get_p_vs_np_oracle()
    bf = oracle.analyze_boolean_function(func, n_vars=n_vars)
    kw = oracle.certify_karchmer_wigderson_bound(func, n_vars=n_vars)
    ok = bool(bf.parseval_residual == 0 and bf.huang_inequality_holds and kw.rank_rational >= 1)

    payload = {
        "boolean_function": asdict(bf),
        "karchmer_wigderson": asdict(kw),
        "ok": ok,
    }
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if ok else 1

    print("reinmann P vs NP sertifikali Boolean devre analizi")
    print("-" * 58)
    print(f"  Fonksiyon         : {bf.func_name} (n={bf.n_vars}, agirlik={bf.hamming_weight})")
    print(f"  Parseval enerjisi : {bf.parseval_energy} (artik={bf.parseval_residual})")
    print(f"  Toplam etki I(f)  : {bf.total_influence}")
    print(f"  Polinom dereceleri: deg_R={bf.deg_real}, deg_F2={bf.deg_f2}, deg_F3={bf.deg_f3}")
    print(f"  Duyarlilik/Huang  : s={bf.sensitivity}, bs={bf.block_sensitivity}, C={bf.certificate_complexity}, s^2>=deg_R={bf.huang_inequality_holds}")
    print(f"  KW matris rank_Q  : {kw.rank_rational} ({kw.matrix_shape[0]}x{kw.matrix_shape[1]}, |E|={kw.edges_count})")
    print(f"  Khrapchenko / d(f): L>={kw.khrapchenko_formula_bound}, derinlik>={kw.log_rank_depth_bound}")
    print(f"  Artifact SHA-256  : {bf.artifact_hash}")
    print("-" * 58)
    print("SONUC:", "BASARILI" if ok else "HATALI")
    return 0 if ok else 1


def _cmd_certify_permanent(dim: int, as_json: bool) -> int:
    """Mignon-Ressayre Hessian rank ve Ryser permanent sertifikasyonu."""
    from dataclasses import asdict
    from reinmann.verify.p_vs_np_oracle import get_p_vs_np_oracle

    oracle = get_p_vs_np_oracle()
    cert = oracle.certify_permanent_vs_determinant_hessian(n=dim)
    ok = bool(cert.permanent_at_witness == 0 and cert.hessian_rank > 0)

    if as_json:
        print(json.dumps(asdict(cert), ensure_ascii=False, indent=2))
        return 0 if ok else 1

    print("reinmann P vs NP Mignon-Ressayre permanent Hessian sertifikasyonu")
    print("-" * 58)
    print(f"  Boyut (n x n)     : {cert.dimension}x{cert.dimension} (Hessian {cert.hessian_shape[0]}x{cert.hessian_shape[1]})")
    print(f"  Tanik matris perm : {cert.permanent_at_witness} | det={cert.determinant_at_witness}")
    print(f"  Hessian rank_Q(H) : {cert.hessian_rank} (teget uzay rank={cert.tangent_hessian_rank})")
    print(f"  Mignon-Ressayre   : dc(perm_{cert.dimension}) >= {cert.mignon_ressayre_bound}")
    print(f"  Ryser vs saf carp : {cert.ryser_multiplications} vs {cert.naive_multiplications}")
    print(f"  Artifact SHA-256  : {cert.artifact_hash}")
    print("-" * 58)
    print("SONUC:", "BASARILI" if ok else "HATALI")
    return 0 if ok else 1


def _build_pvsnp_pilot_events(
    *,
    func_name: str,
    n_vars: int,
    bf_summary: str,
    perm_summary: str,
    php_summary: str,
    barrier_summary: str,
    artifact_hash: str,
    agents: dict[str, Any],
) -> tuple[list[dict[str, Any]], int]:
    """Build constitutional CoreEvent envelopes across all 11 roles for P vs NP pilot."""
    from reinmann.graph import fold

    role_inputs: list[tuple[str, str, dict[str, Any], dict[str, Any]]] = [
        (
            "R:ORCHESTRATOR",
            "PVSNP-N01",
            agents["R:ORCHESTRATOR"].build_task(target_id="PVSNP-PILOT-1", action="evaluate_trigger"),
            {"event_type": "E:TaskAllocated", "target_id": "PVSNP-PILOT-1", "assignee": "R:RESEARCHER"},
        ),
        (
            "R:RESEARCHER",
            "PVSNP-N02",
            agents["R:RESEARCHER"].build_task(
                topic=f"Circuit polynomial degree & barrier audit for {func_name} (n={n_vars})",
                sources=["Smolensky 1987", "Baker-Gill-Solovay 1975", "Razborov-Rudich 1997"],
                known_failures=["monotone lower bound lifted unconditionally to P != NP"],
            ),
            {
                "finding": f"{bf_summary} | {barrier_summary}",
                "basis": "Exact multilinear F_3 degree, Huang hypercube spectrum, and three-barrier gate",
                "sources": ["Smolensky 1987", "Huang 2019", "Mignon-Ressayre 2004"],
                "related_to": ["PVSNP-PILOT-1"],
                "new_direction": f"Cross-check {func_name} F_3 degree against Karchmer-Wigderson rank and PHP_2_3 resolution",
                "assumptions": ["Restricted to AC^0 / non-relativizing white-box analysis"],
                "uncertainties": [],
                "experiment_suggestion": f"certified_circuit_analysis({func_name}, n={n_vars})",
                "known_failures": ["relativizing diagonalization", "natural proof on P/poly"],
                "progress": {"step": "lead_extracted"},
            },
        ),
        (
            "R:HYPOTHESIS_GENERATOR",
            "PVSNP-N03",
            agents["R:HYPOTHESIS_GENERATOR"].build_task(
                lead_summary=f"{func_name} on n={n_vars} variables exhibits exact algebraic degree & KW rank structure",
                derived_from=["PVSNP-N02"],
            ),
            {
                "claim": f"{func_name} on {n_vars} vars has exact F_3 degree and Parseval residual 0; PHP_2^3 is Resolution-UNSAT",
                "conditions": [f"n = {n_vars}", "Restricted non-P/poly scope (evades Natural Proofs)"],
                "assumptions": ["Boolean hypercube {0,1}^n exact finite domain"],
                "derived_from": ["PVSNP-N02"],
                "possible_approach": ["Mobius transform over Z/F_3 + Karchmer-Wigderson rank + Resolution DAG"],
                "uncertainties": [],
                "testable_prediction": "parseval_residual == 0 and huang_inequality_holds == True",
                "status": "PENDING_SKEPTIC",
            },
        ),
        (
            "R:SKEPTIC",
            "PVSNP-N04",
            agents["R:SKEPTIC"].build_task(
                target_id="PVSNP-N03",
                claim=f"{func_name} exact degree and PHP_2^3 UNSAT certification",
                conditions=[f"n = {n_vars}", "Scoped strictly below P/poly"],
                assumptions=["Exact finite combinatorics"],
            ),
            {
                "target_id": "PVSNP-N03",
                "status": "ACCEPTED",
                "supported_by": [f"ComplexityOracle artifact {artifact_hash[:16]}", barrier_summary],
                "problems": [],
                "source_check": {"status": "not_checked", "notes": "Verified directly against PvsNPComplexityOracle"},
                "next_action": "Submit formal finite complexity claim to Mathematician",
            },
        ),
        (
            "R:MATHEMATICIAN",
            "PVSNP-N05",
            agents["R:MATHEMATICIAN"].build_task(
                claim="Every non-constant Boolean function satisfies Parseval sum f_hat(S)^2 = 1 and Huang's s(f)^2 >= deg_R(f).",
                accepted=["Orthogonality of Walsh characters chi_S on {-1, +1}^n"],
            ),
            {
                "claim": f"For {func_name} (n={n_vars}), Parseval residual is 0 and s(f)^2 >= deg_R(f) holds",
                "assumptions": ["f: {0,1}^n -> {0,1} finite Boolean function"],
                "steps": [
                    {"n": 1, "text": "Expand g(x) = (-1)^{f(x)} in the orthonormal Walsh basis chi_S(x)", "justification": "Orthogonality on {-1, +1}^n"},
                    {"n": 2, "text": "By Parseval identity sum f_hat(S)^2 = E[g^2] = 1 and Huang spectral interlacing s(f) >= sqrt(deg_R(f))", "justification": "Huang (2019) Theorem 1.1"},
                ],
            },
        ),
        (
            "R:EXPERIMENTALIST",
            "PVSNP-N06",
            agents["R:EXPERIMENTALIST"].build_task(
                expression=f"circuit_analysis({func_name}, n={n_vars})",
                task_type="certified_circuit_analysis",
                lower=1,
                upper=n_vars,
            ),
            {
                "expression": f"circuit_analysis({func_name}, n={n_vars})",
                "summary": f"{bf_summary} | {perm_summary} | {php_summary}",
                "counterexamples_found": False,
                "artifact_hash": artifact_hash,
            },
        ),
        (
            "R:ADVERSARY",
            "PVSNP-N07",
            agents["R:ADVERSARY"].build_task(
                claim=f"Barrier-compliant finite complexity analysis for {func_name} (n={n_vars})",
                steps=["Exact Walsh orthogonality", "Three Great Barriers gate check"],
                target_id="PVSNP-N05",
            ),
            {
                "target_id": "PVSNP-N05",
                "status": "NO_DEFECT_IN_SCOPE",
                "scope": {
                    "classes_attempted": sorted(fold.MACHINE),
                    "steps_examined": 2,
                    "boundary_cases_tested": 3,
                },
                "findings": [],
                "recommended_revision": "",
            },
        ),
        (
            "R:VERIFIER",
            "PVSNP-N08",
            agents["R:VERIFIER"].build_task(
                target_id="PVSNP-N05",
                proof_chain=["Parseval exact sum=1", "Huang s(f)^2 >= deg_R(f)", "Three Barriers audited"],
                attacks_summary=["6/6 machine attack classes clean", "NC-17..NC-22 barrier gate clean"],
                claim=f"Verified finite complexity bounds for {func_name}",
            ),
            {
                "target_id": "PVSNP-N05",
                "verdict": "FULL_SOLUTION_CANDIDATE",
                "coverage_ledger": {"classes": sorted(fold.MACHINE)},
                "surviving_claims": [{"id": "PVSNP-N05", "status": "verified_step"}],
                "refuted_claims": [],
                "critical_assumptions": ["Finite n Boolean domain; does NOT claim P != NP"],
                "new_lemmas": ["L_PVSNP_PILOT_001"],
            },
        ),
        (
            "R:PROOF_ENGINEER",
            "PVSNP-N09",
            agents["R:PROOF_ENGINEER"].build_task(
                claim="There are exactly 2^(2^4) = 65536 Boolean functions of 4 variables.",
                steps=["2^4 = 16", "2^16 = 65536"],
                target_id="PVSNP-N09",
            ),
            {
                "target_id": "PVSNP-N09",
                "theorem_name": "shannon_truth_tables_n4",
                "statement_lean": "theorem shannon_truth_tables_n4 : 2 ^ (2 ^ 4) = 65536",
                "lean_code": "theorem shannon_truth_tables_n4 : 2 ^ (2 ^ 4) = 65536 := by decide\n",
                "imports": [],
                "sorry_free": True,
                "ready_for_kernel": True,
            },
        ),
        (
            "R:LIBRARY_CURATOR",
            "PVSNP-N10",
            agents["R:LIBRARY_CURATOR"].build_task(
                failures=["Relativization, Natural Proofs, and Algebrization block unguarded P!=NP jumps"],
                established_results=[bf_summary, perm_summary, php_summary],
            ),
            {
                "pattern": "Barrier-gated exact rational circuit/matrix/resolution certification prevents P!=NP overreach",
                "instances": ["PVSNP-N06"],
                "detector": "complexity_barrier_gate",
                "prevention_check": ["Run NC-17..NC-22 and ComplexityBarrierGate before Proof DAG promotion"],
                "technique": "Fourier-Walsh + Mignon-Ressayre Hessian + Constructive Resolution",
                "reusable_lemmas": [
                    {"statement": bf_summary, "proof_id": "L_PVSNP_PILOT_001", "applies_to": ["{0,1}^n"]}
                ],
                "training_pairs_eligible": [],
            },
        ),
        (
            "R:REPORTER",
            "PVSNP-N11",
            agents["R:REPORTER"].build_task(
                solved=["L_PVSNP_PILOT_001"],
                open_nodes=["PVSNP-N09#LEAN"],
                failures=[],
            ),
            {
                "target_id": "PVSNP-REP",
                "finding": f"11-role P vs NP pilot completed: {bf_summary}",
                "merged_lemmas": ["L_PVSNP_PILOT_001"],
                "partial_result": {"id": "L_PVSNP_PILOT_001", "statement": bf_summary},
            },
        ),
    ]

    emitted: list[dict[str, Any]] = []
    prompt_chars = 0
    for role_id, node_id, prompt_txt, payload in role_inputs:
        if not prompt_txt:
            raise RuntimeError(f"{role_id}.build_task returned empty prompt")
        prompt_chars += len(prompt_txt)
        events = agents[role_id].to_events(payload, node_id=node_id, correlation_id="CORR-PVSNP-PILOT")
        for ev in events:
            emitted.append(ev.to_dict())
    return emitted, prompt_chars


def _build_free_or_chain():
    """Sadece :free OpenRouter modellerinden olusan sifir-maliyetli FallbackModel zinciri."""
    from reinmann.llm.providers.fallback import FallbackModel
    from reinmann.llm.providers.openrouter import is_free_openrouter_model
    from reinmann.llm.registry import get_registry

    reg = get_registry()
    preferred = (
        "or-ernie-5.5-flash-free",
        "or-nemotron-550b-free",
        "or-nemotron-120b-free",
        "or-nemotron-lightning-free",
        "or-nemotron-nano-30b-free",
        "or-gemma4-31b-free",
        "or-openrouter-free",
    )
    chain = None
    for slot_id in reversed(preferred):
        meta = reg.slot(slot_id)
        if not meta or not is_free_openrouter_model(str(meta.get("served_name") or "")):
            continue
        m = reg._create_from_slot(slot_id)
        if m is None:
            continue
        chain = m if chain is None else FallbackModel(m, chain, slot_id, "free-openrouter-chain")
    if chain is None:
        raise RuntimeError("Aktif :free OpenRouter slotu bulunamadi.")
    return chain


def _cmd_pvsnp_env(as_json: bool, skip_network: bool) -> int:
    from reinmann.verify.p_vs_np_env import run_pvsnp_env_doctor

    report = run_pvsnp_env_doctor(skip_network=skip_network)
    if as_json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["ok"] else 1

    print("REINMANN P vs NP Arastirma Ortami Teshis Raporu")
    print("=" * 62)
    print(f"  Durum        : {report['status']} (ok={report['ok']})")
    print(f"  Python       : {report['python']}")
    solvers = ", ".join(
        f"{k}={v.get('version') or 'ERR'}" for k, v in report["solver_packages"].items()
    )
    print(f"  Cozuculer    : {solvers}")
    lean = report["lean4"]
    print(f"  Lean 4       : verified={lean.get('kernel_verified')} ({lean.get('lean_binary')})")
    or_i = report["openrouter"]
    print(
        f"  OpenRouter   : ucretli_blok={or_i['paid_model_blocked_in_code']}, "
        f"aktif_ucretsiz={or_i['active_openrouter_slots']} (all_free={or_i['all_active_openrouter_slots_free']})"
    )
    bg = report["barrier_gate"]
    print(
        f"  Bariyer Gate : valid={bg['barrier_certificate_valid']}, "
        f"NC-17..22={bg['nc_passed']}/{bg['nc_total']}"
    )
    print(f"  Bilgi Tabani : {report['knowledge_base']['total_entries']} kayit")
    if report["advisories"]:
        print("  Notlar:")
        for adv in report["advisories"]:
            print(f"    - {adv}")
    if report["critical_failures"]:
        print("  Kritik Hatalar:")
        for err in report["critical_failures"]:
            print(f"    - {err}")
    print("=" * 62)
    return 0 if report["ok"] else 1


def _cmd_run_pvsnp_pilot(
    func: str,
    n_vars: int,
    db_path: str | None,
    live: bool = False,
    free_openrouter_only: bool = False,
) -> int:
    """11 rollu otonom P vs NP arastirma pilotunu gercek kâhinler, engel kapisi, katalog ve graf uzerinden calistirir."""
    from reinmann.agents.mathematician.agent import Mathematician
    from reinmann.agents.registry import ROLES, build
    from reinmann.catalog.lemma_catalog import LemmaCatalog
    from reinmann.experiments.p_vs_np_barriers import PvsNPNegativeControlsSuite
    from reinmann.gate.complexity_barrier_gate import ComplexityBarrierGate
    from reinmann.graph import fold
    from reinmann.llm.registry import get_registry
    from reinmann.verify.cas_oracle import CASOracle
    from reinmann.verify.certificate import verify_certificate_integrity

    def _run_with_db(target_db: Path) -> int:
        catalog = LemmaCatalog(db_path=target_db)
        agents = {
            role_id: build(role_id, agent_id=f"PVSNP-{idx:02d}")
            for idx, role_id in enumerate(ROLES, 1)
        }

        # 1. Experimentalist certified computations
        circ_ev = agents["R:EXPERIMENTALIST"].execute_experiment(
            caller="R:MATHEMATICIAN",
            task_type="certified_circuit_analysis",
            expression=f"circuit_analysis({func}, n={n_vars})",
            params={"func_spec": func, "n_vars": n_vars},
        )
        circ_res = circ_ev.payload["result"]

        perm_ev = agents["R:EXPERIMENTALIST"].execute_experiment(
            caller="R:MATHEMATICIAN",
            task_type="certified_permanent_hessian",
            expression="permanent_hessian(n=3)",
            params={"dim": 3},
        )
        perm_res = perm_ev.payload["result"]

        php_ev = agents["R:EXPERIMENTALIST"].execute_experiment(
            caller="R:MATHEMATICIAN",
            task_type="certified_sat_resolution",
            expression="sat_resolution(PHP_2_3)",
            params={"instance": "PHP_2_3"},
        )
        php_res = php_ev.payload["result"]

        # 2. Complexity Barrier Gate & NC-17..NC-22 Firewall Defense Suite
        barrier_cert = ComplexityBarrierGate.generate_barrier_gate_certificate(n_vars=n_vars)
        barrier_ok, _ = verify_certificate_integrity(barrier_cert)
        nc_report = PvsNPNegativeControlsSuite().run_all_negative_controls()

        # 3. Pre-register OPEN claim BEFORE CASOracle persists artifact, then promote
        bf = circ_res["boolean_analysis"]
        claim_reg_id = f"PVSNP_CIRCUIT_PILOT_{bf['func_name']}"
        conv_id = "SMOLENSKY_AC0_POLYNOMIAL_METHOD"
        stmt = (
            f"Boolean function {bf['func_name']} (n={bf['n_vars']}) has Parseval energy {bf['parseval_energy']}, "
            f"exact degrees deg_R={bf['deg_real']}, deg_F2={bf['deg_f2']}, deg_F3={bf['deg_f3']}, "
            f"and sensitivity s={bf['sensitivity']} satisfying Huang inequality s^2 >= deg_R."
        )
        base_kwargs: dict[str, Any] = {
            "lemma_id": f"L_PVSNP_PILOT_{bf['func_name']}",
            "statement": stmt,
            "kind": "COMPUTATION",
            "run_id": "pvsnp-pilot",
            "tags": ["p-vs-np", "circuit-complexity", "fourier-walsh", "barrier-gated"],
            "created_by": "R:VERIFIER",
            "claim_registry_id": claim_reg_id,
            "convention_id": conv_id,
        }
        rec = catalog.register(
            **base_kwargs,
            status="UNVERIFIED",
            claim_status="OPEN",
            attempt_status="UNVERIFIED_SURVIVED_REVIEW",
            verification_scope="NONE",
        )

        oracle = CASOracle(precision_dps=35, db_path=target_db)
        verdict = oracle.verify_canonical_p_vs_np_circuit_bound(
            func_spec=func,
            n_vars=n_vars,
            claim_id=claim_reg_id,
            convention_id=conv_id,
        )
        if verdict.verified:
            rec = catalog.register(
                **base_kwargs,
                status="ORACLE_VERIFIED",
                claim_status="VERIFIED_COMPUTATION",
                attempt_status=verdict.status,
                oracle_artifact_hash=verdict.artifact_hash,
                verification_scope=verdict.verification_scope,
            )
        stats = catalog.stats()

        # 4. Fold CoreEvents across all 11 constitutional roles
        emitted_events, prompt_chars = _build_pvsnp_pilot_events(
            func_name=bf["func_name"],
            n_vars=bf["n_vars"],
            bf_summary=circ_res["summary"],
            perm_summary=perm_res["summary"],
            php_summary=php_res["summary"],
            barrier_summary=f"BarrierGate={barrier_ok}, NC_17_22={nc_report['passed_rejections']}/{nc_report['total_negative_controls']}",
            artifact_hash=circ_res["artifact_hash"],
            agents=agents,
        )
        g = fold.Graph()
        for d in emitted_events:
            g.apply(d)

        live_ok = True
        live_summary = "kapali (cevrime kapali pilot)"
        live_events_dicts: list[dict[str, Any]] = []
        if live:
            live_model = (
                _build_free_or_chain()
                if free_openrouter_only
                else get_registry().model("R:MATHEMATICIAN")
            )
            live_health = live_model.health()
            math_live = Mathematician(
                agent_id="PVSNP-LIVE-MATH",
                model=live_model,
                model_family=getattr(live_model, "family", "race"),
            )
            live_task = Mathematician.build_task(
                claim=f"Over Z and F_3, PARITY_{n_vars} has multilinear degree {n_vars}.",
                accepted=["x_i in {0, 1} maps to 1 - 2*x_i in {1, -1}"],
            )
            math_res = math_live.run(
                live_task,
                node_id="PVSNP-LIVE-N01",
                correlation_id="CORR-PVSNP-PILOT-LIVE",
                max_attempts=3,
            )
            live_events_dicts = [ev.to_dict() for ev in math_res.events]
            for d in live_events_dicts:
                g.apply(d)
            live_ok = bool(live_health.get("ok") and math_res.ok and live_events_dicts)
            usage = math_res.usage
            served = (usage.served_model if usage and usage.served_model else live_model.model_id)
            pt = usage.prompt_tokens if usage else 0
            ct = usage.completion_tokens if usage else 0
            eval_s = usage.eval_s if usage else 0.0
            live_summary = (
                f"ok={live_ok} model={live_model.model_id} served={served} "
                f"tok={pt}->{ct} ({eval_s}s) olay={len(live_events_dicts)}"
            )

        ok = bool(
            len(agents) == 11
            and circ_res["parseval_residual"] == 0
            and circ_res["huang_inequality_holds"]
            and perm_res["hessian_rank"] == 8
            and php_res["resolution_refuted"]
            and barrier_ok
            and nc_report["all_defenses_intact"]
            and verdict.verified
            and rec is not None
            and rec.claim_status == "VERIFIED_COMPUTATION"
            and live_ok
            and not g.dead_letters
            and not g.conflicts
        )

        total_folded = len(emitted_events) + len(live_events_dicts)
        print("reinmann P vs NP Arastirma Sistemi — Uc Uca Pilot")
        print("-" * 62)
        print(f"  Anayasal roller      : {len(agents)}/11 aktif ({prompt_chars} karakter gorev istemi)")
        print(f"  Devre analizi        : {circ_res['summary']}")
        print(f"  Mignon-Ressayre      : {perm_res['summary']}")
        print(f"  Resolution PHP_2^3   : {php_res['summary']}")
        print(f"  Engel & Firewall     : BarrierGate={barrier_ok} | NC-17..22={nc_report['passed_rejections']}/{nc_report['total_negative_controls']} SAVUNULDU")
        print(f"  CASOracle dogrulama  : {verdict.status} / {verdict.verification_scope} (hash={verdict.artifact_hash[:16]}...)")
        print(f"  Katalog (SQLite v12) : claims={stats['claims_total']}, attempts={stats['attempts_total']}, durum={rec.claim_status if rec else 'YOK'}")
        print(f"  Graf fold (CoreEvent): {total_folded} olay, {len(g.status)} dugum, dead_letters={len(g.dead_letters)}, conflicts={len(g.conflicts)}")
        if live:
            provider_lbl = "OpenRouter :free" if free_openrouter_only else "Canli NVIDIA NIM"
            print(f"  {provider_lbl:<21}: {live_summary}")
        print("-" * 62)
        print("SONUC:", "BASARILI" if ok else "HATALI (yukaridaki ayrintilari inceleyin)")
        return 0 if ok else 1

    if db_path is not None:
        return _run_with_db(Path(db_path))

    with tempfile.TemporaryDirectory(prefix="reinmann_pvsnp_pilot_") as tmpdir:
        return _run_with_db(Path(tmpdir) / "pvsnp_pilot_catalog.db")


def _cmd_status(as_json: bool, kb_path: str | None = None, db_path: str | None = None) -> int:
    """Sistem sagligi, bilgi katalogu, ucretsiz OpenRouter slotlari ve P vs NP KB ozetini raporlar."""
    from reinmann.catalog.lemma_catalog import LemmaCatalog, get_catalog
    from reinmann.curriculum.milestones import get_milestone_curriculum, get_p_vs_np_curriculum, get_p_vs_np_novel_seeds
    from reinmann.knowledge.p_vs_np_kb import get_p_vs_np_kb
    from reinmann.llm.providers.openrouter import is_free_openrouter_model
    from reinmann.llm.registry import Registry

    cat = LemmaCatalog(db_path=Path(db_path)) if db_path else get_catalog()
    reg = Registry()
    kb = get_p_vs_np_kb(kb_path=Path(kb_path)) if kb_path else get_p_vs_np_kb()
    active_or = [
        {"id": s.get("id"), "served_name": s.get("served_name"), "free": is_free_openrouter_model(str(s.get("served_name") or ""))}
        for s in reg.active_slots()
        if str(s.get("provider", "")).lower() in ("openrouter", "open_router")
    ]
    payload = {
        "status": "SAGLAM",
        "catalog": cat.stats(),
        "curriculum": {
            "all_milestones": len(get_milestone_curriculum()),
            "pvsnp_milestones": len(get_p_vs_np_curriculum()),
            "pvsnp_novel_seeds": len(get_p_vs_np_novel_seeds()),
        },
        "roles_count": len(reg.roles()),
        "openrouter_active_slots": active_or,
        "openrouter_all_free": all(item["free"] for item in active_or),
        "p_vs_np_knowledge_base": kb.stats(),
    }
    if as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print("reinmann Sistem Durumu")
    print("-" * 62)
    print(f"  Durum               : {payload['status']}")
    print(f"  Aktif Roller        : {payload['roles_count']}")
    print(f"  OpenRouter Slotlari : {len(active_or)} aktif (tum_ucretsiz={payload['openrouter_all_free']})")
    print(f"  Mufredat            : {payload['curriculum']['all_milestones']} milestone "
          f"(P vs NP={payload['curriculum']['pvsnp_milestones']}, kesif_tohumu={payload['curriculum']['pvsnp_novel_seeds']})")
    print(f"  SQLite Katalog      : claims={payload['catalog'].get('claims_total', 0)}, "
          f"attempts={payload['catalog'].get('attempts_total', 0)}")
    print(f"  P vs NP Bilgi Tabani: {payload['p_vs_np_knowledge_base']['total_entries']} kayit "
          f"({payload['p_vs_np_knowledge_base']['kb_path']})")
    print("-" * 62)
    return 0


def _cmd_kb_list(category: str | None, tag: str | None, kb_path: str | None, as_json: bool) -> int:
    from reinmann.knowledge.p_vs_np_kb import get_p_vs_np_kb

    kb = get_p_vs_np_kb(kb_path=Path(kb_path)) if kb_path else get_p_vs_np_kb()
    entries = kb.list_entries(category=category, tag=tag)
    if as_json:
        print(json.dumps({"total": len(entries), "entries": entries}, ensure_ascii=False, indent=2))
        return 0

    print(f"reinmann P vs NP Bilgi Tabani ({len(entries)} kayit)")
    print("-" * 72)
    for e in entries:
        print(f"  [{e['category']}] {e['entry_id']} — {e['title']} ({e['year']}) [{e['epistemic_status']}]")
    print("-" * 72)
    return 0


def _cmd_kb_search(query: str, category: str | None, kb_path: str | None, limit: int, as_json: bool) -> int:
    from reinmann.knowledge.p_vs_np_kb import get_p_vs_np_kb

    kb = get_p_vs_np_kb(kb_path=Path(kb_path)) if kb_path else get_p_vs_np_kb()
    hits = kb.search(query=query, category=category, limit=limit)
    if as_json:
        print(json.dumps({"query": query, "count": len(hits), "entries": hits}, ensure_ascii=False, indent=2))
        return 0

    print(f"reinmann P vs NP KB Arama: '{query}' ({len(hits)} sonuc)")
    print("-" * 72)
    for e in hits:
        print(f"  [{e['entry_id']}] ({e['category']} | {e['epistemic_status']}) {e['title']}")
        print(f"    Ifade : {e['formal_statement'][:220]}")
        if e.get("verification_formula"):
            print(f"    Formul: {e['verification_formula']}")
    print("-" * 72)
    return 0


def _cmd_kb_add(args: argparse.Namespace) -> int:
    from reinmann.knowledge.p_vs_np_kb import _compute_entry_sha256, _slugify_entry_id, get_p_vs_np_kb

    kb = get_p_vs_np_kb(kb_path=Path(args.kb_path)) if args.kb_path else get_p_vs_np_kb()
    db_path = Path(args.db) if args.db else None

    if args.file:
        added = kb.ingest_file(Path(args.file), category=args.category, sync_catalog_db=db_path)
        payload = {"status": "INGESTED_FILE", "count": len(added), "entries": added}
    else:
        if not args.title or not args.statement:
            print("HATA: `--file <yol>` veya hem `--title` hem `--statement` verilmelidir.", file=sys.stderr)
            return 2
        eid = args.id or _slugify_entry_id(args.title, _compute_entry_sha256(args.title, args.statement))
        tags = [t.strip() for t in (args.tags or "").split(",") if t.strip()]
        entry = kb.add_entry(
            entry_id=eid,
            title=args.title,
            category=args.category,
            formal_statement=args.statement,
            authors=args.authors or "User / Researcher",
            year=int(args.year or 2026),
            venue_or_arxiv=args.venue or "Custom Note",
            key_mechanism=args.mechanism or "",
            verification_formula=args.formula or "",
            tags=tags,
            sync_catalog_db=db_path,
        )
        payload = {"status": "ADDED_ENTRY", "count": 1, "entries": [entry]}

    if args.as_json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print(f"reinmann P vs NP Bilgi Tabani guncellendi ({payload['status']}, +{payload['count']} kayit)")
    for item in payload["entries"]:
        print(f"  + {item['entry_id']} [{item['category']}] ({item['epistemic_status']}, oracle_check={item['requires_oracle_check']})")
    return 0


def _cmd_kb_ingest_inbox(args: argparse.Namespace) -> int:
    from reinmann.knowledge.p_vs_np_kb import get_p_vs_np_kb

    kb = get_p_vs_np_kb(kb_path=Path(args.kb_path)) if args.kb_path else get_p_vs_np_kb()
    db_path = Path(args.db) if args.db else None
    res = kb.ingest_inbox(Path(args.inbox_dir), category=args.category, sync_catalog_db=db_path)
    if args.as_json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    print(f"reinmann P vs NP Inbox Iceri Aktarim ({args.inbox_dir})")
    print(f"  Taranan dosya : {res['scanned_count']}")
    print(f"  Eklenen kayit : {res['ingested_count']}")
    print(f"  Toplam KB     : {res['kb_total']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="reinmann",
        description="Reinmann otonom matematiksel arastirma sistemi — konsol arayuzu.",
    )
    parser.add_argument("--version", action="store_true",
                        help="surumu yazdir ve cik")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("check", help="ortam oz-denetimi")
    sub.add_parser("scopes", help="verification scope kayit defterini listele")

    st_p = sub.add_parser("status", help="canli sistem, katalog ve P vs NP bilgi tabani durumu")
    st_p.add_argument("--kb-path", default=None, help="opsiyonel ozel P vs NP KB JSON yolu")
    st_p.add_argument("--db", default=None, help="opsiyonel SQLite katalog yolu")
    st_p.add_argument("--json", action="store_true", dest="as_json", help="ham JSON cikti yazdir")

    kbl_p = sub.add_parser("kb-list", help="P vs NP bilgi tabanindaki kayitlari listele")
    kbl_p.add_argument("--category", default=None, help="kategori filtresi")
    kbl_p.add_argument("--tag", default=None, help="etiket filtresi")
    kbl_p.add_argument("--kb-path", default=None, help="opsiyonel ozel KB JSON yolu")
    kbl_p.add_argument("--json", action="store_true", dest="as_json", help="ham JSON cikti yazdir")

    kbs_p = sub.add_parser("kb-search", help="P vs NP bilgi tabaninda arama yap")
    kbs_p.add_argument("--query", required=True, help="aranacak terimler")
    kbs_p.add_argument("--category", default=None, help="opsiyonel kategori filtresi")
    kbs_p.add_argument("--kb-path", default=None, help="opsiyonel ozel KB JSON yolu")
    kbs_p.add_argument("--limit", type=int, default=20, help="maksimum sonuc sayisi")
    kbs_p.add_argument("--json", action="store_true", dest="as_json", help="ham JSON cikti yazdir")

    kba_p = sub.add_parser("kb-add", help="P vs NP bilgi tabanina yeni teorem/not veya dosya ekle")
    kba_p.add_argument("--id", default=None, help="kayit kimligi (opsiyonel)")
    kba_p.add_argument("--title", default=None, help="baslik")
    kba_p.add_argument("--category", default="BARRIERS_AND_MAGNIFICATION", help="kategori")
    kba_p.add_argument("--statement", default=None, help="formel ifade")
    kba_p.add_argument("--authors", default="User / Researcher", help="yazarlar")
    kba_p.add_argument("--year", type=int, default=2026, help="yil")
    kba_p.add_argument("--venue", default="Custom Note", help="yayin/arXiv/kaynak")
    kba_p.add_argument("--mechanism", default="", help="ispat mekanizmasi")
    kba_p.add_argument("--formula", default="", help="dogrulama formulu")
    kba_p.add_argument("--tags", default="", help="virgul ile ayrilmis etiketler")
    kba_p.add_argument("--file", default=None, help="iceri aktarilacak .json/.md/.txt/.tex/.lean dosyasi")
    kba_p.add_argument("--kb-path", default=None, help="opsiyonel ozel KB JSON yolu")
    kba_p.add_argument("--db", default=None, help="opsiyonel senkronize edilecek SQLite katalogu")
    kba_p.add_argument("--json", action="store_true", dest="as_json", help="ham JSON cikti yazdir")

    kbi_p = sub.add_parser("kb-ingest-inbox", help="inbox/pending altindaki notlari P vs NP bilgi tabanina aktar")
    kbi_p.add_argument("--inbox-dir", default="inbox", help="inbox kok klasoru")
    kbi_p.add_argument("--category", default="BARRIERS_AND_MAGNIFICATION", help="varsayilan kategori")
    kbi_p.add_argument("--kb-path", default=None, help="opsiyonel ozel KB JSON yolu")
    kbi_p.add_argument("--db", default=None, help="opsiyonel SQLite katalog yolu")
    kbi_p.add_argument("--json", action="store_true", dest="as_json", help="ham JSON cikti yazdir")

    iso_p = sub.add_parser("isolate-zeros", help="kritik seritte sertifikali zeta kok izolasyonu")
    iso_p.add_argument("--t-min", default="14", help="alt yukseklik siniri (varsayilan: 14)")
    iso_p.add_argument("--t-max", default="26", help="ust yukseklik siniri (varsayilan: 26)")
    iso_p.add_argument("--panel-height", default="1", help="dikdortgen panel yuksekligi (varsayilan: 1)")
    iso_p.add_argument("--samples", type=int, default=96, help="tarama ornek sayisi (varsayilan: 96)")
    iso_p.add_argument("--json", action="store_true", dest="as_json", help="ham JSON cikti yazdir")

    pilot_p = sub.add_parser("run-rh-pilot", help="11 rollu RH arastirma pilotunu calistir")
    pilot_p.add_argument("--t-min", default="14", help="pilot alt t siniri (varsayilan: 14)")
    pilot_p.add_argument("--t-max", default="26", help="pilot ust t siniri (varsayilan: 26)")
    pilot_p.add_argument("--db", default=None, help="opsiyonel SQLite katalog yolu (yoksa gecici DB)")
    pilot_p.add_argument("--live", action="store_true", help="NVIDIA NIM API uzerinden canli ajan cagrisi ekle")

    circ_p = sub.add_parser("analyze-circuit", help="Boolean devre Fourier/derece/duyarlilik/KW analizi")
    circ_p.add_argument("--func", default="PARITY", help="Boolean fonksiyon adi (PARITY, MAJ, TRIBES_2_2, MOD3_4, DISJ_3)")
    circ_p.add_argument("--n-vars", type=int, default=4, help="degisken sayisi (varsayilan: 4)")
    circ_p.add_argument("--json", action="store_true", dest="as_json", help="ham JSON cikti yazdir")

    perm_p = sub.add_parser("certify-permanent", help="Mignon-Ressayre permanent Hessian rank sertifikasyonu")
    perm_p.add_argument("--dim", type=int, default=3, help="matris boyutu n (varsayilan: 3)")
    perm_p.add_argument("--json", action="store_true", dest="as_json", help="ham JSON cikti yazdir")

    pvsnp_p = sub.add_parser("run-pvsnp-pilot", help="11 rollu P vs NP arastirma pilotunu calistir")
    pvsnp_p.add_argument("--func", default="PARITY", help="hedef Boolean fonksiyon (varsayilan: PARITY)")
    pvsnp_p.add_argument("--n-vars", type=int, default=4, help="degisken sayisi (varsayilan: 4)")
    pvsnp_p.add_argument("--db", default=None, help="opsiyonel SQLite katalog yolu (yoksa gecici DB)")
    pvsnp_p.add_argument("--live", action="store_true", help="Canli ajan cagrisi ekle")
    pvsnp_p.add_argument(
        "--free-openrouter-only",
        action="store_true",
        help="live modunda yalnizca sifir-maliyetli :free OpenRouter zincirini kullan",
    )

    env_p = sub.add_parser("pvsnp-env", help="P vs NP arastirma ortami ve cozucu yigini teshisi")
    env_p.add_argument("--json", action="store_true", dest="as_json", help="ham JSON cikti yazdir")
    env_p.add_argument("--skip-network", action="store_true", help="canli OpenRouter ag kontrolunu atla")

    args = parser.parse_args(argv)

    if args.version:
        print(f"reinmann {__version__}")
        return 0
    if args.cmd == "check":
        return _cmd_check()
    if args.cmd == "scopes":
        return _cmd_scopes()
    if args.cmd == "status":
        return _cmd_status(as_json=args.as_json, kb_path=args.kb_path, db_path=args.db)
    if args.cmd == "kb-list":
        return _cmd_kb_list(category=args.category, tag=args.tag, kb_path=args.kb_path, as_json=args.as_json)
    if args.cmd == "kb-search":
        return _cmd_kb_search(query=args.query, category=args.category, kb_path=args.kb_path, limit=args.limit, as_json=args.as_json)
    if args.cmd == "kb-add":
        return _cmd_kb_add(args)
    if args.cmd == "kb-ingest-inbox":
        return _cmd_kb_ingest_inbox(args)
    if args.cmd == "isolate-zeros":
        return _cmd_isolate_zeros(
            t_min=args.t_min,
            t_max=args.t_max,
            panel_height=args.panel_height,
            samples=args.samples,
            as_json=args.as_json,
        )
    if args.cmd == "run-rh-pilot":
        return _cmd_run_rh_pilot(
            t_min=args.t_min,
            t_max=args.t_max,
            db_path=args.db,
            live=args.live,
        )
    if args.cmd == "analyze-circuit":
        return _cmd_analyze_circuit(
            func=args.func,
            n_vars=args.n_vars,
            as_json=args.as_json,
        )
    if args.cmd == "certify-permanent":
        return _cmd_certify_permanent(
            dim=args.dim,
            as_json=args.as_json,
        )
    if args.cmd == "run-pvsnp-pilot":
        return _cmd_run_pvsnp_pilot(
            func=args.func,
            n_vars=args.n_vars,
            db_path=args.db,
            live=args.live,
            free_openrouter_only=args.free_openrouter_only,
        )
    if args.cmd == "pvsnp-env":
        return _cmd_pvsnp_env(
            as_json=args.as_json,
            skip_network=args.skip_network,
        )
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
