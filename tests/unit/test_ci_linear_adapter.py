import hashlib
import hmac
import json
import unittest

from services.ci_linear_adapter.adapter import (
    EventRejected,
    handle_webhook,
    parse_workflow_run,
    verify_signature,
)


REPO = "tonyty163-bzl/laoteng-ai-control"
SECRET = "test-only-secret"


def sample_payload():
    return {
        "repository": {"full_name": REPO},
        "workflow_run": {
            "id": 98765,
            "name": "API quality",
            "conclusion": "failure",
            "head_sha": "a" * 40,
            "html_url": "https://github.com/tonyty163-bzl/laoteng-ai-control/actions/runs/98765",
        },
    }


class FakeSink:
    def __init__(self):
        self.records = {}

    def create_or_update(self, record):
        self.records.setdefault(record.idempotency_key, record)
        return "https://linear.example.test/issue/TEST-1"


class AdapterContractTests(unittest.TestCase):
    def signed(self, body):
        digest = hmac.new(SECRET.encode(), body, hashlib.sha256).hexdigest()
        return "sha256=" + digest

    def test_valid_signature(self):
        body = json.dumps(sample_payload()).encode()
        self.assertTrue(verify_signature(SECRET, body, self.signed(body)))

    def test_missing_secret_fails_closed(self):
        body = json.dumps(sample_payload()).encode()
        self.assertFalse(verify_signature(None, body, self.signed(body)))

    def test_invalid_signature_rejected_before_sink(self):
        body = json.dumps(sample_payload()).encode()
        sink = FakeSink()
        with self.assertRaises(EventRejected):
            handle_webhook(
                body, "sha256=" + "0" * 64, secret=SECRET,
                allowed_repositories={REPO}, sink=sink,
            )
        self.assertEqual(sink.records, {})

    def test_unknown_repository_rejected(self):
        payload = sample_payload()
        payload["repository"]["full_name"] = "someone/else"
        with self.assertRaises(EventRejected):
            parse_workflow_run(payload, allowed_repositories={REPO})

    def test_non_failure_run_rejected(self):
        payload = sample_payload()
        payload["workflow_run"]["conclusion"] = "success"
        with self.assertRaises(EventRejected):
            parse_workflow_run(payload, allowed_repositories={REPO})

    def test_missing_required_fields_rejected(self):
        payload = sample_payload()
        del payload["workflow_run"]["head_sha"]
        with self.assertRaises(EventRejected):
            parse_workflow_run(payload, allowed_repositories={REPO})

    def test_duplicate_delivery_uses_same_idempotency_key(self):
        body = json.dumps(sample_payload()).encode()
        sink = FakeSink()
        first = handle_webhook(
            body, self.signed(body), secret=SECRET,
            allowed_repositories={REPO}, sink=sink,
        )
        second = handle_webhook(
            body, self.signed(body), secret=SECRET,
            allowed_repositories={REPO}, sink=sink,
        )
        self.assertEqual(first, second)
        self.assertEqual(len(sink.records), 1)


if __name__ == "__main__":
    unittest.main()
