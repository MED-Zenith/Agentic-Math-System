"""
tests/test_memory_write_firewall.py — Özellik 1.6 & 1.7: Bellek Yazım Güvenliği ve Konsolidasyon testleri.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from reinmann.agents.library_curator.agent import LibraryCurator
from reinmann.memory.institutional_memory import (
    DirectMemoryInsertError,
    InstitutionalMemoryStore,
    MemoryWriteFirewall,
    MemoryWriteRequested,
)
from reinmann.verify.certificate import create_certificate


def test_direct_insert_is_blocked_inv04(tmp_path: Path) -> None:
    """INV-04: Doğrudan INSERT yapılamaz; yalnızca MemoryWriteRequested olayı ile yazılır."""
    store = InstitutionalMemoryStore(db_path=tmp_path / "fw_inv04.db")

    with pytest.raises(DirectMemoryInsertError):
        store.direct_insert(layer="MEM-POS", content={"statement": "x = x"})

    with pytest.raises(DirectMemoryInsertError):
        store.write_event({"layer": "MEM-POS"})  # type: ignore[arg-type]


def test_oracle_certified_requires_valid_certificate_inv01(tmp_path: Path) -> None:
    """INV-01: ORACLE_CERTIFIED yazımlar gerçek oracle sertifikası olmadan reddedilir."""
    store = InstitutionalMemoryStore(db_path=tmp_path / "fw_inv01.db")
    firewall = MemoryWriteFirewall()

    # Sertifikasız ORACLE_CERTIFIED denemesi -> reddedilmeli
    bad_ev = MemoryWriteRequested(
        layer="MEM-POS",
        content={"statement": "zeta(1/2 + i*t) = 0"},
        epistemic_status="ORACLE_CERTIFIED",
        model_family="qwen-math",
        source_event_id="EVT-FAKE-1",
    )
    assert firewall.validate(bad_ev) is False
    with pytest.raises(PermissionError):
        store.write_event(bad_ev)

    # MEM-POS katmanına LLM_JUDGMENT yazma denemesi -> reddedilmeli
    llm_pos_ev = MemoryWriteRequested(
        layer="MEM-POS",
        content={"statement": "zeta(1/2 + i*t) = 0"},
        epistemic_status="LLM_JUDGMENT",
        model_family="qwen-math",
        source_event_id="EVT-FAKE-2",
    )
    assert firewall.validate(llm_pos_ev) is False
    with pytest.raises(PermissionError):
        store.write_event(llm_pos_ev)

    # Geçerli kriptografik sertifika ile ORACLE_CERTIFIED -> kabul edilmeli
    stmt = "sin(x)**2 + cos(x)**2 = 1"
    cert = create_certificate(
        certificate_id="CERT-TRIG-1",
        statement=stmt,
        definition_closure_hash="",
        assumption_context_hash="",
        verification_scope="SYMBOLIC_IDENTITY",
        verifier_identity="SymPyOracle",
        verifier_version="sympy-1.13",
        scoped_proposition=stmt,
        payload={"identity": stmt, "residual": "0"},
        created_at=1700000000.0,
    )
    good_ev = MemoryWriteRequested(
        layer="MEM-POS",
        content={"statement": stmt},
        epistemic_status="ORACLE_CERTIFIED",
        model_family="deepseek-prover",
        source_event_id="EVT-GOOD-1",
        certificate=cert,
    )
    assert firewall.validate(good_ev) is True
    saved = store.write_event(good_ev)
    assert saved.layer == "MEM-POS"
    assert saved.epistemic_status == "ORACLE_CERTIFIED"
    assert saved.status == "ACTIVE"


def test_provenance_inv13_and_unique_active_index(tmp_path: Path) -> None:
    """INV-13: model_family zorunludur; idx_canonical aynı aktif kaydın tekrarına izin vermez."""
    store = InstitutionalMemoryStore(db_path=tmp_path / "fw_inv13.db")

    missing_family_ev = MemoryWriteRequested(
        layer="MEM-NEG",
        content={"statement": "bad claim", "reason": "circular"},
        epistemic_status="LLM_JUDGMENT",
        model_family="",
        source_event_id="EVT-NO-FAM",
    )
    with pytest.raises(PermissionError):
        store.write_event(missing_family_ev)

    valid_neg = MemoryWriteRequested(
        layer="MEM-NEG",
        content={"statement": "x + 1 = x", "reason": "1 != 0 contradiction"},
        epistemic_status="LLM_JUDGMENT",
        model_family="critic-llm",
        source_event_id="EVT-NEG-OK",
    )
    rec1 = store.write_event(valid_neg)
    assert rec1.status == "ACTIVE"

    # Aynı canonical_hash ve layer ile ikinci ACTIVE kayıt UNIQUE INDEX (idx_canonical) tarafından engellenir
    with pytest.raises(sqlite3.IntegrityError):
        store.write_event(valid_neg)


def test_library_curator_memory_consolidation(tmp_path: Path) -> None:
    """Özellik 1.7 & Bitiş Kriteri: R:LIBRARY_CURATOR konsolidasyon döngüsü çalışıyor."""
    db_path = tmp_path / "consolidation.db"
    store = InstitutionalMemoryStore(db_path=db_path)
    curator = LibraryCurator(memory_store=store)

    # Aynı hata tipinde 3 ham MEM-NEG girişi yazalım
    for idx in range(1, 4):
        ev = MemoryWriteRequested(
            layer="MEM-NEG",
            content={
                "statement": f"circular_claim_{idx}(x) = {idx} * x",
                "error_type": "CIRCULAR_LOGIC_STEP_3",
                "reason": f"Dairesel mantık adım-3 (örnek {idx})",
            },
            epistemic_status="LLM_JUDGMENT",
            model_family="adversary-v1",
            source_event_id=f"EVT-RAW-NEG-{idx}",
        )
        store.write_event(ev)

    # Düşük değerli bir MEM-COST girişi yazalım
    cost_ev = MemoryWriteRequested(
        layer="MEM-COST",
        content={
            "approach": "naive_taylor_expansion",
            "tokens_spent": 12000,
            "outcome": "FAILED",
        },
        epistemic_status="DETERMINISTIC",
        model_family="orchestrator",
        source_event_id="EVT-COST-1",
    )
    store.write_event(cost_ev)

    summary = curator.consolidate_memory(batch_size=100)
    assert len(summary["patterns_created"]) == 1
    assert summary["superseded_neg_count"] == 3
    assert summary["archived_cost_count"] == 1

    # Ham girişler SUPERSEDED olmalı, yeni özet örüntü ACTIVE olmalı
    active_neg = store.list_entries(layer="MEM-NEG", status="ACTIVE")
    assert len(active_neg) == 1
    assert active_neg[0].content.get("is_consolidated_pattern") is True
    assert active_neg[0].content.get("count") == 3

    superseded_neg = store.list_entries(layer="MEM-NEG", status="SUPERSEDED")
    assert len(superseded_neg) == 3
    for s_entry in superseded_neg:
        assert s_entry.superseded_by == active_neg[0].id
