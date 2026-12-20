-- SYS-001 isolated PostgreSQL integrity contract fixture.
-- TEST ONLY: this creates disposable objects in a dedicated schema and rolls back.
-- Run against a disposable PostgreSQL database with:
--   psql "$TEST_DATABASE_URL" -v ON_ERROR_STOP=1 -f tests/postgres/sys001_integrity_contract.sql
-- This is NOT an Alembic migration and must never be applied to shared/production databases.

BEGIN;

CREATE SCHEMA sys001_contract_test;
SET LOCAL search_path TO sys001_contract_test, public;

CREATE TABLE task_projection (
    id uuid PRIMARY KEY,
    current_execution_id uuid NULL
);

CREATE TABLE execution (
    id uuid PRIMARY KEY,
    task_id uuid NOT NULL REFERENCES task_projection(id) ON DELETE RESTRICT,
    CONSTRAINT uq_execution_task_id_id UNIQUE (task_id, id)
);

ALTER TABLE task_projection
    ADD CONSTRAINT fk_task_current_execution_same_task
    FOREIGN KEY (id, current_execution_id)
    REFERENCES execution (task_id, id)
    ON DELETE RESTRICT;

CREATE TABLE approval (
    id uuid PRIMARY KEY,
    task_id uuid NOT NULL REFERENCES task_projection(id) ON DELETE RESTRICT,
    execution_id uuid NULL,
    CONSTRAINT fk_approval_execution_same_task
      FOREIGN KEY (task_id, execution_id)
      REFERENCES execution (task_id, id)
      ON DELETE RESTRICT
);

CREATE TABLE event_inbox (
    event_id uuid PRIMARY KEY,
    source text NOT NULL,
    source_event_id text NULL,
    fallback_dedupe_key text NULL,
    CONSTRAINT ck_inbox_exactly_one_dedupe_key CHECK (
      (source_event_id IS NOT NULL AND fallback_dedupe_key IS NULL)
      OR
      (source_event_id IS NULL AND fallback_dedupe_key IS NOT NULL)
    )
);

CREATE UNIQUE INDEX uq_inbox_source_event
    ON event_inbox (source, source_event_id)
    WHERE source_event_id IS NOT NULL;

CREATE UNIQUE INDEX uq_inbox_fallback_key
    ON event_inbox (source, fallback_dedupe_key)
    WHERE fallback_dedupe_key IS NOT NULL;

CREATE TABLE event_outbox (
    id uuid PRIMARY KEY,
    idempotency_key text NOT NULL UNIQUE,
    payload text NOT NULL
);

CREATE TABLE audit_event (
    id uuid PRIMARY KEY,
    action text NOT NULL
);

-- Disposable role used only to verify executor grants in this transaction.
CREATE ROLE sys001_executor NOLOGIN;
GRANT USAGE ON SCHEMA sys001_contract_test TO sys001_executor;
GRANT SELECT, INSERT ON audit_event TO sys001_executor;

INSERT INTO task_projection (id) VALUES
 ('00000000-0000-0000-0000-000000000001'),
 ('00000000-0000-0000-0000-000000000002');

INSERT INTO execution (id, task_id) VALUES
 ('10000000-0000-0000-0000-000000000001',
  '00000000-0000-0000-0000-000000000001'),
 ('10000000-0000-0000-0000-000000000002',
  '00000000-0000-0000-0000-000000000002');

-- Positive case: NULL current execution is allowed before work starts.
INSERT INTO approval (id, task_id, execution_id) VALUES
 ('20000000-0000-0000-0000-000000000001',
  '00000000-0000-0000-0000-000000000001', NULL);

-- Positive case: same-task references are accepted.
UPDATE task_projection
SET current_execution_id = '10000000-0000-0000-0000-000000000001'
WHERE id = '00000000-0000-0000-0000-000000000001';

INSERT INTO approval (id, task_id, execution_id) VALUES
 ('20000000-0000-0000-0000-000000000002',
  '00000000-0000-0000-0000-000000000001',
  '10000000-0000-0000-0000-000000000001');

-- Negative case DB-001: cross-task current execution must fail.
DO $$
BEGIN
  BEGIN
    UPDATE task_projection
      SET current_execution_id = '10000000-0000-0000-0000-000000000002'
      WHERE id = '00000000-0000-0000-0000-000000000001';
    RAISE EXCEPTION 'DB-001 failed: cross-task current execution was accepted';
  EXCEPTION WHEN foreign_key_violation THEN
    NULL; -- expected
  END;
END $$;

-- Negative case DB-002: cross-task approval execution must fail.
DO $$
BEGIN
  BEGIN
    INSERT INTO approval (id, task_id, execution_id) VALUES
      ('20000000-0000-0000-0000-000000000003',
       '00000000-0000-0000-0000-000000000001',
       '10000000-0000-0000-0000-000000000002');
    RAISE EXCEPTION 'DB-002 failed: cross-task approval execution was accepted';
  EXCEPTION WHEN foreign_key_violation THEN
    NULL; -- expected
  END;
END $$;

-- Negative case DB-003: both dedupe keys NULL must fail.
DO $$
BEGIN
  BEGIN
    INSERT INTO event_inbox (event_id, source) VALUES
      ('30000000-0000-0000-0000-000000000001', 'linear');
    RAISE EXCEPTION 'DB-003 failed: empty dedupe keys were accepted';
  EXCEPTION WHEN check_violation THEN
    NULL; -- expected
  END;
END $$;

-- Negative case DB-003: both dedupe keys populated must fail.
DO $$
BEGIN
  BEGIN
    INSERT INTO event_inbox (event_id, source, source_event_id, fallback_dedupe_key)
    VALUES ('30000000-0000-0000-0000-000000000002', 'linear', 'evt-1', 'fallback-1');
    RAISE EXCEPTION 'DB-003 failed: two dedupe keys were accepted';
  EXCEPTION WHEN check_violation THEN
    NULL; -- expected
  END;
END $$;

-- Positive dedupe cases: either key may be used on its own.
INSERT INTO event_inbox (event_id, source, source_event_id)
VALUES ('30000000-0000-0000-0000-000000000003', 'linear', 'evt-unique');
INSERT INTO event_inbox (event_id, source, fallback_dedupe_key)
VALUES ('30000000-0000-0000-0000-000000000004', 'linear', 'fallback-unique');

-- Negative case DB-006: source event uniqueness must reject a duplicate.
DO $$
BEGIN
  BEGIN
    INSERT INTO event_inbox (event_id, source, source_event_id)
    VALUES ('30000000-0000-0000-0000-000000000005', 'linear', 'evt-unique');
    RAISE EXCEPTION 'DB-006 failed: duplicate source event was accepted';
  EXCEPTION WHEN unique_violation THEN
    NULL; -- expected
  END;
END $$;

-- Negative case DB-007: fallback dedupe uniqueness must reject a duplicate.
DO $$
BEGIN
  BEGIN
    INSERT INTO event_inbox (event_id, source, fallback_dedupe_key)
    VALUES ('30000000-0000-0000-0000-000000000006', 'linear', 'fallback-unique');
    RAISE EXCEPTION 'DB-007 failed: duplicate fallback key was accepted';
  EXCEPTION WHEN unique_violation THEN
    NULL; -- expected
  END;
END $$;

-- Negative case: referenced execution cannot be deleted.
DO $$
BEGIN
  BEGIN
    DELETE FROM execution
      WHERE id = '10000000-0000-0000-0000-000000000001';
    RAISE EXCEPTION 'RESTRICT failed: referenced execution was deleted';
  EXCEPTION WHEN foreign_key_violation THEN
    NULL; -- expected
  END;
END $$;

-- DB-004: outbox row must roll back with the business transaction.
SAVEPOINT business_tx;
INSERT INTO event_outbox (id, idempotency_key, payload)
VALUES ('40000000-0000-0000-0000-000000000001', 'synthetic-db-004', 'test-only');
ROLLBACK TO SAVEPOINT business_tx;
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM event_outbox WHERE idempotency_key = 'synthetic-db-004') THEN
    RAISE EXCEPTION 'DB-004 failed: outbox row survived business transaction rollback';
  END IF;
END $$;

-- DB-005: executor may read/append audit, but UPDATE and DELETE must be denied.
SET LOCAL ROLE sys001_executor;
DO $$
BEGIN
  BEGIN
    UPDATE audit_event SET action = 'tampered' WHERE id = '50000000-0000-0000-0000-000000000001';
    RAISE EXCEPTION 'DB-005 failed: executor UPDATE permission unexpectedly granted';
  EXCEPTION WHEN insufficient_privilege THEN
    NULL; -- expected
  END;
  BEGIN
    DELETE FROM audit_event WHERE id = '50000000-0000-0000-0000-000000000001';
    RAISE EXCEPTION 'DB-005 failed: executor DELETE permission unexpectedly granted';
  EXCEPTION WHEN insufficient_privilege THEN
    NULL; -- expected
  END;
END $$;
RESET ROLE;

-- Any unexpected condition raises an error; no test objects or role persist.
ROLLBACK;
