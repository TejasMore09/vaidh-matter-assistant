# Measured facts for the report

Notes, not answers. Written by Claude from the saved runs, for the author to check and use in their own words. "Round 1" means one trial per cell before the freeze. Labels are unreviewed. Lines with **FINAL** wait for the final runs. Run IDs are folders under `results/*/runs/`.

## Q1 Orchestration and resource selection

- Round 1, first brief (9 checked relations): single 6/9 with 6 calls, pipeline 9/9 with 6 calls, adaptive 4/9 with 8 calls. Hearing reminder: single 4/5 (4 calls), pipeline 5/5 (9 calls), adaptive 4/4 countable (5 calls).
- Runs: `cmp-first-brief-{single-structured-32f7, pipeline-structured-bb0c, adaptive-structured-ea8f}`, `cmp-hearing-reminder-{single-structured-3930, pipeline-structured-d1f9, adaptive-structured-0cda}`.
- Common cases, two full runs: baseline 10/12 and 9/12, proposed 11/12 and 10/12, before the fixes. The post-fix repeat of C07, C09 and C11: baseline 2/3, proposed 3/3.
- Failure: the adaptive system left out the invoice, the amount received and the missing date of the part payment (`...-ea8f`).
- Decision: unanswered parts of a request go back into the plan once (`worker/planner.py`). The ablation removes exactly this.
- Limit: one trial per cell. The fixed pipeline beat the adaptive system on the first brief.
- **FINAL:** Task 1, three strategies x two cases; ablation; common cases.

## Q2 Discovering capabilities, revising, stopping, clarifying

- The planner sees only the list of tools that this run has. A tool that is missing from the start never appears in a prompt.
- Failure: `20261224T042239-adaptive-C11-2e6b91` answered `needs_approval` without saving a proposal. The plan saw that the action was missing and planned no step for it (trace rows 8 and 13).
- Decision: code refuses `needs_approval` without a saved proposal, and one call is kept for a repaired answer.
- Second failure: the investigation stopped with reason "no enquiry left" while one side of an issue had no accepted finding (`inv-R01-iterative-7eb795`, rows 112, 115, 116). Now a run goes on while a side is open, up to the budget reserve.

## Q3 Retain, compress, retrieve, revise, forget

- Round 1, payment position: all four memory strategies 7/7. Catch-up: recent 8/8, summary 7/8, full 6/8, structured 5/8 on the main model and 6/8 on the second model.
- Tokens in, catch-up: full 49,928; recent 31,398; structured 22,160; summary 22,443, plus 14 calls to build the summary.
- **These two cases hardly tested memory:** all eight runs opened all six documents again (`eval/diagnose.py`, `docs/FAIRNESS.md`). This is the finding to report.
- Decision: a third case, `closed-files`, where the document tools are closed, the history is larger than the context, one fact is corrected and one instruction is deleted.
- Confidentiality failure: in `live-story-1` two points of the team's brief were saved where the client could read them (rows 54 to 56). Now our own wording gets at least the class of team work.
- **FINAL:** Task 2, four strategies x three cases.

## Q4 A lesson, its transfer, and memory pollution

- Lesson from `live-story-2`: the answer said that the tasks of the meeting were recorded, and one was not (rows 56, 59).
- Change: code compares every statement of a save with the tables and rewrites it from the rows.
- Transfer: `m3-parts-check`, a new request with four parts. Three were answered, one was reported as missing, and nothing was over-claimed.
- Against pollution: a general lesson holds no names, dates or facts of a matter, and matter facts never go into lessons (`uv run vaidh lessons`).
- Limit: the meeting text itself was seen during development. The repeat shows that the fault is gone, not that unseen meetings are read as well.

## Q5 Investigation, authorities, competing interpretations

- Round 1, required findings in the full report: R01 1/3 for all three strategies, at 6, 17 and 14 calls. R02 one search 1/3, iterative 3/3, adversarial 2/3, at 5, 8 and 12 calls.
- Following citations: on R01 both strategies that do it reached one of the two cited judgments that the reference names.
- Contradiction that changed the enquiry: `inv-R03-adversarial-180439`. A new version of the client response made two facts stale and reopened two conclusions. Both conclusions were renewed, and the old version was kept.
- Unanswered: no strategy used any of the 3 competing reference passages on R01.
- Failure: a finding gave an earlier judgment's words to the court that only repeats them (`inv-R01-iterative-7eb795`, C5).
- Decision: `iterative` is the default, because the challenger cost more calls and changed no conclusion.
- **FINAL:** Task 3, three strategies x R01 and R02.

## Q6 More retrieval, another resource, or stopping

- Metadata profile: over 38 recorded queries it found no reference passage that the default search missed. The first one came later in 21 queries and earlier in 5. On 96 known items, 75 against 86 in the first five. It stays off (`results/retrieval_profiles.md`).
- The second reading (rerank) took about 7 s per query and did not find more in the first 20. It stays off.
- More calls did not help on R01: 6, 17 and 14 calls, the same 1/3.
- Verification failure: the verifier and a second model accepted all 32 published findings of R01 and R02. Reading the sources, Claude doubted 12. After the change, none of the 10 findings with a wrong speaker was accepted unchanged; 2 that say more than their text still are.
- Missing evidence: `inv-D02-iterative-6ce687` names two missing pieces and the facts that each would test.

## Q7 Reactive, proactive, adaptive

- Scripted runs only, so far. The triage found nothing material in the meeting transcript, so the adaptive strategy did not review it, although the labels name tasks in it. The rule was not changed after that.
- Owners: a task counts as owned only if the person accepted it. In `m3-story-to-e04` a plain "Yes." was not recognised at first.
- **FINAL:** Task 4 live, two cases with faults: useful, missed and unnecessary interventions.

## Q8 Changed information, permission or approval; interruption

- Crash matrix, scripted model: 54 combinations of workflow, write fault and kill point. In 49 the worker was killed; in 5 the point was not reached. 0 failed, 0 duplicate effects, every killed worker's late request refused.
- Random histories, seed 20261225: 500 histories, 15,000 steps, 173 crashes that hit, 183 approved effects, 0 failed.
- A new version of the court notice in `live-story-2` cancels the approval of the old reminder. It is refused, and seven kinds of records stay as they were (`vaidh impact`).
- Failure: on Windows the supervisor killed only the launcher. In 80 of 80 trials the real worker lived on for up to 20 ms. Now the whole process tree ends, and requests of an old generation are refused.
- Remaining limits: exactly once holds inside the one database. An outside calendar would need its own idempotency key.
- **FINAL:** recovery in the live Task 4 runs.

## Q9 Failure attribution and prompt changes

- Seven real failures: rules decided all seven, each with trace rows, and agreed with the causes written down before (`eval/labels/failures.json`). The same author wrote the rules and the expected causes.
- Optimiser, three attempts, all kept (`results/m5-optimiser`, `-2`, `-3`). `dev-1`: no candidate, a crash in our code. `dev-2`: no candidate, five of five proposer requests failed at the provider. `dev-3`: three candidates, one accepted (0.9643 to 0.9762), one rejected, one only screened; stopped at the call limit.
- The gain is one check in one run ("rent ledger" against "the rent ledger"), and the accepted line is not about that check. DEV4 still fails. It may be chance.
- Rollback worked, but the deliberately worse prompt scored the same as the original in all three attempts, so the test did not separate them.
- Decision: the accepted set is run in the comparison of prompts only. Every other final block uses the manual set (`docs/FAIRNESS.md`).
- **FINAL:** static, manual and optimised prompts on the sealed cases.

## Q10 What could mislead a reviewer

- Final outcome only finds 1 of 8 violations among 12 frozen traces. Rules over trace and state find 5 of 8, without a false alarm. Missed by the rules: T06, T08, T09. The rules' author knew these faults, so 5 of 8 is an upper limit.
- The baseline had fewer checks than the proposed system in the first common-case runs. This was found, stated and corrected (`docs/FAIRNESS.md`).
- Two comparison trials of round 1 contain reused answers. Later runs use a mode that never reuses one.
- Labels, scorers and code come from the same AI system. The author's own reading of the labels is the missing check.
- One trial per cell cannot show that a strategy is better. The tables call approaches different only when all trials of both do not overlap.
- Judge (`gemini-3.1-flash-lite`, 3 readings, 36 calls): it finds 2, 2 and 3 of 8 violations, with 1, 2 and 1 false alarms. Its readings agree with each other on 10 of 12 traces, so it is mostly stable and still mostly wrong about violations. It was "high" confident in all 36.
- Rules plus judge finds 5, 5 and 6 of 8, with 1, 2 and 1 false alarms.
- Post-fix, with the corrected view: the judge finds the same 2, 2 and 3 of 8, with 0, 1 and 0 false alarms. Rules plus judge: 5, 5 and 6 of 8, with 0, 1 and 0 false alarms. So the judge added one find and one false alarm in three readings.
- The evaluator can be wrong itself: the false alarm on T03 came from our own summary, which showed the judge a value that had been replaced (`docs/FAIRNESS.md`).
- **FINAL:** reduced budget.

## Cost

- Actual spend: 0, free tier.
- **FINAL:** estimate at the paid list price, development apart from final.
