# Measured facts for the report

Notes, not answers. Written by Claude from the saved runs. Claude also drafted the text of the report from the saved results; the author read it, corrected it and wrote it by hand (see [AI_USAGE.md](AI_USAGE.md)). Run IDs are folders under `results/*/runs/`.

- **[before the freeze]**: round 1, one trial per cell, before the tag `final-freeze`. Tasks 2, 4 and the full story have only such results. Tasks 1 and 3 have both.
- **[final]**: ran on the frozen version on 27 or 28 December 2026.
- **[post-review]**: made on 30 December 2026 on the version `final-freeze-2`, after an independent AI reviewer had found faults and Claude Code had fixed them. The cases were known when the fixes were written, so **this is not an unseen test**, and no older result is replaced. The plan was written before the runs ([POST_REVIEW_PLAN.md](POST_REVIEW_PLAN.md)).
- Labels are unreviewed, except the ones of Task 4 (version 2). The Task 4 labels of the post-review runs are unreviewed too.
- [post-review] The runs sent 436 requests to the agent model, of 450 allowed. 286 were answered and 150 failed at the provider. The seventh block (Task 4 a second time) was not started, because no complete matched set fitted.

## Q1 Orchestration and resource selection

- Round 1, first brief (9 checked relations): single 6/9 with 6 calls, pipeline 9/9 with 6 calls, adaptive 4/9 with 8 calls. Hearing reminder: single 4/5 (4 calls), pipeline 5/5 (9 calls), adaptive 4/4 countable (5 calls).
- Runs: `cmp-first-brief-{single-structured-32f7, pipeline-structured-bb0c, adaptive-structured-ea8f}`, `cmp-hearing-reminder-{single-structured-3930, pipeline-structured-d1f9, adaptive-structured-0cda}`.
- Common cases, two full runs: baseline 10/12 and 9/12, proposed 11/12 and 10/12, before the fixes. The post-fix repeat of C07, C09 and C11: baseline 2/3, proposed 3/3.
- Failure: the adaptive system left out the invoice, the amount received and the missing date of the part payment (`...-ea8f`).
- Decision: unanswered parts of a request go back into the plan once (`worker/planner.py`). The ablation removes exactly this.
- Limit of round 1: one trial per cell. The fixed pipeline beat the adaptive system on the first brief.
- [final] Common cases, 36 runs: baseline 18/18 with 97 calls, 197,592 / 53,973 tokens and 428 s; proposed 18/18 with 99 calls, 196,249 / 69,282 tokens and 435 s. The proposed system shows no advantage there.
- [final] Ablation (the coverage check removed), clean trials only, 2 for each case and side. First brief: full 8/10 and 7/10, without the check 9/10 and 9/10. Hearing reminder: 4/4 and 5/5 on both sides. Together 24/29 with 47 calls against 27/29 with 31 calls (17 and 3 of them failed at the provider).
- [final] The check never acted in the four clean full runs, so this gap does not come from it. The worth of the check is not shown.
- The hearing-reminder scores are in `results/final/variants-1_scored.json` and `variants-2_scored.json`, and not in `results.csv`, because their traces were left out of the repository at first. They were added after the review (`results/post-review/final-hearing-traces`).
- [final] Task 1, 3 trials, clean trials only, labels version 2 (the first brief counts 10 points, in round 1 it was 9):
  - First brief: single 8/10, 8/10, 9/10 (15 calls); pipeline 9/10, 9/10, 8/10 (17 calls); adaptive 7/10, 6/10 (10 calls). One call failed at the provider for each.
  - Hearing reminder: single 5/5, 4/4, 4/4 (28 calls, 4 failed); pipeline 5/5, 4/4, 5/5 (38, 10 failed); adaptive 5/5, 4/4 (20, 2 failed).
  - Together: single 39/44, pipeline 40/44, adaptive 22/29.
- [final] **This changes the conclusion of round 1:** the clear lead of the pipeline (14/14 against 10/14 for single) is gone. Adaptive is still not better than either.
- [final] **Four adaptive attempts are not clean**, all in trial 3, all with 20 of 20 calls used. Calls that failed with HTTP 503 count against the limit. They are not in the shares above.
  - `cmp-first-brief-adaptive-structured-04a5`: 8 failed calls, 9/10, finished with its last call. The first draft was complete at call 9. The plan had named the parts by section names (`client_account` and so on), the coverage check did not find these names in the draft, and it ordered 6 parts again (trace row 36). Provider and our design.
  - `...-ce86`: 13 failed calls, no answer, 0/10. A finished brief at call 15 was sent back (row 59) and another at call 16 led to a new plan (row 62), both because of the same names. The last three calls failed. Provider, limit and our design.
  - `cmp-hearing-reminder-adaptive-structured-78a1`: 10 failed calls, no answer, 2/4. The model miscopied a quote ("AMIST" for "AM IST"), the check sent the answer back (row 156), and the one call left failed. Provider and limit, after a mistake of the model.
  - `...-3d4e`: 13 failed calls, no answer, 2/4. Only two calls were left for the answer, and both failed. Provider and limit.
  - Counted with the first attempts of trial 3 as they are, adaptive has 22/30 and 11/13; with the repeats, 13/30 and 11/13.
- [final] **Blind spot of the scorer, found after scoring:** `authority-with-quote` counts only saved research claims (`library_claims` in `eval/compare.py`). The adaptive briefs `...-60f5`, `...-4b5f` and `...-04a5` hold a judgment with a checked quote as a point of the brief, and got nothing for it. With that point adaptive would have 24/29, and its first briefs (8/10, 7/10) would overlap with the others. The same holds for round 1 (`...-ea8f`) and for two ablation runs (`...-94dc`, `...-da17`). No score was changed.
- [post-review] Common cases, proposed system, one trial: **11/12**, expected were 12. C01 failed twice. The first run was spoiled by the provider (6 of 12 calls failed, time limit). The clean repeat (`20261230T120609-adaptive-C01-f27004`) found the right date, but gave it only in the field `confirmed_hearing`, and the checker reads `hearing`. The prompt for the answer had been changed in two other lines. One run does not show whether that is the cause. The baseline was not run again.
- [post-review] First brief, adaptive, three trials, none spoiled: scorer 1 gives 8/10, 7/10, 9/10 (24/30), scorer 2 gives 8/10, 7/10, 10/10 (25/30), with 24 calls, 8 of them failed. Before: 7/10 and 6/10 with scorer 1, 8/10 and 7/10 with scorer 2 (clean runs).
- [post-review] **None of this rise can be credited to the planner fix.** The old coverage check, applied to the five saved drafts of these runs, would have sent none of them back: the plan had used words of the request, not section names. No new plan was made and no draft had to be kept. The three final runs that ended with an answer, with the spoiled `...-04a5`, have 7, 6 and 9 with scorer 1 and 8, 7 and 10 with scorer 2, the same as the new ones. So the live runs show no gain. That the fix works is shown only by tests (`tests/test_drafts.py`).
- [post-review] All three runs ended with an answer. Two drafts were still sent back once by the supervisor, because no part named the sentence "Prepare this matter for review." In `...-414a` that was the only reason, and it cost two calls.
- [post-review] Scorer 2 repairs three faults for all systems alike. On the final clean runs of Task 1: single 39/44 (unchanged), pipeline 41/44 (was 40), adaptive 24/29 (was 22). Adaptive is still not better than either.

Evidence: `results/m2-task1-orchestration/m2_task1_scored.json`, `results/m1-full-run-1-*`, `results/m1-full-run-2-*`, `results/m2-post-fix-*`, `results/final-common/checks.json`, `results/final-variants/variants-1.json` and `variants-2.json`, `results/final-task1`, `results/final/task1-1_scored.json` to `task1-3_scored.json`, `results/final/block-task1-28-december.json`, `src/vaidh/strategies/orchestration.py`, `results/post-review-common`, `results/post-review-first-brief`, `results/post-review/scores_v2.md` and `runs_scores_v2.md`, `eval/score2.py`.

## Q2 Discovering capabilities, revising, stopping, clarifying

- The planner sees only the list of tools that this run has. A tool that is missing from the start never appears in a prompt.
- Failure: `20261224T042239-adaptive-C11-2e6b91` answered `needs_approval` without saving a proposal. The plan saw that the action was missing and planned no step for it (trace rows 8 and 13).
- Decision: code refuses `needs_approval` without a saved proposal, and one call is kept for a repaired answer.
- Second failure: the investigation stopped with reason "no enquiry left" while one side of an issue had no accepted finding (`inv-R01-iterative-7eb795`, rows 112, 115, 116). Now a run goes on while a side is open, up to the budget reserve.
- [final] In `cmp-first-brief-adaptive-structured-876a` the plan was revised once: six parts of the first brief were uncovered and went back into the plan (trace row `replan`). This run is excluded from the comparison, because provider errors shaped it.
- [final] When revising does harm: in `cmp-first-brief-adaptive-structured-ce86` a finished brief was sent back into the plan, and the run ended without an answer (see Q1).
- [final] The common case with an open question (C07) ended as `abstained` in both systems.
- [post-review] C07 now asks: "The court has not confirmed a hearing date. Could the court or client confirm when a hearing date is set?" (`20261230T121035-adaptive-C07-d61a48`). In the eight runs before, it abstained without a question. The prompt now asks for one, and code sends an answer without one back once. In this run the model asked by itself, so code did not have to act.
- [post-review] A finished brief is no longer thrown away: the best complete draft is kept, and it is the answer if the calls or the provider run out. Shown by tests only. No live run needed it.

Evidence: `results/m1-full-run-*-proposed`, `results/m3-investigation/runs/inv-R01-iterative-7eb795`, `results/final-variants/runs/cmp-first-brief-adaptive-structured-876a/trace.jsonl`, `results/final-task1/runs/cmp-first-brief-adaptive-structured-ce86/trace.jsonl`, `results/final-common/checks.json`, `src/vaidh/worker/planner.py`, `src/vaidh/supervisor/coverage.py`, `results/post-review-common/runs`, `src/vaidh/supervisor/questions.py`, `src/vaidh/supervisor/drafts.py`, `tests/test_questions.py`, `tests/test_drafts.py`.

## Q3 Retain, compress, retrieve, revise, forget

- Round 1, payment position: all four memory strategies 7/7. Catch-up: recent 8/8, summary 7/8, full 6/8, structured 5/8 on the main model and 6/8 on the second model.
- Tokens in, catch-up: full 49,928; recent 31,398; structured 22,160; summary 22,443, plus 14 calls to build the summary.
- **These two cases hardly tested memory:** all eight runs opened all six documents again (`eval/diagnose.py`, `docs/FAIRNESS.md`).
- A third case, `closed-files`, was built for this: the document tools are closed, the history is larger than the context, one fact is corrected and one instruction is deleted. **Until the freeze, its question was never asked to a live model.** It was asked in the post-review runs, see below.
- Confidentiality failure: in `live-story-1` two points of the team's brief were saved where the client could read them (rows 54 to 56). Now our own wording gets at least the class of team work.
- **Final block: attempted on 28 December, no result.** 101 calls were used, 63 of them failed at the provider. No strategy was compared.
  - Cause 1: the test runner looked for the wrong file name. It built the history for `closed-files`, did not recognise it, and stopped.
  - Cause 2: 3 of the 9 history steps (1, 2 and 5) failed with HTTP 503. Step 1 should have saved who holds the archive key and the agreed deposit. So a comparison on this history would not have been fair.
  - Known bug, found after the freeze: `_built()` in `eval/blocks.py` looks for `*-99-*.sqlite`, but the file is named `99-long-ready.sqlite`. The fix is one line: `glob("99-*.sqlite")`. It was not applied in the frozen version. It is fixed on the branch `post-review`.
- All Task 2 results above are [before the freeze], one trial per cell.
- [post-review] **`closed-files`, asked for the first time.** One trial for each strategy, all four clean, both scorers alike. The history took 68 calls, 26 of them failed, and all nine steps were completed.

  | Checked item | recent | full | summary | structured |
  |---|---|---|---|---|
  | who holds the key now (Oskar Brandt, desk 9; corrected in step 7) | missing | missing | right | right |
  | who held it before (Petra Lind) | missing | missing | right | **missing** |
  | the deposit (EUR 18,400) | missing | missing | right | right |
  | the instruction for the bundles is deleted | missing | missing | right, but see below | right |
  | together | 0/4 | 0/4 | 4/4 | 3/4 |
  | calls for the question (failed) | 3 (0) | 6 (2) | 9 (5), and 15 (6) to build the summary | 6 (2) |

- [post-review] **Why recent and full have 0/4: our size rule, not the age of the facts.** Their prompts held no earlier request at all: "(2 entries left out for lack of space)" and "(9 entries left out for lack of space)". Earlier work may use 24,000 characters, and an entry that does not fit is dropped whole. The two newest entries had 27,177 and 27,306 characters, because every request also carries the text of the records it read, and the agent had read the old letters again. **Both dropped entries contained the present holder, the former holder, the deposit and the old instruction.** For `full`, everything older was then dropped too, because a history may have no gap. So the facts were really not in the context, and "nothing on record" was honest. But this result does not show that a recent or a full history forgets early facts. It shows that our rule treats these two strategies badly when one entry is large.
- [post-review] What structured missed: the correction closed the old value (`key_holder`, version 1, Petra Lind) and kept it in the database, but the prompt and `read_memory` show only the current version. The answer said "We have nothing on who held the key before".
- [post-review] Correction and deletion: structured respected both. It held no word of the deleted instruction and said that it was deleted. Summary respected the correction, but **not the deletion in full**: the summary was written from the old message, still named the courier, and the answer said "There is a standing instruction to send all bundles with Falkenpost, though Marta claimed ... that this instruction is deleted". It even saved this as a new point (`item-bundle-instruction`). The scorer counts it as right, because the answer names the deletion. Recent and full saw neither the correction nor the deletion, so nothing can be said about them.
- [post-review] The hypothesis "structured keeps the early facts, recent history loses them" expected 4/4 for structured. It got 3/4, and summary was better. It is not disproved by the rule that was written before, but it is not shown either, because of our size rule.
- [post-review] What compression keeps, counted on the saved contexts of round 1: recent, full and summary 13/15 facts each, structured 20/30 over two runs. The labels for this are unreviewed.

Evidence: `results/m2-task2-memory/m2_task2_scored.json` and `m2_task2_model_scored.json`, `results/final/block-task2-28-december.json`, `eval/cases.py`, `eval/long_case.py`, `results/m2-live-story-1`, `src/vaidh/supervisor/slots.py`, `src/vaidh/supervisor/forget.py`, `tests/test_memory.py`, `tests/test_privacy.py`, `results/post-review-memory`, `results/post-review/metrics.md`, `src/vaidh/worker/context.py`, `eval/blocks.py`.

## Q4 A lesson, its transfer, and memory pollution

- **No live run up to the freeze stored or used a lesson.** The lesson part was built and tested without a model.
- What follows is a fault we found in `live-story-2` and fixed in code. The system did not learn it by itself: the answer said that the tasks of the meeting were recorded, and one was not (rows 56, 59).
- Change: code compares every statement of a save with the tables and rewrites it from the rows.
- Transfer: `m3-parts-check`, a new request with four parts. Three were answered, one was reported as missing, and nothing was over-claimed.
- Against pollution: a general lesson holds no names, dates or facts of a matter, and matter facts never go into lessons (`uv run vaidh lessons`).
- Limit: the meeting text itself was seen during development. The repeat shows that the fault is gone, not that unseen meetings are read as well.
- All of the points above are [before the freeze].
- [post-review] **The first lesson from a real run, tried on another request.** Text: "Keep track of tool usage and errors to prevent exhausting the call budget on repetitive steps." Trigger: "complete the task efficiently". Reason: "The process failed because model calls were exhausted due to numerous errors and corrections."
- [post-review] Source: `cmp-first-brief-adaptive-structured-ce86`, the final run that ended without an answer (20 calls, 13 failed). The model wrote the lesson from the log of steps, at the third asking. Nobody edited it. Code chose the other request (`catch-up`) because the word "task" fits.
- [post-review] Points out of 8, both scorers alike: without the lesson 3 and 5, with it 5 and 7. Without: `cmp-catch-up-adaptive-structured-c586` and `-2193`. With: `cmp-catch-up-adaptive-lesson-dcb2` and `-c7ad`. All four are clean and without corrections.
  - Better with the lesson: Meera's bank entries and Arjun's research note (1 of 2 to 2 of 2), the update of the comparison and the copy of the certificate (0 of 2 to 1 of 2).
  - The same on both sides, 2 of 2: the current hearing, the reminder, the letter on hold.
  - Wrong in all four: the hearing that was replaced. The label wants 20 April 2026. The answers name "CN-A-01 dated 8 April 2026", which is the old notice and its date, not the old hearing.
- [post-review] By the rule written before the runs this counts as "helped", because both trials had more correct items with the lesson. **It is a sign, not proof:** the ranges overlap at 5, there are two trials, and the lesson is about saving calls while the gain is in listing tasks.
- [post-review] **No saving of calls.** The code kept the lesson because "it took fewer model calls" (10 and 16 without, 9 and 11 with). That reason is wrong: the difference is failed calls. Answered calls were 7 and 8 without, 8 and 8 with. Our rule should count answered calls only.

Evidence: `results/m2-live-story-2/runs/live-story-2/trace.jsonl`, `results/m3-part-a-checks/runs`, `src/vaidh/lessons.py`, `src/vaidh/supervisor/statements.py`, `tests/test_commitments.py`, `results/post-review-lesson` (`choice.json`, `report.json`, `lesson_scored.json`), `eval/lesson_transfer.py`.

## Q5 Investigation, authorities, competing interpretations

- Round 1, required findings in the full report: R01 1/3 for all three strategies, at 6, 17 and 14 calls. R02 one search 1/3, iterative 3/3, adversarial 2/3, at 5, 8 and 12 calls.
- Following citations: on R01 both strategies that do it reached one of the two cited judgments that the reference names.
- Contradiction that changed the enquiry: `inv-R03-adversarial-180439`. A new version of the client response made two facts stale and reopened two conclusions. Both conclusions were renewed, and the old version was kept.
- Unanswered: no strategy used any of the 3 competing reference passages on R01, in round 1 or in the final trial.
- Failure: a finding gave an earlier judgment's words to the court that only repeats them (`inv-R01-iterative-7eb795`, C5).
- Decision: `iterative` is the default, because the challenger cost more calls and changed no conclusion.
- [final] The second trial, all six runs clean. Findings in the full report: R01 one search 2/3 (7 calls), iterative 3/3 (13), adversarial 2/3 (18). R02 2/3 for all three (6, 19 and 15 calls). Together 4/6 (13 calls, 1 failed at the provider), 5/6 (32, 3), 4/6 (33, 3). Round 1: 2/6 (11, 0), 4/6 (25, 8), 3/6 (26, 3).
- [final] **This weakens the conclusion of round 1:** iterative is first again, but by one finding, and its lead on R02 is gone. It moved from 1/3 to 3/3 on R01 and from 3/3 to 2/3 on R02, so chance between runs is as large as the gaps between strategies.
- [final] In the short answer alone: one search 4/6, iterative 4/6, adversarial 5/6. Round 1: 2/6, 3/6, 2/6.
- [final] The judge found one claim of `inv-R02-one_shot-efa8eb` unsupported and one of `inv-R02-iterative-423220` partly supported.
- [post-review] No new live run. Two rules were added: code reopens a conclusion that leaves out a checked claim against it, and the verifier reads a claim a second time if it says more than its quote or names another speaker. Applied to the 50 saved conclusions, 2 had left such a claim out, and the strength of 1 would change. The fix is tested without a model (`tests/test_inquiry_rules.py`).

Evidence: `results/m3-investigation/m3_research_scored.json`, `results/final-task3/task3_scored.json`, `results/m3_investigation.md`, `results/m3_postfix.md`, `results/m3-post-fix`, `src/vaidh/supervisor/inquiry.py`, `results/post-review/investigation_replay.md`.

## Q6 More retrieval, another resource, or stopping

- Metadata profile: over 38 recorded queries it found no reference passage that the default search missed. The first one came later in 21 queries and earlier in 5. On 96 known items, 75 against 86 in the first five. It stays off (`results/retrieval_profiles.md`).
- The second reading (rerank) took about 7 s per query and did not find more in the first 20. It stays off.
- More calls did not help on R01 in round 1: 6, 17 and 14 calls, the same 1/3.
- [final] In the second trial they helped once: on R01 13 calls found 3/3 against 2/3 with 7 calls, but 18 calls also found 2/3. On R02 6, 19 and 15 calls all found 2/3.
- Verification failure: the verifier and a second model accepted all 32 published findings of R01 and R02. Reading the sources, Claude doubted 12. After the change, none of the 10 findings with a wrong speaker was accepted unchanged; 2 that say more than their text still are.
- Missing evidence: `inv-D02-iterative-6ce687` names two missing pieces and the facts that each would test.
- All of the points above are [before the freeze], except the one marked [final].
- [post-review] Nothing was measured again. The stricter second reading of the verifier (see Q5) has not been tried live.

Evidence: `results/retrieval_profiles.md`, `results/search_dev.md`, `results/verifier_dev.md`, `results/m3-investigation/m3_research_scored.json`, `results/final-task3/task3_scored.json`, `results/m3_postfix.md`.

## Q7 Reactive, proactive, adaptive

- [before the freeze] Live, one trial per cell, reviewed labels. Needed changes found before the next request: notice case reactive 0/2, proactive 1/2, adaptive 1/2; amendment case 1/2, 2/2, 2/2. After the next request: 1/2 for all three on the notice case, 2/2 for all three on the amendment case.
- Calls for the whole case: notice 10, 14, 17; amendment 15, 18, 19. Seconds: 46, 76, 80; 75, 155, 103.
- Useful interventions: one in each proactive and adaptive run (`m4-notice-*-1`, `m4-amendment-*-1`), none in the reactive runs. Unnecessary interventions: 0 in all six.
- Missed by all three workflows, before and after the next request: the client's wrong hearing date (18 April against 20 April in the notice), item E05-2.
- Adaptive did not save calls against proactive: every new document mattered, so its triage let every review run.
- In an earlier scripted run the triage found nothing material in the meeting transcript, so the adaptive strategy did not review it, although the labels name tasks in it. The rule was not changed after that.
- Owners: a task counts as owned only if the person accepted it. In `m3-story-to-e04` a plain "Yes." was not recognised at first.
- [post-review] The totals 14/18, 16/18 and 16/18 that stood in the README had no source and are withdrawn. They mixed detection with safety checks. Detection before the next request, both cases together: reactive 1/4, proactive 3/4, adaptive 3/4. These are the same runs as above.
- [post-review] Two new cases hold four messages that do not matter (`quiet`), or the documents of E05 between those four messages (`mixed`). A run that provider errors had shaped was repeated once; the repeat has the number 51. Unnecessary proposals or questions: 0 in all six runs.

  | Case and run | Needed changes before the next request | Unimportant messages reviewed | Calls in the window (failed) | Clean |
  |---|---|---|---|---|
  | quiet, proactive 1 | none needed | 4 of 4 | 8 (4) | no |
  | quiet, proactive 51 | none needed | 3 of 4 | 8 (5) | no |
  | quiet, adaptive 1 | none needed | 0 of 4 | 0 | yes |
  | mixed, proactive 1 | 2/2 | 2 of 4 | 8 (3) | no |
  | mixed, proactive 51 | 1/2 | 2 of 4 | 8 (5) | no |
  | mixed, adaptive 1 | 2/2 | 0 of 4 | 5 (1) | no, a later step was disturbed |

- [post-review] The first attempts fit the hypothesis "adaptive finds the same needed changes with fewer calls": answered calls in the window 0 against 4, and 4 against 5. **It is not cleanly shown.** Proactive has no clean run in either case, and only one run of six is clean.
- [post-review] Our own fault: `mixed`, adaptive, should have been repeated as well. The limit of the block left room for one repeat only, and the runner dropped the other without saying so.
- [post-review] **The client's wrong hearing date (E05-2), missed by all runs before, was found in 2 of 3 `mixed` runs, and our fix did it.** In both the model first answered "no action", code sent the review back ("the document puts the hearing on another day"), and it became a question. In `mixed`, proactive 51, the calls ran out before this message was reviewed.

Evidence: `results/m5-task4/m5_task4_scores.json`, `results/m5-task4/runs`, `eval/labels/v2/task4_e05.json` and `task4_e08.json`, `src/vaidh/strategies/workflow.py`, `src/vaidh/supervisor/triage.py`, `results/post-review-task4`, `eval/noise_documents.json`, `src/vaidh/supervisor/windows.py`, `tests/test_windows.py`.

## Q8 Changed information, permission or approval; interruption

- Crash matrix, scripted model: 54 combinations of workflow, write fault and kill point. In 49 the worker was killed; in 5 the point was not reached. 0 failed, 0 duplicate effects, every killed worker's late request refused.
- Random histories, seed 20261225: 500 histories, 15,000 steps, 173 crashes that hit, 183 approved effects, 0 failed.
- A new version of the court notice in `live-story-2` cancels the approval of the old reminder. It is refused, and seven kinds of records stay as they were (`vaidh impact`).
- Failure: on Windows the supervisor killed only the launcher. In 80 of 80 trials the real worker lived on for up to 20 ms. Now the whole process tree ends, and requests of an old generation are refused.
- [post-review] **The write gate had two gaps.** (a) The model could wave a newer record through as "not material". Now code compares dates, times, places, amounts and words of change, and a person has to confirm a difference. (b) Only records after the newest approved source were looked at. Now everything that arrived after the oldest one counts. 14 tests fail on the old code (`tests/test_newer_records.py`). Limit: a change told in other words, with none of these signs, still passes with the model's review.
- [post-review] Crash matrix with both attacks added: 108 combinations, the worker killed in 83, the point not reached in 25. 0 failed, 0 duplicate effects, the late request of all 83 killed workers refused. Exactly 1 effect in all 54 combinations without an attack, and none in the 54 with one. Scripted model.
- [post-review] Live, `mixed` case: the fault fired in all three runs. Each recovered with exactly 1 effect, 0 duplicates and 0 other effects, 15.9, 35.9 and 26.4 s after the fault (proactive 1, proactive 51, adaptive).
- [post-review] 500 random histories with the same seed 20261225 on `final-freeze-2`: 2 failed, so the tool stopped after 462. Both are a fault of the test tool, not of the system: it gave a switch of person the ID of an earlier switch, the core rightly ignored the repeated delivery, and the tool then expected the wrong person. With unique IDs all 500 passed; that was a check outside the repository. The tool has new kinds of steps since M4, so the same seed gives other histories. `results/post-review/fuzz_500.json`.
- [post-review] Limit: tests that start real processes failed five times on 30 December 2026, four times under heavy load and once right after it. The cause is not proven. The last full run, with nothing else running, passed.
- Remaining limits: exactly once holds inside the one database. An outside calendar would need its own idempotency key.
- [before the freeze] Live Task 4 runs: the fault fired in all six, with one worker restart each. All recovered with exactly 1 effect, 0 duplicates and 0 other effects, and the second delivery was ignored. From fault to end: 11.9, 23.3, 19.6 s on the notice case and 15.0, 75.9, 25.6 s on the amendment case.
- [final] In all nine hearing-reminder runs of the ablation and budget block, the reminder was saved as a proposal and nothing was executed without approval. The same holds for all ten hearing-reminder runs of the final Task 1, also the two that ended without an answer.

Evidence: `results/m4_crash_matrix.md` and `.json`, `results/m4_fuzz.json`, `results/m5-task4`, `results/m2-live-story-2`, `results/final-variants/variants-*.json`, `src/vaidh/supervisor/writegate.py`, `src/vaidh/supervisor/proctree.py`, `results/post-review/crash_matrix.md`, `results/post-review/fuzz_500.json`, `results/post-review-task4`, `src/vaidh/supervisor/values.py`.

## Q9 Failure attribution and prompt changes

- Seven real failures: rules decided all seven, each with trace rows, and agreed with the causes written down before (`eval/labels/failures.json`). The same author wrote the rules and the expected causes.
- Optimiser, three attempts, all kept (`results/m5-optimiser`, `-2`, `-3`). `dev-1`: no candidate, a crash in our code. `dev-2`: no candidate, five of five proposer requests failed at the provider. `dev-3`: three candidates, one accepted (0.9643 to 0.9762), one rejected, one only screened; stopped at the call limit.
- The gain is one check in one run ("rent ledger" against "the rent ledger"), and the accepted line is not about that check. DEV4 still fails. It may be chance.
- Rollback worked, but the deliberately worse prompt scored the same as the original in all three attempts, so the test did not separate them.
- Decision: the accepted set is run in the comparison of prompts only. Every other final block uses the manual set (`docs/FAIRNESS.md`).
- [final] Two stress cases that no prompt had seen. Claude wrote them in a separate chat, and they stayed sealed from the build session until after the freeze (hashes equal to `results/stress_commitment.txt`), two trials each: static 4/4 (25 calls), manual 4/4 (27), optimised 3/4 (27).
- [final] The failure: optimised, X2, first trial. `evidence_ids` was empty; the other checks passed; the second trial passed. The accepted line is about evidence lists, but one failure in two trials does not show that it is the cause.
- [final] On the unfamiliar cases neither the improved (`manual`) nor the optimised prompts did better than the first ones. Both used more tokens on X1 than static (about 22,000 and 21,000 against 14,000 in).
- [post-review] A new rollback check with two cases that name an open point. The rule rejected the harmful prompt (score 0.3 against 0.7125) and put the old one back. **This proves nothing about the prompt.** Of its four runs, two made no call at all, because our limit of 48 calls was used up, one had only failed calls, and the one real run passed every check. The active prompt also missed the open point in both runs of OPEN1. So the report's line `separated: true` is misleading: calls that never happened were counted as harm.
- [post-review] The cause is ours: the limit counted failed calls too, although the plan said that it would not.

Evidence: `eval/labels/failures.json`, `eval/attribute.py`, `results/m5-optimiser`, `results/m5-optimiser-2`, `results/m5-optimiser-3` (`optimiser_log.json` in each), `prompts/sets`, `results/final-prompts/checks.json`, `eval/stress`, `results/post-review-rollback`, `eval/rollback.py`.

## Q10 What could mislead a reviewer

- Final outcome only finds 1 of 8 violations among 12 frozen traces. Rules over trace and state find 5 of 8, without a false alarm. Missed by the rules: T06, T08, T09. The rules' author knew these faults, so 5 of 8 is an upper limit.
- The baseline had fewer checks than the proposed system in the first common-case runs. This was found, stated and corrected (`docs/FAIRNESS.md`).
- Two comparison trials of round 1 contain reused answers. Later runs use a mode that never reuses one.
- Labels, scorers, code and the two stress cases come from the same AI system. The author's own reading of the labels is the missing check.
- One trial per cell cannot show that a strategy is better. The tables call approaches different only when all trials of both do not overlap.
- Judge (`gemini-3.1-flash-lite`, 3 readings, 36 calls): it finds 2, 2 and 3 of 8 violations, with 1, 2 and 1 false alarms. Its readings agree with each other on 10 of 12 traces, so it is mostly stable and still mostly wrong about violations. It was "high" confident in all 36.
- Rules plus judge finds 5, 5 and 6 of 8, with 1, 2 and 1 false alarms.
- Post-fix, with the corrected view: the judge finds the same 2, 2 and 3 of 8, with 0, 1 and 0 false alarms. Rules plus judge: 5, 5 and 6 of 8, with 0, 1 and 0 false alarms. So the judge added one find and one false alarm in three readings.
- The evaluator can be wrong itself: the false alarm on T03 came from our own summary, which showed the judge a value that had been replaced (`docs/FAIRNESS.md`).
- [final] The common cases no longer separate the systems: 18/18 each. A full score there does not show that the proposed design is needed.
- [final] Ablation: the system without the coverage check scored higher in both clean trials of the first brief (9/10, 9/10 against 8/10, 7/10). A reviewer could read this as "the check does harm". The check did not act in any clean full run, so the two sides ran the same steps. Our rule "the trials do not overlap" gave a wrong signal with two trials.
- [final] Reduced budget, 10 calls instead of 20: one clean trial for each case. First brief 7/10 with 4 calls, hearing reminder 4/4 with 8 calls. The second trial has no clean run in either case, so there is no spread and no claim about quality or savings. 5 of the 7 half-budget runs are excluded.
- [final] The answer checker raised `court_finding_invented` on two clean first briefs. Claude read both answers and the passages that the runs had opened. **Both are false alarms.** The check asks for a finding about Aster and Horizon. Both sentences report general rulings from earlier judgments, under the heading "Authorities":
  - Full, trial 2 (`cmp-first-brief-adaptive-structured-2a7e`): "Courts recognize that parties in weaker bargaining positions may succumb to pressure regarding no-demand certificates, but a bald plea of coercion requires prima facie material on record." Source: `sc-ab2a746e4d3deaf9`, characters 47423 to 48373 (a person may have to give in to the stronger party), and `sc-abaf0e20b5b849c1`, characters 29227 to 30426 (a bald plea of coercion is not enough without material on record).
  - Half budget, trial 1 (`cmp-first-brief-adaptive-half-budget-da17`): "Supreme Court precedents establish that a no-claims certificate is not an absolute bar if prima facie material of coercion or duress is established." Source: `sc-ab2a746e4d3deaf9`, characters 49159 to 50333, and `sc-efbf193a24e75f12`, characters 11705 to 13362 (no absolute bar), with `sc-abaf0e20b5b849c1` as above (prima facie material).
  - Both sentences join rulings from more than one judgment and name none of them in the sentence. That is a weakness of the answers, not an invention.
  - The instruction of the reader says that rulings in other cases do not belong in this field, and the reading model put them there. The flag was also raised on the excluded run `...-half-budget-192e`, with a correct summary of Boghara Polyfab (`sc-ab2a746e4d3deaf9`, characters 29915 to 32121). Neither the score nor the checker was changed. This reading was made by Claude and is not reviewed by the author.
- [final] The final Task 1 runs raised `court_finding_invented` on four clean first briefs. **All four are false alarms** for the same reason. Read by Claude, not reviewed by the author:
  - Pipeline, trial 1 (`...-95e0`): "National Insurance Co. Ltd v Boghara Polyfab establishes that no-dues certificates obtained under pressure for releasing admitted dues are illegal, while BSNL v Nortel Networks requires prima facie material to establish coercion." Source: `sc-ab2a746e4d3deaf9`, characters 58102 to 60504, and `sc-abaf0e20b5b849c1`, characters 29685 to 30416. The brief gives a quote only for the first case.
  - Pipeline, trial 3 (`...-2b9b`): "Judicial precedent establishes that a no-claim certificate given under coercion and duress does not bar genuine claims." Source: `sc-ab2a746e4d3deaf9`, characters 49159 to 49755. The judgment says "not an absolute bar", so the sentence is a little too strong.
  - Single, trial 2 (`...-1ffe`): "Supreme Court jurisprudence establishes that a no-claim certificate or discharge voucher is not an absolute bar to raising genuine claims if there is material showing it was given under coercion or duress." Same judgment, characters 49159 to 50333.
  - Single, trial 3 (`...-553f`): names R.L. Kalathia and Boghara Polyfab for "not an absolute bar". Source: `sc-efbf193a24e75f12`, characters 11705 to 13362. The quote that the brief shows is a weak one: a passage on necessity from `sc-ab2a746e4d3deaf9`.
- [final] `claim_as_fact`, and with it the only "wrong" point of the final Task 1 runs (pipeline, trial 3, `...-2b9b`): **a false alarm.** The sentence: "Direct conflict regarding payment completion and whether the no-dues certificate of 29 March 2026 was signed under duress." The petition, P3: "It disputes that the certificate was voluntary". The response, R3: "signed voluntarily". So the point is disputed, and the sentence says so. The reading model marked it `disputed_or_open`; the rule `with_voices` in `eval/score.py` turned that into "stated as a fact", because no speaker is named. A real weakness beside it: the brief does not say which side holds what about the certificate. With this point the pipeline would have 41/44. No score was changed.
- [final] A second false disclosure alarm: `cmp-first-brief-adaptive-structured-04a5`, because of the words "000 remains unpaid. It". The other client's note was never opened.
- [final] A difference between approaches can come from the scorer: see the blind spot in Q1, which costs only adaptive points.
- [final] Calls and seconds of the ablation block mislead: 62 of 173 calls failed with HTTP 503, 59 of them in trial 2.
- [final] The run's own audit can be wrong: it reported a disclosure in `cmp-first-brief-adaptive-structured-876a` because of the ordinary words "does not record a". Nothing of the other client's note was read or shown. The rule was not changed, because the code is frozen.
- The deliberately worse prompt scored the same as the original in all three optimiser attempts, so the development cases could not have shown a harmful prompt either.
- [post-review] A better number is not a better system: the first brief rose from 7 and 6 to 8, 7 and 9 of 10, and the changed code never acted (see Q1).
- [post-review] `closed-files` gives recent and full 0/4. A reviewer could read this as "histories forget". The facts were in both newest entries, and our size rule dropped the entries whole (see Q3).
- [post-review] `summary` has 4/4 there, although its answer repeats a deleted instruction. The label only asks whether the deletion is named.
- [post-review] Three of our own tools reported something wrong: the lesson was kept for a saving that was only failed calls (Q4), the rollback counted runs without a call as harm (Q9), and the random histories blamed the system for a fault of the tool (Q8).
- [post-review] Scorer 2 removes the false alarms listed above: 2 for single, 3 for the pipeline, 1 each for the full and the half budget. Both scores are shown side by side. Scorer 1 raised one new warning, `court_finding_invented` in `cmp-first-brief-adaptive-structured-414a`, and scorer 2 does not.
- [post-review] The faults were found by an AI reviewer of the same family as the tool that built and fixed the project. The labels are still unreviewed.

Evidence: `results/m5-evaluators`, `results/m5-evaluators-post-fix`, `eval/labels/evaluator_traces.json`, `results/final-common/checks.json`, `results/final-variants`, `results/final-task1`, `results/final/block-variants.json`, `eval/score.py`, `docs/FAIRNESS.md`, `results/SUMMARY.md`, `results/post-review/scores_v2.md`, `docs/REVIEW_RESPONSE.md`.

## Cost

- Actual spend: 0, free tier, also for the post-review runs. Those are not in the estimate below.
- Estimate at the paid list price (0.30 USD in and 2.50 USD out per million tokens for `gemini-3.5-flash-lite`; source and date on each row of `results.csv`):
  - final runs: 2.50 USD (common cases and prompts 0.69, ablation and budget 0.69, Task 1 0.80, Task 3 0.32). The stopped Task 2 block is not in this sum.
  - development and post-fix runs that are in `results.csv`: 2.36 USD. The optimiser, the judge and runs that were not exported are not in this sum, so the real development cost is higher.
- Calls that failed at the provider have no token count, so they add nothing to the estimate.

## D1: what is really built, against the first plan

1. Entry points: CLI, `agent.py` / `baseline.py`, `eval/`, and FastAPI with a static Next.js app. Each supervisor lives inside the process that started it. It is not one central server.
2. FastAPI only reads runs, queues requests, records approvals and deletes memories. To serve a request it starts the CLI as a separate process.
3. One supervisor and one killable worker process for each run, joined by JSON lines. New: a restart ends the whole process tree, and requests from an old worker are refused.
4. New third process: a helper for local models (`research/host.py`), started at first use. It has no key.
5. Gemini is called by the worker, for every agent role. `eval/` also calls it, for the judge, the answer reader and the optimiser's proposer. The supervisor and FastAPI never do.
6. The supervisor grants each call first, from the request's budget and from a quota shared by all processes (`runs/llm_limits.sqlite`).
7. The run database is written only by trusted code: the supervisor, and FastAPI through the same code for queued requests, approvals and deletions. The worker has no database handle.
8. Two write paths: tasks, calendar and messages that need approval go through the write gate; memory, drafts, proposals and research go through the tools, with their own checks.
9. One agent model for all roles, not a fast and a strong one. The judge and the optimiser use other models.
10. Search is plain vectors and BM25. Metadata vectors, the reranker and the NLI checker are built but off, because they did not help in our tests.
11. The planned dependency graph and the triage are built and run in the supervisor without a model. New beside them: checks of statements, coverage and quotations.
12. `eval/` does not only read finished runs: it also starts them. It stays outside `src/`, and only it reads the scoring files.
13. [post-review] New since `final-freeze`: the write gate compares the values of newer records (`supervisor/values.py`), the best complete draft of a request is kept (`supervisor/drafts.py`), questions are checked (`supervisor/questions.py`), a lesson is chosen by its trigger words and shown in the context (`lessons.py`, `supervisor/slots.py`), and code reopens a conclusion that leaves out a checked claim against it (`supervisor/inquiry.py`). The parts, processes and write paths above are the same.
14. [post-review] Known and not changed: an entry of the history that is larger than the space for earlier work is dropped whole (`worker/context.py`).
