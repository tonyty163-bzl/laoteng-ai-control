import unittest

from agents.runtime.core import (
    AgentRegistry, AgentSpec, InMemoryLedger, Orchestrator,
    Task, TaskStatus, AgentResult,
)
from agents.runtime.demo import run_demo


class EchoExecutor:
    def execute(self, request):
        return AgentResult("ok", {"objective": request.objective})


class AgentRuntimeTests(unittest.TestCase):
    def test_registry_routes_by_unique_capability(self):
        registry = AgentRegistry()
        registry.register(AgentSpec("product", "产品", frozenset({"product.analyze"})))
        self.assertEqual(registry.route("product.analyze").agent_id, "product")

    def test_dependency_blocks_execution_until_handoff(self):
        registry = AgentRegistry()
        registry.register(AgentSpec("a", "A", frozenset({"build"})))
        registry.register(AgentSpec("b", "B", frozenset({"review"})))
        ledger = InMemoryLedger()
        orchestrator = Orchestrator(registry, ledger, {"a": EchoExecutor(), "b": EchoExecutor()})
        orchestrator.add_task(Task("A", "R", "A", "build", "build"))
        orchestrator.add_task(Task("B", "R", "B", "review", "review", ("A",)))
        with self.assertRaises(RuntimeError):
            orchestrator.execute("B")
        orchestrator.execute("A")
        orchestrator.handoff("A", "B")
        self.assertEqual(ledger.tasks["B"].status, TaskStatus.READY)
        orchestrator.execute("B")

    def test_implementer_cannot_self_verify(self):
        registry = AgentRegistry()
        registry.register(AgentSpec("builder", "研发", frozenset({"build", "quality.verify"})))
        ledger = InMemoryLedger()
        orchestrator = Orchestrator(registry, ledger, {"builder": EchoExecutor()})
        orchestrator.add_task(Task("A", "R", "A", "build", "build"))
        orchestrator.execute("A")
        with self.assertRaises(PermissionError):
            orchestrator.verify("A", "builder", "builder", True, "self approval")

    def test_demo_has_qa_rework_loop_and_final_pass(self):
        result = run_demo()
        self.assertFalse(result["qa_first_passed"])
        self.assertTrue(result["final_passed"])
        self.assertIn("ARTIFACT_HANDED_OFF", result["event_types"])
        self.assertEqual(result["event_types"].count("QA_VERDICT"), 2)


if __name__ == "__main__":
    unittest.main()
