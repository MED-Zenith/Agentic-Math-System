"""
src/reinmann/orchestrator/agent_loop.py — Multi-Agent Research Episode Loop & State Machine
"""
from __future__ import annotations

import logging
import random
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

from reinmann.curriculum.milestones import (
    get_milestone_curriculum,
    get_novel_conjecture_seeds,
)
from reinmann.gate.formal_verification_gate import verify_lean_formalization
from reinmann.graph.firewall import VerificationFirewall
from reinmann.graph.model import ConceptRecord, NodeStatus, SpeculationStatus
from reinmann.graph.research_graph import ResearchGraph, compute_mathematical_signature
from reinmann.graph.speculation_graph import SpeculationGraph
from reinmann.llm.schema_validator import validate_output
from reinmann.llm.schemas.math_probe_v1 import MathProbe
from reinmann.memory.discovery_journal import DiscoveryJournal, JournalEntry
from reinmann.memory.episode_store import EpisodeRecord, EpisodeState, EpisodeStore
from reinmann.memory.gap_tracker import GapRecord, GapTracker
from reinmann.memory.institutional_memory import PreProposalGate, PreProposalGateError
from reinmann.orchestrator.turn_budget import TurnBudgetManager
from reinmann.telemetry.metrics import TelemetryCollector
from reinmann.tools.tool_executor import ToolExecutionResult, ToolExecutor
from reinmann.verify.certificate import PROMOTABLE_SCOPES, compute_statement_hash

logger = logging.getLogger("reinmann.orchestrator.loop")


@dataclass
class TurnOutcome:
    turn_index: int
    state: EpisodeState
    success: bool
    status: str
    rejection_reason: Optional[str] = None
    promoted_claim_ids: list[str] = field(default_factory=list)
    tokens_consumed: int = 0
    duration_ms: float = 0.0


@dataclass
class AgentLoopResult:
    episode_id: str
    final_state: EpisodeState
    turns_completed: int
    total_tokens: int
    promoted_claims: list[str]
    obstacles_encountered: list[str]
    history: list[TurnOutcome]
    outcome: str
    report: str = ""


def select_gap_as_milestone(gap: GapRecord) -> dict[str, Any]:
    """Formats an open gap as an actionable research milestone."""
    return {
        "id": f"GAP_CLOSURE_{gap.id}",
        "title": f"Close Gap #{gap.id}: {gap.missing_lemma[:60]}",
        "target_statement": gap.missing_lemma,
        "prompt": (
            f"Address and resolve the verified gap in '{gap.problem_signature}'. "
            f"Adversary detected missing bridge lemma: '{gap.missing_lemma}'. "
            f"Flaw mechanism: {gap.flaw_mechanism or 'Deductive leap without certified lemma'}. "
            f"Formulate a rigorous formalization or CAS certificate to close this missing lemma. "
            f"Conclude in \\boxed{{}}."
        ),
        "checkable_criterion": f"Certification or proof of bridge lemma: {gap.missing_lemma}",
        "expected_status": "OPEN",
        "convention_id": "STANDARD",
        "verification_scope": "SYMBOLIC_IDENTITY",
        "citation_ids": [],
        "is_gap_closure": True,
        "is_novel": False,
        "gap_id": gap.id,
        "problem_signature": gap.problem_signature,
        "missing_lemma": gap.missing_lemma,
    }


def select_next_milestone(
    proof_dag: ResearchGraph,
    gap_tracker: Optional[GapTracker] = None,
    milestone_pool: Optional[list[dict[str, Any]]] = None,
    novel_seeds: Optional[list[dict[str, Any]]] = None,
    rng: Optional[random.Random] = None,
    domain: str = "all",
) -> dict[str, Any]:
    """
    Intelligent milestone and exploration selector (Phase 13.3):
    - 20% Exploration Budget: Novel conjecture exploration
    - 60% Open Gap Resolution: Priority queue from GapTracker (fewest attempts first)
    - 20% Unattempted Milestone Pool: Redundancy-checked curriculum (excludes recent 3 verified signatures)
    """
    r = rng.random() if rng is not None else random.random()

    # 1. Redundancy check: signatures verified in the recent turns
    recent_verified = proof_dag.get_recent_verified_signatures(n=3)

    # 2. Retrieve open gaps
    open_gaps = gap_tracker.get_priority_gaps(limit=3) if gap_tracker else []

    seeds = novel_seeds if novel_seeds is not None else get_novel_conjecture_seeds(domain=domain)
    pool = milestone_pool if milestone_pool is not None else get_milestone_curriculum(domain=domain)

    # 3. 20% Novel conjecture exploration
    if r < 0.20:
        unverified_seeds = [
            s for s in seeds
            if proof_dag.count_verified_with_signature(compute_mathematical_signature(s.get("target_statement") or s.get("title", ""))) == 0
        ]
        target_seeds = unverified_seeds if unverified_seeds else seeds
        chosen_seed = (rng.choice(target_seeds) if rng else random.choice(target_seeds)) if target_seeds else None
        if chosen_seed:
            item = dict(chosen_seed)
            item["selection_mode"] = "NOVEL_CONJECTURE"
            item["is_novel"] = True
            return item

    # 4. 60% Open gap resolution (when open gaps exist)
    if r < 0.80 and open_gaps:
        # Highest priority gap (index 0, fewest attempts)
        gap = open_gaps[0]
        item = select_gap_as_milestone(gap)
        item["selection_mode"] = "GAP_CLOSURE"
        return item

    # 5. 20% Unattempted Milestone Pool: prioritize zero-verified milestones first
    unattempted = [
        m for m in pool
        if compute_mathematical_signature(m.get("target_statement") or m.get("prompt") or "") not in recent_verified
        and proof_dag.count_verified_with_signature(compute_mathematical_signature(m.get("target_statement") or m.get("prompt") or "")) == 0
    ]
    if unattempted:
        available_milestones = unattempted
    else:
        # Prioritize unattempted novel seeds / RH attacks before re-verifying curriculum pool
        unverified_seeds = [
            s for s in seeds
            if proof_dag.count_verified_with_signature(compute_mathematical_signature(s.get("target_statement") or s.get("title", ""))) == 0
        ]
        if unverified_seeds:
            chosen = (rng.choice(unverified_seeds) if rng else random.choice(unverified_seeds))
            item = dict(chosen)
            item["selection_mode"] = "NOVEL_CONJECTURE"
            item["is_novel"] = True
            return item

        available_milestones = [
            m for m in pool
            if compute_mathematical_signature(m.get("target_statement") or m.get("prompt") or "") not in recent_verified
            and proof_dag.count_verified_with_signature(compute_mathematical_signature(m.get("target_statement") or m.get("prompt") or "")) < 3
        ]

    if available_milestones:
        chosen = (rng.choice(available_milestones) if rng else random.choice(available_milestones))
        item = dict(chosen)
        item["selection_mode"] = "CURRICULUM_POOL"
        item["is_novel"] = False
        return item

    # 6. Fallback: If all milestones are saturated or redundant, prioritize unverified novel seeds
    unverified_seeds = [
        s for s in seeds
        if proof_dag.count_verified_with_signature(compute_mathematical_signature(s.get("target_statement") or s.get("title", ""))) == 0
    ]
    target_seeds = unverified_seeds if unverified_seeds else seeds
    if target_seeds:
        chosen = (rng.choice(target_seeds) if rng else random.choice(target_seeds))
        item = dict(chosen)
        item["selection_mode"] = "FALLBACK_NOVEL"
        item["is_novel"] = True
        return item

    # Ultimate fallback: first item in pool
    fallback = dict(pool[0]) if pool else {"id": "FALLBACK", "prompt": "Fallback milestone"}
    fallback["selection_mode"] = "FALLBACK"
    fallback["is_novel"] = False
    return fallback


class AgentLoop:
    """State machine driver managing an autonomous mathematical research episode."""

    def __init__(
        self,
        episode_store: Optional[EpisodeStore] = None,
        discovery_journal: Optional[DiscoveryJournal] = None,
        firewall: Optional[VerificationFirewall] = None,
        budget_manager: Optional[TurnBudgetManager] = None,
        tool_executor: Optional[ToolExecutor] = None,
        telemetry: Optional[TelemetryCollector] = None,
        gap_tracker: Optional[GapTracker] = None,
        pre_proposal_gate: Optional[PreProposalGate] = None,
        max_retries_per_claim: int = 3,
        domain: str = "all",
    ) -> None:
        self.proof_graph = ResearchGraph()
        self.spec_graph = SpeculationGraph(proof_graph=self.proof_graph)
        self.firewall = firewall or VerificationFirewall(self.spec_graph, self.proof_graph)
        self.journal = discovery_journal or DiscoveryJournal()
        self.episode_store = episode_store or EpisodeStore()
        self.budget_manager = budget_manager or TurnBudgetManager()
        self.tool_executor = tool_executor or ToolExecutor()
        self.telemetry = telemetry or TelemetryCollector()
        self.gap_tracker = gap_tracker or GapTracker()
        self.pre_proposal_gate: Optional[PreProposalGate] = (
            pre_proposal_gate
            if pre_proposal_gate is not None
            else PreProposalGate(db_path=self.episode_store.db_path)
        )
        self.max_retries = max_retries_per_claim
        self.domain = domain

    def run_episode(
        self,
        episode_id: str,
        target_hypothesis: str,
        llm_generator: Callable[[str, dict[str, Any]], str],
        token_estimator: Optional[Callable[[str, str], int]] = None,
        max_turns: int = 10,
        max_tokens: int = 50000,
    ) -> AgentLoopResult:
        """Executes the full state machine for a target hypothesis."""
        if self.pre_proposal_gate is None:
            raise PreProposalGateError(
                "INV-01: Öneri-öncesi bellek kapısı (PreProposalGate) olmadan öneri üretilemez."
            )

        self.budget_manager.max_turns = max_turns
        self.budget_manager.max_tokens_per_episode = max_tokens

        # Initialize or retrieve episode record
        ep_record = self.episode_store.get_episode(episode_id)
        if not ep_record:
            ep_record = EpisodeRecord(
                episode_id=episode_id,
                target_hypothesis=target_hypothesis,
                state=EpisodeState.PLANNING,
                max_turns=max_turns,
                max_tokens=max_tokens,
            )
            self.episode_store.create_episode(ep_record)

        current_state = EpisodeState.PLANNING
        self.episode_store.update_state(episode_id, current_state)

        turn_history: list[TurnOutcome] = []
        promoted_claims: list[str] = []
        obstacles: list[str] = []
        retry_count = 0
        last_rejection_reason = ""

        while True:
            # Check Turn & Token Budget
            can_proceed, budget_reason = self.budget_manager.can_proceed(
                current_turn=ep_record.current_turn,
                total_tokens=ep_record.total_tokens,
            )
            if not can_proceed:
                logger.warning("Episode %s: %s", episode_id, budget_reason)
                current_state = EpisodeState.FAILED
                self.episode_store.update_state(episode_id, current_state, outcome=budget_reason)
                break

            turn_idx = ep_record.current_turn + 1
            turn_start = time.time()

            # 1. State: PLANNING -> Context Injection from Discovery Journal
            current_state = EpisodeState.PLANNING
            self.episode_store.update_state(episode_id, current_state)

            # 1b. Pre-Proposal Mandatory Memory Gate Check (Özellik 1.4 / INV-01)
            gate_result = self.pre_proposal_gate.check(target_hypothesis)
            if gate_result.action != "PROCEED":
                duration_ms = (time.time() - turn_start) * 1000.0
                gate_msg = f"PRE_PROPOSAL_GATE_{gate_result.action}: {gate_result.reason}"
                if gate_result.hint:
                    gate_msg += f" ({gate_result.hint})"
                obstacles.append(gate_msg)
                turn_history.append(
                    TurnOutcome(
                        turn_index=turn_idx,
                        state=EpisodeState.COMPLETED if gate_result.action == "SKIP" else EpisodeState.FAILED,
                        success=(gate_result.action == "SKIP"),
                        status=f"GATE_{gate_result.action}_{gate_result.reason}",
                        rejection_reason=None if gate_result.action == "SKIP" else gate_msg,
                        tokens_consumed=0,
                        duration_ms=duration_ms,
                    )
                )
                current_state = EpisodeState.COMPLETED if gate_result.action == "SKIP" else EpisodeState.FAILED
                self.episode_store.update_state(episode_id, current_state, outcome=gate_msg)
                break

            journal_context = self.journal.format_for_prompt(query=target_hypothesis, limit=4)
            gap_context = self.gap_tracker.format_for_prompt(limit=3) if self.gap_tracker else ""
            prompt_context = {
                "episode_id": episode_id,
                "turn": turn_idx,
                "target_hypothesis": target_hypothesis,
                "journal_context": journal_context,
                "gap_context": gap_context,
                "last_rejection": last_rejection_reason if last_rejection_reason else None,
                "retry_count": retry_count,
            }

            base_prompt = f"Target Hypothesis: {target_hypothesis}\nEpistemic Negative Memory:\n{journal_context}\n"
            if gap_context:
                base_prompt += f"\n{gap_context}\n"
            if last_rejection_reason:
                base_prompt += f"\nPREVIOUS REJECTION FEEDBACK (DO NOT REPEAT):\n{last_rejection_reason}\n"

            # 2. State: GENERATE_PROBE
            current_state = EpisodeState.GENERATE_PROBE
            self.episode_store.update_state(episode_id, current_state)

            raw_output = llm_generator(base_prompt, prompt_context)
            est_tokens = token_estimator(base_prompt, raw_output) if token_estimator else (len(base_prompt) + len(raw_output)) // 4
            turn_tokens_ok, turn_tokens_reason = self.budget_manager.validate_turn_tokens(est_tokens)
            if not turn_tokens_ok:
                logger.warning("Episode %s turn %d token overflow: %s", episode_id, turn_idx, turn_tokens_reason)

            # Step 2a: Validate Structured Output
            is_valid, parsed_probe, schema_err = validate_output(raw_output, "math_probe_v1")
            if not is_valid or not isinstance(parsed_probe, MathProbe):
                # Schema Rejection -> State: JOURNAL -> RETRY_OR_ADVANCE
                current_state = EpisodeState.JOURNAL
                self.episode_store.update_state(episode_id, current_state)

                entry_id = f"OBS_SCH_{episode_id}_{turn_idx}"
                self.journal.add_entry(
                    JournalEntry(
                        entry_id=entry_id,
                        episode_id=episode_id,
                        role="R:MATHEMATICIAN",
                        entry_type="OBSTACLE",
                        summary=f"Schema violation: {schema_err}",
                        details={"error": schema_err, "raw_snippet": raw_output[:250]},
                        severity="HIGH",
                    )
                )
                obstacles.append(schema_err or "Unknown schema error")
                last_rejection_reason = f"Schema validation error: {schema_err}"
                retry_count += 1

                self.episode_store.record_turn(episode_id, est_tokens, EpisodeState.RETRY_OR_ADVANCE)
                ep_record = self.episode_store.get_episode(episode_id)  # type: ignore

                duration_ms = (time.time() - turn_start) * 1000.0
                self.telemetry.record_schema_violation(
                    episode_id=episode_id,
                    error_message=schema_err or "Unknown schema error",
                    raw_snippet=raw_output,
                )
                self.telemetry.record_turn_event(
                    episode_id=episode_id,
                    turn_index=turn_idx,
                    role="R:MATHEMATICIAN",
                    event_type="SCHEMA_REJECTED",
                    status="FAILURE",
                    tokens=est_tokens,
                    duration_ms=duration_ms,
                    details={"error": schema_err},
                )
                turn_history.append(
                    TurnOutcome(
                        turn_index=turn_idx,
                        state=EpisodeState.RETRY_OR_ADVANCE,
                        success=False,
                        status="SCHEMA_REJECTED",
                        rejection_reason=schema_err,
                        tokens_consumed=est_tokens,
                        duration_ms=duration_ms,
                    )
                )

                if retry_count >= self.max_retries:
                    current_state = EpisodeState.FAILED
                    self.episode_store.update_state(episode_id, current_state, outcome="MAX_RETRIES_EXCEEDED_SCHEMA")
                    break
                continue

            # 3. State: VERIFY
            current_state = EpisodeState.VERIFY
            self.episode_store.update_state(episode_id, current_state)

            turn_promoted: list[str] = []
            turn_failed = False
            fail_reason = ""

            for claim in parsed_probe.claims:
                # 3a. Formalizer Gate Check
                if claim.lean_statement_attempt:
                    lean_ok, lean_msg = verify_lean_formalization(claim.lean_statement_attempt)
                    if not lean_ok:
                        fail_reason = f"Lean Formalization Gate rejected: {lean_msg}"
                        turn_failed = True
                        entry_id = f"FAIL_LEAN_{claim.claim_id}_{turn_idx}"
                        self.journal.add_entry(
                            JournalEntry(
                                entry_id=entry_id,
                                episode_id=episode_id,
                                role="R:FORMALIZER",
                                entry_type="FAILED_ROUTE",
                                summary=fail_reason,
                                details={"claim_id": claim.claim_id, "lean_code": claim.lean_statement_attempt},
                                related_claim_ids=[claim.claim_id],
                                severity="HIGH",
                            )
                        )
                        break

                # 3b. Firewall Negative Controls Check (NC-9 .. NC-16)
                try:
                    self.firewall.verify(claim)
                except Exception as fw_exc:
                    exc_name = type(fw_exc).__name__
                    fail_reason = f"Verification Firewall rejected ({exc_name}): {fw_exc}"
                    turn_failed = True
                    entry_id = f"OBS_FW_{claim.claim_id}_{turn_idx}"
                    self.journal.add_entry(
                        JournalEntry(
                            entry_id=entry_id,
                            episode_id=episode_id,
                            role="R:VERIFIER",
                            entry_type="OBSTACLE",
                            summary=fail_reason,
                            details={"claim_id": claim.claim_id, "exc_type": type(fw_exc).__name__, "statement": claim.statement},
                            related_claim_ids=[claim.claim_id],
                            severity="CRITICAL",
                        )
                    )
                    self.telemetry.record_firewall_rejection(
                        episode_id=episode_id,
                        claim_id=claim.claim_id,
                        violation_type=exc_name,
                        statement=claim.statement,
                        reason=str(fw_exc),
                    )
                    break

                # 3c. Tool Requests Execution & CAS Verification
                tool_cert = None
                if claim.tool_requests:
                    for tool_req in claim.tool_requests:
                        tool_res = self.tool_executor.execute(
                            tool_req,
                            statement_context=claim.statement,
                            definition_hash=claim.definition_hash,
                        )
                        self.telemetry.record_tool_execution(
                            episode_id=episode_id,
                            engine=tool_req.engine,
                            task=tool_req.task,
                            success=tool_res.success,
                            duration_ms=tool_res.execution_time_ms,
                            error_message=tool_res.error_message,
                        )
                        if not tool_res.success:
                            fail_reason = f"Tool verification rejected ({tool_req.engine}:{tool_req.task}): {tool_res.error_message}"
                            turn_failed = True
                            entry_id = f"FAIL_TOOL_{claim.claim_id}_{turn_idx}"
                            self.journal.add_entry(
                                JournalEntry(
                                    entry_id=entry_id,
                                    episode_id=episode_id,
                                    role="R:VERIFIER",
                                    entry_type="FAILED_ROUTE",
                                    summary=fail_reason,
                                    details={"claim_id": claim.claim_id, "engine": tool_req.engine, "task": tool_req.task, "error": tool_res.error_message},
                                    related_claim_ids=[claim.claim_id],
                                    severity="HIGH",
                                )
                            )
                            break
                        if tool_res.certificate:
                            tool_cert = tool_res.certificate

                if turn_failed:
                    break

                # 4. State: PROMOTE_OR_REJECT
                current_state = EpisodeState.PROMOTE_OR_REJECT
                self.episode_store.update_state(episode_id, current_state)

                # Add to speculation graph then promote
                # GLM audit F2.2: varsayımlı (koşullu) iddialar için CONCEPT kaydı
                # oluşturulur; promote_to_proof varsayımları concept'ten okuyarak
                # iddiayı PARTIAL_RESULT (koşullu) dalına yönlendirir.
                concept_id: Optional[str] = None
                if claim.assumptions:
                    concept_id = f"CONCEPT_{claim.claim_id}"
                    self.spec_graph.register_concept(ConceptRecord(
                        concept_id=concept_id,
                        informal_motivation="Conditional claim (explicit assumptions)",
                        formal_definition=claim.statement,
                        assumptions=list(claim.assumptions),
                    ))
                self.spec_graph.add_speculation(
                    node_id=claim.claim_id,
                    statement=claim.statement,
                    status=SpeculationStatus.FORMALIZATION_CANDIDATE,
                    concept_id=concept_id,
                    properties={"definition_hash": claim.definition_hash, "type": claim.type},
                )

                # GLM audit F2.2 — UYDURMA SERTİFİKA YOLU KAPALI (INV-01/INV-29):
                # Önceki kod, kanıt denemesi olmayan her iddia için
                # residual=0'lık SYMBOLIC_IDENTITY sertifikası UYDURUYORDU. Artık:
                #   1) lean_code: yalnızca gerçek kernel-check'ten gelen LEAN_KERNEL
                #      sertifikasıyla terfi eder; statik denetim yalnızca negatif
                #      kontrol amaçlıdır (firewall fail-closed PermissionError atar).
                #   2) tool_cert: yalnızca PROMOTABLE_SCOPES içindeki gerçek oracle
                #      sertifikaları terfi ettirir.
                #   3) İkisi de yoksa iddia TERFİ ETMEZ — kanıt beklenir.
                promoted_node = None
                promote_refusal: str | None = None
                if claim.lean_statement_attempt:
                    try:
                        promoted_node = self.firewall.promote_to_proof(
                            speculation_node_id=claim.claim_id,
                            lean_code=claim.lean_statement_attempt,
                            certificate=(tool_cert if tool_cert is not None
                                        and tool_cert.verification_scope == "LEAN_KERNEL"
                                        else None),
                        )
                    except PermissionError as exc:
                        promote_refusal = (
                            f"Lean statik denetimi yeterli değil; kernel-check "
                            f"çalıştırılmadı (INV-01): {exc}"
                        )
                elif tool_cert is not None and tool_cert.verification_scope in PROMOTABLE_SCOPES:
                    promoted_node = self.firewall.promote_to_proof(
                        speculation_node_id=claim.claim_id,
                        certificate=tool_cert,
                    )
                elif claim.assumptions:
                    # GLM audit F2.2 (denge): AÇIK varsayımlı (koşullu) iddialar
                    # sertifika olmadan da PARTIAL_RESULT olarak terfi edebilir —
                    # bu yol VERIFIED yazmaz (INV-01'i ihlal etmez); firewall
                    # bunu koşullu düğüm dalına yönlendirir, NC-9/örtük-RH ve
                    # döngüsellik denetimleri yine çalışır.
                    try:
                        promoted_node = self.firewall.promote_to_proof(
                            speculation_node_id=claim.claim_id,
                        )
                    except PermissionError as exc:
                        promote_refusal = f"Koşullu terfi reddedildi: {exc}"
                else:
                    promote_refusal = (
                        "Doğrulama kanıtı yok (tool sertifikası bulunamadı); "
                        "uydurma sertifika üretilmez — kernel/oracle doğrulaması bekleniyor."
                    )

                if promoted_node is None:
                    entry_id = f"AWAIT_VERIFICATION_{claim.claim_id}_{turn_idx}"
                    self.journal.add_entry(
                        JournalEntry(
                            entry_id=entry_id,
                            episode_id=episode_id,
                            role="R:VERIFIER",
                            entry_type="OBSTACLE",
                            summary=promote_refusal or "unknown refusal",
                            details={"claim_id": claim.claim_id, "awaiting": "kernel_oracle_verification"},
                            related_claim_ids=[claim.claim_id],
                            severity="HIGH",
                        )
                    )
                    obstacles.append(promote_refusal or "promotion refused")
                    continue

                turn_promoted.append(promoted_node.id)
                promoted_claims.append(promoted_node.id)

                # Record verified node in telemetry — GLM audit: bayat 'cert' yerel
                # değişkeni kaldırıldı; kapsam/doğrulayıcı bilgisi GERÇEK kaynaktan gelir.
                if tool_cert is not None:
                    scope_name = tool_cert.verification_scope
                    verifier_name = tool_cert.verifier_identity
                    cert_hash = tool_cert.certificate_hash
                elif claim.lean_statement_attempt:
                    scope_name, verifier_name, cert_hash = "LEAN_KERNEL", "Lean4Kernel", ""
                else:
                    scope_name, verifier_name, cert_hash = "CONDITIONAL_ASSUMPTIONS", "Firewall:ConditionalBranch", ""
                self.telemetry.record_verified_node(
                    episode_id=episode_id,
                    node_id=promoted_node.id,
                    statement=claim.statement,
                    scope=scope_name,
                    verifier=verifier_name,
                    certificate_hash=cert_hash,
                )

            duration_ms = (time.time() - turn_start) * 1000.0

            # GLM audit R5: 0-iddia/0-terfi SUCCESS kapısı KAPALI. Model hiç iddia
            # üretmemişse ya da üretilen hiçbir iddia doğrulama kanıtı kazanamadıysa
            # tur BAŞARISIZDIR — sessiz boş başarı yok.
            if not turn_promoted and not turn_failed:
                turn_failed = True
                if parsed_probe.claims:
                    fail_reason = (
                        f"Terfi edilen iddia yok ({len(parsed_probe.claims)} claim işlendi, "
                        "0 terfi): kernel/oracle doğrulama kanıtı eksik (INV-01)."
                    )
                else:
                    fail_reason = "Model 0 iddia üretti; doğrulanacak içerik yok."

            if turn_failed:
                obstacles.append(fail_reason)
                last_rejection_reason = fail_reason
                retry_count += 1

                if self.gap_tracker:
                    try:
                        self.gap_tracker.record_gap(
                            problem=target_hypothesis,
                            missing_lemma=fail_reason,
                            flaw_mechanism=fail_reason,
                            episode_id=episode_id,
                        )
                    except Exception as gap_err:
                        logger.warning("Failed to record gap in tracker: %s", gap_err)

                self.episode_store.record_turn(episode_id, est_tokens, EpisodeState.RETRY_OR_ADVANCE)
                ep_record = self.episode_store.get_episode(episode_id)  # type: ignore

                self.telemetry.record_turn_event(
                    episode_id=episode_id,
                    turn_index=turn_idx,
                    role="R:VERIFIER",
                    event_type="TURN_REJECTED",
                    status="FAILURE",
                    tokens=est_tokens,
                    duration_ms=duration_ms,
                    details={"reason": fail_reason},
                )
                turn_history.append(
                    TurnOutcome(
                        turn_index=turn_idx,
                        state=EpisodeState.RETRY_OR_ADVANCE,
                        success=False,
                        status="REJECTED_UNDER_REVIEW",
                        rejection_reason=fail_reason,
                        tokens_consumed=est_tokens,
                        duration_ms=duration_ms,
                    )
                )

                if retry_count >= self.max_retries:
                    current_state = EpisodeState.FAILED
                    self.episode_store.update_state(episode_id, current_state, outcome=f"MAX_RETRIES_EXCEEDED: {fail_reason}")
                    break
            else:
                # Success turn!
                retry_count = 0
                last_rejection_reason = ""
                if self.gap_tracker:
                    try:
                        for obs in obstacles:
                            self.gap_tracker.mark_resolved(
                                problem_signature=target_hypothesis,
                                missing_lemma=obs,
                            )
                        for cid in turn_promoted:
                            self.gap_tracker.mark_resolved(
                                problem_signature=target_hypothesis,
                                missing_lemma=cid,
                            )
                        self.gap_tracker.mark_resolved(
                            problem_signature=target_hypothesis,
                        )
                    except Exception as gap_err:
                        logger.warning("Failed to resolve gap in tracker: %s", gap_err)

                self.episode_store.record_turn(episode_id, est_tokens, EpisodeState.COMPLETED)
                ep_record = self.episode_store.get_episode(episode_id)  # type: ignore

                self.telemetry.record_turn_event(
                    episode_id=episode_id,
                    turn_index=turn_idx,
                    role="R:VERIFIER",
                    event_type="TURN_PROMOTED",
                    status="SUCCESS",
                    tokens=est_tokens,
                    duration_ms=duration_ms,
                    details={"promoted": turn_promoted},
                )
                turn_history.append(
                    TurnOutcome(
                        turn_index=turn_idx,
                        state=EpisodeState.COMPLETED,
                        success=True,
                        status="PROMOTED_TO_PROOF_DAG",
                        promoted_claim_ids=turn_promoted,
                        tokens_consumed=est_tokens,
                        duration_ms=duration_ms,
                    )
                )

                current_state = EpisodeState.COMPLETED
                outcome_msg = f"SUCCESS: {len(promoted_claims)} claim(s) successfully certified into Proof DAG."
                self.episode_store.update_state(episode_id, current_state, outcome=outcome_msg)
                break

        final_ep = self.episode_store.get_episode(episode_id) or ep_record
        report_md = self.telemetry.generate_markdown_report(
            episode_id=episode_id,
            target_hypothesis=target_hypothesis,
            outcome=final_ep.outcome or current_state.value,
        )
        return AgentLoopResult(
            episode_id=episode_id,
            final_state=current_state,
            turns_completed=final_ep.current_turn,
            total_tokens=final_ep.total_tokens,
            promoted_claims=promoted_claims,
            obstacles_encountered=obstacles,
            history=turn_history,
            outcome=final_ep.outcome or current_state.value,
            report=report_md,
        )
