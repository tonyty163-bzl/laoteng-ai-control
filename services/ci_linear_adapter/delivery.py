"""Bounded delivery orchestration with an injected durable-store contract.

The included protocols are storage boundaries only; no production database
adapter is supplied in this slice.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from .adapter import FailureRecord, IssueSink


class DeliveryStore(Protocol):
    def claim(self, key: str) -> bool: ...
    def delivered_url(self, key: str) -> str | None: ...
    def mark_delivered(self, key: str, url: str) -> None: ...
    def record_failure(self, key: str, attempt: int, error_class: str) -> None: ...
    def move_to_dead_letter(self, key: str, attempts: int, error_class: str) -> None: ...


@dataclass(frozen=True)
class DispatchResult:
    status: str
    issue_url: str | None
    attempts: int


class DispatchInProgress(RuntimeError):
    pass


def dispatch_failure(
    record: FailureRecord,
    *,
    sink: IssueSink,
    store: DeliveryStore,
    max_attempts: int = 3,
) -> DispatchResult:
    """Deliver once per idempotency key; retry transient sink failures boundedly.

    Backoff scheduling belongs to the durable worker. This function records
    attempts and dead-letters exhausted deliveries without sleeping.
    """
    if max_attempts < 1:
        raise ValueError("max_attempts must be at least one")
    key = record.idempotency_key
    if not store.claim(key):
        existing = store.delivered_url(key)
        if existing:
            return DispatchResult("already_delivered", existing, 0)
        raise DispatchInProgress("delivery is already claimed or queued")

    last_error = "UnknownError"
    for attempt in range(1, max_attempts + 1):
        try:
            url = sink.create_or_update(record)
            if not isinstance(url, str) or not url.startswith("https://"):
                raise ValueError("issue sink returned an invalid HTTPS URL")
            store.mark_delivered(key, url)
            return DispatchResult("delivered", url, attempt)
        except Exception as exc:  # sink boundary; never leak exception text/secrets
            last_error = type(exc).__name__
            store.record_failure(key, attempt, last_error)

    store.move_to_dead_letter(key, max_attempts, last_error)
    return DispatchResult("dead_letter", None, max_attempts)
