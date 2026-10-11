"""
src/reinmann/orchestrator/turn_budget.py — Turn & Token Budget Management
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class TurnBudgetManager:
    """Monitors turn limits and token consumption per episode."""

    max_turns: int = 10
    max_tokens_per_episode: int = 50000
    max_tokens_per_turn: int = 4096

    def can_proceed(self, current_turn: int, total_tokens: int) -> tuple[bool, str]:
        """Checks if another turn can be initiated without exceeding limits."""
        if current_turn >= self.max_turns:
            return False, f"BUDGET_EXHAUSTED: Turn limiti aşıldı ({current_turn}/{self.max_turns})."
        if total_tokens >= self.max_tokens_per_episode:
            return False, f"BUDGET_EXHAUSTED: Toplam token bütçesi aşıldı ({total_tokens}/{self.max_tokens_per_episode})."
        return True, "OK"

    def validate_turn_tokens(self, turn_tokens: int) -> tuple[bool, str]:
        """Validates that a single turn did not exceed single-turn bounds."""
        if turn_tokens > self.max_tokens_per_turn:
            return False, f"TURN_TOKEN_OVERFLOW: Tekil tur token sınırı aşıldı ({turn_tokens}/{self.max_tokens_per_turn})."
        return True, "OK"
