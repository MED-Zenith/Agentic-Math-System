"""
tests/unit/test_bus_queue.py — Event Bus ve Task Queue Birim Testleri
"""
import unittest

from reinmann.bus.event_bus import EventBus
from reinmann.bus.events import Event, EventType
from reinmann.bus.task_queue import TaskPriority, TaskQueue, TaskStatus
from reinmann.graph.model import NodeKind, NodeStatus
from reinmann.graph.research_graph import ResearchGraph
from reinmann.graph.writer import GraphWriter


class TestBusAndQueue(unittest.TestCase):

    def test_event_bus_publish_subscribe(self):
        bus = EventBus()
        received = []

        bus.subscribe(EventType.CLAIM_POSTED, lambda e: received.append(e))

        ev = Event(
            event_type=EventType.CLAIM_POSTED,
            emitter="R:MATHEMATICIAN",
            payload={"id": "C1", "statement": "x > 0"},
        )
        bus.publish(ev)

        self.assertEqual(len(received), 1)
        self.assertEqual(received[0].payload["id"], "C1")

    def test_event_bus_routes_to_graph_writer(self):
        bus = EventBus()
        graph = ResearchGraph()
        writer = GraphWriter(graph)

        # GraphWriter tüm olayları dinler ve grafiğe atomik yazar
        bus.subscribe_all(lambda e: writer.process_event({
            "event_type": e.event_type.value if hasattr(e.event_type, "value") else str(e.event_type),
            "emitter": e.emitter,
            "payload": e.payload,
        }))

        ev = Event(
            event_type=EventType.CLAIM_POSTED,
            emitter="R:MATHEMATICIAN",
            payload={"id": "LEMMA:1", "statement": "All zeros on critical line", "kind": NodeKind.LEMMA},
        )
        bus.publish(ev)

        node = graph.get_node("LEMMA:1")
        self.assertIsNotNone(node)
        self.assertEqual(node.statement, "All zeros on critical line")

    def test_task_queue_prioritization(self):
        queue = TaskQueue()

        # Normal ve Critical görevler ekle
        queue.push_task("R:MATHEMATICIAN", "derive_step", {"step": 1}, priority=TaskPriority.NORMAL)
        queue.push_task("R:MATHEMATICIAN", "solve_bottleneck", {"step": 2}, priority=TaskPriority.CRITICAL)

        # Critical olan önce çekilmeli
        t1 = queue.pop_task("R:MATHEMATICIAN")
        self.assertIsNotNone(t1)
        self.assertEqual(t1.action, "solve_bottleneck")
        self.assertEqual(t1.priority, TaskPriority.CRITICAL)

        t2 = queue.pop_task("R:MATHEMATICIAN")
        self.assertIsNotNone(t2)
        self.assertEqual(t2.action, "derive_step")
        self.assertEqual(t2.priority, TaskPriority.NORMAL)

    def test_task_queue_freeze_unfreeze(self):
        queue = TaskQueue()
        queue.push_task("R:MATHEMATICIAN", "task1", {}, priority=TaskPriority.NORMAL)

        # VRAM kritik (%95+) -> dondur
        queue.freeze_queue("R:MATHEMATICIAN")
        self.assertIsNone(queue.pop_task("R:MATHEMATICIAN"))

        # Yük düştü -> çöz
        queue.unfreeze_queue("R:MATHEMATICIAN")
        t = queue.pop_task("R:MATHEMATICIAN")
        self.assertIsNotNone(t)
        self.assertEqual(t.action, "task1")


if __name__ == "__main__":
    unittest.main()
