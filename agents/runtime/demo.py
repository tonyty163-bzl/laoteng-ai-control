"""Repeatable sandbox demonstration: product -> engineering -> independent QA."""
from __future__ import annotations

from .core import (
    AgentRegistry, AgentRequest, AgentResult, AgentSpec,
    InMemoryLedger, Orchestrator, Task, TaskStatus,
)


class ProductExecutor:
    def execute(self, request: AgentRequest) -> AgentResult:
        return AgentResult(
            summary="需求已拆解为可验收的最小交付",
            artifact={
                "requirement": request.objective,
                "acceptance_criteria": ["提供运行入口", "保留任务交接记录", "QA可独立验证"],
            },
        )


class EngineeringExecutor:
    def __init__(self) -> None:
        self.revision = 0

    def execute(self, request: AgentRequest) -> AgentResult:
        self.revision += 1
        product_spec = request.context.get("T-PRODUCT")
        if not product_spec:
            raise ValueError("missing product handoff")
        artifact = {
            "implementation": "sandbox orchestration demo",
            "revision": self.revision,
            "product_spec": product_spec,
        }
        # The first pass intentionally misses one criterion so the demo proves
        # the QA -> engineering feedback loop rather than a happy path only.
        if self.revision > 1:
            artifact["acceptance_criteria"] = product_spec["acceptance_criteria"]
        return AgentResult("研发沙箱产物已生成", artifact)


class QAExecutor:
    def execute(self, request: AgentRequest) -> AgentResult:
        implementation = request.context["T-ENGINEERING"]
        product_spec = implementation["product_spec"]
        missing = [
            item for item in product_spec["acceptance_criteria"]
            if item not in implementation.get("acceptance_criteria", [])
        ]
        return AgentResult(
            summary="验收未通过" if missing else "验收通过",
            artifact={"passed": not missing, "missing_criteria": missing},
        )


def run_demo() -> dict:
    registry = AgentRegistry()
    registry.register(AgentSpec("product", "产品 Agent", frozenset({"product.analyze"})))
    registry.register(AgentSpec("engineering", "研发 Agent", frozenset({"engineering.build"})))
    registry.register(AgentSpec("qa", "QA Agent", frozenset({"quality.verify"})))

    ledger = InMemoryLedger()
    engineering = EngineeringExecutor()
    orchestrator = Orchestrator(
        registry, ledger,
        {"product": ProductExecutor(), "engineering": engineering, "qa": QAExecutor()},
    )
    run_id = "sandbox-run-001"
    orchestrator.add_task(Task("T-PRODUCT", run_id, "需求分析", "打通多 Agent 协作", "product.analyze"))
    orchestrator.add_task(Task("T-ENGINEERING", run_id, "研发实现", "实现可演示协作链路", "engineering.build", ("T-PRODUCT",)))
    orchestrator.add_task(Task("T-QA", run_id, "独立验收", "验证研发交付", "quality.verify", ("T-ENGINEERING",)))

    orchestrator.execute("T-PRODUCT")
    orchestrator.handoff("T-PRODUCT", "T-ENGINEERING")
    orchestrator.execute("T-ENGINEERING")
    orchestrator.handoff("T-ENGINEERING", "T-QA")
    qa_first = orchestrator.execute("T-QA")
    orchestrator.verify("T-QA", "qa", "engineering", bool(qa_first.artifact["passed"]), qa_first.summary)

    if not qa_first.artifact["passed"]:
        engineering_task = ledger.tasks["T-ENGINEERING"]
        engineering_task.status = TaskStatus.READY
        engineering_task.input_artifacts["qa_feedback"] = qa_first.artifact
        orchestrator.execute("T-ENGINEERING")
        qa_task = ledger.tasks["T-QA"]
        qa_task.status = TaskStatus.READY
        orchestrator.handoff("T-ENGINEERING", "T-QA")
        qa_final = orchestrator.execute("T-QA")
        orchestrator.verify("T-QA", "qa", "engineering", bool(qa_final.artifact["passed"]), qa_final.summary)
    else:
        qa_final = qa_first

    return {
        "run_id": run_id,
        "final_passed": bool(qa_final.artifact["passed"]),
        "qa_first_passed": bool(qa_first.artifact["passed"]),
        "event_types": [event["event_type"] for event in ledger.events],
        "events": ledger.events,
    }


if __name__ == "__main__":
    import json
    print(json.dumps(run_demo(), ensure_ascii=False, indent=2))
