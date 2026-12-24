-- Added in schema version 3. Every statement can run again, so an older run gains these when it is
-- opened for writing. Reading an older run never changes it.

-- Which sources have had their commitments listed, and what was listed and could not be saved.
CREATE TABLE IF NOT EXISTS scans (
  uid TEXT NOT NULL, version INTEGER NOT NULL, part INTEGER NOT NULL, turn INTEGER NOT NULL,
  listed INTEGER NOT NULL, unsaved TEXT NOT NULL, unexplained TEXT NOT NULL, complete INTEGER NOT NULL,
  PRIMARY KEY (uid, version, part)
);

-- Everything a legal investigation records: issues, facts, enquiries, evidence, authorities, findings,
-- challenges, conclusions, gaps and the stop. One versioned row each; the links are in `edges`.
CREATE TABLE IF NOT EXISTS research (
  uid TEXT NOT NULL, version INTEGER NOT NULL, inquiry INTEGER NOT NULL, type TEXT NOT NULL,
  item TEXT NOT NULL, body TEXT NOT NULL, status TEXT NOT NULL, turn INTEGER NOT NULL,
  org TEXT NOT NULL, matter TEXT NOT NULL, visibility TEXT NOT NULL,
  valid_from_seq INTEGER NOT NULL, valid_to_seq INTEGER,
  PRIMARY KEY (uid, version)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_current_research ON research (uid) WHERE valid_to_seq IS NULL;
