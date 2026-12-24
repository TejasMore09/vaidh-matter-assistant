-- Added in schema version 4. Every statement can run again, so an older run gains these when it is
-- opened for writing. Reading an older run never changes it.

-- One row for each observation window: who was active, what the workflow strategy decided and why.
CREATE TABLE IF NOT EXISTS windows (
  window_id INTEGER PRIMARY KEY, event_id TEXT NOT NULL, strategy TEXT NOT NULL, actor_id TEXT NOT NULL,
  turn INTEGER, -- the turn that reviewed the documents, or NULL when nothing was reviewed
  decision TEXT NOT NULL CHECK (decision IN ('wait', 'review', 'no_review')),
  reason TEXT NOT NULL, documents TEXT NOT NULL, seq INTEGER NOT NULL,
  org TEXT NOT NULL, matter TEXT NOT NULL, visibility TEXT NOT NULL,
  opened TEXT NOT NULL, closed TEXT
);

-- How the review of one changed document ended. Exactly one outcome each, and never edited.
CREATE TABLE IF NOT EXISTS document_reviews (
  review_id INTEGER PRIMARY KEY, turn INTEGER NOT NULL, uid TEXT NOT NULL, version INTEGER NOT NULL,
  outcome TEXT NOT NULL CHECK (outcome IN
    ('new_proposal', 'modified_proposal', 'cancelled_proposal', 'clarification', 'no_action')),
  what_changed TEXT NOT NULL, quote TEXT NOT NULL, reason TEXT NOT NULL, question TEXT NOT NULL,
  affected TEXT NOT NULL, proposals TEXT NOT NULL, corrected TEXT NOT NULL, seq INTEGER NOT NULL,
  org TEXT NOT NULL, matter TEXT NOT NULL, visibility TEXT NOT NULL,
  UNIQUE (turn, uid, version),
  FOREIGN KEY (uid, version) REFERENCES documents (uid, version)
);
CREATE TRIGGER IF NOT EXISTS document_reviews_no_update BEFORE UPDATE ON document_reviews
BEGIN SELECT RAISE(ABORT, 'document_reviews is append-only'); END;
CREATE TRIGGER IF NOT EXISTS document_reviews_no_delete BEFORE DELETE ON document_reviews
BEGIN SELECT RAISE(ABORT, 'document_reviews is append-only'); END;
