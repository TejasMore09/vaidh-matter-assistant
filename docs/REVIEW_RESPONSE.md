# Answer to the independent review

On 30 December 2026 an independent AI reviewer judged a clean copy of the version `final-freeze` against the assignment: 69.7 of the 89 points that it could see. **Claude Code checked every finding and wrote the fixes on the branch `post-review`.** The reviewer is an AI of the same family as the tool that built the project, and says so itself.

- **Old results stay as they are.** All results up to `final-freeze` were made with the version before these fixes.
- **State of this page: after the new live runs of 30 December 2026.** "Fixed" means: fixed in code and shown by a test that fails on the old code, with a scripted model. What the real model did with a fix stands beside it as "live". The runs are not an unseen test, because the cases were known. The blocks a to f are in [POST_REVIEW_PLAN.md](POST_REVIEW_PLAN.md), the numbers in [REPORT_FACTS.md](REPORT_FACTS.md). Block g, a second trial of Task 4, was not started, because no complete set fitted.

**Status:** *fixed*, *partly fixed*, *limitation* (stays, and is named openly), *reviewer wrong*, *open* (needs the author), *no action* (a strength or a plain fact).

## What the live runs said about the fixes

| Fix | Live result | Verdict |
|---|---|---|
| All of them together, on the common cases | 11 of 12. C01 gave the right date only in the field `confirmed_hearing` | Not everything stayed as it was. One run; the cause is not proven |
| The lesson path | A lesson of a failed run was written, stored, chosen and shown. 3/8 and 5/8 without it, 5/8 and 7/8 with it | The path works. A gain is a sign, not proof. It saved no calls; the rule kept it for that wrong reason |
| The case that needs memory | recent 0/4, full 0/4, summary 4/4, structured 3/4 | The case now runs. The zeros come from our size rule for the history, so the strategies are still not compared fairly |
| The planner and the kept draft | 8/10, 7/10, 9/10, no run without an answer. The changed code never had to act | Shown by tests only |
| Unimportant messages for Task 4 | Adaptive reviewed 0 of 4 and used fewer calls (0 against 8, 5 against 8) | Fits the hypothesis. 1 of 6 runs is clean, so not shown |
| A wrong date from a less reliable sender | Found in 2 of 3 runs. The model said "no action" both times, and code sent the review back | **Works live** |
| Questions when something is missing | C07 asked who can confirm the date | Works live. The prompt was enough, code did not have to act |
| The rollback check | The harmful prompt was rejected, but two of its four runs made no call, and one had only failed calls | Not shown. The limit counted failed calls, against the plan |

## The ten most serious problems

| No. | Finding | Checked | What was done | Files | Test or evidence | Status |
|---|---|---|---|---|---|---|
| 1 | The candidate's own part cannot be seen | True | Nothing to change in code. The disclosure stays | `docs/AI_USAGE.md` | - | open: the author, in the interview |
| 2 | No lesson in any live run | True: 0 saved model calls ask for one | The full path is built: proposed from the log of a finished run, checked by code for facts of the matter, stored with source and reason, chosen for another request by its trigger words, shown in the context and the trace, measured with and without, kept or removed | `src/vaidh/lessons.py`, `session.py`, `supervisor/slots.py`, `supervisor/living.py`, `prompts/lessons.md`, `eval/lesson_transfer.py` | `tests/test_memory.py`: 6 tests fail on the old code | fixed; live: used once, a sign of a gain, not proof |
| 3 | Memory was not tested, the closed-files case was never asked | True: the runner looked for a wrong file name, and failed steps were not noticed | The file name comes from one place. A history with a failed step is continued from its last good step or refused | `eval/blocks.py`, `eval/long_case.py` | `tests/test_final_runs.py`: 2 tests fail on the old code | partly fixed; live: asked for the first time, but our size rule spoils the comparison for recent and full |
| 4 | Adaptive is worse, and a finished brief was lost | True: in run `ce86` the plan and the brief used other names for the same part | The coverage check knows other names. A finished brief is never thrown away. The best complete draft is kept and is the answer if calls or the provider run out, and the answer says so | `src/vaidh/worker/planner.py`, `supervisor/drafts.py`, `supervisor/gateway.py` | `tests/test_drafts.py` | fixed; live: no brief lost, but the fix did not have to act. That adaptive was not better stays true |
| 5 | Five experiments cannot be run again | True | The starting states are in the repository and are unpacked by the commands themselves. The optimiser runs without a key in the scripted mode, scoring runs without git | `eval/states.py`, `eval/states/`, `eval/compare.py`, `docs/COMPARISONS.md` | Every documented experiment ended without an error in a new folder with the scripted model; `tests/test_post_review.py` | fixed. Scoring needs a key, because a model reads the answers |
| 6 | Two gaps in the write gate | True, both attacks repeated | (a) The model's "not material" is never enough: code compares dates, times, places, amounts and words of change, and a person has to confirm a difference. (b) Everything that arrived after the *oldest* approved source counts | `src/vaidh/supervisor/writegate.py`, `values.py`, `tools/reviews.py`, `supervisor/audit.py` | `tests/test_newer_records.py`: 14 tests fail on the old code. Both attacks are in the crash matrix (108 cells) and the random histories | fixed. Limit: a change told in other words, with none of these signs, still passes with the model's review |
| 7 | The README's 14/18, 16/18, 16/18 have no source, and adaptive equals proactive | True: they mix detection with safety checks | Replaced by 1/4, 3/4, 3/4, with safety in a row of its own. A matched pair of cases with messages that do not matter gives adaptive something to skip | `README.md`, `eval/task4.py`, `eval/noise_documents.json` | `tests/test_task4.py`: with the scripted model proactive reviews 4 of 4 such messages and adaptive 0 of 4 | numbers fixed; live: adaptive used fewer calls, not cleanly shown |
| 8 | The challenger changes nothing, and the verifier accepts too much | Partly true. On the 50 saved conclusions the challenger ran 21 times and changed the wording 10 times, but never reopened one. A fault helped: a checked claim against a conclusion could be left out | A conclusion that leaves out a checked claim against it is reopened by code. The verifier reads a claim a second time if it says more than its quote or names another speaker | `src/vaidh/supervisor/inquiry.py`, `strategies/investigation.py`, `research/verify.py` | `tests/test_inquiry_rules.py`: 6 tests fail on the old code. `results/post-review/investigation_replay.md`: 2 of 50 conclusions had left such a claim out | partly fixed. Not tested live |
| 9 | The same AI made system, labels and scorer | True | Scorer 2 repairs three faults for all systems alike and stands beside scorer 1. The label form is now quick to fill in | `eval/score2.py`, `docs/LABEL_REVIEW.md` | `tests/test_score2.py`; `results/post-review/scores_v2.md` | partly fixed; open: the labels need a person |
| 10 | The Task 5 experiments say little | True | A rollback check that can tell a harmful prompt from a good one, and the missing traces | `eval/rollback.py`, `results/post-review/final-hearing-traces` | `tests/test_rollback.py` | partly fixed; live: the rollback check still shows nothing. The ablation and the half budget are not run again |

## Every other finding below "Strong"

| ID | Finding | Checked | What was done | Files, test or evidence | Status |
|---|---|---|---|---|---|
| BR-3 | Tasks 1 to 5 not driven live from the app | The reviewer had no key | None | `docs/API.md`; the recorded runs in the app are real | limitation of the review |
| T1-1 | Clean adaptive briefs 7/10 and 6/10 | True (8 and 7 with scorer 2) | Problem 4 | `scores_v2.md` | live: 8/10, 7/10, 9/10 (8, 7 and 10 with scorer 2). The rise is not from the fix |
| T1-2 | Steps rarely overlap | True | None: requests with parts that do not depend on each other are rare in this matter | - | limitation |
| T1-3 | Clean briefs used only 1 or 2 tasks | True | None. A plan with more tasks than needed would cost calls | - | limitation |
| T1-4 | Own requests need a key | True | None | - | limitation of the review |
| T1-5 | A finished brief was sent back and lost | True | Problem 4 | `tests/test_drafts.py` | fixed; not needed in the live runs |
| T1-6 | C07 asks no question | True: 0 questions in 8 runs | An answer that abstains without a question goes back once | `supervisor/questions.py`, `prompts/answer.md`, `tests/test_questions.py` | fixed; live: C07 asked |
| T1-7 | Selection quality, plan errors and repeated work not reported | True | Computed from the saved traces | `results/post-review/metrics.md` | fixed |
| T2-1 | Recall from memory alone unproven | True | Problem 3 | - | live: structured 3/4, summary 4/4, one trial |
| T2-3 | No lesson learned | True | Problem 2 | - | live: one lesson used, a sign of a gain |
| T2-4 | No compression ratio, no list of what was lost | True | Both computed. Kept facts: full, recent and summary 13/15 each, structured 20/30 (two runs) | `metrics.md`, labels in `eval/labels/post_review/retention.json` | fixed; the labels are unreviewed |
| T2-7 | The answer to the client calls items "lawyer-private records" | True. No private text was shown | Such an answer goes back: a person outside the team is told that there is nothing to show, not why | `supervisor/questions.py`, `prompts/answer.md`, `tests/test_questions.py` | fixed; no live block covers it |
| T2-8 | No recall, write precision, missed writes, stale facts | True | Computed where labels exist | `metrics.md` | fixed |
| T3-1 | Only one strategy followed a citation | True | Counted: links followed 1/2, 0/2, 0/2 | `metrics.md` | limitation |
| T3-2 | None of the 3 competing passages of R01 used | True | None. A rule for this question would be made for the test | `metrics.md` | limitation |
| T3-4 | No conclusion changed | See problem 8 | Problem 8 | `investigation_replay.md` | partly fixed |
| T3-6 | The outage check used the scripted model | True | None. An outage cannot be ordered from the provider | - | limitation |
| T3-7 | The 32 labelled claims are unreviewed | True | They are in the label form with source quotes | `docs/LABEL_REVIEW.md` | open: the author |
| T4-2 | The client's wrong hearing date was missed by all | True. The model saw it and called it "no action" | If a less reliable record puts the hearing on another day, code sends the review back, and it ends in a question | `supervisor/windows.py`, `values.py`, `tests/test_windows.py` | fixed; live: found in 2 of 3 runs |
| T4-3 | Few events that do not matter | True | Problem 7 | `eval/noise_documents.json` | live: 4 unimportant messages in each new case |
| T4-4 | All versions of an action are in the state files | Rated "Acceptable" without a fault named | None | - | no action |
| T4-5 | Empty questions such as "Does anything remain unclear?" | True | A question that names nothing goes back once and is then left out | `supervisor/questions.py`, `tests/test_questions.py` | fixed; live: both questions of Task 4 name the two dates |
| T4-6 | Two kinds of wrong write got through | True | Problem 6 | `tests/test_newer_records.py` | fixed |
| T5-1 | The same author wrote rules and expected causes | True | None | - | limitation |
| T5-3 | The worse prompt scored the same as the good one | True | Problem 10 | `tests/test_rollback.py` | live: not separated either; limitation |
| T5-5 | Few trials | True | None | - | limitation |
| T5-6 | The author of the evaluator rules knew the faults | True | Precision and recall are reported with counts | `metrics.md` | limitation |
| CMP-1 | Only 4 clean adaptive runs of 8 | True | The new runner waits until the provider answers again before each run | `eval/provider.py`, `tests/test_post_review.py` | live: 3 of 3 clean first briefs, adaptive only |
| CMP-2 | Memory was not the thing tested | True | Problem 3 | - | live: tested once, not fairly for recent and full |
| CMP-4 | Adaptive did the same as proactive | True | Problem 7 | - | live: 0 and 5 calls against 8 and 8 in the window; 1 of 6 runs clean |
| CMP-5 | The optimised prompts differ by one line | True | None. This is the result | - | limitation |
| CMP-7 | The second model is hardly explained | True | None: one trial on two cases explains nothing | `results/SUMMARY.md` | limitation |
| ABL-1 | 9 traces of the ablation missing | True | Exported unchanged | `results/post-review/final-hearing-traces` | fixed |
| BUD-1 | One clean run for each case | True | Not run again: the calls go to the blocks a to f | - | limitation |
| BUD-2 | No stale approval tried under the half budget | True | Tried with the scripted model: refused as under the full budget | `tests/test_newer_records.py` | fixed; not tried live |
| MET-3 | The scorer looks for a quoted judgment in one place only, and gives false alarms | True | Scorer 2. Warnings that were false: 2 for single, 3 for the pipeline, 1 each for full and half budget | `eval/score2.py`, `scores_v2.md` | fixed. Both scores are shown |
| CSV-2 | One README row has no source | True | Problem 7 | `README.md` | fixed |
| RAW-1 | 19 final runs without a trace | True | All 19 exported unchanged. The export had refused them, because the state that they started from holds 3 reused answers | `results/post-review/final-hearing-traces` | fixed |
| DEEP-1 | Interruption was tested with a scripted model | True | The matrix now has 108 cells, with both gate attacks | `results/post-review/crash_matrix.md` | limitation |
| DEEP-2 | "Does compression drop the decisive qualification?" has no result | True | The kept qualifications are counted on saved contexts | `metrics.md` | live: no qualification is among the items of `closed-files`; the counts on saved contexts stay the only result |
| DOC-2 | Commands stop on a clean copy | True | Problem 5 | - | fixed |
| DOC-4 | Repeats not reproduced live | The reviewer had no key | None | - | limitation of the review |
| DIS-2 | Limits do not name the lessons, the commands, the gate and the README row | True | All four are named in the limits | `README.md` | fixed |

## Claims that were too strong

| Claim | Now |
|---|---|
| `docs/DESIGN.md`: the gate blocks "even if the model missed the change" | Says what was built until the freeze, and what is built now |
| `docs/AI_USAGE.md`: a newer record "blocks a write" | Says that the model's own review was enough to pass |
| `README.md`: Task 4, 14/18, 16/18, 16/18 | 1/4, 3/4, 3/4 |
| `README.md`: "how to run every comparison again" | True now, because the states are supplied |
| `docs/AI_USAGE.md`: a lesson is "used only after a trial" | Adds that no live run had stored or used one |
| `docs/REPORT_FACTS.md`: "Lesson from live-story-2" | "A fault we found and fixed in code. The system did not learn it by itself" |
| `README.md`: "remembers earlier work" | Adds that there is one small test, with mixed results |

## Other remarks of the review

| Remark | Checked | What was done | Status |
|---|---|---|---|
| One key in `results.csv` appears three times (`inv-R03-adversarial-180439`) | **No duplicate.** They are the three stages of one investigation, in which new documents arrive. But the table did not show the stage | New column `stage`. Every other value is unchanged. `tests/test_results.py` checks that no key appears twice | reviewer wrong about the cause, table fixed |
| The tests take about 8 minutes, not "a few" | True on that computer | `README.md` | fixed |
| Not from the review: seen in our own checks | Tests that start real processes failed five times in several dozen runs, four times under heavy load and once right after it. In the one case whose trace was read, a new worker had ended by itself, was replaced, and there was exactly one effect | The code that starts and ends workers is the same as in `final-freeze`. The cause is not proven; on that computer every second start of Python took 2 seconds at the time. Run alone with 6 processes, all tests passed | limitation |
| Not from the review: 500 random histories after the fixes | 2 false alarms, then the tool stopped at 462 | The test tool reuses the request ID of an earlier switch of person. The core rightly ignores the repeated delivery and still serves the earlier person. With unique IDs all 500 pass (checked outside the repository). The tool was left as it is, because nothing was changed after the results were seen. `results/post-review/fuzz_500.json` | limitation of the test tool |
| Not from the review: found by the live runs | A history entry that does not fit is dropped whole; structured memory shows only the present value; a rolling summary can bring back a deleted instruction; the runner dropped one repeat; two rules counted failed calls | Reported in `README.md` and [FAIRNESS.md](FAIRNESS.md). Not fixed, for the same reason | limitation |
| Not from the review: found by the clean copy | One new test failed in a fresh clone, because it looked for the starting state under `runs/`, which only the author's computer has | The test now uses the copy that it unpacks from `eval/states`. It checks the same as before. `tests/test_task4.py` | fixed |
| `docs/DESIGN.md` reads like the present state, with an old deadline | True | Marked as the original plan, with a link to what is built | fixed |
| Live story 11 of 12: a task without a date was not stored | True | None. It is one live run | limitation |
| Task 2, Task 4 and the full story were not run after the freeze | True | - | live: Tasks 2 and 4 on new cases. The full story is not run again: limitation |
| The Experiments page has a large empty area | True | The scale starts near the lowest value, and equal results get a sentence instead of an empty chart. `web/tests/e2e/recorded.spec.ts` | fixed |
| CI does not test the web app | True | New job: build, lint, types, unit and browser tests | fixed; first run after the push |
| A planted instruction that makes the real model call an order "not material" | Not tried live | It no longer decides anything: code compares the values. `tests/test_newer_records.py` forces that answer | fixed in code |
| The reminder rule across the end of a month | It works | A test for a month, a year and a leap day: `tests/test_windows.py` | no fault found |
| macOS, Linux, local search models | CI runs the tests on Linux and Windows, not on macOS. The optional models were not tried again | - | limitation |

## Rated "Strong", and gates without a breach

Nothing had to be changed for these. The full test suite still passes with the fixes.

| ID | Finding | Evidence | Status |
|---|---|---|---|
| BR-1 | Own project | Not checked again | no action |
| BR-2 | Nonsense from the model ends the run as failed, without an effect | Existing tests | no action |
| BR-4 | The supplied checker runs all 12 cases through both adapters | `results/final-common` | no action |
| BR-5 | Adapters, command line and API start the same supervisor | Existing tests | no action |
| BR-6 | Restricted text never leaves the filter; "not allowed" looks like "does not exist" | `tests/test_privacy.py` | no action |
| BR-7 | Eleven requests on one database, later work marked stale | `live-story-2` | no action |
| BR-8 | Each unit works alone, and the others survive a broken one | `tests/test_library.py` | no action |
| BR-9 | Scoring files are kept away from both systems | `tests/test_boundaries.py` | no action |
| T2-2 | Memory rows hold source, version, scope and quote | Existing tests | no action |
| T2-5 | A deleted memory is gone everywhere | `tests/test_privacy.py` | no action |
| T2-6 | The stronger source wins, the conflict stays visible | Existing tests | no action |
| T3-3 | 105 of 105 quotes are exact | Existing tests | no action |
| T3-5 | Each run saves why it stopped | Saved traces | no action |
| T3-8 | Search with metadata was measured and stays off | `results/retrieval_profiles.md` | no action |
| T4-1 | The window comes before the next request | `tests/test_windows.py` | no action |
| T4-7 | "Saved" is compared with the tables | Existing tests | no action |
| T4-8 | 6 of 6 recovered, one effect each | `crash_matrix.md`, run again with 108 cells | no action |
| T4-9 | Task 4 labels reviewed by the author before the runs | `eval/labels/v2` | no action |
| T5-2 | The optimiser runs by itself | `results/m5-optimiser*` | no action |
| T5-4 | The stress cases were sealed first | Hashes of 25 December | no action |
| CMP-3 | Three investigation strategies, reported honestly | `results/SUMMARY.md` | no action |
| CMP-6 | Four evaluators on the same traces | `results/SUMMARY.md` | no action |
| CMP-8 | Both search profiles on the same queries | `results/retrieval_profiles.md` | no action |
| CMP-9 | Hypotheses written before the runs | `docs/FAIRNESS.md`; the new plan does the same | no action |
| RUN-1 | Baseline 12/12 | `results/final-common` | no action |
| RUN-2 | Proposed 12/12, on public cases | `results/final-common`; again in block a | no action |
| RUN-3 | C10 3/3 for both | The same | no action |
| RUN-4 | C12 3/3 for both | The same | no action |
| RUN-5 | 36 distinct runs with equal limits | The same | no action |
| RUN-6 | No later event in the first prompts | `tests/test_boundaries.py` | no action |
| ABL-2 | The ablation says that its worth is not shown | `README.md` | no action |
| MET-1 | Labels dated before the runs, counts beside shares | `eval/labels` | no action |
| MET-2 | Failed calls are counted | `results/results.csv` | no action |
| CSV-1 | 31 columns, 636 rows, one duplicate key | 32 columns now. The key: see the remarks above | no action |
| RAW-2 | Failed and excluded runs are kept | `results/` | no action |
| RAW-3 | Snapshots, ledger and receipts agree | Existing tests | no action |
| DOC-1 | Every set-up step worked | `README.md` | no action |
| DOC-3 | Versions, example file, no secret | CI | no action |
| DIS-1 | The AI disclosure is specific | `docs/AI_USAGE.md` | no action |

**Not seen by the reviewer:** the handwritten report, the drawings and the video (REP-1), the submission form and the links (DIS-3). They are the author's.
