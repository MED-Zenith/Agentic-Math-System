"""
src/reinmann/bus/task_queue.py — Dağıtık Görev Kuyruğu (Task Queue)

Kullanıcının Orijinal Anayasası (docs/SYSTEM_BLUEPRINT.md §1 & §2.1):
  - Mantıksal görev kuyruğu binlerce görevi tamponlayabilir.
  - Orkestratör görevleri önceliklendirir (CRITICAL_BOTTLENECK, Doğrulayıcı vb.).
  - Ajanlar durumsuz (stateless) hesaplama birimleridir; kuyruktan görev tüketir.
"""
from __future__ import annotations

import heapq
import threading
import time
import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class TaskPriority(int, Enum):
    CRITICAL = 1   # Darboğaz veya preemptive doğrulama
    HIGH = 2       # Şüpheci veya Karşıtçı öncelikli adımları
    NORMAL = 3     # Rutin araştırma ve türetim
    LOW = 4        # Arka plan taraması veya literatür keşfi


class TaskStatus(str, Enum):
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    FROZEN = "FROZEN"  # VRAM kritik (%95+) olduğunda dondurulan görevler


@dataclass(order=True)
class Task:
    priority: int
    task_id: str = field(compare=False)
    role: str = field(compare=False)
    action: str = field(compare=False)
    payload: dict[str, Any] = field(compare=False, default_factory=dict)
    status: TaskStatus = field(compare=False, default=TaskStatus.PENDING)
    created_at: float = field(compare=False, default_factory=time.time)
    assigned_worker: str | None = field(compare=False, default=None)

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "role": self.role,
            "action": self.action,
            "priority": self.priority,
            "status": self.status.value if isinstance(self.status, Enum) else str(self.status),
            "payload": self.payload,
            "created_at": self.created_at,
            "assigned_worker": self.assigned_worker,
        }


class TaskQueue:
    """Öncelikli Dağıtık Görev Kuyruğu (Priority Task Queue)."""

    def __init__(self) -> None:
        self._lock = threading.RLock()
        # role -> min-heap of Task
        self._queues: dict[str, list[Task]] = {}
        self._all_tasks: dict[str, Task] = {}

    def push_task(
        self,
        role: str,
        action: str,
        payload: dict[str, Any],
        priority: TaskPriority | int = TaskPriority.NORMAL,
        task_id: str | None = None,
    ) -> Task:
        with self._lock:
            tid = task_id or f"TASK:{uuid.uuid4().hex[:8]}"
            pri_val = priority.value if isinstance(priority, TaskPriority) else int(priority)
            task = Task(
                priority=pri_val,
                task_id=tid,
                role=role,
                action=action,
                payload=payload,
            )
            self._all_tasks[tid] = task
            if role not in self._queues:
                self._queues[role] = []
            heapq.heappush(self._queues[role], task)
            return task

    def pop_task(self, role: str, worker_id: str | None = None) -> Task | None:
        with self._lock:
            q = self._queues.get(role, [])
            frozen_skipped: list[Task] = []
            selected: Task | None = None
            while q:
                task = heapq.heappop(q)
                if task.status == TaskStatus.FROZEN:
                    frozen_skipped.append(task)
                    continue
                if task.status == TaskStatus.PENDING:
                    task.status = TaskStatus.IN_PROGRESS
                    task.assigned_worker = worker_id
                    selected = task
                    break
            for ft in frozen_skipped:
                heapq.heappush(q, ft)
            return selected

    def complete_task(self, task_id: str) -> None:
        with self._lock:
            task = self._all_tasks.get(task_id)
            if task:
                task.status = TaskStatus.COMPLETED

    def fail_task(self, task_id: str) -> None:
        with self._lock:
            task = self._all_tasks.get(task_id)
            if task:
                task.status = TaskStatus.FAILED

    def freeze_queue(self, role: str | None = None) -> None:
        """VRAM kritik (%95+) olduğunda kuyruğu dondurur."""
        with self._lock:
            targets = [role] if role else list(self._queues.keys())
            for r in targets:
                for task in self._queues.get(r, []):
                    if task.status == TaskStatus.PENDING:
                        task.status = TaskStatus.FROZEN

    def unfreeze_queue(self, role: str | None = None) -> None:
        """Yük düştüğünde kuyruğu tekrar aktif hale getirir."""
        with self._lock:
            targets = [role] if role else list(self._queues.keys())
            for r in targets:
                for task in self._queues.get(r, []):
                    if task.status == TaskStatus.FROZEN:
                        task.status = TaskStatus.PENDING

    def get_task(self, task_id: str) -> Task | None:
        with self._lock:
            return self._all_tasks.get(task_id)

    def count(self, role: str | None = None) -> int:
        with self._lock:
            if role:
                return len(self._queues.get(role, []))
            return sum(len(q) for q in self._queues.values())

    def clear(self) -> None:
        with self._lock:
            self._queues.clear()
            self._all_tasks.clear()
