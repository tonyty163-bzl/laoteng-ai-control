"""Fail-closed GitHub Actions failure event adapter.

This module deliberately has no network client and never reads credentials.
The caller must inject an approved issue sink; production webhook wiring is
out of scope for this first sandbox implementation.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import json
from typing import Any, Protocol


class EventRejected(ValueError):
    """Raised when a webhook cannot be safely accepted."""


@dataclass(frozen=True)
class FailureRecord:
    source_system: str
    repository: str
    run_id: str
    workflow_name: str
    conclusion: str
    commit_sha: str
    run_url: str
    fingerprint: str
    severity: str
    summary: str

    @property
    def idempotency_key(self) -> str:
        raw = f"{self.source_system}:{self.run_id}:{self.fingerprint}"
        return hashlib.sha256(raw.encode()).hexdigest()


class IssueSink(Protocol):
    def create_or_update(self, record: FailureRecord) -> str:
        """Return the canonical issue URL; implementation owns idempotency."""


def verify_signature(secret: str | None, body: bytes, signature_header: str | None) -> bool:
    if not secret or not signature_header:
        return False
    if not signature_header.startswith("sha256="):
        return False
    supplied = signature_header.removeprefix("sha256=")
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, supplied)


def parse_workflow_run(
    payload: dict[str, Any],
    *,
    allowed_repositories: set[str],
) -> FailureRecord:
    if not isinstance(payload, dict):
        raise EventRejected("payload must be an object")
    repository = payload.get("repository")
    repo_name = repository.get("full_name") if isinstance(repository, dict) else None
    if not isinstance(repo_name, str) or repo_name not in allowed_repositories:
        raise EventRejected("repository is not allowlisted")

    run = payload.get("workflow_run")
    if not isinstance(run, dict):
        raise EventRejected("workflow_run is required")
    if run.get("conclusion") != "failure":
        raise EventRejected("only failed workflow runs are accepted")

    run_id = run.get("id")
    commit_sha = run.get("head_sha")
    run_url = run.get("html_url")
    workflow_name = run.get("name") or "GitHub Actions workflow"
    if not isinstance(run_id, (str, int)) or not str(run_id).strip():
        raise EventRejected("workflow run id is required")
    if not isinstance(commit_sha, str) or not commit_sha.strip():
        raise EventRejected("commit SHA is required")
    if not isinstance(run_url, str) or not run_url.startswith("https://github.com/"):
        raise EventRejected("trusted GitHub run URL is required")

    fingerprint_source = json.dumps(
        {"repository": repo_name, "workflow": workflow_name, "conclusion": "failure"},
        sort_keys=True,
        separators=(",", ":"),
    )
    fingerprint = hashlib.sha256(fingerprint_source.encode()).hexdigest()
    severity = "S2"
    summary = f"GitHub Actions failed: {workflow_name}"
    return FailureRecord(
        source_system="github-actions",
        repository=repo_name,
        run_id=str(run_id),
        workflow_name=str(workflow_name),
        conclusion="failure",
        commit_sha=commit_sha,
        run_url=run_url,
        fingerprint=fingerprint,
        severity=severity,
        summary=summary,
    )


def handle_webhook(
    body: bytes,
    signature_header: str | None,
    *,
    secret: str | None,
    allowed_repositories: set[str],
    sink: IssueSink,
) -> str:
    """Verify, parse and hand off one event. Missing secret always rejects."""
    if not verify_signature(secret, body, signature_header):
        raise EventRejected("invalid webhook signature or missing secret")
    try:
        payload = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise EventRejected("invalid JSON payload") from exc
    record = parse_workflow_run(payload, allowed_repositories=allowed_repositories)
    return sink.create_or_update(record)
