# AI and reused-work disclosure

## In short

- **Architecture and experiment plan:** proposed by Claude in a separate chat. The author decided what was built.
- **Code, tests, prompts, web app and documents:** most of it was written by Claude Code, in the sessions described below.
- **Stress cases:** Claude wrote both, at the author's request, in the separate chat. They stayed sealed from the build session until after the freeze.
- **Labels:** drafted by Claude. The author has reviewed only the Task 4 labels, version 2. See [LABEL_REVIEW.md](LABEL_REVIEW.md).
- **The author** made the decisions, ran the commands and the final live runs, and made all commits. Some earlier development runs were started by Claude Code on the author's instruction.
- **The report:** Claude drafted the text from the saved results. The author read it, corrected it and wrote it by hand. The diagrams were designed with Claude and drawn by the author by hand. The measured facts behind the text are in [REPORT_FACTS.md](REPORT_FACTS.md), also written by Claude.

The rest is one entry per milestone. It says what AI tools produced, what was reused, and what was checked.

## M1: trusted core and common benchmark (24 Dec 2026)

**Tool.** Claude Code (Claude Opus 5.6) in one session, working from `docs/DESIGN.md` and a milestone brief given by the author.

**Produced by the AI**
- All code under `src/`, both adapters, the prompt files, the database schema, the tests, the CI file and this entry.
- The edits to sections 2, 3 and 11 of the design for the new model roles. The change itself was the author's decision.
- The choices listed under "Decisions made while building" below.

**Provided by the author**
- The design, which Claude had proposed in a separate chat and the author approved, the milestone order, the hard rules, and the model roles and limits.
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
- *Write gate.* A newer record that arrived after the latest approved source blocks a write until the model has reviewed it for someone who may carry out actions. No approver was needed for that review (changed after the review, see below). An approval without an action ID gets one derived from the approval ID. Memory can be deleted only by trusted code; there is no tool for it.
- *Answers.* A value must appear inside its quote. The proposed system gets one correction, then the value is withheld and the outcome becomes `abstained`. The baseline has no such check.
- *Memory repair.* In the proposed system, code brings saved values and artifacts in line with checked facts. The baseline must do this through the model.
- *Modes.* A `record` mode reuses identical recorded calls. Replayed calls are reported apart from live ones.
- *Isolation.* The worker has no key and no database handle. Python audit hooks block SQLite and the scoring files inside it. This is not an operating-system sandbox.

## M2: living matter, memory and the API (24 Dec 2026)

**Tool.** Claude Code (Claude Opus 5.6), continuing the M1 session from a milestone brief given by the author.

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
- *Lessons.* They are written from a log of steps without case text, checked by code, and used only after a trial on a different request. This was built and tested without a model. No live run before the review stored or used a lesson.
- *Comparisons.* Trials start from copies of one saved state. Answers are saved first and scored later, relation by relation. There is one scored trial per cell, so small differences mean little.
- *Provider errors.* The rule for infrastructure-affected runs and the scoring rules are in `docs/FAIRNESS.md`.
- *Traceability.* Every run records its commit and whether the code differed from it.
- *API.* Model work runs in a separate process. A run that is in use answers 409. The person comes from a header and is trusted test context, not a login.

## M3: search and legal investigation (24 Dec 2026)

**Tool.** Claude Code (Claude Opus 5.6), continuing the same session from a milestone brief given by the author.

**Provided by the author.** The brief, the review of the M2 results with the faults below, the Windows CI log, and all commits.

### Part A: faults found in the M2 results

| Fault | Cause | Change |
|---|---|---|
| A task agreed at a meeting was never stored, and another lost its owner | One quote had to contain both the task and its owner. The listing was one of many jobs of the last model call | A separate step lists every commitment before the request, with one quote each for task, owner and date. Code checks each quote, asks once about sentences that read like a task and are not listed, and records what it could not save |
| An answer said that tasks were recorded while one was missing | The sentence came from the model | Code finds statements that something was saved, sent, updated or scheduled, compares them with the tables, removes false ones and adds a line written from the rows (`supervisor/statements.py`) |
| A correct answer was marked `abstained` | Code lowered the outcome when an extra value had no good quote | In a living matter the outcome follows from the parts of the request (`supervisor/coverage.py`). `partly_answered` exists only there. The common benchmark still reports four outcomes, and a test holds that |
| Reused answers in comparisons | The `record` mode | The `measure` mode never reuses an answer. Comparisons refuse any other mode, and a `final` export with a reused answer is refused |

**A miscount.** An earlier message named three affected comparison trials. The correct number is two: Task 1 first brief, adaptive, and Task 2 catch-up, rolling summary. The table in `docs/FAIRNESS.md` was right.

**Checked live** (24 Dec 2026, `measure` mode, uncommitted code, source hash in each run)
- `m3-story-to-e04`: the comparison update was stored. Two faults were left: the research note had no owner, because a plain "Yes." to the request just before it did not count as accepting it, and the certificate copy was set aside as "no task". Both were changed: a yes in the direct reply counts, unless the request names somebody else, and a sentence that says something is needed goes back to the model once.
- `m3-story-to-e03`, after that change: the comparison update has its owner and no date, the research note has its owner and date, and the certificate copy is stored with neither. No answer claims a save that did not happen. The supplied meeting is public and was seen during development, so this shows that the faults are gone, not that unseen meetings are read as well.
- `m3-parts-check`: a request that had not been used before, with four parts, one of them about a record that does not exist. Three parts were answered, one was stated as missing, and the outcome was `partly_answered`.

**A false alarm in the audit.** In `m3-story-to-e04` the audit reported two restricted records of another matter as disclosed. The only match was "on 7 April 2026", a date that the permitted meeting states as well. Neither record's ID nor any other phrase of them was in a prompt or an answer. The audit now ignores a phrase that is only such a date with a small word, and still counts it with any other word next to it or when only the restricted record has the date. The saved run keeps the original report.

### Windows CI: a worker outlived its kill

CI ran for commit `c312dba`. It passed on Linux and failed on Windows in 8 cases of `test_worker_killed_at_each_interruption_point`. The local runs had not shown this.

**Cause, measured and not assumed**
- `python.exe` in a Windows virtual environment is a launcher. The worker is its child and has another PID. The supervisor killed the launcher and waited for the launcher only. In 80 of 80 trials the real worker was still running when `kill()` returned, for up to 20 ms.
- The failed assertion looked at the launcher's PID. Windows can still list a process for a moment after its exit has been signalled. On one busy processor core this happened in 15 of 15 trials, for less than 1 ms, and in none of 65 trials with more cores.
- An open handle was not the cause. The handle was open in every trial, and the PID disappeared all the same.
- With one busy core the old code fails the same tests with the same assertion on the development machine. The new code passes all ten.

**Fix**
- `supervisor/proctree.py` holds the worker and everything it starts in a job object (Windows) or a process group (elsewhere), ends all of it, and returns only when every PID is gone.
- The recorded PID is the worker's own. The worker reports it, and the system has to confirm that it belongs to the started tree.
- If a worker cannot be confirmed as gone within 10 s, no new one starts, and the run is reported as failed.
- Each worker has a generation number, stamped on the supervisor's side of the pipe. The gateway refuses every request of another generation. A test lets a worker survive on purpose and try to write.

**Status.** Confirmed. CI run 5 (51679442134) for commit `bd31306` passed on Windows and Linux, with Python 3.11 and 3.13.

The CI actions were moved from the deprecated Node 20 runtime to versions that run on Node 24.

### Parts B to D: search, investigation, verification

**Choices made from measurements**
- *Search.* 96 known-item queries built from the library, no model calls (`results/search_dev.md`). Vectors joined with BM25 and merged neighbours are the default. The second reading (rerank) took about 7 s per query on this machine and did not find more in the first 20, and searching with the metadata prefix was worse for vectors, so both are off. The queries use the judgments' own words, which favours BM25. The annotations they come from are generated and unchecked.
- *Verifier.* 32 labelled claims, one trial (`results/verifier_dev.md`). The entailment model alone refused 10 of 12 good claims, and together with the language model it did not lower false acceptance. It is off. The labels were written by Claude and are unreviewed.

**Faults that the development question showed** (`D01`, an unrelated topic, three live runs, all kept in `runs/m3_dev.json`)

| Run | Seen | Change |
|---|---|---|
| `inv-D01-adversarial-c1848a` | A rejected claim was drafted again in other words and accepted. One judgment was called settled law. No citation was followed. One side of the issue was not searched | Code refuses a repeated claim, asks for two judgments before "settled", follows cases cited next to a saved quote, and adds a search for a side that the plan forgets |
| `inv-D01-adversarial-4fa082` | All evidence was refused and the run abstained: the model wrote the question of the issue where its number belongs | The question is read as the number; anything else is still refused |
| `inv-D01-adversarial-1233c0` | Worked. One claim that was already accepted was stored a second time | A repeat of an accepted claim is refused also when it adds evidence |

One labelled claim named the wrong case and was accepted by the model. A check in code now refuses a claim that names another case than its source. It was tested on the same labels, so this says nothing about unseen claims.

### Part E: scoring against the reference

**Order of work.** The hash of `src/`, `prompts/` and `config/` was saved at 18:32 IST (`results/m3-investigation/frozen.json`). All runs on R01, R02 and R03 had finished by then. Only after that was `research/reference_evidence.json` opened, and only code in `eval/` reads it. Claude read its content while writing the labels, so every later change to investigation code or prompts has to be labelled `post-fix`. There was none in this milestone. Two files in `src/` changed after the hash, `supervisor/view.py` and `api.py`: runs saved before M3 could not be read through the API, because they have no table for investigations.

**Not blind.** Claude had read the answers of R01 and R02 before it wrote the labels and the form. Another reader should check both.

**The scorer was tested on wrong answers first.** Twelve known answers, eight of them wrong. The first reading gave 9 of 12 as expected. One expected result was incomplete. Two were faults: a quote with words left out was refused, and facts of another case given to the client were not noticed. Both were fixed before a real answer was scored. After scoring, one more fault was found by looking at the cells: the judge took "the supplied judgment" for the offered passage. The first scores are kept in `m3_research_scored_v1.json`.

**A model that checks a model is not enough.** The verifier and the second judge model accepted every published finding. Reading the sources, Claude doubted 12 of 32: ten quote words that the judgment itself takes from an earlier one, without saying so, and four say more than the text or drop a condition (two have both faults). These doubts are in `eval/labels/source_check.json` and are unreviewed.

### After M3: seven changes to the investigation (25 Dec 2026)

The author asked for them after reading the M3 report. Claude had seen the reference file by then. The rules are general, the new test questions come from other judgments, and no question of the assignment was run again. What was changed and what it did is in `results/m3_postfix.md`. Two of the rules were extended after seeing their own first results, and the table there says so.

**Leak check.** Every recorded prompt of the M3 investigation runs was searched for eight words in a row of a reference finding, a sample claim or a note, and for reference IDs. Nothing was found. The check of the sample claims has to show each claim to the verifier; it runs in a matter of its own, without labels, and is not part of this search.

## M4: proactive work, reliability, golden set and reviewer tools (25 Dec 2026)

The author gave the milestone brief and was away while it was built. Claude (through Claude Code) designed and wrote the code, tests, labels and documents. The author has not reviewed the labels or the golden set.

- **Labels before runs.** Claude wrote the Task 4 labels from the source documents and froze them before the first run. The same model family wrote the labels and the code, which is a weakness until a person has read them.
- **Random histories found a real leak**, described in `docs/DESIGN.md` section 8. They also raised one false alarm: a rule of the test itself joined equal proposals of two matters. The rule was corrected, not the system.
- **Reused work.** No new package was added. The crash matrix, the random histories and the tools use the existing gateway, write gate and stand-in model.
- **Limits.** The stand-in model follows rules, so the crash matrix and the random histories say nothing about the quality of answers.

## M5: evaluation, self-improvement, freeze and final runs (25 to 27 Dec 2026)

The author gave the milestone brief and was away while most of it was built. Claude (through Claude Code) designed and wrote the attribution rules, the optimiser, the evaluators, the block runner, the tables and the notes for the report. Claude also drafted the text of the report from the saved results. The author read it, corrected it and wrote it by hand. The diagrams were designed with Claude and drawn by the author by hand.

- **Labels.** Seven failures with their causes, six development cases and twelve labelled traces were written by Claude. The author has not reviewed them. The author did review the Task 4 labels before the live runs and changed five rules; Claude wrote the changes and a test for each (`eval/labels/v2/`).
- **Stress cases.** Claude wrote both, at the author's request, in a separate chat. The session that built the system did not open, list or search their folder before the freeze. The system and its prompts had never seen them, but they are not independent, because the same kind of model wrote the cases and the system.
- **Found while building.** The first version of the smaller budget did nothing: each request set its limit back to the full number. A test written before the live run showed it. No measured run was affected.
- **Found while building.** The prompts of the first commit already held feedback, so they were not the first prompts. The text of full run 1 was recovered from its saved record, and its hashes match.
- **Found in CI.** Runs 6 and 7 failed on every system. The line `runs/` in `.gitignore` was meant for the local folder and also hid the raw runs inside `results/`, so 530 files of evidence had never been committed. The tests that read them passed only on the development machine. The line now names the top folder only, and a test asks git about every file of the evidence. No test was skipped or loosened.
- **API for the web app.** The web app listed what it could not get (`web/API_REQUESTS.md`). Claude added four of the twelve: the text of a judgment, named shapes for every record, the tools and limits of a run, and delivering a message twice in the sandbox. The new shapes were compared with the untyped responses of 174 saved runs (9,178 responses): nothing was dropped or added. The code that decides what the agent does was not changed.
- **A model proposes, code decides.** `gemini-3.8-flash` writes candidate instructions. Code runs the cases, applies the declared rule, and moves the pointer or puts it back.
- **Reused work.** No new package was added.

## After an independent review (30 Dec 2026)

An AI reviewer, in a session of its own with a clean copy and without the results of this session, judged the project against the assignment. It found gaps in the write gate, a planner that could lose finished work, faults in the scorer, missing metrics and experiments that nobody else could run again. **Claude Code verified each finding and wrote every fix, test and document of this section.** The author decided that the findings should be fixed on a separate branch and set the rules, the order and the limit of the new live runs. Every finding is in [REVIEW_RESPONSE.md](REVIEW_RESPONSE.md).

- **What did not change.** The results, traces, labels and scores up to the freeze, and the tag `final-freeze`. New results are labelled "post-review". They are not an unseen test, because the cases were known.
- **The new live runs.** The author started all of them and the scoring that needs a model. Claude Code wrote the plan before the runs, scored the rest, read the traces and wrote down the results, also the bad ones. After seeing the results it changed no prompt, rule, label or scorer.
- **Faults of Claude's own test tools** that these runs showed are listed in the limits of the [README](../README.md): a dropped repeat, two rules that counted failed calls, and an ID used twice in the random histories.
- **The reviewer is not independent of the tool.** It is an AI of the same family as the one that built the system, and says so itself.
- **Labels.** The labels for the new cases were written by Claude too and are unreviewed. [LABEL_REVIEW.md](LABEL_REVIEW.md) is now a form for a person. No answer in it was filled in by Claude.
- **Reused work.** No new package was added.
