# YUN-14 CI-to-Linear adapter: implementation note v0.1

## Implemented in this slice

- Pure-Python webhook signature verification for GitHub's `X-Hub-Signature-256` format.
- Fail-closed behavior when the secret or signature header is absent or invalid.
- Allowlist validation for the repository full name.
- Strict parsing of failed `workflow_run` events; success/cancelled/unknown conclusions are rejected.
- Required run ID, commit SHA and HTTPS GitHub Actions URL validation.
- Stable fingerprint and idempotency key derived from source, run ID and normalized workflow identity.
- Injected `IssueSink` protocol; no network access or credentials are read by this module.
- Unit tests with a fake sink for signature, allowlist, payload validation and duplicate delivery.

## Run tests

```bash
python -m unittest discover -s tests/unit -v
```

## Explicit limitations

This is a parsing/verification and handoff boundary, not a deployed webhook server or a live Linear integration. The current fake sink demonstrates the idempotent sink contract only within the test process. A durable database-backed idempotency store, Linear API client, retry/dead-letter worker, webhook HTTP endpoint, secret provisioning, and sandbox end-to-end test remain unimplemented.

The adapter currently classifies accepted workflow failures as S2. Production severity mapping must be policy-driven from trusted workflow/repository metadata and reviewed before enabling any automatic action. No issue creation occurs unless an explicitly injected sink is supplied by a future approved integration layer.
