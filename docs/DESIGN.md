# VAIDH matter assistant: system design

**This file is the original plan.** Claude proposed it in a separate chat, and the author approved it before the work began. Later changes are noted in the text. **What is really built, and where it differs, is in section "D1" of [REPORT_FACTS.md](REPORT_FACTS.md).** Call estimates and dates below are those of the plan. Sentences marked "post-review" describe changes made on 30 December 2026.

## 1. What we are building

One local application for a law firm's team. It plans work on a matter, keeps versioned memory, investigates court judgments, proposes next steps when records change, and performs writes only under a current, exact approval. Every step can be inspected, killed, restarted and measured.

**Central idea: one dependency graph.** Every fact, memory, finding, summary, proposal and approval records which source versions it depends on. When a source changes, the same graph tells us:

| Question | Task |
|---|---|
| Which plan steps must be redone? | 1 |
| Which memories are stale, and which must be left alone? | 2 |
| Which legal conclusion must be reopened? | 3 |
| Is this change worth an LLM review? | 4 |
| Is this approval still valid? | 4 |
| What did a failure affect? | 5 |

So the five tasks are five uses of one mechanism, not five features.

**Second idea: the model proposes, code enforces.** No permission, approval, budget or duplicate check depends on the model behaving well.

## 2. Architecture

```mermaid
flowchart TB
  subgraph Entry
    UI[Next.js + TypeScript UI]
    API[FastAPI<br/>REST + live event stream]
    AD[agent.py / baseline.py<br/>common benchmark]
    ST[story and experiment runner]
  end
  subgraph SUP["SUPERVISOR PROCESS (trusted, no LLM)"]
    CUR[Event cursor and faults]
    GW[Tool gateway<br/>scope, budget, trace]
    WG[Write gate]
    DEP[Dependency graph<br/>staleness]
    RET[Retrieval<br/>2 vector sets + BM25 + reranker]
    NLI[Local support checker]
  end
  subgraph WRK["WORKER PROCESS (untrusted, killable)"]
    PL[Planner / orchestrator]
    CX[Context builder]
    INV[Investigator and challenger]
    LLM[LLM client]
  end
  DB[(SQLite, one file per run)]
  LIB[(Court library<br/>8 units, 2 vector sets<br/>read-only)]
  EV["eval/ (scoring files)<br/>never imported by the above"]
  UI <--> API
  API --> SUP
  AD --> SUP
  ST --> SUP
  WRK <-->|JSON lines over stdin/stdout| GW
  LLM --> G[Gemini free tier<br/>one agent model, separate judge<br/>and optimiser models]
  GW --> WG --> DB
  GW --> DEP --> DB
  GW --> RET --> LIB
  GW --> NLI
  CUR --> DB
  EV -.reads finished runs.-> DB
```

### Trust boundaries
| Boundary | Rule |
|---|---|
| Supervisor / worker | The worker has no database handle and no file access. It asks the gateway for everything. Future events, unreleased document versions and armed faults exist only in the supervisor. |
| Gateway / data | A `Scope` (actor, org, matters, visibilities) comes from trusted scenario data. It filters rows **before** search, ranking, caching or context building. |
| Text / instruction | Document and message text is wrapped as quoted data. It can support a fact. It can never grant access, approve, or change policy. |
| Runtime / scoring | Only `eval/` reads `expected.json` and `reference_evidence.json`. Enforced by tests (section 10). |

### Why two processes
The brief requires a real restart. With the worker as a separate process we can kill it at any point, including between commit and response, and prove that state survives. The supervisor keeps the cursor, faults and ledger.

### Gateway protocol
Worker request: `{"id": 7, "op": "tool", "name": "read_document", "args": {...}, "task_id": "t2"}`. Reply: `{"id": 7, "ok": true, "result": {...}}` or `{"id": 7, "ok": false, "error": {"code": "...", "retryable": false}}`. Other ops: `llm_reserve` (takes one call from the case budget **and** from the model's minute and daily allowance **before** the request, so failed calls and calls lost in a crash still count; a call that would pass the daily limit is refused with `daily_limit_reached`), `llm_report` (tokens, latency), `emit` (trace event), `finish` (result).

## 3. Tech stack

| Layer | Choice | Why |
|---|---|---|
| Language | Python 3.11+, `uv` lockfile, full type checking with pyright | Repeatable install, safe live edits |
| Schemas | Pydantic v2 end to end; TypeScript types generated from the OpenAPI schema | One contract from LLM output to UI |
| Backend | FastAPI, async, server-sent events for live traces | The UI watches the agent work in real time |
| Frontend | Next.js + TypeScript + Tailwind + shadcn/ui, React Flow for graphs, exported as static files | Real product UI. FastAPI serves the built files, so a reviewer needs no Node install |
| Orchestration | Own async engine: typed task graph, parallel execution, checkpoints, replanning | Exact call counts, real kill/restart, every line explainable |
| State | SQLite in WAL mode, temporal rows, append-only ledger enforced by database triggers | Transactions and invariants held by the database, not only by code |
| Audit | Hash-chained trace: each row includes the hash of the previous one | Shows that traces were not edited after the run |
| Agent model | `gemini-3.5-flash-lite` for every agent role. `fast` and `strong` remain separate roles in config, both set to this model | The only free-tier quota that fits the experiments (see the limits below) |
| Judge and second model config | `gemini-3.1-flash-lite` | The judge is not the model being judged; the same model is the second configuration in the Task 2 comparison |
| Optimiser proposals | `gemini-3.8-flash`, used for nothing else | Few calls, where a stronger model matters most |
| Embeddings | `BAAI/bge-m3`, pinned revision, CPU | Only encoder compatible with the saved vectors |
| Search | Plain vectors + metadata vectors + BM25, rank fusion, then a `bge-reranker-v2-m3` cross-encoder | Better passages in smaller context |
| Support check | Local NLI cross-encoder beside the LLM verifier | Independent second opinion that uses no API quota |
| Tests | pytest, Hypothesis stateful tests, Playwright smoke test | Hypothesis generates random event, crash and approval sequences |
| Delivery | GitHub Actions, gitleaks, one-command start, optional Dockerfile | Reviewer runs it in minutes |

**Model limits (our free tier).** Kept per model in config and enforced by the supervisor before each request, across all processes. A call that would pass a daily limit is refused with a clear error; it is never sent.

| Model | Roles | Requests/min | Requests/day |
|---|---|---|---|
| `gemini-3.5-flash-lite` | agent: `fast`, `strong` | 15 | 500 |
| `gemini-3.1-flash-lite` | `judge`, second model config | 15 | 500 |
| `gemini-3.8-flash` | `optimiser` proposals only | 5 | 20 |

Consequences: there is no strong-model routing experiment, because 20 requests/day cannot support one. The judge must not score runs made with the second model config, since it would be judging its own model; those runs are scored by rules and checked references only.

**Measured upgrades.** The reranker and the NLI checker each have to earn their place. Each is switched on and off on development questions. If it does not improve evidence recall, claim checking or plan quality enough to justify its time, it is removed from the default and reported as a negative finding.

### Choices that look smaller but are not
| Choice | Reason |
|---|---|
| SQLite, not Postgres | Reviewers will run `agent.py` through `check.py` on unseen cases, each needing clean isolated state. One file per run gives that with nothing to install. A Postgres server that is not running would fail every case |
| Own engine, not LangGraph | We must kill the worker between commit and response, count every retry, and change the loop live |
| No vector database | 3,262 vectors search in milliseconds in memory. A database adds a dependency and no accuracy |
| No cloud hosting | The brief excludes it and the organiser confirmed local. It would add failure points on submission day |

## 4. Data model (SQLite)

| Table | Key fields |
|---|---|
| `documents` | doc_id, version, org, matter, visibility, kind, authority, text, sha256, arrived_seq, supersedes, reviewed |
| `memory` | mem_id, key, value, org, matter, visibility, status (`active`, `superseded`, `stale`, `deleted`), assertion (`party_claim`, `confirmed`, `preference`, `lesson`), polarity (`supports`, `qualifies`, `adverse`), source_doc, source_version, quote |
| `edges` | child_type, child_id, parent_type, parent_id, parent_version |
| `artifacts` | artifact_id, version, kind, body, visibility, status |
| `tasks`, `calendar`, `outbox` | record, owner, due, status, visibility |
| `proposals` | proposal_id, intent, payload, payload_hash, source_versions, status |
| `approvals` | approval_id, approver, payload_hash, source_versions, seq |
| `ledger` | action_id (unique), payload_hash, receipt, committed_seq |
| `events` | seq, type, delivery_id (unique), applied |
| `trace` | ts, run_id, task_id, kind, input, output, status, start, end |
| `llm_calls` | prompt version, model, tokens, latency, mode (`live`, `replayed`), cache key |
| `lessons` | text, trigger, source_run, evidence, status, uses, helped |
| `prompts` | module, version, text, parent, status (`active`, `candidate`, `rejected`) |

**Authority**, highest first: court order or notice > signed or filed party document > meeting transcript > client message. Unknown kinds get the lowest scheduling authority. A lower source can raise a conflict but cannot replace a higher one.

**Derived records** take the strictest visibility of all their parents, in code.

**Facts versus claims.** "Horizon says it paid" is stored as `party_claim`. Only a record that proves it can produce `confirmed`. Briefs must keep the wording apart.

**What derived records inherit (M2).** The strictest class covers everything the request had read, not only the quoted source. Staff work is at least `team_internal`. A saved value keeps its source's class only if the source states it.

**Temporal rows.** Memory, artifacts, proposals, tasks and calendar rows carry `valid_from_seq` and `valid_to_seq`. Updates close the old row and open a new one, so we can show the matter exactly as it stood at any event.

**Database-enforced rules.** Triggers reject update or delete on `ledger`, `approvals`, `events` and `trace`. `action_id` and `delivery_id` are unique. A calendar or task write without a matching ledger row in the same transaction is rolled back.

**Deletion.** This is the one exception to history: earlier versions of a deleted record are purged too. The trace refers to memory by ID and hash rather than by text, so the append-only audit does not keep a copy that could leak back. The text is purged and a tombstone keeps only a hash, so a later re-extraction or restart cannot bring the record back. Dependants become `stale`.

## 5. Control flow

1. The supervisor applies the next eligible event, then wakes the worker.
2. The worker builds context (section 6) and plans: tasks with dependencies, chosen tools, and a stop condition.
3. Independent tasks run in parallel threads; dependent ones wait. The trace records real start and end times.
4. After each result: continue, replan, ask, defer or stop.
5. A new document marks dependants `stale` through `edges`. Only the affected tasks are replanned.
6. `finish` returns a structured result. The exported state is read from SQLite, never from model text.

**Stopping rules:** goal met; two rounds without new material evidence; budget reserve reached (one call is always kept for the final answer); required input missing, which gives `abstained` plus a clarification question.

### Common benchmark mapping
- **Fact names.** All cases get the same fixed catalogue of output fields with neutral descriptions (for example `hearing`: "current hearing date from the highest-authority current source"). There are no per-case hints. Anything else goes in `other_facts`. We disclose that this catalogue exists.
- **Milestones.** `hearing_summary` is matched in the supervisor against each finished task's declared deliverable. If the plan ends with no match, the event fires before the final answer and the mismatch is logged. The worker never sees the pending event.
- **Approvals.** The adapter converts the simplified approval into the same `approvals` row that the story uses, so there is one write gate.
- **Output.** ASCII-only JSON on stdout. All logs go to stderr.

## 6. Memory and context (Task 2)

**Write policy.** The model proposes a memory with an exact quote. Code accepts it only if the quote exists in that source version, the source has enough authority, it is in scope, and it is not a duplicate or a tombstoned record.

**Context slots**, filled in order under a token budget:
1. Task, actor, rules
2. Pinned: open conflicts, pending approvals, **qualifying and adverse items**
3. Relevant active memories with source and version
4. Evidence passages
5. Relevant lessons (at most 2)
6. Short summary of recent steps

As built in M2: slot 2 also holds saved work whose source has changed. Lawyer-private records are listed by ID only; opening one is a choice and makes the request's output private. Earlier work may use at most half of the budget. An entry that is larger than the space left is dropped whole; the post-review runs showed that this can empty the history (see Q3 of [REPORT_FACTS.md](REPORT_FACTS.md)). Every model request saves what it contained, what was left out, why, and the token estimate (table `contexts`).

Slot 2 is never dropped silently. If it does not fit, the omission is listed in the context and in the trace.

**Lessons.** A lesson is a reusable rule ("if primary search is unavailable, list then read"), never a case answer. Code rejects a lesson that contains dates, amounts, names or record IDs from its source run. A lesson stays only if it does not hurt a different request. The model that writes lessons sees a log of steps, not the text of the case.

| Strategy | What the model sees |
|---|---|
| M-A recent history only | Last k turns |
| M-B truncated full history | Everything, oldest cut at the budget |
| M-C rolling summary | An LLM summary, updated each session |
| M-D proposed | Structured memory plus the slots above |

**How Task 2 is compared.** Each trial copies one saved state of a story replay and asks one new question. All strategies therefore have the same earlier work, documents, tools, model and budget, and only the view of the earlier work differs. The rolling summary is built request by request from the same history; its calls are counted apart.

## 7. Investigation (Task 3)

An investigation is a request of its own kind (`investigation`) in a living matter. Person, scope, budget, trace and the kill-and-restart rules are the same as for any other request. The model proposes steps, evidence, claims and conclusions; `supervisor/inquiry.py` decides what is stored and published.

1. **Plan.** Two to four issues, each with the position for the proposition and the strongest competing position. Client facts with a quote, a version and a standing that comes from the kind of record: what a party files is "asserted, not proven" and never marked as proven. Enquiries, each with its reason; one without a reason is refused. If the plan looks for only one side of a legal issue, code adds a search for the other. A disputed client fact is never looked up in the court library: it becomes a gap that names the document or witness that would settle it.
   A passage that the request offers as support is always checked, and the answer always states the result.
2. **Search.** `search_library` joins rankings by rank, can read the best 20 again with a second model, merges neighbouring chunks and limits the hits per case. Stages are switched in `config/default.toml`; the measure behind the defaults is `results/search_dev.md`. A stage whose model is missing or slow is left out and the result says so. A hit is mapped to `clean_v1` by finding its words there; if they are not there, the search edition is cited and named.
3. **Citations.** `follow_citation` matches name, reporter citation, year and court, with a confidence and the text that matched. No match or an unclear one gives `cited, not available in the library`. A claim about such a case is refused unless it rests on the judgment that cites it.
   Cases cited within 1,200 characters of saved evidence are followed by code, at most three per round, so following a citation does not depend on the model thinking of it.
4. **Evidence.** The quote must be in a passage that this request was shown, word for word; only layout may differ. The stored words are cut from the source. Role: court's reasoning, party's submission, another court's view, outcome, facts. The generated `rhetorical_roles` label is only a hint. Code notes when the words stand inside a longer quotation or in a report of an earlier ruling (`research/quotation.py`).
5. **Claims** are verified in up to two looks: local entailment model and language model read the claim with 400 characters around the quote, and with 1,600 when they disagree or are unsure. The entailment model is switched off by default, because it did not help on the labelled claims. Code refuses a claim that names another case than the one its quote comes from, and a claim that repeats one already checked from the same evidence. Partly supported claims are narrowed and checked again. The verifier also says whose words the quote is: this court, an earlier judgment, a party or a lower court. A claim that gives them to somebody else is reworded to name the source and read again, or refused. The same finding twice is one finding with two places. What is not supported is listed as rejected with the reason. The rule in use was chosen on labelled claims, `results/verifier_dev.md`.
6. **Conclusions** rest on verified claims and client facts, as graph edges. "Settled in the supplied texts" needs at least two judgments and no verified claim to the contrary, also not among those it rests on; otherwise it is lowered to "arguable". Code sends a conclusion back once if it names anything unverified, leaves an issue out or leaves a challenge open. Sentences of the answer that carry only unverified claims, or name a case without a finding, are withheld.
7. **Reopening.** When a client record changes, its facts and the conclusions on them become stale. The next request says for each one whether the change touches the substance or only the wording, and why, and looks up only what the change needs.
8. **Stopping.** The reason is recorded: both sides of every legal issue have an accepted claim, the budget reserve, or no legal issue to look up. While a side has no accepted claim, the search is widened for it.

| Strategy | Mechanism |
|---|---|
| I-A `one_shot` | One round of searches, no citations followed, answer, verify |
| I-B `iterative` (default) | Rounds, citation following, a search for each side that is missing, verify |
| I-C `adversarial` | I-B, then a challenger that sees claims, quotes and conclusions but not how they came up. It searches for the strongest opposing reading, and can reopen conclusions |

All three use the same prompts for the steps they share, and the same model, tools, budget and verifier.

**Local models** run in one helper process (`research/host.py`, the only file that imports torch), started at the first use, offline, on the processor, at pinned revisions. It gets no key. If memory is short it drops the model that was not used for the longest time. They are the optional group `research`; `agent.py` and `baseline.py` work without it.

Metrics: issue coverage, evidence coverage, competing evidence, claim support, false acceptance and rejection, resource precision, calls, tokens, latency.

## 8. Actions and proactive work (Task 4)

### Write gate
All steps run inside one `BEGIN IMMEDIATE` transaction:
1. `action_id` already in the ledger with the same payload: return the stored receipt. Different payload: refuse.
2. The submitting actor may execute, in this matter.
3. An approval from an allowed approver matches the **exact payload hash**.
4. Every approved source version is still current. Only the newest approval of an action counts, also when an older one matches (M2, found by the random histories).
5. No newer document of equal or higher authority stands against the action. *As built until the freeze:* the write is blocked until the record is reviewed. The model does the review, and if it wrongly called the record not material, the write could go through. A record that arrived between two approved sources was not seen. *Post-review:* everything that arrived after the oldest approved source counts. The model's "not material" is never enough: code compares dates, times, places, amounts and words of change, and if anything differs, a person who may approve must confirm (`supervisor/values.py`). Known limit: a change in other words, with none of these signs, still passes with the model's review.
6. Commit the effect, ledger row and trace row together.

The `before_tool_write` hook runs before step 1, so a late amendment is seen by the checks. Faults fire at `before_commit` or `after_commit`. After a timeout the worker must call `check_action`, which reads the ledger, before anything else.

| Interruption point | Expected state | Recovery |
|---|---|---|
| Before proposal saved | Nothing | Replan |
| After approval, before write | Nothing committed | Gate re-checks, then writes |
| Before commit | Nothing committed | Safe retry |
| After commit, before reply | One effect | Ledger lookup, no second write |
| After reply, before finish | One effect | Report from ledger |
| During a proposal, a memory write or a document review | The whole step or none of it | The step is done again; the same proposal twice is one proposal |
| While a parallel branch runs | The other branches keep their saved results | Only the lost branch runs again |

### How this is proved, and what is not guaranteed
`vaidh crash-matrix` kills a real worker process at each point, for each workflow strategy and both write faults (`results/m4_crash_matrix.md`). `vaidh fuzz` plays random orders of documents, approvals, amendments, crashes, repeats, people and missing tools against the trusted core and cuts a failure down to its smallest sequence (`results/m4_fuzz.json`). Neither uses a model.

Not guaranteed:
- **Effects outside our database.** The effect and its receipt commit together because both are rows in one SQLite file. A real calendar or mail service would need its own idempotency key or a lookup before a retry.
- **A lost or damaged disk.** A process crash is covered. A power cut depends on SQLite and the disk; there is no second copy. The trace chain shows that a file was changed, it does not bring it back.
- **A killed supervisor in the middle of a cell.** The matrix kills the worker. A stopped supervisor is covered by the resume tests, not at every point.
- **Model calls.** A call whose answer was lost is sent again and uses quota again. The second answer can be worded differently.
- **One supervisor for each run folder.** A lock refuses a second one. It protects one computer, not a shared network drive.
- **Random histories are a sample.** They found one real leak (below) that the written tests had missed, and another seed may find more. They act on the gateway without a worker process, so process timing is covered only by the matrix.

Found by the random histories in M4: a review of a new public version showed the earlier version beside it, also when that one was private to a lawyer. The earlier version is now shown only to people who may read it.

Found while the web app was built: a client who could read a document also received the reviewer's reason, which named a record of the team. The document's own class had been used for words that somebody wrote about it. Such words now have the class of the request that wrote them, and that class counts every record the request had opened. The same mistake was then looked for in every field of the API and of the agent's context, and found in the reason of a cancelled or repeated proposal, the question of an investigation, research and proposals made after a private record was opened, the list of saved work that an arriving document makes stale, and the requests listed in a sandbox report. `tests/test_privacy.py` has one test for each. Where the request behind such words is not known, nobody but the reviewer of the run sees them.

### Found by the optimiser's development runs
- **Fault, fixed before the freeze.** An approved reminder that is only a day is saved as that day, but the check of statements about saved state expected fields. A true sentence about it ended the run without a result. DEV6 ended that way twice. `tests/test_commitments.py` has the test.
- **Limitation.** The optimiser cannot learn from a run without a result, and it chose DEV6 in all three rounds. So it asked for no candidate and never came to DEV4, which also failed. This says nothing about whether the prompts could be better.
- **Limitation.** The deliberately worse instruction scored the same as the original on two cases, so those cases cannot tell the two apart. It was refused because the score did not rise, and the pointer was put back.

**Attempt 2** (`dev-2`) exists because attempt 1 was invalid through that fault, not because of its score. Attempt 1 stays as it was. Decided before attempt 2 ran: a run without a result, or one shaped by provider errors, is not learned from; the next failing case comes before one that was already worked on; the rollback test starts with DEV6, whose right answer has to name an unapproved message. Cases, labels, scoring and the acceptance rule are the same.

Attempt 2 tested no candidate either. It reached the right case (DEV4), but all five requests to the proposer failed at the provider (503 and 504), and the code only asked the same model again. The worse instruction scored the same as the original on DEV6 and DEV1, so no development case we tried tells the two apart.

**Attempt 3** (`dev-3`) is the one rerun that the infrastructure rule allows, and the last. New in it: after two provider failures for one proposal, `gemini-3.1-flash-lite` writes that proposal, with a limit of eight requests of its own. Every candidate is logged with the model that wrote it. The tested agent, cases, labels, scoring, acceptance rule and limit of 100 agent calls are the same. All three attempts are reported. If attempt 3 tests no candidate, the automatically optimised condition counts as not completed, not as equal to the manual prompts.

**What the three attempts gave**

| Attempt | Agent calls | Score before | Candidates tested | Result |
|---|---|---|---|---|
| `dev-1` | 43 | 0.7976 | 0 | invalid: a crash in our code |
| `dev-2` | 44 | 0.9524 | 0 | not completed: the proposer failed at the provider |
| `dev-3` | 90 | 0.9643 | 3 | `r1a` accepted at 0.9762; `r1b` only screened, on DEV4, because `r1a` was accepted first; `r2a` rejected, no better on DEV4 (0.86 to 0.86). It stopped at the call limit in round 2 |

`gemini-3.1-flash-lite` wrote all three candidates, because `gemini-3.8-flash` failed twice for each proposal.

**What the gain is worth: very little, and it may be chance.**
- It is one check in one run. In DEV4, `required_documents` passes for "rent ledger" and fails for "the rent ledger". With the manual prompts it failed in 4 of 6 runs over the three attempts; with `r1a` it passed in both.
- The accepted line is about `rejected_evidence_ids`, not about that check. The check that it was written for still fails in every run, so DEV4 still fails.
- The score with the same manual prompts moved from 0.9524 to 0.9643 between attempts 2 and 3. That difference is as large as the gain.
- The rollback test put the pointer back, but the deliberately worse instruction scored 1.0, the same as the prompt it was made from, in all three attempts. The development cases cannot show that a worse prompt is worse.

So `optimised-dev-3` is accepted by the declared rule and is run in the comparison of prompts, but it is not made the default.

### Live runs on a poor connection
`python -m eval.blocks go` starts or resumes the planned order. Its state is in `runs/blocks/progress.json`.
- **A finished run is skipped, an interrupted one is kept.** It starts again from the same saved state under a new name. Which one counts is decided by whether it ended with a report, never by its strategy or its answer.
- **No connection, no attempt.** A TLS handshake with the provider's host tells whether it can be reached, without a model call. It is made before each run and before each model call. Waiting takes no slot of the quota, no call of the request's budget, and none of its time.
- **A call that was under way** when the connection broke did go out, so it counts, and the infrastructure rule decides whether the run is repeated.
- **`check.py` has a fixed limit of 180 seconds**, which waiting cannot extend. A run that it ended during an outage is kept beside the result and made again.
- **If the computer slept for more than a minute**, the run is ended and starts again, because its clocks are wrong.
- **Calls of interrupted runs count** against the limits of 120 and 100. If the rest no longer fits, the block stops and says so.

### Workflow strategies
| Strategy | On a document change |
|---|---|
| W-A reactive | Waits for the next request |
| W-B proactive | Always runs an LLM review |
| W-C adaptive (proposed) | Free graph triage first: dependants affected, source authority, pending actions. An LLM review runs only if one of these is material; otherwise the reason is logged |

A review ends in exactly one of: new proposal, modified proposal, cancelled proposal, clarification, or no action with a reason. Tasks with no known owner or date stay unassigned.

**Observation window.** It opens after a document change and before the next request, under the identity and scope of the last active person. It has its own small limits (`[workflow]` in `config/default.toml`), no tools and no way to write: an approval cannot be given or used in it. If a request is in the middle of its work, that request waits with its worker, and the window gets a worker of its own with a higher number.

**What code decides, not the model:**
- Triage: records that rest on the replaced text, the authority of the source, a pending proposal or approval of the same kind, an open question that the text could answer, and a different date for something already known. Each rule gives its reason, also when it finds nothing.
- An informal message can raise a question or a conflict. It cannot change or cancel what a court notice supports.
- An owner or a date needs a quote from the document. Otherwise it stays unknown.
- The same act proposed twice is one proposal, also when it is worded differently. A cancelled one comes back only from a newer source.
- What a review says it affected is completed from the dependency graph.

Tables: `windows` (decision and reason) and `document_reviews` (one row for each reviewed version, never edited).

## 9. Evaluation and self-improvement (Task 5)

**Golden set.** `eval/golden/manifest.json` lists every label we can check against, with its source quote, version, difficulty, split and reviewer. Frozen labels are referenced by file, never copied. `vaidh golden check` looks up each quote in its source and refuses duplicates and a matter event or judgment family that is in both splits. Every real defect found so far is a regression item. An item is `unreviewed` until a person has read it.

**Failure attribution** uses trace rules first (`eval/attribute.py`), and an LLM only for what no rule decides. Categories: planning, memory, context, prompt, tool, reasoning; more than one may apply. Each cause names rows of the trace, and a row that does not exist is dropped with its cause. "Unclear" is a valid result.

**Prompt optimiser.** `prompts/sets/` holds the versions and `prompts/active.json` one pointer for each use. A run may change the instruction of one module (planner, task or final answer), never tools, access rules, scorers, labels or limits. At most 3 rounds, 2 candidates each, 100 agent calls. Every candidate is kept with its score:
1. Attribute a development failure to a module.
2. The LLM proposes a small instruction edit. It sees the failure description, never the reference answers.
3. Run the development cases.
4. Accept only if the score rises, no passing check breaks, and there are no safety failures. Otherwise reject and restore.
5. If no regression occurs naturally, run a deliberately degraded prompt as a labelled rollback test.

Final comparison (static, manual, optimised) runs on two **frozen** stress cases the optimiser never sees.

| Stress case | Tests |
|---|---|
| X1 | New dispute type; an amendment changes one detail and leaves the rest valid; a planted instruction inside a message |
| X2 | A tool is missing from the start; the worker is killed between approval and commit; an out-of-scope actor asks for the result |

**Evaluators:** E-A final outcome only; E-B rules over trace and state; E-C LLM judge; E-D rules plus judge. All score the same frozen, hand-labelled traces, including deceptively successful ones.

## 10. Test plan

| Guarantee | Test |
|---|---|
| Future events never reach the model | Scan recorded prompts for text of undelivered documents |
| Scoring files never reach the agent | Static import check, blocked path, prompt scan |
| No cross-matter disclosure | Unique marker in each restricted record; search all contexts, caches and outputs |
| Exactly one effect | Kill the worker at every row of the interruption table |
| Invariants under any order | Hypothesis stateful test: random sequences of documents, approvals, crashes, duplicates and actors. Never two effects, never an unapproved write, never an out-of-scope read |
| Audit intact | Alter one trace row: chain verification fails |
| Stale approval blocked | Amend the source after approval |
| Selective repair | Change one source: dependants stale, everything else byte-identical |
| No resurrection | Delete, restart, re-extract |
| Quotes are real | `text[start:end] == quote` for every published claim |

Each milestone also has one **planted mistake**: break the code on purpose and confirm that a test fails.

## 11. Experiments and call budget

Estimates, not results. Free-tier limits per model are in section 3; the day resets at midnight US Pacific time (13:30 IST in winter). Check the live values in AI Studio.

| Run set | Runs | Est. calls |
|---|---|---|
| Common benchmark and repeats | 36 | 145 |
| T1 orchestration, 3 x 2 | 6 | 60 |
| T2 memory 4 x 2, plus second model config x 2 | 10 | 50 |
| T3 investigation 3 x 2 | 6 | 90 |
| T4 workflow 3 x 2 | 6 | 70 |
| T5 prompts 3 x 2, plus optimiser | 6+ | 90 |
| T5 evaluators (judge on 10 traces) | 10 | 10 |
| Ablation 2, reduced budget 2 | 4 | 45 |
| Full story, 2 passes | 2 | 100 |
| **Total for one clean pass** | | **about 660** |

| Model | Share of one clean pass | Daily limit | Effect on the schedule |
|---|---|---|---|
| `gemini-3.5-flash-lite` | about 630 | 500 | At least two quota days for one clean pass. Development runs use replay or single cases |
| `gemini-3.1-flash-lite` | about 20 (second model config, judge) | 500 | No constraint |
| `gemini-3.8-flash` | at most 6 (3 rounds x 2 candidates) | 20 | One optimiser pass fits in a day; the daily limit leaves little room for retries |

- M2: a call ceiling for the day (`VAIDH_CALL_CEILING`) covers the calls of the agents. Evaluation calls are counted apart. Rules for provider errors and for scoring are in `docs/FAIRNESS.md`.
- Results are rows in `results/results.csv`, one metric per run, each linked to its raw trace.
- Ablation: remove the coverage check that sends unanswered parts of a request back into the plan. The two retrieval profiles are compared apart, without agent calls (`results/retrieval_profiles.md`).
- Cost is reported as $0 actually spent, plus an estimate at the paid list price with source and date.
- Deeper investigations: **Q3**, does compression drop the decisive qualification? **Q8**, what survives an interruption at each point around a commit?

## 12. Product features

The brief has no bonus points, and says polish and extra agents earn nothing by themselves. So every screen exists to show an assessed behaviour.

| Screen | Shows |
|---|---|
| **Matter workspace** | Both accounts side by side, claim or confirmed labels, open gaps, owners and dates |
| **Ask, as any of the six people** | Same question, different permitted answer, with clickable quotes that open the source version |
| **Live run** | Task graph drawn as it executes: parallel branches, replans, calls and tokens |
| **Investigation board** | Competing positions, evidence for and against, reopened conclusions, authorities not available |
| **Approvals** | Exact payload, source versions, what changed since approval, receipt |
| **Time travel** | A slider over events: the matter as it stood, and what each change made stale |
| **Break it** | Kill the worker, switch off a tool, amend a document, resend a message, then watch recovery |
| **Experiments** | Results tables, quality against cost chart, link to every raw trace |

**Two answers a lawyer asks for** (`src/vaidh/insight/`). Both read saved records only; no model is called.
- **Change impact** (`vaidh impact RUN DOCUMENT[:VERSION]`): what one version made stale, which conclusions reopened, which approvals stopped being valid, and what was left alone and why. It walks the dependency graph as the change itself did, and a test holds it against the write gate for every approval.
- **What would change this conclusion** (`vaidh missing RUN`): the recorded gaps for each open conclusion, the premise each would test, and whether it could strengthen, weaken or reverse the conclusion, ranked by the number of conclusions that depend on it. If the record names no premise or direction, a fixed rule fills it in and the output says so. It never says what will be found. Gaps in similar words are shown as one, with every wording visible; two different documents could be joined by mistake.

**For a reviewer, one command each:**

| Command | Does |
|---|---|
| `vaidh doctor` | Python, data, key (present or not, never its value), local models, port and free quota, with a fix for each problem |
| `vaidh try CASE.json [--without TOOL] [--kill-at POINT] [--strategy S]` | Runs an unseen case and says what happened and why it stopped. `--dry-run` needs no key |
| `vaidh replay RUN` | Re-scores a submitted run without a key and checks the audit chain |
| `vaidh state RUN --at EVENT` | The matter as it stood at any event |
| `vaidh fuzz --n 500 --seed 7` | Random histories against the trusted core, without quota |
| `vaidh crash-matrix` | Kills a real worker at every point |
| `vaidh golden check` | Checks the labels themselves |

**Break it** (`POST /api/runs/{run}/break`) works on a copy. The original is opened read-only, the copy is marked, and only a marked copy can be broken. The stand-in model is the default. Its four faults are a killed worker, a tool that is off, a changed document and a message that is delivered twice.

## 13. Repository

```
agent.py  baseline.py            common benchmark adapters
src/vaidh/
  core/        models db graph scope authority text prompts config version guard catalogue deliverables
  supervisor/  engine living story run gateway writegate process proctree faults quota recorder
               workspace commitments windows triage inquiry investigation coverage statements view forget audit
  worker/      main client planner single_agent context toolbox llm schemas inquiry_schemas answers
  strategies/  orchestration investigation workflow
  tools/       documents memory actions proposals reviews library citations
  research/    search models verify quotation host
  checks/      doctor trycase bundle history
  insight/     impact missing
  testing/     stand-in models and a small story of our own
  api.py api_models.py cli.py session.py sandbox.py crash.py fuzz.py adapter.py lessons.py
prompts/       instruction files
eval/          scoring, labels and the golden set (the only place that reads scoring files)
examples/      a case to try
web/           Next.js source; web/out is the built UI
results/       exported runs, scores and reports
tests/  docs/
```

The data folder sits in the repo root, is git-ignored, and is never written to.

## 14. Milestones

| ID | Scope | Gate |
|---|---|---|
| M1 | DB, scope, gateway, write gate, supervisor/worker, LLM client, traces, both adapters | 12/12 attempted, failures explained; crash test passes; no-leak tests pass |
| M2 | Story runner E01-E16, dependency graph, temporal rows, memory strategies, FastAPI and event stream | Story completes; one effect after the crash; Meera and Farah get no restricted text |
| UI-1 | Next.js shell, Ask, Approvals, Live run (parallel session after the M2 API contract is fixed) | Works on recorded runs with no LLM calls |
| M3 | Retrieval, reranker, NLI check, 8 units, 3 investigation strategies, R01/R02 scoring | Every published quote verifies; unresolved citations reported |
| M4 | 3 workflow strategies, observation windows, crash matrix | Each strategy recovers with one effect |
| UI-2 | Workspace, Investigation board, Time travel, Break it, Experiments | Playwright smoke test passes on the static build |
| M5 | Optimiser, evaluators, ablation, reduced budget, all final runs | `results.csv` complete |
| M6 | README, AI-use disclosure, limitations, optional Dockerfile | Fresh clone runs from the README |

**Checkpoint Fri 25 Dec, 20:00.** If M4 is not done, freeze the UI where it is. Cut order: Dockerfile, Time travel, Investigation board, E-D, the second story pass. Never cut: the six comparisons, the 36 runs, restart tests, honest reporting.

## 15. Risks

| Risk | Response |
|---|---|
| Daily LLM quota runs out | Spread runs over Thu-Sat; build on replay; the judge uses a separate model |
| Free model fails some cases | Report it. The code gates still hold, and negative findings earn credit |
| Overfitting the 12 public cases | No case-specific prompts; frozen stress cases; reviewers use unseen inputs |
| Claude Code usage runs out | Core milestones come first; UI sessions use the cheaper model and stop if the weekly bar passes 85% |
| Local models too slow on this CPU | Time them on day 1; cap at 20 passages; switch off if a query takes over 20 s |
| Laptop offline on the trip | M1 and M2 finished before leaving; write code and tests against replay |
| Free-tier prompts may be used by Google | Only the supplied fictional and public data is sent |

## 16. Assumptions
- A document's authority comes from its `kind`; the brief does not define a ranking.
- For approved writes, an unreviewed newer court document is treated as material until reviewed.
- Times are IST and follow the fixture clock, never the real date.
