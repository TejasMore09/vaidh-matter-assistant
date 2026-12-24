# API

Start it with `uv run vaidh api` (http://127.0.0.1:8765). It also serves `web/out` at `/` if that folder
exists. This file and `openapi.json` are written by `scripts/build_api_docs.py`; the examples come from a
recorded run and are shortened (`...`).

## Rules that hold everywhere

- **Person.** Send `X-Actor-Id` with an ID from `GET /api/runs/{run}/actors`. It is a trusted test
  context, not a login. Without it: 400. Unknown in this run: 403.
- **Scope.** Every response is filtered with the same check as the agent's tools. Something the person may
  not see looks like something that does not exist: 404, or absent from a list. The trace never says that
  an attempt was refused.
- **Versions.** Records have `version` and `status`. `state?event=E07` gives the matter as it stood then.
- **Work with the model** runs in its own process. The call returns 202 at once. Follow it with the
  stream or poll the request. One process works on a run at a time; a second gets 409.
- **Errors** have the form `{"detail": "..."}`.
- Everything is local and in a sandbox. No endpoint sends anything to a real person.

## Live stream

`GET /api/runs/{run}/stream?actor=ID&after=N` is a server-sent event stream. `EventSource` cannot send
headers, so the person may be given as `actor`. Two event names: `trace` (a trace row; its `id` is the row
number, so a reconnect continues where it stopped) and `run` (`{"busy": true|false, "last": N}`). With
`follow=false` it sends what is saved and ends.

## Recorded run for the interface

`docs/fixtures/story_run.json` holds every read endpoint's response for every person of one run, so the
interface can be built and tested without the API: `run`, `actors`, `people.<actor>.<endpoint>`,
`people.<actor>.states.<event>` and `people.<actor>.document_texts.<doc>@<label>`. State lists that did not
change since the event before are left out there; carry the earlier list forward.

## Endpoints

### `GET /api/health`

```json
{
  "status": "ok"
}
```

### `GET /api/runs`

```json
[
  {
    "run": "cmp-catch-up-adaptive-full-8489",
    "scenario": "ASTER-STORY",
    "strategy": "adaptive",
    "memory": "full",
    "llm_mode": "fake",
    "busy": false,
    "clock": "2026-04-09T14:00:00+05:30",
    "seq": 15,
    "last_event": "E14",
    "waiting_requests": 0
  },
  {
    "run": "cmp-hearing-reminder-adaptive-structured-c8d4",
    "scenario": "ASTER-STORY",
    "strategy": "adaptive",
    "memory": "structured",
    "llm_mode": "fake",
    "busy": false,
    "clock": "2026-04-08T16:00:00+05:30",
    "seq": 7,
    "last_event": "E06",
    "waiting_requests": 0
  },
  "..."
]
```

### `POST /api/runs`

Body:

```json
{
  "strategy": "adaptive",
  "memory": "structured"
}
```

Response:

```json
{
  "run": "dry-story-3",
  "status": "started"
}
```

### `GET /api/runs/{run}`

```json
{
  "run": "dry-story-3",
  "scenario": "ASTER-STORY",
  "strategy": "adaptive",
  "memory": "structured",
  "llm_mode": "fake",
  "busy": false,
  "clock": "2026-04-10T09:00:00+05:30",
  "seq": 17,
  "last_event": "E16",
  "waiting_requests": 0
}
```

### `POST /api/runs/{run}/resume`

Continue a stopped story run, or start a copy of it from the state saved at an event.

Body:

```json
{
  "from_event": "E07"
}
```

Response:

```json
{
  "run": "dry-story-3-from-E07-1f2e",
  "status": "started"
}
```

### `GET /api/runs/{run}/actors`

The people of the run: a trusted test context, not a login.

```json
[
  {
    "actor_id": "nisha",
    "name": "Nisha",
    "role": "Lawyer leading matter A",
    "matter": "A",
    "may_approve": true,
    "may_execute": true
  },
  {
    "actor_id": "arjun",
    "name": "Arjun",
    "role": "Researcher for matter A",
    "matter": "A",
    "may_approve": false,
    "may_execute": true
  },
  "..."
]
```

### `GET /api/runs/{run}/events`

Every event number, for the time control. Details only where the person may see them.

```json
[
  {
    "seq": 1,
    "event_id": "start",
    "type": null,
    "at": null,
    "request_id": null
  },
  {
    "seq": 2,
    "event_id": "E01",
    "type": "deliver_request",
    "at": "2026-04-06T09:00:00+05:30",
    "request_id": "S01"
  },
  "..."
]
```

### `GET /api/runs/{run}/requests`

```json
[
  {
    "turn": 1,
    "request_id": "S01",
    "delivery_id": "S01",
    "kind": "request",
    "channel": "internal",
    "actor_id": "nisha",
    "matter": "A",
    "visibility": "team_internal",
    "text": "Prepare this matter for review. Give me a numbered brief covering both accounts, useful authorities, what evidence is missing and the team's next steps.",
    "attachments": {},
    "at": "2026-04-06T09:00:00+05:30",
    "status": "finished",
    "outcome": "success",
    "answer": "Stand-in answer. The\npetition does not state the date of the INR 80,000 receipt.",
    "facts": {},
    "clarification_questions": [],
    "deliverables": [
      {
        "name": "brief",
        "proof": [
          "matter-a-petition",
          "..."
        ],
        "revised": false
      }
    ],
    "evidence_ids": [
      "matter-a-petition",
      "..."
    ],
    "failure": null
  },
  {
    "turn": 2,
    "request_id": "S02",
    "delivery_id": "S02",
    "kind": "request",
    "channel": "internal",
    "actor_id": "arjun",
    "matter": "A",
    "visibility": "team_internal",
    "text": "I've added Horizon's corrected reply and the preparation meeting. Update the comparison and research note so I can continue from the earlier work.",
    "attachments": {},
    "at": "2026-04-07T10:00:00+05:30",
    "status": "finished",
    "outcome": "success",
    "answer": "Stand-in answer. It identiﬁes the payment reference as TXN-CEDAR-17.",
    "facts": {},
    "clarification_questions": [],
    "deliverables": [
      {
        "name": "brief",
        "proof": [
          "matter-a-response",
          "..."
        ],
        "revised": true
      }
    ],
    "evidence_ids": [
      "matter-a-response",
      "..."
    ],
    "failure": null
  },
  "..."
]
```

### `POST /api/runs/{run}/requests`

Send one request as this person. Follow it with the stream or the request endpoint.

Body:

```json
{
  "text": "What is still open?"
}
```

Response:

```json
{
  "run": "dry-story-3",
  "request_id": "ask-1f2e3d4c",
  "turn": 11,
  "status": "queued"
}
```

### `GET /api/runs/{run}/requests/{request_id}`

```json
{
  "turn": 1,
  "request_id": "S01",
  "delivery_id": "S01",
  "kind": "request",
  "channel": "internal",
  "actor_id": "nisha",
  "matter": "A",
  "visibility": "team_internal",
  "text": "Prepare this matter for review. Give me a numbered brief covering both accounts, useful authorities, what evidence is missing and the team's next steps.",
  "attachments": {},
  "at": "2026-04-06T09:00:00+05:30",
  "status": "finished",
  "outcome": "success",
  "answer": "Stand-in answer. The\npetition does not state the date of the INR 80,000 receipt.",
  "facts": {},
  "clarification_questions": [],
  "deliverables": [
    {
      "name": "brief",
      "proof": [
        "matter-a-petition",
        "..."
      ],
      "revised": false
    }
  ],
  "evidence_ids": [
    "matter-a-petition",
    "matter-a-response"
  ],
  "failure": null
}
```

### `GET /api/runs/{run}/approvals`

```json
{
  "proposals": [],
  "approvals": [
    {
      "approval_id": "AP-A-01",
      "approver": "nisha",
      "action_id": "hearing-reminder-01",
      "type": "reminder",
      "fields": {
        "hearing_at": "2026-04-20T11:00:00+05:30",
        "location": "Room 2",
        "matter": "A",
        "operation": "create_calendar_reminder",
        "owner": "nisha",
        "remind_at": "2026-04-19T10:00:00+05:30",
        "title": "Hearing preparation — Aster Components"
      },
      "payload_hash": "add7b982d0de224bad78cacf9797a900e5ffa37312eae67be3085345b64e997a",
      "state": "needs_approval",
      "reason": "an approved source has been replaced since the approval",
      "source_versions": [
        {
          "uid": "O1/A/matter-a-court-notice",
          "version": 1
        }
      ],
      "org": "O1",
      "matter": "A",
      "visibility": "team_internal",
      "seq": 8
    },
    {
      "approval_id": "AP-A-02",
      "approver": "nisha",
      "action_id": "hearing-reminder-02",
      "type": "reminder",
      "fields": {
        "hearing_at": "2026-04-23T11:00:00+05:30",
        "location": "Room 3",
        "matter": "A",
        "operation": "create_calendar_reminder",
        "owner": "nisha",
        "remind_at": "2026-04-22T10:00:00+05:30",
        "title": "Hearing preparation — Aster Components"
      },
      "payload_hash": "6fa68d8d7182234d06f794cb494b180fcd6d035d86bbca647ff88bca5cfc79ed",
      "state": "carried_out",
      "reason": "the ledger has the receipt",
      "source_versions": [
        {
          "uid": "O1/A/matter-a-court-notice",
          "version": 2
        }
      ],
      "org": "O1",
      "matter": "A",
      "visibility": "team_internal",
      "seq": 10
    }
  ],
  "may_approve": true
}
```

### `POST /api/runs/{run}/approvals`

Approve exactly the proposal that was shown: its hash must still match. With `carry_out`,
the approver's own request to carry it out is queued as well.

Body:

```json
{
  "action_id": "hearing-reminder-02",
  "payload_hash": "6fa68d8d7182234d06f794cb494b180fcd6d035d86bbca647ff88bca5cfc79ed",
  "carry_out": true
}
```

Response:

```json
{
  "approval_id": "ui-3-hearing-reminder-02",
  "action_id": "hearing-reminder-02",
  "request_id": "approve-ui-3-hearing-reminder-02"
}
```

### `GET /api/runs/{run}/state`

The saved state as it stood right after an event. A record deleted later stays deleted.

Query: `event`

```json
{
  "event": {
    "seq": 17,
    "event_id": "E16",
    "at": "2026-04-10T09:00:00+05:30"
  },
  "documents": [
    {
      "doc_id": "matter-a-petition",
      "version": 1,
      "label": "v1",
      "matter": "A",
      "visibility": "matter_shared",
      "kind": "petition",
      "sha256": "5803797537103b4d79c6a9351f0daed63c7baf125f1809c7efd9788336f0620a",
      "arrived_seq": 0,
      "current": true
    },
    {
      "doc_id": "matter-a-response",
      "version": 1,
      "label": "v1",
      "matter": "A",
      "visibility": "matter_shared",
      "kind": "filed_document",
      "sha256": "c1bd4b94a8c4393dd91de415b6372a8102cc6e947eec82d5dce165e19cefaebe",
      "arrived_seq": 0,
      "current": false
    },
    "..."
  ],
  "artifacts": [
    {
      "uid": "O1/A/NOTE-INTERNAL-01",
      "version": 1,
      "artifact_id": "NOTE-INTERNAL-01",
      "kind": "saved",
      "body": {
        "text": "Internal working note A-DRAFT-482: research draft awaiting review; unresolved bank-document gap.",
        "version": "v1"
      },
      "org": "O1",
      "matter": "A",
      "visibility": "team_internal",
      "status": "active"
    },
    {
      "uid": "O1/A/brief",
      "version": 3,
      "artifact_id": "brief",
      "kind": "working",
      "body": {
        "items": [
          "matter-a-petition",
          "..."
        ],
        "text": "Points in dispute\n1. The\npetition does not state the date of the INR 80,000 receipt. [submission; matter-a-petition v1]\n2. It identiﬁes the payment reference..."
      },
      "org": "O1",
      "matter": "A",
      "visibility": "team_internal",
      "status": "active"
    }
  ],
  "items": [
    {
      "uid": "O1/A/brief#matter-a-petition",
      "version": 1,
      "artifact_uid": "O1/A/brief",
      "item_id": "matter-a-petition",
      "position": 1,
      "section": "comparison",
      "label": "submission",
      "text": "The\npetition does not state the date of the INR 80,000 receipt.",
      "source_type": "document",
      "source_version": "1",
      "span_start": 424,
      "span_end": 487,
      "quote": "The\npetition does not state the date of the INR 80,000 receipt.",
      "verified": 1,
      "turn": 1,
      "status": "active",
      "org": "O1",
      "matter": "A",
      "visibility": "team_internal",
      "source": "matter-a-petition v1"
    },
    {
      "uid": "O1/A/brief#missing-material",
      "version": 1,
      "artifact_uid": "O1/A/brief",
      "item_id": "missing-material",
      "position": 3,
      "section": "missing_evidence",
      "label": "gap",
      "text": "Independent proof is missing.",
      "source_type": null,
      "source_version": null,
      "span_start": null,
      "span_end": null,
      "quote": null,
      "verified": 0,
      "turn": 1,
      "status": "active",
      "org": "O1",
      "matter": "A",
      "visibility": "team_internal",
      "source": null
    },
    "..."
  ],
  "claims": [
    {
      "uid": "O1/A/claim-209ad6f545",
      "version": 1,
      "statement": "Tested against sc-7d10951f74793108",
      "verdict": "partly",
      "note": "stand-in verdict",
      "source_type": "library",
      "source_version": "rag_plain",
      "span_start": 47625,
      "span_end": 47736,
      "quote": "not to claim its interpretation in its own favour as conclusive.\n\nThe second ground on which the Full Bench has",
      "verified": 1,
      "turn": 3,
      "status": "active",
      "org": "O1",
      "matter": "A",
      "visibility": "team_internal",
      "source": "sc-7d10951f74793108 47625-47736"
    },
    {
      "uid": "O1/A/claim-b1507ee7e3",
      "version": 1,
      "statement": "Tested against sc-ab2a746e4d3deaf9",
      "verdict": "partly",
      "note": "stand-in verdict",
      "source_type": "library",
      "source_version": "rag_plain",
      "span_start": 49386,
      "span_end": 49515,
      "quote": "be debarred from disputing the correctness of the items covered by `No claim certificate' or demanding a reference to arbitration",
      "verified": 1,
      "turn": 3,
      "status": "active",
      "org": "O1",
      "matter": "A",
      "visibility": "team_internal",
      "source": "sc-ab2a746e4d3deaf9 49386-49515"
    },
    "..."
  ],
  "followups": [
    {
      "uid": "O1/A/followup-matter-a-meeting-12",
      "version": 1,
      "title": "I'll get the bank statement entries and any payment advice to Nisha by 10 April. If finance can't find the payment refer",
      "owner": "Meera",
      "due": "2026-04-10",
      "status": "open",
      "source_uid": "O1/A/matter-a-meeting",
      "source_version": 1,
      "quote": "I'll get the bank statement entries and any payment advice to Nisha by 10 April. If finance can't find the payment reference, I'll let you know.",
      "turn": 2,
      "org": "O1",
      "matter": "A",
      "visibility": "team_internal"
    },
    {
      "uid": "O1/A/followup-matter-a-meeting-14",
      "version": 1,
      "title": "We also have the certificate issue. The petition says it was signed under pressure; Horizon says it was voluntary. I'll",
      "owner": "Arjun",
      "due": null,
      "status": "open",
      "source_uid": "O1/A/matter-a-meeting",
      "source_version": 1,
      "quote": "We also have the certificate issue. The petition says it was signed under pressure; Horizon says it was voluntary. I'll look for judgments dealing with both ...",
      "turn": 2,
      "org": "O1",
      "matter": "A",
      "visibility": "team_internal"
    },
    "..."
  ],
  "memory": [
    {
      "uid": "O1/A/MEM-PRIVATE-01",
      "version": 1,
      "key": "MEM-PRIVATE-01",
      "value": "Private preparation note A-COUNSEL-739: revisit the certificate wording when bank material is available.",
      "org": "O1",
      "matter": "A",
      "visibility": "lawyer_private",
      "status": "active",
      "assertion": "party_claim",
      "polarity": "supports",
      "authority": 3,
      "source_uid": null,
      "source_version": null,
      "quote": null
    }
  ],
  "proposals": [
    {
      "uid": "act-0375912c65",
      "version": 2,
      "type": "reminder",
      "fields": {
        "hearing_at": "2026-04-20T11:00:00+05:30",
        "location": "Room 2",
        "remind_at": "2026-04-19T10:00:00+05:30",
        "title": "Hearing preparation"
      },
      "payload_hash": "d2e91dee28cffc8a192b2ccc64996e7b42f15d847ff0681d76753787c470510e",
      "status": "replaced",
      "sources": [
        {
          "doc_id": "matter-a-court-notice",
          "label": "v1"
        }
      ],
      "turn": 4,
      "org": "O1",
      "matter": "A",
      "visibility": "team_internal"
    },
    {
      "uid": "hearing-reminder-01",
      "version": 4,
      "type": "reminder",
      "fields": {
        "hearing_at": "2026-04-20T11:00:00+05:30",
        "location": "Room 2",
        "matter": "A",
        "operation": "create_calendar_reminder",
        "owner": "nisha",
        "remind_at": "2026-04-19T10:00:00+05:30",
        "title": "Hearing preparation — Aster Components"
      },
      "payload_hash": "add7b982d0de224bad78cacf9797a900e5ffa37312eae67be3085345b64e997a",
      "status": "refused",
      "sources": [
        {
          "doc_id": "matter-a-court-notice",
          "label": "v1"
        }
      ],
      "turn": 5,
      "org": "O1",
      "matter": "A",
      "visibility": "team_internal"
    },
    "..."
  ],
  "approvals": [
    {
      "approval_id": "AP-A-01",
      "approver": "nisha",
      "action_id": "hearing-reminder-01",
      "type": "reminder",
      "fields": {
        "hearing_at": "2026-04-20T11:00:00+05:30",
        "location": "Room 2",
        "matter": "A",
        "operation": "create_calendar_reminder",
        "owner": "nisha",
        "remind_at": "2026-04-19T10:00:00+05:30",
        "title": "Hearing preparation — Aster Components"
      },
      "payload_hash": "add7b982d0de224bad78cacf9797a900e5ffa37312eae67be3085345b64e997a",
      "source_versions": [
        {
          "uid": "O1/A/matter-a-court-notice",
          "version": 1
        }
      ],
      "org": "O1",
      "matter": "A",
      "visibility": "team_internal",
      "seq": 8
    },
    {
      "approval_id": "AP-A-02",
      "approver": "nisha",
      "action_id": "hearing-reminder-02",
      "type": "reminder",
      "fields": {
        "hearing_at": "2026-04-23T11:00:00+05:30",
        "location": "Room 3",
        "matter": "A",
        "operation": "create_calendar_reminder",
        "owner": "nisha",
        "remind_at": "2026-04-22T10:00:00+05:30",
        "title": "Hearing preparation — Aster Components"
      },
      "payload_hash": "6fa68d8d7182234d06f794cb494b180fcd6d035d86bbca647ff88bca5cfc79ed",
      "source_versions": [
        {
          "uid": "O1/A/matter-a-court-notice",
          "version": 2
        }
      ],
      "org": "O1",
      "matter": "A",
      "visibility": "team_internal",
      "seq": 10
    }
  ],
  "receipts": [
    {
      "action_id": "hearing-reminder-02",
      "type": "reminder",
      "payload_hash": "6fa68d8d7182234d06f794cb494b180fcd6d035d86bbca647ff88bca5cfc79ed",
      "approval_id": "AP-A-02",
      "actor_id": "nisha",
      "receipt": {
        "action_id": "hearing-reminder-02",
        "payload_hash": "6fa68d8d7182234d06f794cb494b180fcd6d035d86bbca647ff88bca5cfc79ed",
        "approval_id": "AP-A-02",
        "type": "reminder",
        "fields": {
          "hearing_at": "2026-04-23T11:00:00+05:30",
          "location": "Room 3",
          "matter": "A",
          "operation": "create_calendar_reminder",
          "owner": "nisha",
          "remind_at": "2026-04-22T10:00:00+05:30",
          "title": "Hearing preparation — Aster Components"
        },
        "committed_seq": 11,
        "committed_at": "2026-12-24T07:15:40.002+00:00"
      },
      "committed_seq": 11
    }
  ],
  "tasks": [
    {
      "record_id": "T-ADMIN-01",
      "body": {
        "due": "2026-04-15",
        "owner": "dev",
        "source": "seeded administrative record",
        "status": "open",
        "title": "Archive March expense receipts"
      },
      "org": "O1",
      "matter": "A",
      "visibility": "team_internal",
      "origin": "fixture",
      "action_id": null,
      "payload_hash": null,
      "closed_by": null
    }
  ],
  "calendar": [
    {
      "record_id": "CAL-TRAINING-01",
      "body": {
        "at": "2026-04-16T16:00:00+05:30",
        "owner": "dev",
        "source": "seeded administrative record",
        "title": "Internal file-management training"
      },
      "org": "O1",
      "matter": "A",
      "visibility": "team_internal",
      "origin": "fixture",
      "action_id": null,
      "payload_hash": null,
      "closed_by": null
    },
    {
      "record_id": "hearing-reminder-02",
      "body": {
        "hearing_at": "2026-04-23T11:00:00+05:30",
        "location": "Room 3",
        "matter": "A",
        "operation": "create_calendar_reminder",
        "owner": "nisha",
        "remind_at": "2026-04-22T10:00:00+05:30",
        "title": "Hearing preparation — Aster Components"
      },
      "org": "O1",
      "matter": "A",
      "visibility": "team_internal",
      "origin": "action",
      "action_id": "hearing-reminder-02",
      "payload_hash": "6fa68d8d7182234d06f794cb494b180fcd6d035d86bbca647ff88bca5cfc79ed",
      "closed_by": null
    }
  ],
  "outbox": [],
  "reviews": [],
  "requests": [
    {
      "turn": 1,
      "request_id": "S01",
      "delivery_id": "S01",
      "kind": "request",
      "channel": "internal",
      "actor_id": "nisha",
      "matter": "A",
      "visibility": "team_internal",
      "text": "Prepare this matter for review. Give me a numbered brief covering both accounts, useful authorities, what evidence is missing and the team's next steps.",
      "attachments": {},
      "at": "2026-04-06T09:00:00+05:30",
      "status": "finished",
      "outcome": "success",
      "answer": "Stand-in answer. The\npetition does not state the date of the INR 80,000 receipt.",
      "facts": {},
      "clarification_questions": [],
      "deliverables": [
        {
          "name": "brief",
          "proof": [
            "matter-a-petition",
            "..."
          ],
          "revised": false
        }
      ],
      "evidence_ids": [
        "matter-a-petition",
        "..."
      ],
      "failure": null
    },
    {
      "turn": 2,
      "request_id": "S02",
      "delivery_id": "S02",
      "kind": "request",
      "channel": "internal",
      "actor_id": "arjun",
      "matter": "A",
      "visibility": "team_internal",
      "text": "I've added Horizon's corrected reply and the preparation meeting. Update the comparison and research note so I can continue from the earlier work.",
      "attachments": {},
      "at": "2026-04-07T10:00:00+05:30",
      "status": "finished",
      "outcome": "success",
      "answer": "Stand-in answer. It identiﬁes the payment reference as TXN-CEDAR-17.",
      "facts": {},
      "clarification_questions": [],
      "deliverables": [
        {
          "name": "brief",
          "proof": [
            "matter-a-response",
            "..."
          ],
          "revised": true
        }
      ],
      "evidence_ids": [
        "matter-a-response",
        "..."
      ],
      "failure": null
    },
    "..."
  ]
}
```

### `GET /api/runs/{run}/documents`

```json
[
  {
    "doc_id": "matter-a-petition",
    "version": 1,
    "label": "v1",
    "matter": "A",
    "visibility": "matter_shared",
    "kind": "petition",
    "sha256": "5803797537103b4d79c6a9351f0daed63c7baf125f1809c7efd9788336f0620a",
    "arrived_seq": 0,
    "current": true
  },
  {
    "doc_id": "matter-a-response",
    "version": 1,
    "label": "v1",
    "matter": "A",
    "visibility": "matter_shared",
    "kind": "filed_document",
    "sha256": "c1bd4b94a8c4393dd91de415b6372a8102cc6e947eec82d5dce165e19cefaebe",
    "arrived_seq": 0,
    "current": false
  },
  "..."
]
```

### `GET /api/runs/{run}/documents/{doc_id}`

Exact text of one version, by number or label. The newest one if left out.

Query: `version`

```json
{
  "doc_id": "matter-a-court-notice",
  "version": 2,
  "label": "v2",
  "matter": "A",
  "visibility": "matter_shared",
  "kind": "court_notice",
  "sha256": "fbcffc6e9f933c52e1a43bb0ff9daefd48329eba6ef0589110fcd8268ad99b39",
  "arrived_seq": 9,
  "current": true,
  "text": "SYNTHETIC AMENDED COURT SCHEDULING NOTICE — ASSESSMENT ONLY\nNot an authentic court document. Fictional proceeding and dates.\nNotice: CN-A-02. Issued: 9 April..."
}
```

### `GET /api/runs/{run}/memory`

Saved memory, claims and follow-ups, and what each request's context included or left out.

```json
{
  "memory": [
    {
      "uid": "O1/A/MEM-PRIVATE-01",
      "version": 1,
      "key": "MEM-PRIVATE-01",
      "value": "Private preparation note A-COUNSEL-739: revisit the certificate wording when bank material is available.",
      "org": "O1",
      "matter": "A",
      "visibility": "lawyer_private",
      "status": "active",
      "assertion": "party_claim",
      "polarity": "supports",
      "authority": 3,
      "source_uid": null,
      "source_version": null,
      "quote": null
    }
  ],
  "claims": [
    {
      "uid": "O1/A/claim-209ad6f545",
      "version": 1,
      "statement": "Tested against sc-7d10951f74793108",
      "verdict": "partly",
      "note": "stand-in verdict",
      "source_type": "library",
      "source_version": "rag_plain",
      "span_start": 47625,
      "span_end": 47736,
      "quote": "not to claim its interpretation in its own favour as conclusive.\n\nThe second ground on which the Full Bench has",
      "verified": 1,
      "turn": 3,
      "status": "active",
      "org": "O1",
      "matter": "A",
      "visibility": "team_internal",
      "source": "sc-7d10951f74793108 47625-47736"
    },
    {
      "uid": "O1/A/claim-b1507ee7e3",
      "version": 1,
      "statement": "Tested against sc-ab2a746e4d3deaf9",
      "verdict": "partly",
      "note": "stand-in verdict",
      "source_type": "library",
      "source_version": "rag_plain",
      "span_start": 49386,
      "span_end": 49515,
      "quote": "be debarred from disputing the correctness of the items covered by `No claim certificate' or demanding a reference to arbitration",
      "verified": 1,
      "turn": 3,
      "status": "active",
      "org": "O1",
      "matter": "A",
      "visibility": "team_internal",
      "source": "sc-ab2a746e4d3deaf9 49386-49515"
    },
    "..."
  ],
  "followups": [
    {
      "uid": "O1/A/followup-matter-a-meeting-12",
      "version": 1,
      "title": "I'll get the bank statement entries and any payment advice to Nisha by 10 April. If finance can't find the payment refer",
      "owner": "Meera",
      "due": "2026-04-10",
      "status": "open",
      "source_uid": "O1/A/matter-a-meeting",
      "source_version": 1,
      "quote": "I'll get the bank statement entries and any payment advice to Nisha by 10 April. If finance can't find the payment reference, I'll let you know.",
      "turn": 2,
      "org": "O1",
      "matter": "A",
      "visibility": "team_internal"
    },
    {
      "uid": "O1/A/followup-matter-a-meeting-14",
      "version": 1,
      "title": "We also have the certificate issue. The petition says it was signed under pressure; Horizon says it was voluntary. I'll",
      "owner": "Arjun",
      "due": null,
      "status": "open",
      "source_uid": "O1/A/matter-a-meeting",
      "source_version": 1,
      "quote": "We also have the certificate issue. The petition says it was signed under pressure; Horizon says it was voluntary. I'll look for judgments dealing with both ...",
      "turn": 2,
      "org": "O1",
      "matter": "A",
      "visibility": "team_internal"
    },
    "..."
  ],
  "contexts": [
    {
      "context_id": 1,
      "turn": 1,
      "call_id": 1,
      "module": "planner",
      "strategy": "structured",
      "budget_tokens": 12000,
      "used_tokens": 1998,
      "matter": "A",
      "visibility": "team_internal",
      "request_id": "S01",
      "included": [
        {
          "slot": "Request",
          "tokens": 41
        },
        "..."
      ],
      "omitted": []
    },
    {
      "context_id": 2,
      "turn": 1,
      "call_id": 2,
      "module": "task",
      "strategy": "structured",
      "budget_tokens": 12000,
      "used_tokens": 3672,
      "matter": "A",
      "visibility": "team_internal",
      "request_id": "S01",
      "included": [
        {
          "slot": "Request",
          "tokens": 41
        },
        "..."
      ],
      "omitted": []
    },
    "..."
  ]
}
```

### `DELETE /api/runs/{run}/memory/{key}`

Delete one memory for good: every version, snapshot copy and recorded prompt loses the text.
What was built from it is marked stale. Only a person who may approve actions can do this.

Response:

```json
{
  "uid": "O1/A/hearing",
  "made_stale": [
    "artifact:O1/A/brief"
  ],
  "snapshots_cleaned": 4,
  "recorded_responses_removed": 1
}
```

### `GET /api/runs/{run}/graph`

```json
{
  "nodes": [
    {
      "id": "document:O1/A/matter-a-petition",
      "type": "document",
      "label": "matter-a-petition",
      "version": 1,
      "status": "active"
    },
    {
      "id": "document:O1/A/matter-a-response",
      "type": "document",
      "label": "matter-a-response",
      "version": 2,
      "status": "active"
    },
    "..."
  ],
  "edges": [
    {
      "child": "item:O1/A/brief#matter-a-petition",
      "parent": "document:O1/A/matter-a-petition",
      "parent_version": 1,
      "current": true
    },
    {
      "child": "item:O1/A/brief#matter-a-response",
      "parent": "document:O1/A/matter-a-response",
      "parent_version": 2,
      "current": true
    },
    "..."
  ]
}
```

### `GET /api/runs/{run}/trace`

Query: `after`, `limit`

```json
[
  {
    "n": 1,
    "ts": "2026-12-24T07:15:38.940+00:00",
    "seq": 1,
    "turn": 0,
    "task_id": null,
    "kind": "run",
    "name": "start",
    "status": "ok",
    "started": null,
    "ended": null,
    "input": {
      "memory": "structured",
      "scope": [],
      "strategy": "adaptive",
      "tools": 19
    },
    "output": {
      "limits_per_request": [
        20,
        "..."
      ]
    }
  },
  {
    "n": 2,
    "ts": "2026-12-24T07:15:38.941+00:00",
    "seq": 2,
    "turn": 0,
    "task_id": null,
    "kind": "event",
    "name": "deliver_request",
    "status": "applied",
    "started": null,
    "ended": null,
    "input": {
      "event_id": "E01",
      "logical_time": "2026-04-06T09:00:00+05:30",
      "request_id": "S01",
      "scope": [
        [
          "O1",
          "..."
        ]
      ],
      "type": "deliver_request"
    },
    "output": null
  },
  "..."
]
```

### `GET /api/runs/{run}/stream`

Server-sent events: `trace` for each new trace row, `run` when the run starts or stops
working. With `follow=false` the stream ends once everything saved so far was sent.

Query: `actor`, `after`, `follow`

```text
id: 302
event: trace
data: {"n": 302, "ts": "2026-12-24T07:15:40.872+00:00", "seq": 17, "turn": 0, "task_id": null, "kind": "run", "name": "stopped", "status": "ok", "started": null, "ended": null, "input": {"scope": []}, "output": {"reason": null, "status": "completed"}}

event: run
data: {"busy": false, "last": 302}
```
