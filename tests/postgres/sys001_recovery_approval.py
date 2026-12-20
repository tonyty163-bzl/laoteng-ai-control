"""Disposable PostgreSQL recovery and approval-gate contract tests.

Synthetic-only. Creates and drops a dedicated schema in the disposable CI database.
"""
import os
import uuid
import psycopg

DSN = os.environ["TEST_DATABASE_URL"]
SCHEMA = "sys001_recovery_approval_contract"


def main():
    with psycopg.connect(DSN, autocommit=True) as conn:
        conn.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        conn.execute(f"CREATE SCHEMA {SCHEMA}")
        conn.execute(f"""
            CREATE TABLE {SCHEMA}.inbox (
                id bigint PRIMARY KEY,
                status text NOT NULL CHECK (status IN ('PENDING','PROCESSING','DONE','DEAD')),
                lease_token uuid,
                lease_expires_at timestamptz,
                attempts integer NOT NULL DEFAULT 0,
                max_attempts integer NOT NULL DEFAULT 3
            );
            CREATE TABLE {SCHEMA}.approval (
                id bigint PRIMARY KEY,
                status text NOT NULL CHECK (status IN ('PENDING','APPROVED','REJECTED','REVOKED','EXPIRED')),
                action_digest text NOT NULL,
                expires_at timestamptz NOT NULL
            );
            INSERT INTO {SCHEMA}.inbox(id,status) VALUES (1,'PENDING');
            INSERT INTO {SCHEMA}.approval VALUES
              (1,'APPROVED','sha256:approved-action',clock_timestamp()+interval '5 minutes'),
              (2,'APPROVED','sha256:expired-action',clock_timestamp()-interval '1 second'),
              (3,'REVOKED','sha256:revoked-action',clock_timestamp()+interval '5 minutes'),
              (4,'APPROVED','sha256:other-action',clock_timestamp()+interval '5 minutes');
        """)

    try:
        # Simulate a worker crash: it claims the event but exits without
        # completing. Once the lease expires, a replacement worker reclaims it.
        token_a = str(uuid.uuid4())
        with psycopg.connect(DSN) as conn:
            row = conn.execute(f"""
                UPDATE {SCHEMA}.inbox
                SET status='PROCESSING', lease_token=%s,
                    lease_expires_at=clock_timestamp()+interval '1 second',
                    attempts=attempts+1
                WHERE id=1 AND status='PENDING'
                RETURNING attempts
            """, (token_a,)).fetchone()
            assert row == (1,), f"first claim failed: {row}"
        # Connection close above represents process termination without ack.
        with psycopg.connect(DSN) as conn:
            conn.execute(f"UPDATE {SCHEMA}.inbox SET lease_expires_at=clock_timestamp()-interval '1 second' WHERE id=1")
            token_b = str(uuid.uuid4())
            row = conn.execute(f"""
                UPDATE {SCHEMA}.inbox
                SET lease_token=%s, lease_expires_at=clock_timestamp()+interval '30 seconds',
                    attempts=attempts+1
                WHERE id=1 AND status='PROCESSING' AND lease_expires_at<=clock_timestamp()
                RETURNING attempts
            """, (token_b,)).fetchone()
            assert row == (2,), f"replacement worker did not reclaim crashed job: {row}"
            stale = conn.execute(f"""
                UPDATE {SCHEMA}.inbox SET status='DONE'
                WHERE id=1 AND status='PROCESSING' AND lease_token=%s
                  AND lease_expires_at>clock_timestamp()
            """, (token_a,))
            assert stale.rowcount == 0, "crashed worker's stale token acknowledged the job"

        # A protected action is allowed only when status, digest and expiry
        # all match the exact approved request.
        def attempt(approval_id, digest):
            with psycopg.connect(DSN) as conn:
                return conn.execute(f"""
                    UPDATE {SCHEMA}.approval
                    SET status='APPROVED'
                    WHERE id=%s AND status='APPROVED'
                      AND action_digest=%s AND expires_at>clock_timestamp()
                    RETURNING id
                """, (approval_id, digest)).fetchone()

        assert attempt(1, "sha256:approved-action") == (1,), "valid approval was not accepted"
        assert attempt(2, "sha256:expired-action") is None, "expired approval was accepted"
        assert attempt(3, "sha256:revoked-action") is None, "revoked approval was accepted"
        assert attempt(4, "sha256:different-action") is None, "approval for another action was accepted"

        print("REC-001 PASS: crashed worker lease expired and replacement reclaimed; stale token rejected")
        print("APR-007 PASS: exact unexpired approval accepted; expired/revoked/mismatched approvals rejected")
    finally:
        with psycopg.connect(DSN, autocommit=True) as conn:
            conn.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")


if __name__ == "__main__":
    main()
