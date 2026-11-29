"""agents/registry.py — Rol kimliginden ajan ornegine.

On bir anayasal rol (spec/roles.json) burada tek noktadan somutlastirilir:
  R:ORCHESTRATOR, R:REPORTER, R:RESEARCHER, R:HYPOTHESIS_GENERATOR,
  R:SKEPTIC, R:MATHEMATICIAN, R:ADVERSARY, R:EXPERIMENTALIST,
  R:VERIFIER, R:PROOF_ENGINEER, R:LIBRARY_CURATOR.
"""
from __future__ import annotations

from .adversary.agent import Adversary
from .base import Agent
from .experimentalist.agent import Experimentalist
from .hypothesis_generator.agent import HypothesisGenerator
from .library_curator.agent import LibraryCurator
from .mathematician.agent import Mathematician
from .orchestrator.agent import Orchestrator
from .proof_engineer.agent import ProofEngineer
from .reporter.agent import Reporter
from .researcher.agent import Researcher
from .skeptic.agent import Skeptic
from .verifier.agent import Verifier

ROLES: dict[str, type[Agent] | None] = {
    "R:ORCHESTRATOR": Orchestrator,
    "R:REPORTER": Reporter,
    "R:RESEARCHER": Researcher,
    "R:HYPOTHESIS_GENERATOR": HypothesisGenerator,
    "R:SKEPTIC": Skeptic,
    "R:MATHEMATICIAN": Mathematician,
    "R:ADVERSARY": Adversary,
    "R:EXPERIMENTALIST": Experimentalist,
    "R:VERIFIER": Verifier,
    "R:PROOF_ENGINEER": ProofEngineer,
    "R:LIBRARY_CURATOR": LibraryCurator,
}


def implemented() -> list[str]:
    return [r for r, cls in ROLES.items() if cls is not None]


def build(role_id: str, **kwargs) -> Agent:
    if role_id not in ROLES:
        raise KeyError(f"bilinmeyen rol: {role_id!r}")
    cls = ROLES[role_id]
    if cls is None:
        raise NotImplementedError(
            f"{role_id} henuz somutlastirilmadi. "
            f"Yazilmis olanlar: {implemented()}")
    return cls(**kwargs)
