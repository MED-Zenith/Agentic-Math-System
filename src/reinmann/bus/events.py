"""
src/reinmann/bus/events.py — Olay Tipleri ve Olay Zarfı

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §1 & §3):
  - Ajanlar birbirini doğrudan çağırmaz.
  - Her aksiyon bir olay (CLAIM_POSTED, STEP_ATTACKED, GAP_FOUND vb.) olarak Event Bus'a düşer.
"""
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class EventType(str, Enum):
    # Temel araştırma ve iddia olayları
    CLAIM_POSTED = "CLAIM_POSTED"
    STEP_ATTACKED = "STEP_ATTACKED"
    GAP_FOUND = "GAP_FOUND"

    # Şüpheci ve onay kapısı
    ACCEPTED = "ACCEPTED"
    REVISION_REQUIRED = "REVISION_REQUIRED"

    # Deneyselci olayları
    EXPERIMENT_REQUESTED = "EXPERIMENT_REQUESTED"
    EXPERIMENT_COMPLETED = "EXPERIMENT_COMPLETED"

    # Sonuç ve Doğrulayıcı olayları
    PARTIAL_RESULT = "PARTIAL_RESULT"
    FULL_SOLUTION_CANDIDATE = "FULL_SOLUTION_CANDIDATE"
    KERNEL_CHECK_PASSED = "KERNEL_CHECK_PASSED"
    KERNEL_CHECK_FAILED = "KERNEL_CHECK_FAILED"

    # Operasyonel ve Hata olayları
    ROLLBACK_TRIGGERED = "ROLLBACK_TRIGGERED"
    CIRCULAR_REASONING_ERROR = "CIRCULAR_REASONING_ERROR"
    TASK_CREATED = "TASK_CREATED"
    STATUS_UPDATED = "STATUS_UPDATED"


@dataclass
class Event:
    event_type: EventType | str
    emitter: str
    payload: dict[str, Any] = field(default_factory=dict)
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: float = field(default_factory=time.time)
    provenance: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "event_type": self.event_type.value if isinstance(self.event_type, Enum) else str(self.event_type),
            "emitter": self.emitter,
            "payload": self.payload,
            "timestamp": self.timestamp,
            "provenance": self.provenance,
        }
