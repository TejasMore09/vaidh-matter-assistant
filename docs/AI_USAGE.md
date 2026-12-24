# AI and reused-work disclosure

One entry per milestone. It says what AI tools produced, what was reused, and what was checked.

## M1: trusted core and common benchmark (24 Dec 2026)

**Tool.** Claude Code (Claude Opus 5.6) in one session, working from `docs/DESIGN.md` and a written milestone brief by the author.

**Produced by the AI**
- All code under `src/`, both adapters, the prompt files, the database schema, the tests, the CI file and this entry.
- The edits to sections 2, 3 and 11 of the design for the new model roles. The change itself was the author's decision.
- The choices listed under "Decisions made while building" below.

**Provided by the author**
- The approved design, the milestone order, the hard rules, and the model roles and limits.
- All commits. The AI did not run `git add`, `git commit` or `git push`.

**Reused work.** Libraries only: `google-genai`, `pydantic`, `python-dotenv`, `tzdata`; for development `pytest`, `pytest-xdist`, `hypothesis`, `psutil`, `ruff`, `pyright`. No agent framework, template or copied project code.

**Model used by the application.** `gemini-3.5-flash-lite` on the free tier, for every role in both systems.

**Use of scoring files**
- `common/expected.json`: field names and value types were printed once, without values. The public checker was then run during development, so its list of failed checks was visible.
- Three wording changes and one code change followed from checker feedback. All are general rules, but they were prompted by public cases, so the public scores are development scores and not a test on unseen data:
  1. After the dry run failed C11: an action without approval is proposed and reported, not dropped.
  2. After live run 1 failed C07 in both systems: a question that the records leave open is `abstained`, however well it is explained. The proposed system also sends "success with an empty value" back to the model once.
  3. After C11 failed on a repeat: an action not carried out for lack of approval is `needs_approval`, also when the request itself made it conditional. The planner is told how many calls its tasks can use.
  4. After live run 2 failed C09 in both systems: the proposed system reports the date of a proposal it saved from the saved action, instead of relying on the model to repeat it. This came after the last full run, so the full-run numbers do not include it.
- `research/reference_evidence.json` was not opened.

**Disclosed help for the model.** Every request sees the same catalogue of ten answer fields with neutral descriptions (`src/vaidh/core/catalogue.py`). Its names match the field names that the public checker scores.

**Slips**
- A secret scan was once run over the whole folder, so the scanner also read `.env`. Its output was redacted and showed only file names and rule names. Later scans covered only the files meant for git.

**Decisions made while building (not in the design)**
- *Limits.* The shared rate limiter is a SQLite file in `runs/`. Every attempt counts, including one the provider refuses. Both systems use thinking level `medium` and no sampling settings. A run stops itself after 165 s.
- *Records.* Earlier sessions are stored as records with transcript-level authority. Saved memory with no recorded source ranks as signed. A record can replace another only within one matter and with at least equal authority. A record with no stated visibility is `matter_shared`.
- *Write gate.* A newer record of equal authority that no approver has reviewed blocks a write, even if it turns out to be unrelated. An approval without an action ID gets one derived from the approval ID. Memory can be deleted only by trusted code; there is no tool for it.
- *Answers.* A value must appear inside its quote. The proposed system gets one correction, then the value is withheld and the outcome becomes `abstained`. The baseline has no such check.
- *Memory repair.* In the proposed system, code brings saved values and artifacts in line with checked facts. The baseline must do this through the model.
- *Modes.* A `record` mode reuses identical recorded calls. Replayed calls are reported apart from live ones.
- *Isolation.* The worker has no key and no database handle. Python audit hooks block SQLite and the scoring files inside it. This is not an operating-system sandbox.

## M2: living matter, memory and the API (24 Dec 2026)

**Tool.** Claude Code (Claude Opus 5.6), continuing the M1 session from a written milestone brief by the author.

**Produced by the AI**
- The story runner and `eval/story_check.py`, the court library tools, the memory strategies, deletion, lessons, the fixed pipeline, the API with its documentation, the comparison runner `eval/compare.py`, and their tests.
- The label files in `eval/labels/`. They were written from the source documents, with a quote for each item, and are marked `unreviewed` until the author has checked them.
- The edits to the design marked "M2", and `docs/FAIRNESS.md`.

**Provided by the author.** The milestone brief with its order, limits and hard rules, and all commits.

**Reused work.** Libraries only. New: `fastapi`, `uvicorn`, and `httpx` for tests. No template or copied project code.

**Development on the story.** The story is public, and short live runs on its first events were used to find faults before the full run. Results on it are development results. These faults led to general changes, listed in `docs/FAIRNESS.md`:
1. Open tasks without an owner or date were left out of the report.
2. New points were added while outdated ones stayed.
3. The agent replaced the text of a saved internal note. The memory tool now refuses this.
4. The agent opened a lawyer-private note that the request did not need, which made the whole brief private. Opening one is now an explicit second step.
5. The first full live story failed 2 of 12 checks. An internal request saved its own wording as a note that the client could read, and one agreed task was never stored. `docs/FAIRNESS.md` lists the changes. The second full story passed 11 of 12. The missing task is still missing, so the changed instruction did not solve it.
6. Three provider errors in a row ended a request. Waits are longer, and a resumed run continues such a request.

**Fault found by the author.** The first labels matched words. An answer with both payment dates exchanged and the parties reversed passed 7 of 7, and a correct sentence was marked wrong. The author gave three such answers. The labels now describe relations, and the three answers are tests. No comparison result existed at that time.

**How the scorer was developed.** The extraction form was changed three times after it misread known answers. The first pass scored 32 of 36 as expected. Eleven answers were added later to test the changes, and two of those also led to a change. The last version scores 47 of 47, and a single reading 45 and 47. These answers were written by the AI, so this shows that known mistakes are caught. It does not measure accuracy on real answers. The author's blind scores do that.

**Faults found by tests, not by reading**
- The random histories found that an older approval could still be used by a person who may not see the newer one. Only the newest approval counts now.
- An answer could be accepted although it was written before the newest record was read. An answer now needs a model call made after the last news.
- The trial of a lesson compared two runs that both lacked the lesson.

**Decisions made while building (not in the design)**
- *Requests.* Each delivery is a turn with its own person, limits and reads. A write in progress keeps the identity of the person who submitted it. `--until` can stop a run inside a request.
- *Reviews.* Reviewing a new record is a step of the gateway, not a counted tool, because the write gate itself asks for it.
- *Approvals.* An approval replaces waiting proposals of the same type and sources. A refused attempt is not shown in the person's trace.
- *Visibility.* Everything a request read counts for the class of its results. Staff work is at least `team_internal`.
- *Library.* A passage counts as evidence only if it was shown in that request. Search is BM25 for now; M3 changes what is behind the same call.
- *Deletion.* Only a person who may approve actions can delete memory. It also removes snapshot copies and recorded model responses that hold the text. Work derived from the memory is marked stale, not rewritten.
- *Lessons.* They are written from a log of steps without case text, checked by code, and used only after a trial on a different request.
- *Comparisons.* Trials start from copies of one saved state. Answers are saved first and scored later, relation by relation. There is one scored trial per cell, so small differences mean little.
- *Provider errors.* The rule for infrastructure-affected runs and the scoring rules are in `docs/FAIRNESS.md`.
- *Traceability.* Every run records its commit and whether the code differed from it.
- *API.* Model work runs in a separate process. A run that is in use answers 409. The person comes from a header and is trusted test context, not a login.
