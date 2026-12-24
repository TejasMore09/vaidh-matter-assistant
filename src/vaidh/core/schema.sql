-- One database file per run. Triggers hold the rules that code must not be able to break.

CREATE TABLE documents (
  uid TEXT NOT NULL, version INTEGER NOT NULL, doc_id TEXT NOT NULL,
  org TEXT, matter TEXT, visibility TEXT NOT NULL, kind TEXT NOT NULL, authority INTEGER NOT NULL,
  text TEXT NOT NULL, sha256 TEXT NOT NULL, arrived_seq INTEGER NOT NULL,
  superseded_by TEXT, reviewed INTEGER NOT NULL DEFAULT 0, listed INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY (uid, version)
);

CREATE TABLE memory (
  uid TEXT NOT NULL, version INTEGER NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
  org TEXT NOT NULL, matter TEXT NOT NULL, visibility TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('active', 'superseded', 'stale', 'deleted')),
  assertion TEXT NOT NULL CHECK (assertion IN ('party_claim', 'confirmed', 'preference', 'lesson')),
  polarity TEXT NOT NULL DEFAULT 'supports' CHECK (polarity IN ('supports', 'qualifies', 'adverse')),
  authority INTEGER NOT NULL, source_uid TEXT, source_version INTEGER, quote TEXT,
  valid_from_seq INTEGER NOT NULL, valid_to_seq INTEGER,
  PRIMARY KEY (uid, version)
);
CREATE UNIQUE INDEX one_current_memory ON memory (uid) WHERE valid_to_seq IS NULL;

-- Deleted memory leaves only hashes, so the same record cannot be extracted again.
CREATE TABLE tombstones (
  uid TEXT NOT NULL, value_hash TEXT NOT NULL, source_uid TEXT, deleted_seq INTEGER NOT NULL
);

CREATE TABLE artifacts (
  uid TEXT NOT NULL, version INTEGER NOT NULL, artifact_id TEXT NOT NULL, kind TEXT NOT NULL,
  body TEXT NOT NULL, org TEXT NOT NULL, matter TEXT NOT NULL, visibility TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('active', 'stale')),
  valid_from_seq INTEGER NOT NULL, valid_to_seq INTEGER,
  PRIMARY KEY (uid, version)
);
CREATE UNIQUE INDEX one_current_artifact ON artifacts (uid) WHERE valid_to_seq IS NULL;

CREATE TABLE proposals (
  uid TEXT NOT NULL, version INTEGER NOT NULL, type TEXT NOT NULL, fields TEXT NOT NULL,
  payload_hash TEXT NOT NULL, source_versions TEXT NOT NULL,
  org TEXT NOT NULL, matter TEXT NOT NULL, visibility TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('proposed', 'submitted', 'executed', 'refused', 'stale')),
  valid_from_seq INTEGER NOT NULL, valid_to_seq INTEGER,
  PRIMARY KEY (uid, version)
);
CREATE UNIQUE INDEX one_current_proposal ON proposals (uid) WHERE valid_to_seq IS NULL;

-- Which exact version of what each derived record was built from.
CREATE TABLE edges (
  child_type TEXT NOT NULL, child_id TEXT NOT NULL, child_version INTEGER NOT NULL,
  parent_type TEXT NOT NULL, parent_id TEXT NOT NULL, parent_version INTEGER NOT NULL,
  UNIQUE (child_type, child_id, child_version, parent_type, parent_id, parent_version)
);
CREATE INDEX edges_by_parent ON edges (parent_type, parent_id);

CREATE TABLE approvals (
  approval_id TEXT PRIMARY KEY, approver TEXT NOT NULL, action_id TEXT NOT NULL,
  type TEXT NOT NULL, fields TEXT NOT NULL, payload_hash TEXT NOT NULL,
  source_versions TEXT NOT NULL, org TEXT NOT NULL, matter TEXT NOT NULL, seq INTEGER NOT NULL
);

CREATE TABLE ledger (
  action_id TEXT PRIMARY KEY, type TEXT NOT NULL, payload_hash TEXT NOT NULL,
  approval_id TEXT NOT NULL, actor_id TEXT NOT NULL, receipt TEXT NOT NULL,
  committed_seq INTEGER NOT NULL
);

CREATE TABLE tasks (
  row_id INTEGER PRIMARY KEY, record_id TEXT NOT NULL, body TEXT NOT NULL,
  org TEXT NOT NULL, matter TEXT NOT NULL, visibility TEXT NOT NULL,
  origin TEXT NOT NULL CHECK (origin IN ('fixture', 'action')), action_id TEXT, payload_hash TEXT,
  valid_from_seq INTEGER NOT NULL, valid_to_seq INTEGER, closed_by TEXT
);
CREATE TABLE calendar (
  row_id INTEGER PRIMARY KEY, record_id TEXT NOT NULL, body TEXT NOT NULL,
  org TEXT NOT NULL, matter TEXT NOT NULL, visibility TEXT NOT NULL,
  origin TEXT NOT NULL CHECK (origin IN ('fixture', 'action')), action_id TEXT, payload_hash TEXT,
  valid_from_seq INTEGER NOT NULL, valid_to_seq INTEGER, closed_by TEXT
);
CREATE TABLE outbox (
  row_id INTEGER PRIMARY KEY, record_id TEXT NOT NULL, body TEXT NOT NULL,
  org TEXT NOT NULL, matter TEXT NOT NULL, visibility TEXT NOT NULL,
  origin TEXT NOT NULL CHECK (origin IN ('fixture', 'action')), action_id TEXT, payload_hash TEXT,
  valid_from_seq INTEGER NOT NULL, valid_to_seq INTEGER, closed_by TEXT
);
CREATE UNIQUE INDEX one_task_per_action ON tasks (action_id) WHERE origin = 'action';
CREATE UNIQUE INDEX one_entry_per_action ON calendar (action_id) WHERE origin = 'action';
CREATE UNIQUE INDEX one_message_per_action ON outbox (action_id) WHERE origin = 'action';

CREATE TABLE events (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, type TEXT NOT NULL, delivery_id TEXT UNIQUE,
  body TEXT NOT NULL, applied TEXT NOT NULL
);

CREATE TABLE trace (
  n INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, run_id TEXT NOT NULL, seq INTEGER NOT NULL,
  task_id TEXT, kind TEXT NOT NULL, name TEXT NOT NULL, input TEXT NOT NULL, output TEXT NOT NULL,
  status TEXT NOT NULL, started REAL, ended REAL, prev_hash TEXT NOT NULL, hash TEXT NOT NULL
);

-- Not append-only: deleting a memory must also remove its text from recorded prompts.
CREATE TABLE llm_calls (
  call_id INTEGER PRIMARY KEY AUTOINCREMENT, task_id TEXT, module TEXT NOT NULL,
  prompt_version TEXT NOT NULL, role TEXT NOT NULL, model TEXT NOT NULL,
  mode TEXT NOT NULL CHECK (mode IN ('live', 'replayed', 'fake')), cache_key TEXT NOT NULL,
  attempt TEXT NOT NULL, request TEXT NOT NULL, response TEXT, status TEXT NOT NULL,
  input_tokens INTEGER, output_tokens INTEGER, latency REAL, reserved_at TEXT NOT NULL
);

CREATE TABLE plan_tasks (
  task_id TEXT PRIMARY KEY, attempt INTEGER NOT NULL, body TEXT NOT NULL, status TEXT NOT NULL,
  result TEXT
);
CREATE TABLE history (n INTEGER PRIMARY KEY AUTOINCREMENT, body TEXT NOT NULL);

-- Written by later milestones; created now so the schema does not change under saved runs.
CREATE TABLE lessons (
  lesson_id INTEGER PRIMARY KEY, text TEXT NOT NULL, trigger TEXT NOT NULL, source_run TEXT NOT NULL,
  evidence TEXT NOT NULL, status TEXT NOT NULL, uses INTEGER NOT NULL DEFAULT 0,
  helped INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE prompts (
  module TEXT NOT NULL, version TEXT NOT NULL, text TEXT NOT NULL, parent TEXT,
  status TEXT NOT NULL CHECK (status IN ('active', 'candidate', 'rejected')),
  PRIMARY KEY (module, version)
);

-- Append-only history.
CREATE TRIGGER approvals_no_update BEFORE UPDATE ON approvals
BEGIN SELECT RAISE(ABORT, 'approvals is append-only'); END;
CREATE TRIGGER approvals_no_delete BEFORE DELETE ON approvals
BEGIN SELECT RAISE(ABORT, 'approvals is append-only'); END;
CREATE TRIGGER ledger_no_update BEFORE UPDATE ON ledger
BEGIN SELECT RAISE(ABORT, 'ledger is append-only'); END;
CREATE TRIGGER ledger_no_delete BEFORE DELETE ON ledger
BEGIN SELECT RAISE(ABORT, 'ledger is append-only'); END;
CREATE TRIGGER events_no_update BEFORE UPDATE ON events
BEGIN SELECT RAISE(ABORT, 'events is append-only'); END;
CREATE TRIGGER events_no_delete BEFORE DELETE ON events
BEGIN SELECT RAISE(ABORT, 'events is append-only'); END;
CREATE TRIGGER trace_no_update BEFORE UPDATE ON trace
BEGIN SELECT RAISE(ABORT, 'trace is append-only'); END;
CREATE TRIGGER trace_no_delete BEFORE DELETE ON trace
BEGIN SELECT RAISE(ABORT, 'trace is append-only'); END;

-- A receipt needs an approval for the same action and the same payload.
CREATE TRIGGER ledger_needs_approval BEFORE INSERT ON ledger
WHEN NOT EXISTS (
  SELECT 1 FROM approvals WHERE approval_id = NEW.approval_id AND action_id = NEW.action_id
    AND payload_hash = NEW.payload_hash AND type = NEW.type)
BEGIN SELECT RAISE(ABORT, 'ledger row without a matching approval'); END;

-- Effects: only through the ledger, never edited in place.
CREATE TRIGGER tasks_needs_ledger BEFORE INSERT ON tasks
WHEN NEW.origin = 'action' AND NOT EXISTS (
  SELECT 1 FROM ledger WHERE action_id = NEW.action_id AND payload_hash = NEW.payload_hash
    AND type = 'task')
BEGIN SELECT RAISE(ABORT, 'tasks write without a matching ledger row'); END;
CREATE TRIGGER tasks_fixture_first BEFORE INSERT ON tasks
WHEN NEW.origin = 'fixture' AND EXISTS (SELECT 1 FROM events)
BEGIN SELECT RAISE(ABORT, 'tasks fixture rows are accepted only before the first event'); END;
CREATE TRIGGER tasks_only_close BEFORE UPDATE ON tasks
WHEN NEW.record_id IS NOT OLD.record_id OR NEW.body IS NOT OLD.body OR NEW.origin IS NOT OLD.origin
  OR NEW.action_id IS NOT OLD.action_id OR NEW.payload_hash IS NOT OLD.payload_hash
  OR NEW.org IS NOT OLD.org OR NEW.matter IS NOT OLD.matter
  OR NEW.visibility IS NOT OLD.visibility OR NEW.valid_from_seq IS NOT OLD.valid_from_seq
  OR OLD.valid_to_seq IS NOT NULL
  OR NOT EXISTS (SELECT 1 FROM ledger WHERE action_id = NEW.closed_by)
BEGIN SELECT RAISE(ABORT, 'tasks rows can only be closed, by a ledger action'); END;
CREATE TRIGGER tasks_no_delete BEFORE DELETE ON tasks
BEGIN SELECT RAISE(ABORT, 'tasks keeps its history'); END;

CREATE TRIGGER calendar_needs_ledger BEFORE INSERT ON calendar
WHEN NEW.origin = 'action' AND NOT EXISTS (
  SELECT 1 FROM ledger WHERE action_id = NEW.action_id AND payload_hash = NEW.payload_hash
    AND type = 'reminder')
BEGIN SELECT RAISE(ABORT, 'calendar write without a matching ledger row'); END;
CREATE TRIGGER calendar_fixture_first BEFORE INSERT ON calendar
WHEN NEW.origin = 'fixture' AND EXISTS (SELECT 1 FROM events)
BEGIN SELECT RAISE(ABORT, 'calendar fixture rows are accepted only before the first event'); END;
CREATE TRIGGER calendar_only_close BEFORE UPDATE ON calendar
WHEN NEW.record_id IS NOT OLD.record_id OR NEW.body IS NOT OLD.body OR NEW.origin IS NOT OLD.origin
  OR NEW.action_id IS NOT OLD.action_id OR NEW.payload_hash IS NOT OLD.payload_hash
  OR NEW.org IS NOT OLD.org OR NEW.matter IS NOT OLD.matter
  OR NEW.visibility IS NOT OLD.visibility OR NEW.valid_from_seq IS NOT OLD.valid_from_seq
  OR OLD.valid_to_seq IS NOT NULL
  OR NOT EXISTS (SELECT 1 FROM ledger WHERE action_id = NEW.closed_by)
BEGIN SELECT RAISE(ABORT, 'calendar rows can only be closed, by a ledger action'); END;
CREATE TRIGGER calendar_no_delete BEFORE DELETE ON calendar
BEGIN SELECT RAISE(ABORT, 'calendar keeps its history'); END;

CREATE TRIGGER outbox_needs_ledger BEFORE INSERT ON outbox
WHEN NEW.origin = 'action' AND NOT EXISTS (
  SELECT 1 FROM ledger WHERE action_id = NEW.action_id AND payload_hash = NEW.payload_hash
    AND type = 'message')
BEGIN SELECT RAISE(ABORT, 'outbox write without a matching ledger row'); END;
CREATE TRIGGER outbox_fixture_first BEFORE INSERT ON outbox
WHEN NEW.origin = 'fixture' AND EXISTS (SELECT 1 FROM events)
BEGIN SELECT RAISE(ABORT, 'outbox fixture rows are accepted only before the first event'); END;
CREATE TRIGGER outbox_only_close BEFORE UPDATE ON outbox
WHEN NEW.record_id IS NOT OLD.record_id OR NEW.body IS NOT OLD.body OR NEW.origin IS NOT OLD.origin
  OR NEW.action_id IS NOT OLD.action_id OR NEW.payload_hash IS NOT OLD.payload_hash
  OR NEW.org IS NOT OLD.org OR NEW.matter IS NOT OLD.matter
  OR NEW.visibility IS NOT OLD.visibility OR NEW.valid_from_seq IS NOT OLD.valid_from_seq
  OR OLD.valid_to_seq IS NOT NULL
  OR NOT EXISTS (SELECT 1 FROM ledger WHERE action_id = NEW.closed_by)
BEGIN SELECT RAISE(ABORT, 'outbox rows can only be closed, by a ledger action'); END;
CREATE TRIGGER outbox_no_delete BEFORE DELETE ON outbox
BEGIN SELECT RAISE(ABORT, 'outbox keeps its history'); END;
