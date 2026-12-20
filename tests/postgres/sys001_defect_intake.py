"""Synthetic failure-to-defect intake contract tests.

Runs only against the disposable PostgreSQL service in CI.
"""
import os
import uuid
import psycopg

DSN = os.environ["TEST_DATABASE_URL"]
SCHEMA = "sys001_defect_intake_contract"


def main():
    with psycopg.connect(DSN, autocommit=True) as conn:
        conn.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        conn.execute(f"CREATE SCHEMA {SCHEMA}")
        conn.execute(f"""
            CREATE TABLE {SCHEMA}.failure_event (
                id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                source_system text NOT NULL,
                source_run_id text NOT NULL,
                fingerprint text NOT NULL,
                severity text NOT NULL CHECK (severity IN ('S0','S1','S2','S3')),
                summary text NOT NULL CHECK (length(trim(summary)) > 0),
                evidence_uri text NOT NULL CHECK (length(trim(evidence_uri)) > 0),
                UNIQUE(source_system, source_run_id, fingerprint)
            );
            CREATE TABLE {SCHEMA}.defect (
                id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                failure_event_id bigint NOT NULL UNIQUE REFERENCES {SCHEMA}.failure_event(id),
                status text NOT NULL CHECK (status IN ('OPEN','IN_PROGRESS','READY_FOR_QA','VERIFIED','REJECTED')),
                assignee text,
                qa_verifier text,
                verified_at timestamptz,
                CHECK (status <> 'VERIFIED' OR
                       (qa_verifier IS NOT NULL AND assignee IS DISTINCT FROM qa_verifier AND verified_at IS NOT NULL))
            );
        """)

    try:
        with psycopg.connect(DSN, autocommit=True) as conn:
            # The same workflow failure delivered twice is one event.
            first = conn.execute(f"""
                INSERT INTO {SCHEMA}.failure_event
                    (source_system,source_run_id,fingerprint,severity,summary,evidence_uri)
                VALUES ('github-actions','run-123','lint-failure','S2','Lint step failed','ci://run-123/log')
                ON CONFLICT (source_system,source_run_id,fingerprint) DO NOTHING
                RETURNING id
            """).fetchone()
            duplicate = conn.execute(f"""
                INSERT INTO {SCHEMA}.failure_event
                    (source_system,source_run_id,fingerprint,severity,summary,evidence_uri)
                VALUES ('github-actions','run-123','lint-failure','S2','Lint step failed','ci://run-123/log')
                ON CONFLICT (source_system,source_run_id,fingerprint) DO NOTHING
                RETURNING id
            """).fetchone()
            assert first is not None and duplicate is None, "duplicate failure event was not idempotent"
            event_id = first[0]
            defect_id = conn.execute(f"""
                INSERT INTO {SCHEMA}.defect(failure_event_id,status)
                VALUES (%s,'OPEN') RETURNING id
            """, (event_id,)).fetchone()[0]

            # A defect cannot be verified without an independent QA identity.
            try:
                conn.execute(f"UPDATE {SCHEMA}.defect SET status='VERIFIED' WHERE id=%s", (defect_id,))
                raise AssertionError("defect verified without QA evidence")
            except psycopg.errors.CheckViolation:
                pass

            # Persist the implementer identity, then attempt self-verification
            # in a separate transaction so the CHECK is tested against committed data.
            with conn.transaction():
                conn.execute(f"""
                    UPDATE {SCHEMA}.defect SET status='READY_FOR_QA', assignee='dev-agent'
                    WHERE id=%s
                """, (defect_id,))
            try:
                with conn.transaction():
                    conn.execute(f"""
                        UPDATE {SCHEMA}.defect
                        SET status='VERIFIED', qa_verifier='dev-agent', verified_at=clock_timestamp()
                        WHERE id=%s
                    """, (defect_id,))
                raise AssertionError("author self-verified defect")
            except psycopg.errors.CheckViolation:
                pass

            # Independent QA identity and timestamp allow verification.
            with conn.transaction():
                conn.execute(f"""
                    UPDATE {SCHEMA}.defect
                    SET status='VERIFIED', qa_verifier='qa-agent', verified_at=clock_timestamp()
                    WHERE id=%s
                """, (defect_id,))
            state = conn.execute(f"SELECT status FROM {SCHEMA}.defect WHERE id=%s", (defect_id,)).fetchone()
            assert state == ('VERIFIED',), f"independent QA verification failed: {state}"

        print("DEF-001 PASS: duplicate CI failure delivery creates one event/defect source")
        print("DEF-002 PASS: defect cannot be verified without independent QA identity and timestamp")
    finally:
        with psycopg.connect(DSN, autocommit=True) as conn:
            conn.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")


if __name__ == "__main__":
    main()
