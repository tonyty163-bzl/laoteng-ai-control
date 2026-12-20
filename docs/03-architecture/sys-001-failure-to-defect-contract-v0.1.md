# SYS-001 failure-to-defect feedback contract v0.1

## Purpose

Define a safe, auditable contract for turning a failed automated check into a tracked defect, routing it to one accountable implementer, and requiring independent QA evidence before closure. This is a design and test contract; it does not claim that a live GitHub-to-Linear automation worker exists.

## Event intake

A failure event must carry:
- source system and immutable source run identifier;
- stable failure fingerprint (normalized check name + failure class + relevant test identity; do not include secrets or raw personal data);
- severity S0-S3, summary, observed timestamp;
- evidence pointer to the CI run/log and commit SHA;
- repository, branch, pull request (if applicable), and workflow identity.

Idempotency key: `(source_system, source_run_id, fingerprint)`. Duplicate webhook deliveries must resolve to the same failure event and must not create duplicate Linear issues. If source run identity is unavailable, fallback deduplication must be marked lower-confidence and must not silently merge unrelated failures.

## Classification and routing

- S0: immediate safety/security stop; execute only pre-approved protective pause, then page the human owner. No autonomous remediation or release.
- S1: security, authorization, data-integrity, or critical-path failure; block progression and require human/security review.
- S2: functional or quality-gate failure; create or update a defect and route to the responsible engineering role.
- S3: non-blocking issue; queue for triage and avoid interrupting active critical work.

Routing is deterministic from repository path, component ownership, failure class, and severity. AI may suggest classification or owner, but cannot override policy or assign itself approval authority. Every defect has one accountable implementer and a different QA verifier.

## Linear issue lifecycle

1. Intake creates or idempotently updates a defect with source run, commit, fingerprint, severity, concise reproduction, and evidence link.
2. Route to one accountable implementer; preserve the original failure event and append later attempts as evidence.
3. Implementer submits a fix commit/PR and records the remediation reference.
4. CI reruns the relevant checks. A passing run moves the defect to READY_FOR_QA, not directly to Done.
5. Independent QA verifies the original failure is reproduced by the test, the fix resolves it, and relevant regression tests pass.
6. Only the independent QA verifier may record verification evidence; the author cannot self-verify.
7. S0/S1, policy exceptions, high-impact changes, and unresolved ambiguity require human owner approval.

## Retry and escalation

- Delivery retries are bounded and use exponential backoff with jitter.
- Exhausted delivery attempts go to a dead-letter queue with immutable error context; no silent drop.
- Repeated CI failures append to the same defect only when the fingerprint and source identity policy match.
- A changed fingerprint creates a separate defect or a human-reviewed related issue.
- Failure to reach Linear does not unblock the pull request or release gate.

## Security and privacy

- CI tokens are least-privilege and stored as repository/environment secrets; never write tokens to logs.
- Webhook signatures and source repository identity must be verified before intake.
- Persist only minimum evidence metadata; link to access-controlled CI logs rather than copying full logs.
- Tool allowlist: read workflow/run metadata; create/update issues in the configured Linear team; add comments/evidence. No merge, deployment, permission, or production-data tools in this workflow.
- Human approval binds the exact action, parameters, evidence, policy version, and expiry.
- Audit intake, deduplication, routing, assignment, retries, approvals, and QA verification.

## Acceptance contract

The disposable PostgreSQL test `tests/postgres/sys001_defect_intake.py` verifies:
- duplicate delivery for the same source/run/fingerprint is idempotent;
- one failure event can create one defect projection;
- a defect cannot enter VERIFIED without QA identity and timestamp;
- the implementer cannot independently verify their own defect.

This test is synthetic and does not call GitHub webhooks or Linear APIs. A production adapter, secret provisioning, webhook signature verification, and end-to-end sandbox test remain separate work and require explicit authorization.
