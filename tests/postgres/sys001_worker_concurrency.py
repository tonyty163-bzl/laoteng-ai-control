"""Disposable PostgreSQL concurrency/lease contract tests for SYS-001.

Uses only synthetic rows in a dedicated schema and drops that schema afterward.
Never point TEST_DATABASE_URL at shared or production infrastructure.
"""
import os
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor

import psycopg

DSN = os.environ["TEST_DATABASE_URL"]
SCHEMA = "sys001_worker_contract"
LOCKED = threading.Event()  # Synchronizes the two independent database sessions.
RELEASE = threading.Event()


def claim(conn, token):
    with conn.cursor() as cur:
        cur.execute(
            f"""
            WITH candidate AS (
                SELECT id FROM {SCHEMA}.event_inbox
                WHERE status = 'PENDING'
                   OR (status = 'PROCESSING' AND lease_expires_at <= clock_timestamp())
                ORDER BY id
                FOR UPDATE SKIP LOCKED
                LIMIT 1
            )
            UPDATE {SCHEMA}.event_inbox AS e
            SET status = 'PROCESSING',
                lease_token = %s,
                lease_expires_at = clock_timestamp() + interval '30 seconds',
                attempts = attempts + 1
            FROM candidate
            WHERE e.id = candidate.id
            RETURNING e.id
            """,
            (token,),
        )
        return cur.fetchone()


def worker_a():
    token = str(uuid.uuid4())
    with psycopg.connect(DSN) as conn:
        with conn.transaction():
            row = claim(conn, token)
            assert row == (1,), f"worker A expected row 1, got {row}"
            LOCKED.set()
            if not RELEASE.wait(timeout=15):
                raise AssertionError("timed out waiting to release worker A transaction")
    return token


def worker_b_during_a_lock():
    assert LOCKED.wait(timeout=10), "worker A did not acquire the row"
    token = str(uuid.uuid4())
    with psycopg.connect(DSN) as conn:
        row = claim(conn, token)
        assert row is None, f"worker B double-claimed a locked row: {row}"
    return token


def main():
    with psycopg.connect(DSN, autocommit=True) as conn:
        conn.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        conn.execute(f"CREATE SCHEMA {SCHEMA}")
        conn.execute(
            f"""
            CREATE TABLE {SCHEMA}.event_inbox (
                id bigint PRIMARY KEY,
                status text NOT NULL CHECK (status IN ('PENDING', 'PROCESSING', 'DONE')),
                lease_token uuid,
                lease_expires_at timestamptz,
                attempts integer NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute(
            f"INSERT INTO {SCHEMA}.event_inbox (id, status) VALUES (1, 'PENDING')"
        )

    try:
        # Two independent PostgreSQL sessions contend for one row. A holds its
        # transaction open after claiming; B must skip the locked row.
        with ThreadPoolExecutor(max_workers=2) as pool:
            a_future = pool.submit(worker_a)
            b_future = pool.submit(worker_b_during_a_lock)
            # B must prove it skipped A's locked row before A commits.
            try:
                b_future.result(timeout=20)
            finally:
                RELEASE.set()
            token_a = a_future.result(timeout=20)

        with psycopg.connect(DSN) as conn:
            # Force A's lease to expire, then B reclaims with a fresh token.
            conn.execute(
                f"UPDATE {SCHEMA}.event_inbox SET lease_expires_at = clock_timestamp() - interval '1 second' WHERE id = 1"
            )
            # An expired worker must be rejected even before another worker reclaims.
            cur = conn.execute(
                f"""
                UPDATE {SCHEMA}.event_inbox
                SET status = 'DONE'
                WHERE id = 1 AND status = 'PROCESSING'
                  AND lease_token = %s AND lease_expires_at > clock_timestamp()
                """,
                (token_a,),
            )
            assert cur.rowcount == 0, "expired worker A unexpectedly completed the event"

            token_b = str(uuid.uuid4())
            row = claim(conn, token_b)
            assert row == (1,), f"worker B should reclaim expired lease, got {row}"

            # The new owner can heartbeat only while its lease is still valid.
            cur = conn.execute(
                f"""
                UPDATE {SCHEMA}.event_inbox
                SET lease_expires_at = clock_timestamp() + interval '60 seconds'
                WHERE id = 1 AND status = 'PROCESSING'
                  AND lease_token = %s AND lease_expires_at > clock_timestamp()
                """,
                (token_b,),
            )
            assert cur.rowcount == 1, "current worker B could not renew its valid lease"

            cur = conn.execute(
                f"""
                UPDATE {SCHEMA}.event_inbox
                SET status = 'DONE', lease_expires_at = NULL
                WHERE id = 1 AND status = 'PROCESSING'
                  AND lease_token = %s AND lease_expires_at > clock_timestamp()
                """,
                (token_b,),
            )
            assert cur.rowcount == 1, "current worker B could not complete its lease"

            status, attempts = conn.execute(
                f"SELECT status, attempts FROM {SCHEMA}.event_inbox WHERE id = 1"
            ).fetchone()
            assert status == "DONE" and attempts == 2, (status, attempts)

        print("WRK-001 PASS: concurrent workers did not double-claim a locked event")
        print("WRK-002 PASS: expired lease was reclaimed; stale token rejected; current token completed")
    finally:
        with psycopg.connect(DSN, autocommit=True) as conn:
            conn.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")


if __name__ == "__main__":
    main()
