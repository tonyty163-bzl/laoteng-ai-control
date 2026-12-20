import unittest

from services.ci_linear_adapter.adapter import FailureRecord
from services.ci_linear_adapter.delivery import dispatch_failure


def record():
    return FailureRecord(
        source_system="github-actions",
        repository="tonyty163-bzl/laoteng-ai-control",
        run_id="42",
        workflow_name="API quality",
        conclusion="failure",
        commit_sha="a" * 40,
        run_url="https://github.com/tonyty163-bzl/laoteng-ai-control/actions/runs/42",
        fingerprint="f" * 64,
        severity="S2",
        summary="workflow failed",
    )


class MemoryStore:
    def __init__(self):
        self.claimed = set()
        self.urls = {}
        self.failures = []
        self.dead = {}

    def claim(self, key):
        if key in self.claimed:
            return False
        self.claimed.add(key)
        return True

    def delivered_url(self, key):
        return self.urls.get(key)

    def mark_delivered(self, key, url):
        self.urls[key] = url

    def record_failure(self, key, attempt, error_class):
        self.failures.append((key, attempt, error_class))

    def move_to_dead_letter(self, key, attempts, error_class):
        self.dead[key] = (attempts, error_class)


class FlakySink:
    def __init__(self, failures):
        self.failures = failures
        self.calls = 0

    def create_or_update(self, item):
        self.calls += 1
        if self.calls <= self.failures:
            raise TimeoutError("synthetic timeout")
        return "https://linear.example.test/issue/TEST-42"


class DeliveryTests(unittest.TestCase):
    def test_retries_then_delivers(self):
        store = MemoryStore()
        sink = FlakySink(failures=2)
        result = dispatch_failure(record(), sink=sink, store=store, max_attempts=3)
        self.assertEqual(result.status, "delivered")
        self.assertEqual(result.attempts, 3)
        self.assertEqual(len(store.failures), 2)
        self.assertEqual(store.dead, {})

    def test_exhaustion_moves_to_dead_letter(self):
        store = MemoryStore()
        sink = FlakySink(failures=9)
        result = dispatch_failure(record(), sink=sink, store=store, max_attempts=3)
        self.assertEqual(result.status, "dead_letter")
        self.assertEqual(result.attempts, 3)
        self.assertEqual(len(store.failures), 3)
        self.assertIn(record().idempotency_key, store.dead)

    def test_duplicate_after_success_returns_existing_issue(self):
        store = MemoryStore()
        first = dispatch_failure(record(), sink=FlakySink(0), store=store)
        second = dispatch_failure(record(), sink=FlakySink(0), store=store)
        self.assertEqual(first.status, "delivered")
        self.assertEqual(second.status, "already_delivered")
        self.assertEqual(first.issue_url, second.issue_url)

    def test_invalid_retry_limit_rejected(self):
        with self.assertRaises(ValueError):
            dispatch_failure(record(), sink=FlakySink(0), store=MemoryStore(), max_attempts=0)


if __name__ == "__main__":
    unittest.main()
