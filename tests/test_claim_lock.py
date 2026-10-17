"""
tests/test_claim_lock.py — Özellik 1.8: Claim-Lock Yaşam Döngüsü (ThreadClaimManager) testleri.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

from reinmann.agents.orchestrator.agent import Orchestrator
from reinmann.memory.institutional_memory import ThreadClaimManager


def test_atomic_claim_prevents_two_agents_simultaneously(tmp_path: Path) -> None:
    """Bitiş Kriteri: Claim-lock aynı anda iki ajana verilemiyor."""
    db_path = tmp_path / "claim_lock.db"
    manager = ThreadClaimManager(db_path=db_path)

    thread = manager.register_thread("Prove Turan inequality for degree d=4 shift n", thread_id="THR-001")
    assert thread.id == "THR-001"
    assert thread.claimed_by is None

    now = datetime.now(timezone.utc)
    assert manager.claim("THR-001", "AGENT-ALPHA", now=now) is True
    # İkinci ajan aynı anda kilitlemeye çalıştığında reddedilmeli
    assert manager.claim("THR-001", "AGENT-BETA", now=now + timedelta(seconds=5)) is False

    current = manager.get_thread("THR-001")
    assert current is not None
    assert current.claimed_by == "AGENT-ALPHA"
    assert current.maturity == "UNDER_TEST"


def test_concurrent_multithreaded_claim_race(tmp_path: Path) -> None:
    db_path = tmp_path / "claim_race.db"
    manager = ThreadClaimManager(db_path=db_path)
    manager.register_thread("Concurrent race problem", thread_id="THR-RACE")

    agents = [f"AGENT-{i}" for i in range(8)]

    def attempt_claim(agent_id: str) -> bool:
        return manager.claim("THR-RACE", agent_id)

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(attempt_claim, agents))

    # Tam olarak 1 ajan kilidi alabilmeli
    assert sum(1 for r in results if r) == 1


def test_release_and_reclaim(tmp_path: Path) -> None:
    db_path = tmp_path / "claim_release.db"
    manager = ThreadClaimManager(db_path=db_path)
    manager.register_thread("Sub-lemma on Dirichlet polynomial mean value", thread_id="THR-002")

    assert manager.claim("THR-002", "AGENT-1") is True
    # Yanlış ajan serbest bırakamaz
    assert manager.release("THR-002", "AGENT-2") is False
    # Doğru ajan serbest bırakır ve harcanan token kaydedilir
    assert manager.release("THR-002", "AGENT-1", tokens_spent=1250, new_maturity="PARTIALLY_VERIFIED") is True

    info = manager.get_thread("THR-002")
    assert info is not None
    assert info.claimed_by is None
    assert info.effort_tokens_spent == 1250
    assert info.maturity == "PARTIALLY_VERIFIED"

    # Artık AGENT-2 kilidi alabilir
    assert manager.claim("THR-002", "AGENT-2") is True


def test_force_release_stale_locks(tmp_path: Path) -> None:
    db_path = tmp_path / "claim_stale.db"
    manager = ThreadClaimManager(db_path=db_path)
    orch = Orchestrator(thread_claims=manager)

    t0 = datetime.now(timezone.utc) - timedelta(hours=3)
    t_fresh = datetime.now(timezone.utc) - timedelta(minutes=30)

    manager.register_thread("Stale thread problem", thread_id="THR-STALE")
    manager.register_thread("Fresh thread problem", thread_id="THR-FRESH")

    assert manager.claim("THR-STALE", "AGENT-OLD", now=t0) is True
    assert manager.claim("THR-FRESH", "AGENT-NEW", now=t_fresh) is True

    released_count = orch.force_release_stale_locks(now=datetime.now(timezone.utc))
    assert released_count == 1

    stale_rec = manager.get_thread("THR-STALE")
    fresh_rec = manager.get_thread("THR-FRESH")
    assert stale_rec is not None and stale_rec.claimed_by is None
    assert fresh_rec is not None and fresh_rec.claimed_by == "AGENT-NEW"
