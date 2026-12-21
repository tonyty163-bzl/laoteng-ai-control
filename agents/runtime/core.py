"""Small, deterministic orchestration core.

This module is deliberately provider-neutral. It does not call an LLM, access
the network, or connect to Linear/GitHub. Production adapters must be added
behind the Executor and Ledger interfaces after the SYS-001 review gates.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Protocol
from uuid import uuid4


class TaskStatus(str, Enum):
    PENDING = "PENDING"
    READY = "READY"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"


@dataclass(frozen=True)
class AgentSpec:
    agent_id: str
    role: str
    capabilities: frozenset[str]
    allowed_tools: frozenset[str] = frozenset()
    version: str = "0.1.0"
    enabled: bool = True


@dataclass
class Task:
    task_id: str
    run_id: str
    title: str
    objective: str
    required_capability: str
    depends_on: tuple[str, ...] = ()
    status: TaskStatus = TaskStatus.PENDING
    assigned_agent_id: str | None = None
    author_agent_id: str | None = None
    input_artifacts: dict[str, Any] = field(default_factory=dict)
    output_artifact: dict[str, Any] | None = None
    last_error: str | None = None


@dataclass(frozen=True)
class AgentRequest:
    run_id: str
    task_id: str
    objective: str
    context: dict[str, Any]


@dataclass(frozen=True)
class AgentResult:
    summary: str
    artifact: dict[str, Any]


class Executor(Protocol):
    def execute(self, request: AgentRequest) -> AgentResult: ...


class AgentRegistry:
    def __init__(self) -> None:
        self._agents: dict[str, AgentSpec] = {}

    def register(self, spec: AgentSpec) -> None:
        if spec.agent_id in self._agents:
            raise ValueError(f"duplicate agent_id: {spec.agent_id}")
        self._agents[spec.agent_id] = spec

    def get(self, agent_id: str) -> AgentSpec:
        try:
            spec = self._agents[agent_id]
        except KeyError as exc:
            raise KeyError(f"unknown agent: {agent_id}") from exc
        if not spec.enabled:
            raise PermissionError(f"agent is disabled: {agent_id}")
        return spec

    def route(self, capability: str) -> AgentSpec:
        matches = [
            agent for agent in self._agents.values()
            if agent.enabled and capability in agent.capabilities
        ]
        if len(matches) != 1:
            raise LookupError(
                f"expected exactly one enabled agent for {capability!r}; "
                f"found {len(matches)}"
            )
        return matches[0]


class InMemoryLedger:
    """Disposable run ledger; never use as a production persistence layer."""

    def __init__(self) -> None:
        self.tasks: dict[str, Task] = {}
        self.events: list[dict[str, Any]] = []

    def save_task(self, task: Task) -> None:
        self.tasks[task.task_id] = task

    def record(self, event_type: str, **payload: Any) -> None:
        self.events.append({
            "event_id": str(uuid4()),
            "event_type": event_type,
            "occurred_at": datetime.now(timezone.utc).isoformat(),
            **payload,
        })


class Orchestrator:
    def __init__(
        self,
        registry: AgentRegistry,
        ledger: InMemoryLedger,
        executors: dict[str, Executor],
    ) -> None:
        self.registry = registry
        self.ledger = ledger
        self.executors = executors

    def add_task(self, task: Task) -> None:
        if task.task_id in self.ledger.tasks:
            raise ValueError(f"duplicate task_id: {task.task_id}")
        if any(dep not in self.ledger.tasks for dep in task.depends_on):
            raise ValueError("dependencies must exist before a task is added")
        task.status = TaskStatus.READY if not task.depends_on else TaskStatus.BLOCKED
        self.ledger.save_task(task)
        self.ledger.record(
            "TASK_CREATED", run_id=task.run_id, task_id=task.task_id,
            dependencies=list(task.depends_on),
        )

    def execute(self, task_id: str, agent_id: str | None = None) -> AgentResult:
        task = self.ledger.tasks[task_id]
        if task.status not in (TaskStatus.READY, TaskStatus.FAILED):
            raise RuntimeError(f"task is not executable: {task.status.value}")
        if any(
            self.ledger.tasks[dep].status != TaskStatus.SUCCEEDED
            for dep in task.depends_on
        ):
            raise RuntimeError("task dependencies are not complete")

        agent = self.registry.get(agent_id) if agent_id else self.registry.route(
            task.required_capability
        )
        if task.required_capability not in agent.capabilities:
            raise PermissionError("agent lacks the required capability")
        executor = self.executors.get(agent.agent_id)
        if executor is None:
            raise LookupError(f"no executor registered for {agent.agent_id}")

        task.status = TaskStatus.RUNNING
        task.assigned_agent_id = agent.agent_id
        self.ledger.save_task(task)
        self.ledger.record(
            "TASK_DISPATCHED", run_id=task.run_id, task_id=task_id,
            agent_id=agent.agent_id, agent_version=agent.version,
        )
        try:
            result = executor.execute(AgentRequest(
                run_id=task.run_id,
                task_id=task_id,
                objective=task.objective,
                context=dict(task.input_artifacts),
            ))
        except Exception as exc:
            task.status = TaskStatus.FAILED
            task.last_error = type(exc).__name__
            self.ledger.save_task(task)
            self.ledger.record(
                "TASK_FAILED", run_id=task.run_id, task_id=task_id,
                agent_id=agent.agent_id, error_type=type(exc).__name__,
            )
            raise

        task.status = TaskStatus.SUCCEEDED
        task.author_agent_id = agent.agent_id
        task.output_artifact = dict(result.artifact)
        task.last_error = None
        self.ledger.save_task(task)
        self.ledger.record(
            "TASK_SUCCEEDED", run_id=task.run_id, task_id=task_id,
            agent_id=agent.agent_id, summary=result.summary,
        )
        return result

    def handoff(self, source_task_id: str, target_task_id: str) -> None:
        source = self.ledger.tasks[source_task_id]
        target = self.ledger.tasks[target_task_id]
        if source.status != TaskStatus.SUCCEEDED or source.output_artifact is None:
            raise RuntimeError("source task has no successful artifact")
        if source_task_id not in target.depends_on:
            raise ValueError("handoff source is not a declared dependency")
        target.input_artifacts[source_task_id] = dict(source.output_artifact)
        if all(
            self.ledger.tasks[dep].status == TaskStatus.SUCCEEDED
            for dep in target.depends_on
        ):
            target.status = TaskStatus.READY
        self.ledger.save_task(target)
        self.ledger.record(
            "ARTIFACT_HANDED_OFF", run_id=target.run_id,
            source_task_id=source_task_id, target_task_id=target_task_id,
            artifact_keys=sorted(source.output_artifact.keys()),
        )

    def verify(
        self,
        task_id: str,
        qa_agent_id: str,
        implementation_agent_id: str,
        passed: bool,
        feedback: str,
    ) -> None:
        qa_agent = self.registry.get(qa_agent_id)
        if "quality.verify" not in qa_agent.capabilities:
            raise PermissionError("agent lacks QA verification capability")
        if qa_agent_id == implementation_agent_id:
            raise PermissionError("implementer cannot verify its own work")
        task = self.ledger.tasks[task_id]
        if task.status != TaskStatus.SUCCEEDED:
            raise RuntimeError("only a completed task can be verified")
        self.ledger.record(
            "QA_VERDICT", run_id=task.run_id, task_id=task_id,
            qa_agent_id=qa_agent_id, implementation_agent_id=implementation_agent_id,
            passed=passed, feedback=feedback,
        )
