"""
tests/test_memory_gate.py — Özellik 1.4: Öneri-Öncesi Zorunlu Sorgu Kapısı (PreProposalGate) testleri.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from reinmann.agents.hypothesis_generator.agent import HypothesisGenerator
from reinmann.agents.mathematician.agent import Mathematician
from reinmann.agents.orchestrator.agent import Orchestrator
from reinmann.memory.episode_store import EpisodeStore
from reinmann.memory.institutional_memory import (
    ClaimNormalizer,
    InstitutionalMemoryStore,
    MemoryWriteRequested,
    PreProposalGate,
    PreProposalGateError,
    ThreadClaimManager,
)
from reinmann.orchestrator.agent_loop import AgentLoop
from reinmann.verify.certificate import create_certificate


def _make_verified_cert(statement: str = "x + 1 = 1 + x"):
    return create_certificate(
        certificate_id="CERT-TEST-1",
        statement=statement,
        definition_closure_hash="",
        assumption_context_hash="",
        verification_scope="SYMBOLIC_IDENTITY",
        verifier_identity="SymPyOracle",
        verifier_version="sympy-1.13",
        scoped_proposition=statement,
        payload={"lhs": "x+1", "rhs": "1+x", "residual": "0"},
        created_at=1700000000.0,
    )


def test_pre_proposal_gate_proceed_when_memory_empty(tmp_path: Path) -> None:
    db_path = tmp_path / "gate_empty.db"
    gate = PreProposalGate(db_path=db_path)

    res = gate.check(r"\zeta(s) \neq 0 \text{ for } \Re(s) > 1")
    assert res.action == "PROCEED"
    assert res.reason is None


def test_pre_proposal_gate_skip_when_already_verified_in_mem_pos(tmp_path: Path) -> None:
    db_path = tmp_path / "gate_pos.db"
    normalizer = ClaimNormalizer()
    store = InstitutionalMemoryStore(db_path=db_path, normalizer=normalizer)
    gate = PreProposalGate(memory=store, normalizer=normalizer, db_path=db_path)

    claim_a = r"x^2 - 1 = (x - 1)(x + 1)"
    cert = _make_verified_cert(claim_a)
    ev = MemoryWriteRequested(
        layer="MEM-POS",
        content={"statement": claim_a, "status": "S:VERIFIED"},
        epistemic_status="ORACLE_CERTIFIED",
        model_family="deepseek-prover",
        source_event_id="EVT-POS-1",
        certificate=cert,
    )
    record = store.write_event(ev)

    # Farklı değişken adıyla aynı iddia sorgulandığında SKIP dönmeli
    claim_b = r"t^2 - 1 = (t - 1)(t + 1)"
    res = gate.check(claim_b)
    assert res.action == "SKIP"
    assert res.reason == "ALREADY_VERIFIED"
    assert res.link is not None
    assert res.link.id == record.id


def test_pre_proposal_gate_block_when_previously_refuted_in_mem_neg(tmp_path: Path) -> None:
    db_path = tmp_path / "gate_neg.db"
    normalizer = ClaimNormalizer()
    store = InstitutionalMemoryStore(db_path=db_path, normalizer=normalizer)
    gate = PreProposalGate(memory=store, normalizer=normalizer, db_path=db_path)

    refuted_claim = "forall n >= 1, sigma(n) < n * log(n)"
    ev = MemoryWriteRequested(
        layer="MEM-NEG",
        content={
            "statement": refuted_claim,
            "error_type": "COUNTEREXAMPLE_AT_SMALL_N",
            "reason": "Çöken ispat: n=1 ve n=2 için log(1)=0 eşitsizliği bozar",
            "reasoning_content": "<think>gizli iç konuşma sızmamalı</think>",
        },
        epistemic_status="LLM_JUDGMENT",
        model_family="qwen-math",
        source_event_id="EVT-NEG-1",
    )
    store.write_event(ev)

    res = gate.check(refuted_claim)
    assert res.action == "BLOCK"
    assert res.reason == "PREVIOUSLY_REFUTED"
    assert res.obstruction is not None
    assert "COUNTEREXAMPLE_AT_SMALL_N" in res.obstruction
    # INV-29: reasoning_content sızmamalı
    assert "reasoning_content" not in res.obstruction
    assert "gizli iç konuşma" not in res.obstruction
    assert res.hint == "Engeli aşacak farklı bir yaklaşım dene"


def test_pre_proposal_gate_conflict_when_thread_claimed_and_active(tmp_path: Path) -> None:
    db_path = tmp_path / "gate_conflict.db"
    normalizer = ClaimNormalizer()
    store = InstitutionalMemoryStore(db_path=db_path, normalizer=normalizer)
    threads = ThreadClaimManager(db_path=db_path, normalizer=normalizer)
    gate = PreProposalGate(memory=store, threads=threads, normalizer=normalizer, db_path=db_path)

    claim = "Jensen polynomial degree d=3 hyperbolicity for shift n=100"
    canonical = normalizer.normalize(claim)
    now = datetime.now(timezone.utc)

    threads.register_thread(problem_statement=claim, thread_id=canonical)
    assert threads.claim(canonical, agent_id="MATHEMATICIAN-01", now=now) is True

    # 30 dakika sonra başka bir ajan önermek isterse CONFLICT almalı
    res = gate.check(claim, now=now + timedelta(minutes=30))
    assert res.action == "CONFLICT"
    assert res.reason == "IN_PROGRESS"
    assert res.claimed_by == "MATHEMATICIAN-01"

    # 2 saat (LOCK_TIMEOUT) geçtikten sonra kilit bayatlar -> PROCEED dönmeli
    res_after_timeout = gate.check(claim, now=now + timedelta(hours=2, minutes=5))
    assert res_after_timeout.action == "PROCEED"


def test_proposal_cannot_be_generated_without_memory_gate(tmp_path: Path) -> None:
    """Bitiş Kriteri: Yeni bir öneri, bellek kapısından geçmeden üretilemiyor."""
    db_path = tmp_path / "integration_gate.db"
    store = InstitutionalMemoryStore(db_path=db_path)
    gate = PreProposalGate(memory=store, db_path=db_path)

    # 1. Mathematician.propose_claim kapısız çağrılırsa PreProposalGateError fırlatır
    math_agent = Mathematician(pre_proposal_gate=None)
    with pytest.raises(PreProposalGateError):
        math_agent.propose_claim("x + 2 = 2 + x")

    # Kapı verildiğinde PROCEED ile üretilir
    proposal = math_agent.propose_claim("x + 2 = 2 + x", gate=gate)
    assert proposal["gate_action"] == "PROCEED"

    # 2. HypothesisGenerator require_gate=True iken kapısız çağrılırsa PreProposalGateError fırlatır
    hyp_gen = HypothesisGenerator(pre_proposal_gate=None)
    with pytest.raises(PreProposalGateError):
        hyp_gen.formulate_hypothesis({"statement": "Re(s) = 1/2"}, require_gate=True)

    # 3. MEM-NEG'de çürütülmüş bir iddia AgentLoop'a verildiğinde llm_generator HİÇ çağrılmaz
    refuted_stmt = "Broken lemma: zeta(0) = 1"
    store.write_event(
        MemoryWriteRequested(
            layer="MEM-NEG",
            content={"statement": refuted_stmt, "reason": "zeta(0) = -1/2"},
            epistemic_status="LLM_JUDGMENT",
            model_family="critic-v1",
            source_event_id="EVT-REF-99",
        )
    )

    ep_store = EpisodeStore(db_path=db_path)
    loop = AgentLoop(episode_store=ep_store, pre_proposal_gate=gate)

    llm_called = False

    def fake_llm(prompt: str, ctx: dict) -> str:
        nonlocal llm_called
        llm_called = True
        return "{}"

    result = loop.run_episode(
        episode_id="EP-BLOCKED-BY-GATE",
        target_hypothesis=refuted_stmt,
        llm_generator=fake_llm,
        max_turns=3,
    )
    assert llm_called is False
    assert result.final_state.value == "FAILED"
    assert any("PRE_PROPOSAL_GATE_BLOCK" in obs for obs in result.obstacles_encountered)

    # 4. AgentLoop.pre_proposal_gate = None yapılırsa run_episode PreProposalGateError fırlatır
    loop.pre_proposal_gate = None
    with pytest.raises(PreProposalGateError):
        loop.run_episode(
            episode_id="EP-NO-GATE",
            target_hypothesis="Some new claim",
            llm_generator=fake_llm,
        )

    # 5. Orchestrator.check_pre_proposal_gate doğrulaması
    orch = Orchestrator(pre_proposal_gate=gate)
    orch_res = orch.check_pre_proposal_gate(refuted_stmt)
    assert orch_res.action == "BLOCK"
