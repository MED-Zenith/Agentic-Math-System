"""
src/reinmann/bus/event_bus.py — Dağıtık Event Bus Altyapısı

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §1):
  - Ajanlar olay yayar (Event Emit).
  - Graph Writer olayları dinler ve Research Graph'a atomik yazar.
  - Orkestratör olayları dinler ve yeni görevler üretir.
"""
from __future__ import annotations

import logging
import threading
from collections import defaultdict
from typing import Any, Callable

from .events import Event, EventType

logger = logging.getLogger("reinmann.bus.event_bus")


class EventBus:
    """Asenkron/Eşzamanlı Olay Veri Yolu (Event Bus)."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._subscribers: dict[str, list[Callable[[Event], Any]]] = defaultdict(list)
        self._all_subscribers: list[Callable[[Event], Any]] = []
        self._history: list[Event] = []

    def subscribe(self, event_type: EventType | str, callback: Callable[[Event], Any]) -> None:
        """Belirli bir olay tipine abone olur."""
        with self._lock:
            key = event_type.value if isinstance(event_type, EventType) else str(event_type)
            self._subscribers[key].append(callback)

    def subscribe_all(self, callback: Callable[[Event], Any]) -> None:
        """Tüm olay tiplerine abone olur (örn. GraphWriter / StateProcessor)."""
        with self._lock:
            self._all_subscribers.append(callback)

    def publish(self, event: Event) -> None:
        """Olayı veri yoluna yayar ve ilgili abonelere dağıtır."""
        with self._lock:
            self._history.append(event)
            e_type = event.event_type.value if isinstance(event.event_type, EventType) else str(event.event_type)
            subscribers = list(self._subscribers.get(e_type, []))
            all_subs = list(self._all_subscribers)

        # Kilit dışı çalıştır (deadlock önleme)
        for sub in subscribers:
            try:
                sub(event)
            except Exception as e:
                logger.error("Abone çağrılırken hata: %s, olay: %s", e, event)

        for sub in all_subs:
            try:
                sub(event)
            except Exception as e:
                logger.error("Genel abone çağrılırken hata: %s, olay: %s", e, event)

    def get_history(self, event_type: EventType | str | None = None) -> list[Event]:
        with self._lock:
            if event_type is None:
                return list(self._history)
            e_type = event_type.value if isinstance(event_type, EventType) else str(event_type)
            return [e for e in self._history if (e.event_type.value if isinstance(e.event_type, EventType) else str(e.event_type)) == e_type]

    def clear(self) -> None:
        with self._lock:
            self._history.clear()
            self._subscribers.clear()
            self._all_subscribers.clear()
