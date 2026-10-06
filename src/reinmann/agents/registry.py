"""
agents/registry.py — tum rol ajanlarini tek noktadan kaydeder.

Yeni rol eklemek = 1) klasor + agent.py  2) roles.yaml'a satir.
Rol sozlesmesi koda GOMULMEZ; JSON/YAML'dan okunur.
"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]      # src/reinmann
ROLE_DIRS = ROOT / "agents"

# 9 Temel Anayasal Rol (SYSTEM_BLUEPRINT.md)
ROLES: dict[str, tuple[str, str]] = {
    "R:ORCHESTRATOR": ("orchestrator", "Orchestrator"),
    "R:REPORTER": ("reporter", "Reporter"),
    "R:RESEARCHER": ("researcher", "Researcher"),
    "R:HYPOTHESIS_GENERATOR": ("hypothesis_generator", "HypothesisGenerator"),
    "R:SKEPTIC": ("skeptic", "Skeptic"),
    "R:MATHEMATICIAN": ("mathematician", "Mathematician"),
    "R:ADVERSARY": ("adversary", "Adversary"),
    "R:EXPERIMENTALIST": ("experimentalist", "Experimentalist"),
    "R:VERIFIER": ("verifier", "Verifier"),
}

_cache: dict[str, object] = {}


def available() -> list[str]:
    return sorted(ROLES)


def build(role_id: str, **kwargs):
    """Rol ajani ornegi kurar."""
    if role_id in _cache and not kwargs:
        return _cache[role_id]
    if role_id not in ROLES:
        raise KeyError(f"bilinmeyen rol: {role_id}\n"
                       f"mevcut: {available()}")
    pkg, cls = ROLES[role_id]
    mod = __import__(f"reinmann.agents.{pkg}.agent", fromlist=[cls])
    obj = getattr(mod, cls)(**kwargs)
    if not kwargs:
        _cache[role_id] = obj
    return obj


def implemented() -> list[str]:
    """Gercekten yazilmis ajanlar (agent.py dosyasi olan)."""
    out = []
    for role, (pkg, _) in ROLES.items():
        if (ROLE_DIRS / pkg / "agent.py").exists():
            out.append(role)
    return sorted(out)
