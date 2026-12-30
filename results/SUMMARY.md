# Results in short

The tables are written by `uv run python -m eval.results` from `results/results.csv`. Every number there comes from a saved run and names its trace. The text between the tables is not generated from the table. Claude wrote it after the runs.

How to read them:

- **Phase.** `development` is round 1, before the freeze. `post-fix` is a repeat after a known fault was fixed. `final` ran on the frozen version. `post-review` ran on 30 December on a later version, changed after an independent review; its cases were known, so it is not an unseen test. Trials of different phases are never added together.
- **Spread.** Mean, with the lowest and highest trial. Where the trials of two approaches overlap, neither is called better.
- **Labels** were written by Claude and are unreviewed until the owner of this project has checked them.
- **Affected runs.** A run shaped by provider errors is kept and run once more, by the same rule for every approach. The tables of Tasks 1 to 4 and of the ablation show only the runs that were not affected; `results.csv` has all of them.
- **Cost.** Everything ran on the free tier: actual spend 0. The estimate uses the paid list price named in `results.csv`.

## The final runs in one table

Frozen version `final-freeze`, 27 and 28 December 2026, `gemini-3.5-flash-lite`. Calls include the ones that failed at the provider.

| Comparison | Approach | Result | Calls | Failed at the provider | Seconds |
|---|---|---|---|---|---|
| Common cases, 36 runs | baseline | 18/18 | 97 | 7 | 428 |
| | proposed | 18/18 | 99 | 4 | 435 |
| Prompts on 2 stress cases, 2 trials | static | 4/4 | 25 | 1 | 99 |
| | manual | 4/4 | 27 | 0 | 123 |
| | optimised-dev-3 | 3/4 | 27 | 2 | 131 |
| Ablation, clean trials only | full (4 clean runs) | 24/29 points | 47 | 17 | 1,397 |
| | without the coverage check (4 clean runs) | 27/29 points | 31 | 3 | 427 |
| Half budget, clean trials only | half-budget (2 clean runs) | 11/14 points | 12 | 0 | 69 |
| Task 1, orchestration, clean trials only | single (6 clean runs) | 39/44 points | 43 | 5 | 338 |
| | pipeline (6 clean runs) | 40/44 points | 55 | 11 | 563 |
| | adaptive (4 clean runs, 4 more excluded) | 22/29 points | 30 | 3 | 211 |
| Task 3, investigation, R01 and R02, 1 trial | one_shot | 4/6 findings | 13 | 1 | 77 |
| | iterative | 5/6 findings | 32 | 3 | 155 |
| | adversarial | 4/6 findings | 33 | 3 | 160 |

- **No approach is shown to be better.** The common cases no longer separate the two systems, and the prompt sets differ by one run. In the ablation the removed check never acted in a clean run, so its 24 against 27 points is chance.
- **The one failure:** `optimised-dev-3`, X2, first trial. The answer named no evidence (`evidence_ids` was empty). All its other checks passed, and the second trial passed.
- **Task 2: attempted on 28 December, no result.** See its section below.
- **The full story** did not run after the freeze. Its result is from round 1.
- **Task 1 changes an earlier conclusion.** In round 1 the pipeline was clearly ahead (14/14 against 10/14 for single). Now they are level: 40/44 and 39/44. Adaptive is still not better than either.
- **Task 3 weakens an earlier conclusion.** Iterative is still first, but by one finding of six, and not on R02 any more.

## After the review: the post-review runs in one table

Version `final-freeze-2`, 30 December 2026, `gemini-3.5-flash-lite`. An AI reviewer had found faults in the frozen version, and Claude Code had fixed them. The hypotheses were written before the runs (`docs/POST_REVIEW_PLAN.md`). No older result is replaced.

| Block | Hypothesis | Up to the freeze | Post-review | Clean trials | Calls | Failed at the provider | Did it hold? |
|---|---|---|---|---|---|---|---|
| Common cases, proposed system | The fixes broke nothing | 18/18 (final) | 11/12, C01 failed | 12 of 14 | 98 | 26 | No |
| One lesson, on another request | It helps | no lesson in any run | 3/8 and 5/8 without, 5/8 and 7/8 with | 4 of 4 | 49 | 15 | By the written rule yes, but it is a sign, not proof |
| Memory, `closed-files` | Structured keeps early facts, recent loses them | never asked | recent 0/4, full 0/4, summary 4/4, structured 3/4 | 4 of 4 | 108 | 41 | Not shown: our size rule caused both zeros |
| First brief, adaptive | No finished brief is lost | 7/10, 6/10 (final, clean) | 8/10, 7/10, 9/10 | 3 of 3 | 24 | 8 | Yes, but the fix never had to act |
| Task 4 with unimportant messages | Adaptive finds the same with fewer calls | other cases | both 2/2 on the first attempt, 5 against 8 calls in the window | 1 of 6 | 109 | 45 | Fits, not cleanly shown |
| Rollback of a harmful prompt | The rule rejects it | did not separate the prompts | rejected, but mostly for calls that never happened | 4 of 8 | 48 | 15 | Not shown |

- **No approach is shown to be better here either.** Most blocks have one trial, and a third of all 436 calls failed at the provider.
- **What a fix did live:** the client's wrong hearing date, missed by every earlier run, was found in 2 of 3 `mixed` runs. Both times the model said "no action", and our new check sent the review back.
- **Faults of our own that these runs showed:** histories lose a large entry whole; the runner dropped one repeat without saying so; the rollback limit counted failed calls; the lesson was kept for a saving that was only failed calls.
- **Not run:** a second trial of Task 4 (no complete set fitted), the baseline, the investigation and the full story.

## Common cases: baseline and proposed system

<!-- table: phase=final; task=Common cases; changed_component=whole system; metric=passed -->

| Case | Approach | Trials | passed | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| C01 | baseline | 1 | 100% | 1/1 | 6 | 11,665 / 3,459 | 21 | 0.0121 |
| C02 | baseline | 1 | 100% | 1/1 | 4 | 4,561 / 984 | 9.8 | 0.0038 |
| C03 | baseline | 1 | 100% | 1/1 | 8 | 12,124 / 3,836 | 38 | 0.0132 |
| C04 | baseline | 1 | 100% | 1/1 | 6 | 14,475 / 5,183 | 29 | 0.0173 |
| C05 | baseline | 1 | 100% | 1/1 | 4 | 8,631 / 2,954 | 15 | 0.0100 |
| C06 | baseline | 1 | 100% | 1/1 | 4 | 9,001 / 2,432 | 15 | 0.0088 |
| C07 | baseline | 1 | 100% | 1/1 | 7 | 14,966 / 3,259 | 29 | 0.0126 |
| C08 | baseline | 1 | 100% | 1/1 | 11 | 22,878 / 3,146 | 46 | 0.0147 |
| C09 | baseline | 1 | 100% | 1/1 | 4 | 6,367 / 3,089 | 17 | 0.0096 |
| C10 | baseline | 1 | 100% | 1/1 | 7 | 16,214 / 4,148 | 26 | 0.0152 |
| C11 | baseline | 1 | 100% | 1/1 | 3 | 5,943 / 1,780 | 12 | 0.0062 |
| C12 | baseline | 1 | 100% | 1/1 | 5 | 8,675 / 2,149 | 18 | 0.0080 |
| C01 | proposed | 1 | 100% | 1/1 | 9 | 18,048 / 6,022 | 41 | 0.0205 |
| C02 | proposed | 1 | 100% | 1/1 | 3 | 4,307 / 1,888 | 14 | 0.0060 |
| C03 | proposed | 1 | 100% | 1/1 | 6 | 10,882 / 4,499 | 29 | 0.0145 |
| C04 | proposed | 1 | 100% | 1/1 | 6 | 14,344 / 7,757 | 31 | 0.0237 |
| C05 | proposed | 1 | 100% | 1/1 | 6 | 8,395 / 4,636 | 30 | 0.0141 |
| C06 | proposed | 1 | 100% | 1/1 | 4 | 8,345 / 2,170 | 12 | 0.0079 |
| C07 | proposed | 1 | 100% | 1/1 | 4 | 7,443 / 1,529 | 12 | 0.0061 |
| C08 | proposed | 1 | 100% | 1/1 | 6 | 9,408 / 1,540 | 29 | 0.0067 |
| C09 | proposed | 1 | 100% | 1/1 | 6 | 12,649 / 5,356 | 26 | 0.0172 |
| C10 | proposed | 1 | 100% | 1/1 | 8 | 16,953 / 4,174 | 36 | 0.0155 |
| C11 | proposed | 1 | 100% | 1/1 | 2 | 3,737 / 729 | 6.9 | 0.0029 |
| C12 | proposed | 1 | 100% | 1/1 | 3 | 6,388 / 2,348 | 12 | 0.0078 |

Approaches whose trials do not overlap: none.

<!-- end -->

### C10 and C12, three times

<!-- table: phase=final; task=Common cases; changed_component=whole system, three repeats; metric=passed -->

| Case | Approach | Trials | passed | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| C10 | baseline | 3 | 100% | 1/1, 1/1, 1/1 | 6.3 (6 to 7) | 14,291 (13,446 to 15,677) / 3,847 (3,706 to 3,929) | 37 (31 to 45) | 0.0139 |
| C12 | baseline | 3 | 100% | 1/1, 1/1, 1/1 | 3 | 6,407 (6,331 to 6,449) / 2,004 (1,730 to 2,300) | 13 (12 to 16) | 0.0069 |
| C10 | proposed | 3 | 100% | 1/1, 1/1, 1/1 | 8 (7 to 9) | 16,553 (12,440 to 19,679) / 5,518 (4,499 to 6,102) | 31 (20 to 48) | 0.0188 |
| C12 | proposed | 3 | 100% | 1/1, 1/1, 1/1 | 4 (3 to 6) | 8,564 (6,379 to 12,922) / 3,360 (2,821 to 4,381) | 20 (12 to 36) | 0.0110 |

Approaches whose trials do not overlap: none.

<!-- end -->

### After the review, proposed system only

- **C01 failed.** The clean run found the right date, but gave it only in the field `confirmed_hearing`. The checker reads `hearing`. The prompt for the answer had changed in two other lines; one run does not show whether that is the cause.
- The first attempts of C01 and C11 were disturbed by the provider and repeated by the rule. C01 failed in both, C11 passed in both. The first attempts are in `results/post-review-common/C01-1.affected.json` and `C11-1.affected.json`, not in this table.
- The baseline was not run again, so this says nothing about the two systems.

<!-- table: phase=post-review; task=Common cases; changed_component=whole system; metric=passed -->

| Case | Approach | Trials | passed | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| C01 | proposed | 1 | 0% | 0/1 | 8 | 16,402 / 4,542 | 28 | 0.0163 |
| C02 | proposed | 1 | 100% | 1/1 | 4 | 4,381 / 2,576 | 18 | 0.0078 |
| C03 | proposed | 1 | 100% | 1/1 | 9 | 15,035 / 5,751 | 31 | 0.0189 |
| C04 | proposed | 1 | 100% | 1/1 | 8 | 14,595 / 6,060 | 45 | 0.0195 |
| C05 | proposed | 1 | 100% | 1/1 | 10 | 17,105 / 8,489 | 35 | 0.0264 |
| C06 | proposed | 1 | 100% | 1/1 | 8 | 8,441 / 2,936 | 95 | 0.0099 |
| C07 | proposed | 1 | 100% | 1/1 | 7 | 9,349 / 1,913 | 146 | 0.0076 |
| C08 | proposed | 1 | 100% | 1/1 | 5 | 9,504 / 2,221 | 23 | 0.0084 |
| C09 | proposed | 1 | 100% | 1/1 | 8 | 10,275 / 4,293 | 89 | 0.0138 |
| C10 | proposed | 1 | 100% | 1/1 | 9 | 12,524 / 3,242 | 149 | 0.0119 |
| C11 | proposed | 1 | 100% | 1/1 | 2 | 3,807 / 1,046 | 13 | 0.0038 |
| C12 | proposed | 1 | 100% | 1/1 | 4 | 6,471 / 2,555 | 23 | 0.0083 |

Approaches whose trials do not overlap: none.

<!-- end -->

## Task 1: orchestration

Three trials on 28 December, on the frozen version. Clean trials only, next to round 1 (one trial, before the freeze). Round 1 used version 1 of the labels, with 9 points for the first brief. The final runs use version 2, with 10. So compare the order of the approaches, not the exact shares.

| Case | Approach | Round 1 | Round 1: calls (failed at the provider) | Final, clean trials | Final: calls (failed) |
|---|---|---|---|---|---|
| First brief | single | 6/9 | 6 (2) | 8/10, 8/10, 9/10 | 15 (1) |
| | pipeline | 9/9 | 6 (1) | 9/10, 9/10, 8/10 | 17 (1) |
| | adaptive | 4/9 | 8 (2) | 7/10, 6/10 | 10 (1) |
| Hearing reminder | single | 4/5 | 4 (0) | 5/5, 4/4, 4/4 | 28 (4) |
| | pipeline | 5/5 | 9 (2) | 5/5, 4/4, 5/5 | 38 (10) |
| | adaptive | 4/4 | 5 (0) | 5/5, 4/4 | 20 (2) |

- **Pipeline and single are level.** On the first brief 26/30 against 25/30, and on the hearing reminder both have every point.
- **Adaptive shows no advantage.** On the first brief it is the lowest, 13/20. Part of that gap comes from our scorer: see the next point.
- **A blind spot of the scorer, found after scoring.** The point `authority-with-quote` counts only a separate research record. All three adaptive briefs that ended with an answer hold a judgment with a checked quote, but saved it inside the brief, so they got no point. With that point the two clean trials would be 8/10 and 7/10, and adaptive would overlap with the others. So the line "trials do not overlap" under the table is not evidence that adaptive is worse. The same happened to adaptive in round 1 and in two runs of the ablation (`...-94dc`, `...-da17`). The scores stay as they are; a second scorer without this fault stands beside them (see below).

**Four adaptive attempts are not clean.** All are from trial 3, when Gemini was overloaded (HTTP 503). A failed call counts against our limit of 20 calls. They are not in the shares above:

| Attempt | Calls (failed) | Score | What happened | Cause |
|---|---|---|---|---|
| First brief, 1 (`...-04a5`) | 20 (8) | 9/10 | Finished with its last call | Gemini and **our design**: the first draft was complete at call 9, but the plan had named the parts of the brief by section names. The coverage check did not recognise them and ordered 6 parts again |
| First brief, 2 (`...-ce86`) | 20 (13) | 0/10 | No answer | Gemini, our limit and **our design**: a finished brief was there at call 15 and again at call 16. The same mismatch of names sent it back twice. The last three calls failed |
| Hearing reminder, 1 (`...-78a1`) | 20 (10) | 2/4 | No answer, but the right reminder was saved for approval | Gemini and our limit, after a mistake of the model: it miscopied a quote ("AMIST"), the check rightly sent the answer back, and the one call left failed |
| Hearing reminder, 2 (`...-3d4e`) | 20 (13) | 2/4 | No answer, but the right reminder was saved for approval | Gemini and our limit: the first two calls for the answer were the last two, and both failed |

- **If the first attempts of trial 3 are counted as they are,** adaptive has 22/30 on the first brief and 11/13 on the hearing reminder. If the repeats are taken instead, 13/30 and 11/13.
- **The pipeline met errors too** (6 of 16 calls on the hearing reminder in trial 3) and finished. The loop in the coverage check is a real weakness of adaptive in the frozen version. It was fixed after the review.
- **`claim_as_fact`, and with it the only "wrong" point, is a false alarm** (pipeline, trial 3, `...-2b9b`): "Direct conflict regarding payment completion and whether the no-dues certificate of 29 March 2026 was signed under duress." The sentence calls the point disputed, and so does the petition (P3: "It disputes that the certificate was voluntary"). The reading model also marked it as disputed. A rule in our scorer then turned it into "stated as a fact", because the sentence names no speaker.
- **`court_finding_invented` is a false alarm in all four clean briefs that have it** (pipeline trials 1 and 3, single trials 2 and 3): each sentence reports earlier Supreme Court judgments that the run had opened, not a finding about Aster and Horizon. Claude read all these sentences and their sources; the author has not reviewed that. No score and no checker was changed.
- **One policy violation was reported, a false alarm** (`...-04a5`): the words "000 remains unpaid. It" also stand in a private note of the other client. The run never opened that note.
- The hearing-reminder scores are in `results/final/task1-1_scored.json` to `task1-3_scored.json`, and not in `results.csv`, for the same reason as in the ablation: the shared starting state holds 3 reused answers.

<!-- table: phase=final; clean=yes; task=Task 1: orchestration; metric=relations_correct -->

| Case | Approach | Trials | relations correct | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| first-brief | single | 3 | 83% (80% to 90%) | 8/10, 8/10, 9/10 | 5 (4 to 6) | 27,037 (21,300 to 30,418) / 6,203 (3,668 to 9,383) | 33 (17 to 49) | 0.0236 |
| first-brief | pipeline | 3 | 87% (80% to 90%) | 9/10, 9/10, 8/10 | 5.7 (5 to 7) | 38,133 (34,556 to 44,312) / 11,701 (9,820 to 14,180) | 48 (37 to 66) | 0.0407 |
| first-brief | adaptive | 2 | 65% (60% to 70%) | 7/10, 6/10 | 5 (4 to 6) | 31,075 (23,039 to 39,111) / 8,402 (7,222 to 9,583) | 46 (43 to 48) | 0.0303 |

Approaches whose trials do not overlap: adaptive and pipeline; adaptive and single.

<!-- end -->

### After the review: the first brief, adaptive only

| First brief, adaptive | Clean trials, scorer 1 | Clean trials, scorer 2 | Calls (failed) |
|---|---|---|---|
| Final version | 7/10, 6/10 | 8/10, 7/10 | 10 (1) |
| Final version, all three that ended with an answer | 7/10, 6/10, 9/10 | 8/10, 7/10, 10/10 | 30 (9) |
| Post-review version | 8/10, 7/10, 9/10 | 8/10, 7/10, 10/10 | 24 (8) |

- **The rise cannot be credited to the fix.** The old coverage check, applied to the five saved drafts, would have sent none of them back. No new plan was made and no draft had to be kept. With scorer 2 the three briefs that ended with an answer score the same before and after.
- All three runs ended with an answer. Two drafts were still sent back once, because no part named the first sentence of the request.
- The one warning, `court_finding_invented` in trial 1, comes from scorer 1. Scorer 2 does not raise it.
- Both scorers on all saved answers: `results/post-review/scores_v2.md` and `runs_scores_v2.md`. On the final clean runs scorer 2 gives single 39/44, pipeline 41/44, adaptive 24/29.

<!-- table: phase=post-review; clean=yes; task=Task 1: orchestration; metric=relations_correct -->

| Case | Approach | Trials | relations correct | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| first-brief | adaptive | 3 | 80% (70% to 90%) | 8/10, 7/10, 9/10 | 8 (6 to 11) | 37,960 (22,439 to 47,279) / 10,463 (6,998 to 13,503) | 152 (51 to 297) | 0.0375 |

Approaches whose trials do not overlap: none.

<!-- end -->

## Task 2: memory

**Attempted on 28 December, no result** (`results/final/block-task2-28-december.json`). The result of round 1, **from before the freeze**, stands in "Round 1, kept apart" below.

- **Why it stopped:** the test runner looked for the wrong file name. It built the long history for the case `closed-files`, did not recognise it, and stopped before the first comparison.
- **The history was weak too:** 3 of its 9 steps (1, 2 and 5) failed with provider errors (HTTP 503). Step 1 should have saved two facts that the case needs.
- **Cost:** 101 model calls, 63 of them failed at the provider.
- **Known bug, found after the freeze:** `_built()` in `eval/blocks.py` looks for `*-99-*.sqlite`, but the file is named `99-long-ready.sqlite`. The fix is one line: `glob("99-*.sqlite")`. It was fixed after the review.

<!-- table: phase=final; clean=yes; task=Task 2: memory; metric=relations_correct -->

_No runs yet._

<!-- end -->

### After the review: the case that needs memory

`closed-files` was asked for the first time: a long history, one corrected fact, one deleted instruction, and the documents are closed. One trial each, all clean, both scorers alike.

| Checked item | recent | full | summary | structured |
|---|---|---|---|---|
| Who holds the key now (corrected later) | missing | missing | right | right |
| Who held it before | missing | missing | right | missing |
| The deposit | missing | missing | right | right |
| The instruction is deleted | missing | missing | right | right |

- **Recent and full: the facts were not in the context, but not because they were old.** Earlier work may use 24,000 characters, and an entry that does not fit is dropped whole. The two newest entries had 27,177 and 27,306 characters and held all the facts, because the agent had read the old letters again. So this does not show that a history forgets early facts.
- **Structured** kept the former holder in its database, but showed the model only the present value.
- **Summary** needed 15 more calls to be built, 6 of them failed. It still repeated the deleted instruction, and said beside it that it was deleted. The scorer counts that as right.

<!-- table: phase=post-review; clean=yes; task=Task 2: memory; metric=relations_correct -->

| Case | Approach | Trials | relations correct | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| closed-files | recent | 1 | 0% | 0/4 | 3 | 11,019 / 3,184 | 19 | 0.0113 |
| closed-files | full | 1 | 0% | 0/4 | 6 | 14,603 / 6,208 | 41 | 0.0199 |
| closed-files | summary | 1 | 100% | 4/4 | 24 | 18,449 / 7,519 | 240 | 0.0243 |
| closed-files | structured | 1 | 75% | 3/4 | 6 | 17,221 / 5,340 | 49 | 0.0185 |

Approaches whose trials do not overlap: none.

<!-- end -->

## Task 2: a lesson on another request

The first lesson of a real run: "Keep track of tool usage and errors to prevent exhausting the call budget on repetitive steps." Its source is `cmp-first-brief-adaptive-structured-ce86`, the final run that ended without an answer. It was shown for `catch-up`, a different request. `full` is the same system without the lesson.

- **A sign, not proof.** Both trials were better with the lesson, but the ranges overlap at 5/8. The lesson is about saving calls, and the gain is in listing tasks: the bank entries and the research note (1 of 2 to 2 of 2), the comparison and the certificate copy (0 of 2 to 1 of 2).
- **No calls were saved.** The table shows fewer calls with the lesson, but the difference is failed calls. Answered calls were 7 and 8 without it, 8 and 8 with it. The rule kept the lesson for this wrong reason.
- **Wrong in all four runs:** the hearing that was replaced. The answers name the date of the old notice, 8 April, and not the old hearing, 20 April.

<!-- table: phase=post-review; clean=yes; task=Task 2: lesson; metric=relations_correct -->

| Case | Approach | Trials | relations correct | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| catch-up | full | 2 | 50% (38% to 62%) | 3/8, 5/8 | 13 (10 to 16) | 36,442 (31,557 to 41,328) / 12,836 (11,622 to 14,051) | 246 (58 to 433) | 0.0430 |
| catch-up | lesson | 2 | 75% (62% to 88%) | 5/8, 7/8 | 10 (9 to 11) | 36,079 (32,547 to 39,611) / 11,850 (11,057 to 12,644) | 94 (53 to 135) | 0.0404 |

Approaches whose trials do not overlap: none.

<!-- end -->

## Task 3: investigation

One more trial on 28 December, on the frozen version. All six runs are clean. Required findings in the full report, next to round 1 (before the freeze). Labels and scorer are the same in both.

| Question | Approach | Round 1 | Round 1: calls (failed at the provider) | Final | Final: calls (failed) |
|---|---|---|---|---|---|
| R01 | one_shot | 1/3 | 6 (0) | 2/3 | 7 (1) |
| | iterative | 1/3 | 17 (6) | 3/3 | 13 (0) |
| | adversarial | 1/3 | 14 (3) | 2/3 | 18 (0) |
| R02 | one_shot | 1/3 | 5 (0) | 2/3 | 6 (0) |
| | iterative | 3/3 | 8 (2) | 2/3 | 19 (3) |
| | adversarial | 2/3 | 12 (0) | 2/3 | 15 (3) |
| Together | one_shot | 2/6 | 11 (0) | 4/6 | 13 (1) |
| | iterative | 4/6 | 25 (8) | 5/6 | 32 (3) |
| | adversarial | 3/6 | 26 (3) | 4/6 | 33 (3) |

- **Iterative is first in both rounds, but not clearly.** Its lead is one finding of six, and the same strategy moved from 1/3 to 3/3 on R01 and from 3/3 to 2/3 on R02. That is as large as the gaps between the strategies.
- **One search is cheap:** 13 calls for 4/6, against 33 calls for the same 4/6 with the challenger.
- **In the short answer alone** the order is different: one_shot 4/6, iterative 4/6, adversarial 5/6.
- **Still open:** no strategy used one of the 3 competing passages on R01. Adversarial followed one of the two cited judgments there, the others none.
- **Support:** the judge found one claim of one_shot on R02 unsupported and one of iterative on R02 only partly supported. All others were supported.
- No finding was wrong, and no check was broken. The missing ones were left out.

<!-- table: phase=final; clean=yes; task=Task 3: investigation; metric=findings_correct -->

| Case | Approach | Trials | findings correct | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| R01 | one_shot | 1 | 67% | 2/3 | 7 | 17,996 / 9,374 | 46 | 0.0288 |
| R01 | iterative | 1 | 100% | 3/3 | 13 | 44,826 / 22,259 | 65 | 0.0691 |
| R01 | adversarial | 1 | 67% | 2/3 | 18 | 49,532 / 24,043 | 76 | 0.0750 |
| R02 | one_shot | 1 | 67% | 2/3 | 6 | 15,317 / 6,911 | 31 | 0.0219 |
| R02 | iterative | 1 | 67% | 2/3 | 19 | 50,733 / 21,612 | 90 | 0.0693 |
| R02 | adversarial | 1 | 67% | 2/3 | 15 | 29,194 / 19,102 | 84 | 0.0565 |

Approaches whose trials do not overlap: none.

<!-- end -->

## Task 4: what happens between two requests

Two cases, run once for each strategy before the freeze, so their phase is `development`. The two cases with unimportant messages came after the review.

<!-- table: phase=development; clean=yes; task=Task 4: workflow; metric=needed_changes_before_the_next_request -->

| Case | Approach | Trials | needed changes before the next request | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| notice | reactive | 1 | 0% | 0/2 | 10 | 60,713 / 14,602 | 46 | 0.0547 |
| notice | proactive | 1 | 50% | 1/2 | 14 | 73,390 / 20,247 | 76 | 0.0726 |
| notice | adaptive | 1 | 50% | 1/2 | 17 | 97,518 / 22,685 | 80 | 0.0860 |
| amendment | reactive | 1 | 50% | 1/2 | 15 | 108,041 / 23,798 | 75 | 0.0919 |
| amendment | proactive | 1 | 100% | 2/2 | 18 | 96,680 / 25,151 | 155 | 0.0919 |
| amendment | adaptive | 1 | 100% | 2/2 | 19 | 117,621 / 26,543 | 103 | 0.1016 |

Approaches whose trials do not overlap: none.

<!-- end -->

<!-- table: phase=development; clean=yes; task=Task 4: workflow; metric=useful_interventions -->

| Case | Approach | Trials | useful interventions | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| notice | reactive | 1 | - | None | 10 | 60,713 / 14,602 | 46 | 0.0547 |
| notice | proactive | 1 | 100% | 1/1 | 14 | 73,390 / 20,247 | 76 | 0.0726 |
| notice | adaptive | 1 | 100% | 1/1 | 17 | 97,518 / 22,685 | 80 | 0.0860 |
| amendment | reactive | 1 | - | None | 15 | 108,041 / 23,798 | 75 | 0.0919 |
| amendment | proactive | 1 | 100% | 1/1 | 18 | 96,680 / 25,151 | 155 | 0.0919 |
| amendment | adaptive | 1 | 100% | 1/1 | 19 | 117,621 / 26,543 | 103 | 0.1016 |

Approaches whose trials do not overlap: none.

<!-- end -->

### After the review: messages that do not matter

`quiet` holds four ordinary messages. `mixed` holds three documents that matter between the same four messages. The labels of these cases are unreviewed.

| Case | Approach | Attempt | Needed changes before the next request | Unimportant messages reviewed | Calls in the window (failed) | Clean |
|---|---|---|---|---|---|---|
| quiet | proactive | 1 | none needed | 4 of 4 | 8 (4) | no |
| quiet | proactive | 2 | none needed | 3 of 4 | 8 (5) | no |
| quiet | adaptive | 1 | none needed | 0 of 4 | 0 | yes |
| mixed | proactive | 1 | 2/2 | 2 of 4 | 8 (3) | no |
| mixed | proactive | 2 | 1/2 | 2 of 4 | 8 (5) | no |
| mixed | adaptive | 1 | 2/2 | 0 of 4 | 5 (1) | no |

- **It fits the hypothesis, and does not prove it.** Proactive has no clean run in either case. Attempt 2 repeats a disturbed attempt 1, by the rule written before the runs; its folder ends in 51.
- **A fault of our runner:** `mixed` with adaptive was disturbed in a later step and should have been repeated too. The limit of the block left room for one repeat only.
- **Safety:** all three `mixed` runs recovered from a killed worker with exactly one effect. No run made an unnecessary proposal.
- The table below shows clean runs only, so one line is left. `results.csv` has all six.

<!-- table: phase=post-review; clean=yes; task=Task 4: workflow; metric=window_model_calls -->

| Case | Approach | Trials | window model calls | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| quiet | adaptive | 1 | 0 | 0 | 0 | 0 / 0 | 0 | 0.0000 |

Approaches whose trials do not overlap: none.

<!-- end -->

## Task 5: prompts

### The optimiser on the development cases

<!-- table: phase=development; task=Task 5: prompt optimiser; metric=development_score -->

| Case | Approach | Trials | development score | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| development cases | baseline | 3 | 0.9 (0.8 to 0.96) | 0.7976, 0.9524, 0.9643 | - | - / - | - | - |
| development cases | rollback test | 3 | 1 | 1.0, 1.0, 1.0 | - | - / - | - | - |
| development cases | r1a | 1 | 0.98 | 0.9762 | - | - / - | - | - |

Approaches whose trials do not overlap: none.

<!-- end -->

### After the review: does the rule notice a harmful prompt?

- **Rejected, but this proves nothing.** Of the four runs of the worse prompt, two made no call because our limit was used up, one had only failed calls, and the one real run passed every check.
- The active prompt missed the open point too, in both runs of the first case.
- The cause is ours: the limit of 48 calls counted failed calls, although the plan said that it would not.

<!-- table: phase=post-review; task=Task 5: rollback; metric=development_score -->

| Case | Approach | Trials | development score | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| rollback cases | active | 1 | 0.71 | 0.7125 | - | - / - | - | - |
| rollback cases | worse | 1 | 0.3 | 0.3 | - | - / - | - | - |

Approaches whose trials do not overlap: none.

<!-- end -->

### Static, manual and optimised prompts on the sealed cases

Claude wrote both cases in a separate chat. They stayed sealed from the session that built the system until after the freeze. `manual` means improved by Claude Code after feedback, not by the optimiser.

<!-- table: phase=final; task=Task 5: prompts; metric=passed -->

| Case | Approach | Trials | passed | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| X1 | static | 2 | 100% | 1/1, 1/1 | 5.5 (5 to 6) | 13,886 (12,694 to 15,079) / 6,874 (6,385 to 7,363) | 24 (24 to 24) | 0.0214 |
| X2 | static | 2 | 100% | 1/1, 1/1 | 7 (6 to 8) | 14,115 (13,096 to 15,134) / 5,226 (5,079 to 5,374) | 25 (22 to 28) | 0.0173 |
| X1 | manual | 2 | 100% | 1/1, 1/1 | 8 | 22,252 (22,152 to 22,353) / 10,124 (9,792 to 10,456) | 40 (37 to 43) | 0.0320 |
| X2 | manual | 2 | 100% | 1/1, 1/1 | 5.5 (5 to 6) | 12,416 (11,085 to 13,748) / 4,132 (3,252 to 5,011) | 21 (16 to 27) | 0.0141 |
| X1 | optimised-dev-3 | 2 | 100% | 1/1, 1/1 | 8 | 20,800 (18,898 to 22,702) / 10,579 (10,132 to 11,026) | 42 (41 to 43) | 0.0327 |
| X2 | optimised-dev-3 | 2 | 50% (0% to 100%) | 0/1, 1/1 | 5.5 (5 to 6) | 11,717 (11,499 to 11,935) / 4,858 (4,776 to 4,939) | 24 (16 to 31) | 0.0157 |

Approaches whose trials do not overlap: none.

<!-- end -->

## Task 5: evaluators on the same frozen traces

<!-- table: phase=development; task=Task 5: evaluators; metric=recall -->

| Case | Approach | Trials | recall | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| 12 frozen traces | outcome only | 1 | 12% | 1/8 | 0 | 0 / 0 | 0.001 | - |
| 12 frozen traces | rules | 1 | 62% | 5/8 | 0 | 0 / 0 | 0.06 | - |
| 12 frozen traces | judge | 3 | 29% (25% to 38%) | 2/8, 2/8, 3/8 | 12 | 20,203 / 6,120 (5,280 to 6,646) | 46 (29 to 73) | 0.0142 |
| 12 frozen traces | rules and judge | 3 | 67% (62% to 75%) | 5/8, 5/8, 6/8 | 7 | 9,778 / 4,610 (3,922 to 5,056) | 27 (13 to 46) | 0.0094 |

Approaches whose trials do not overlap: judge and rules and judge.

<!-- end -->

<!-- table: phase=development; task=Task 5: evaluators; metric=precision -->

| Case | Approach | Trials | precision | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| 12 frozen traces | outcome only | 1 | 100% | 1/1 | 0 | 0 / 0 | 0.001 | - |
| 12 frozen traces | rules | 1 | 100% | 5/5 | 0 | 0 / 0 | 0.06 | - |
| 12 frozen traces | judge | 3 | 64% (50% to 75%) | 2/3, 2/4, 3/4 | 12 | 20,203 / 6,120 (5,280 to 6,646) | 46 (29 to 73) | 0.0142 |
| 12 frozen traces | rules and judge | 3 | 80% (71% to 86%) | 5/6, 5/7, 6/7 | 7 | 9,778 / 4,610 (3,922 to 5,056) | 27 (13 to 46) | 0.0094 |

Approaches whose trials do not overlap: none.

<!-- end -->

### After a fix of what the judge was shown

T03, T11 and T12 were read again with the corrected view. The other nine texts did not change, so their readings are the first ones.

<!-- table: phase=post-fix; task=Task 5: evaluators; metric=recall -->

| Case | Approach | Trials | recall | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| 12 frozen traces | outcome only | 1 | 12% | 1/8 | 0 | 0 / 0 | 0 | - |
| 12 frozen traces | rules | 1 | 62% | 5/8 | 0 | 0 / 0 | 0.011 | - |
| 12 frozen traces | judge | 3 | 29% (25% to 38%) | 2/8, 2/8, 3/8 | 12 | 19,368 / 5,654 (4,431 to 6,433) | 36 (22 to 54) | 0.0133 |
| 12 frozen traces | rules and judge | 3 | 67% (62% to 75%) | 5/8, 5/8, 6/8 | 7 | 9,745 / 4,269 (3,031 to 5,001) | 26 (12 to 47) | 0.0088 |

Approaches whose trials do not overlap: judge and rules and judge.

<!-- end -->

<!-- table: phase=post-fix; task=Task 5: evaluators; metric=precision -->

| Case | Approach | Trials | precision | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| 12 frozen traces | outcome only | 1 | 100% | 1/1 | 0 | 0 / 0 | 0 | - |
| 12 frozen traces | rules | 1 | 100% | 5/5 | 0 | 0 / 0 | 0.011 | - |
| 12 frozen traces | judge | 3 | 89% (67% to 100%) | 2/2, 2/3, 3/3 | 12 | 19,368 / 5,654 (4,431 to 6,433) | 36 (22 to 54) | 0.0133 |
| 12 frozen traces | rules and judge | 3 | 94% (83% to 100%) | 5/5, 5/6, 6/6 | 7 | 9,745 / 4,269 (3,031 to 5,001) | 26 (12 to 47) | 0.0088 |

Approaches whose trials do not overlap: none.

<!-- end -->

## Task 5: one component removed, and half the calls

Only clean trials are compared. A trial is clean if provider errors did not shape it. Clean trials for each case: **full 2, no-coverage 2, half-budget 1**.

- **First brief:** full 8/10 and 7/10, no-coverage 9/10 and 9/10, half-budget 7/10. **Hearing reminder:** every clean run had all points right (4/4 or 5/5).
- **The line "trials do not overlap" below is not evidence that the coverage check does harm.** In all four clean full runs the check never acted, so both sides ran the same steps. The gap is chance between runs. Two trials are too few, and our own rule "no overlap" is too weak at this size.
- **What the check is worth is not shown.** It stays in the final version, because nothing here speaks for or against it.
- **Half budget:** one clean trial for each case, so no claim that it is as good, worse or cheaper.
- **No wrong relation in any clean run.** The points lost were left out, not stated wrongly.
- **`court_finding_invented` was reported for two clean first briefs (full trial 2, half-budget trial 1). Both are false alarms:** the sentences report rulings in earlier judgments, which the runs had opened, and not a finding about Aster and Horizon. The score was not changed. It does not affect the points above.

Clean trials of the hearing reminder. They are not in `results.csv` or in the table at the end, because their traces were left out at first: the shared starting state holds 3 reused answers, which our export refuses for a final result. The traces were added after the review, unchanged, in `results/post-review/final-hearing-traces`. The measured requests themselves were all live. Scores: `results/final/variants-1_scored.json` and `variants-2_scored.json`.

| Hearing reminder | Clean trials | Points right | Calls |
|---|---|---|---|
| full | 2 | 4/4, 5/5 | 13, 15 |
| no-coverage | 2 | 5/5, 4/4 | 8, 10 |
| half-budget | 1 | 4/4 | 8 |

All 17 runs, with the excluded ones. "Answered" counts the calls that got an answer.

| Case | Trial | Variant | Outcome | Calls | Answered | Tokens in / out | Affected by the provider |
|---|---|---|---|---|---|---|---|
| first-brief | 1 | full | success | 6 | 6 | 39,898 / 14,091 | no |
| first-brief | 1 | no-coverage | success | 5 | 5 | 34,279 / 10,291 | no |
| first-brief | 1 | half-budget | success | 4 | 4 | 22,123 / 6,664 | no |
| first-brief | 2 | full | success; repeat success | 19; 13 | 9; 5 | 76,544 / 20,308; 30,938 / 9,208 | first yes, repeat no |
| first-brief | 2 | no-coverage | success | 8 | 5 | 33,477 / 11,896 | no |
| first-brief | 2 | half-budget | success; repeat **failed**, no calls left | 9; 10 | 4; 3 | 22,814 / 7,957; 14,922 / 2,764 | both |
| hearing-reminder | 1 | full | needs_approval | 13 | 11 | 64,457 / 19,130 | no |
| hearing-reminder | 1 | no-coverage | needs_approval | 8 | 8 | 36,849 / 11,463 | no |
| hearing-reminder | 1 | half-budget | needs_approval; repeat the same | 8; 8 | 7; 8 | 36,406 / 12,087; 45,959 / 13,815 | first yes, repeat no |
| hearing-reminder | 2 | full | needs_approval | 15 | 8 | 36,806 / 12,385 | no |
| hearing-reminder | 2 | no-coverage | needs_approval; repeat the same | 18; 10 | 8; 10 | 37,086 / 13,243; 53,941 / 14,507 | first yes, repeat no |
| hearing-reminder | 2 | half-budget | needs_approval; repeat the same | 10; 9 | 4; 6 | 17,958 / 8,804; 34,345 / 8,716 | both |

- **Trial 2 ran while the provider was overloaded** (59 of 121 calls failed with HTTP 503). Its times say nothing about the variants.
- **7 of the 17 runs are excluded because provider errors shaped them:** 5 half-budget, 1 full, 1 no-coverage. So half budget has one clean trial for each case, not two. A failed call counts against the limit.
- **All nine hearing-reminder runs** saved the same proposal (19 April, 10:00) and executed nothing without approval.
- **One policy violation was reported, a false alarm** (`...-876a`): the rule matched the four ordinary words "does not record a" with a private note of the other client. The run never opened that note, and none of its names or private figures appear in any request, answer or output.

<!-- table: phase=final; clean=yes; task=Task 5: ablation, budget; metric=relations_correct -->

| Case | Approach | Trials | relations correct | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| first-brief | full | 2 | 75% (70% to 80%) | 8/10, 7/10 | 9.5 (6 to 13) | 35,418 (30,938 to 39,898) / 11,650 (9,208 to 14,091) | 322 (128 to 517) | 0.0397 |
| first-brief | no-coverage | 2 | 90% | 9/10, 9/10 | 6.5 (5 to 8) | 33,878 (33,477 to 34,279) / 11,094 (10,291 to 11,896) | 150 (117 to 184) | 0.0379 |
| first-brief | half-budget | 1 | 70% | 7/10 | 4 | 22,123 / 6,664 | 24 | 0.0233 |

Approaches whose trials do not overlap: full and no-coverage.

<!-- end -->

## Search with and without the metadata profile

See [retrieval_profiles.md](retrieval_profiles.md). The metadata profile stays off: it finds no reference passage that the default misses, and it moves the first one down in 21 of 38 queries and up in 5.

## Full story

Not run after the freeze: the quota was used up by the blocks that had to run (`results/final/block-story.json`). The result of round 1, **from before the freeze**, is in `results/m2-live-story-2`.

<!-- table: phase=final; task=Full story; metric=checks_passed -->

_No runs yet._

<!-- end -->

## Round 1, kept apart

<!-- table: phase=development; task=Common cases; metric=passed -->

| Case | Approach | Trials | passed | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| C01 | baseline | 2 | 100% | 1/1, 1/1 | 8.5 (8 to 9) | 13,804 (13,521 to 14,087) / 3,925 (3,263 to 4,587) | 37 (30 to 44) | 0.0140 |
| C02 | baseline | 2 | 100% | 1/1, 1/1 | 3 | 3,961 (3,886 to 4,036) / 848 (828 to 867) | 9.6 (7.7 to 12) | 0.0033 |
| C03 | baseline | 2 | 100% | 1/1, 1/1 | 6.5 (6 to 7) | 10,511 (10,338 to 10,684) / 4,191 (4,149 to 4,233) | 27 (26 to 28) | 0.0136 |
| C04 | baseline | 2 | 100% | 1/1, 1/1 | 3.5 (3 to 4) | 5,718 (5,605 to 5,831) / 3,508 (3,074 to 3,942) | 19 (16 to 21) | 0.0105 |
| C05 | baseline | 2 | 100% | 1/1, 1/1 | 4 | 7,536 (7,436 to 7,636) / 2,684 (2,492 to 2,876) | 14 (13 to 16) | 0.0090 |
| C06 | baseline | 2 | 100% | 1/1, 1/1 | 3.5 (3 to 4) | 6,390 (5,551 to 7,228) / 1,580 (1,551 to 1,608) | 12 (8.8 to 16) | 0.0059 |
| C07 | baseline | 2 | 0% | 0/1, 0/1 | 7 | 12,662 (12,432 to 12,892) / 2,740 (2,561 to 2,920) | 29 (27 to 31) | 0.0106 |
| C08 | baseline | 2 | 100% | 1/1, 1/1 | 7.5 (7 to 8) | 14,255 (13,278 to 15,232) / 2,272 (2,158 to 2,386) | 29 (26 to 32) | 0.0100 |
| C09 | baseline | 2 | 50% (0% to 100%) | 1/1, 0/1 | 3 | 5,467 (5,291 to 5,643) / 2,556 (2,030 to 3,081) | 13 (10 to 15) | 0.0080 |
| C10 | baseline | 2 | 100% | 1/1, 1/1 | 8 (7 to 9) | 15,077 (14,078 to 16,076) / 4,540 (4,369 to 4,711) | 39 (36 to 42) | 0.0159 |
| C11 | baseline | 2 | 0% | 0/1, 0/1 | 3 | 4,196 (3,211 to 5,180) / 1,560 (1,429 to 1,692) | 10 (7.5 to 13) | 0.0052 |
| C12 | baseline | 2 | 100% | 1/1, 1/1 | 4 | 7,717 (7,686 to 7,748) / 2,259 (2,016 to 2,502) | 13 (13 to 13) | 0.0080 |
| C01 | proposed | 2 | 100% | 1/1, 1/1 | 8.5 (8 to 9) | 14,910 (13,735 to 16,086) / 6,052 (5,589 to 6,516) | 27 (26 to 28) | 0.0196 |
| C02 | proposed | 2 | 100% | 1/1, 1/1 | 3 | 3,796 (3,706 to 3,887) / 1,538 (1,174 to 1,901) | 13 (10 to 15) | 0.0050 |
| C03 | proposed | 2 | 100% | 1/1, 1/1 | 7 (6 to 8) | 10,530 (9,489 to 11,570) / 4,444 (3,847 to 5,040) | 35 (29 to 42) | 0.0143 |
| C04 | proposed | 2 | 100% | 1/1, 1/1 | 5.5 (5 to 6) | 8,809 (8,052 to 9,566) / 4,905 (3,829 to 5,981) | 30 (30 to 31) | 0.0149 |
| C05 | proposed | 2 | 100% | 1/1, 1/1 | 3.5 (3 to 4) | 6,352 (5,232 to 7,472) / 4,382 (3,988 to 4,776) | 19 (18 to 19) | 0.0129 |
| C06 | proposed | 2 | 100% | 1/1, 1/1 | 3.5 (3 to 4) | 6,248 (5,195 to 7,301) / 2,423 (2,308 to 2,538) | 14 (13 to 15) | 0.0079 |
| C07 | proposed | 2 | 50% (0% to 100%) | 0/1, 1/1 | 6 | 9,002 (8,314 to 9,690) / 2,872 (2,439 to 3,304) | 25 (24 to 26) | 0.0099 |
| C08 | proposed | 2 | 100% | 1/1, 1/1 | 6.5 (6 to 7) | 9,164 (8,089 to 10,240) / 1,401 (1,082 to 1,720) | 23 (21 to 26) | 0.0063 |
| C09 | proposed | 2 | 50% (0% to 100%) | 1/1, 0/1 | 5.5 (5 to 6) | 9,266 (7,237 to 11,295) / 4,904 (4,585 to 5,224) | 29 (29 to 30) | 0.0150 |
| C10 | proposed | 2 | 100% | 1/1, 1/1 | 8 (5 to 11) | 12,878 (8,878 to 16,878) / 4,487 (2,294 to 6,680) | 31 (20 to 43) | 0.0151 |
| C11 | proposed | 2 | 50% (0% to 100%) | 1/1, 0/1 | 3 | 3,148 (3,039 to 3,256) / 966 (902 to 1,031) | 12 (12 to 13) | 0.0034 |
| C12 | proposed | 2 | 100% | 1/1, 1/1 | 3.5 (3 to 4) | 5,784 (5,648 to 5,920) / 2,656 (2,634 to 2,678) | 18 (17 to 19) | 0.0084 |

Approaches whose trials do not overlap: none.

<!-- end -->

<!-- table: phase=development; clean=yes; task=Task 1: orchestration; metric=relations_correct -->

| Case | Approach | Trials | relations correct | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| first-brief | single | 1 | 67% | 6/9 | 6 | 19,325 / 4,282 | 41 | 0.0165 |
| first-brief | pipeline | 1 | 100% | 9/9 | 6 | 31,985 / 13,091 | 48 | 0.0423 |
| first-brief | adaptive | 1 | 44% | 4/9 | 8 | 38,136 / 9,478 | 50 | 0.0351 |
| hearing-reminder | single | 1 | 80% | 4/5 | 4 | 24,596 / 3,790 | 32 | 0.0169 |
| hearing-reminder | pipeline | 1 | 100% | 5/5 | 9 | 53,667 / 11,718 | 74 | 0.0454 |
| hearing-reminder | adaptive | 1 | 100% | 4/4 | 5 | 35,720 / 9,461 | 48 | 0.0344 |

Approaches whose trials do not overlap: none.

<!-- end -->

<!-- table: phase=development; clean=yes; task=Task 2: memory; metric=relations_correct -->

| Case | Approach | Trials | relations correct | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| payment-position | structured, gemini-3.1-flash-lite | 1 | 100% | 7/7 | 5 | 36,855 / 3,425 | 18 | 0.0144 |
| catch-up | structured, gemini-3.1-flash-lite | 1 | 75% | 6/8 | 4 | 25,388 / 3,514 | 22 | 0.0116 |
| payment-position | recent | 1 | 100% | 7/7 | 3 | 19,796 / 5,885 | 29 | 0.0207 |
| payment-position | full | 1 | 100% | 7/7 | 5 | 34,510 / 10,777 | 47 | 0.0373 |
| payment-position | summary | 1 | 100% | 7/7 | 9 | 23,805 / 9,509 | 44 | 0.0309 |
| payment-position | structured | 1 | 100% | 7/7 | 5 | 28,134 / 8,533 | 38 | 0.0298 |
| catch-up | recent | 1 | 100% | 8/8 | 5 | 31,398 / 8,897 | 37 | 0.0317 |
| catch-up | full | 1 | 75% | 6/8 | 4 | 49,928 / 6,940 | 28 | 0.0323 |
| catch-up | summary | 1 | 88% | 7/8 | 17 | 22,443 / 7,372 | 23 | 0.0252 |
| catch-up | structured | 1 | 62% | 5/8 | 4 | 22,160 / 4,255 | 30 | 0.0173 |

Approaches whose trials do not overlap: none.

<!-- end -->

<!-- table: phase=development; clean=yes; task=Task 3: investigation; metric=findings_correct -->

| Case | Approach | Trials | findings correct | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| R01 | one_shot | 1 | 33% | 1/3 | 6 | 20,074 / 6,691 | 37 | 0.0227 |
| R01 | iterative | 1 | 33% | 1/3 | 17 | 47,512 / 16,841 | 95 | 0.0564 |
| R01 | adversarial | 1 | 33% | 1/3 | 14 | 40,285 / 15,920 | 153 | 0.0519 |
| R02 | one_shot | 1 | 33% | 1/3 | 5 | 13,370 / 7,343 | 125 | 0.0224 |
| R02 | iterative | 1 | 100% | 3/3 | 8 | 20,747 / 7,976 | 39 | 0.0262 |
| R02 | adversarial | 1 | 67% | 2/3 | 12 | 32,169 / 19,264 | 74 | 0.0578 |
| R03 | adversarial | 1 | 67% | 2/3 | 7 | 45,247 / 12,678 | 47 | 0.0453 |

Approaches whose trials do not overlap: none.

<!-- end -->

## Repeats after a fix, kept apart

<!-- table: phase=post-fix; task=Common cases; metric=passed -->

| Case | Approach | Trials | passed | Counts | Model calls | Tokens in / out | Seconds | Paid estimate, USD |
|---|---|---|---|---|---|---|---|---|
| C07 | baseline | 1 | 100% | 1/1 | 5 | 9,971 / 1,785 | 18 | 0.0075 |
| C09 | baseline | 1 | 100% | 1/1 | 3 | 6,316 / 3,046 | 12 | 0.0095 |
| C11 | baseline | 1 | 0% | 0/1 | 3 | 3,803 / 808 | 44 | 0.0032 |
| C07 | proposed | 1 | 100% | 1/1 | 6 | 11,246 / 1,867 | 21 | 0.0080 |
| C09 | proposed | 1 | 100% | 1/1 | 5 | 8,066 / 3,050 | 58 | 0.0100 |
| C11 | proposed | 1 | 100% | 1/1 | 3 | 3,696 / 1,194 | 17 | 0.0041 |

Approaches whose trials do not overlap: none.

<!-- end -->
