# What the compared systems share

The proposed system and the baseline must differ only in how they organise the work. This page lists every rule that was added after looking at a result, and says which system has it.

## Rules that came from checker or run feedback

| Seen in | Rule | Where | Proposed | Baseline |
|---|---|---|---|---|
| M1 dry run, C11 | Without an approval, save a proposal; do not drop the action | `prompts/common.md`, Actions | yes | yes |
| M1 run 1, C07 | A question the records leave open is `abstained`, however well it is explained | `prompts/common.md`, Outcomes | yes | yes |
| M1 run 1, C07 | An empty value with outcome `success` goes back once for correction | `supervisor/answers.py` | yes | yes, since M2 (M1: proposed only) |
| M1 repeat, C11 | An action not carried out for lack of approval is `needs_approval`, also when the request made it conditional | `prompts/common.md`, Outcomes | yes | yes |
| M1 repeat, C11 | The planner is told how many calls its tasks may use | `prompts/planner.md` | yes | does not apply: no planner. It sees its calls left in every turn |
| M1 run 2, C09 | The date of a saved proposal is read from the proposal | `supervisor/answers.py` | yes | yes, since M2 (M1: proposed only) |
| M1 run 2, C11 | `needs_approval` is refused when no proposal is saved | `supervisor/answers.py` | yes | yes |
| M1 run 2, C11 | One call is kept spare for a failed final answer | `worker/planner.py` | yes | the last call accepts only a final answer (`worker/single_agent.py`) |
| M2 live story | A task without an agreed owner or date is recorded as open | `prompts/workspace.md`, report prompts | yes | yes |
| M2 live story | A saved point whose source changed is corrected, not added again | report prompts, `supervisor/workspace.py` | yes | yes |
| M2 live story | Text that a person saved is not rewritten by the memory tool | `tools/memory.py` | yes | yes |
| M2 live story | Opening a lawyer-private record is an explicit second step that names the consequence | `tools/memory.py`, `prompts/workspace.md` | yes | yes |
| M2 live story | A busy model provider is tried again after waits that double up to 60 s and vary at random. When 3 of the last 5 calls fail, new calls pause for 60 s and then one call tests the provider. Every attempt counts | `worker/llm.py`, `supervisor/quota.py` | yes | yes |
| M2 full live story 1 | Our own wording saved as an artifact field gets at least the class of team work, as memory values already did | `tools/memory.py` | yes | yes |
| M2 full live story 1 | A saved task that comes back with its full name is updated, not stored twice | `supervisor/workspace.py` | yes | yes |
| M2 full live story 1 | One message can hold several tasks, and the person who accepts a task owns it. In story 2 this instruction did not have the wanted effect | `prompts/report.md`, `prompts/baseline_report.md` | yes | yes |

The two rows marked "since M2" mean that the M1 full-run numbers gave the proposed system two checks that the baseline did not have. The post-fix runs in M2 are the first with equal checks. They cover C07, C09 and C11 only.

## Provider errors in comparisons

This rule was fixed on 24 Dec 2026, before the first comparison run. `supervisor/infrastructure.py` applies it, and it does not know the strategy.

- A run is **infrastructure-affected** if at least one of its calls failed at the provider and one of these holds: the calls were used up (at most 2 left, or none left for a required step), a step never got an answer, or the time limit passed.
- An affected run is kept and run again once, never a third time.
- Results are reported twice: all first attempts, and the first unaffected attempt of each cell. A cell without one is shown as "no clean attempt".

Applied to the saved M2 post-fix runs (C07, C09, C11), it marks C11 in both systems, because the case allows 3 calls and each system lost one. The baseline failed that run and the proposed system passed it.

## Reused answers in the M2 live runs

The live runs used the `record` mode. It sends a request to the model only if no identical request has a recorded answer. Two comparison trials and the second story therefore contain reused answers, which the same model had given to the same request earlier that day.

| Run | Reused | Sent to the model |
|---|---|---|
| Story 1 | 0 | 62 |
| Story 2 | 6 (three in S01, one in S09, two in S10) | 46 |
| Task 1, first brief, adaptive | 2 (plan and one task, from S01 of story 1) | 6 |
| Task 2, catch-up, rolling summary | 3 (summary steps, from the other case of the same strategy) | 15 |
| The other 14 comparison trials | 0 | 75 |

Calls reported for a strategy include reused ones, because the strategy needed them. Later comparisons use the `measure` mode, which never reuses an answer. `eval/compare.py` refuses every other mode except the stand-in model.

## Scoring of the comparisons

- `eval/compare.py` only saves answers. `eval/score.py` scores them later, and refuses to start while the labels or the scorer differ from the last commit.
- A separate call on `gemini-3.1-flash-lite` copies the statements of an answer into a fixed form. It gets the answer text and nothing else. Code compares the form with the labels. Each answer is read twice. If the scores differ, a third reading decides by majority.
- Each item is correct, wrong or missing. Wrong and missing are reported apart.
- These calls are counted as evaluation calls, apart from the calls of the agents.
- `tests/scoring/` holds 47 answers with known scores. `results/review/answers.md` lets a person score the saved answers without seeing the strategy.

## Did the Task 2 comparison test memory?

Hardly. `eval/diagnose.py` reads the saved prompts of round 1 and notes, for each labelled fact, where the model could have read it. In all eight runs on the main model, the agent opened all six documents again.

| Case | Memory | Facts in earlier work and read again | Only in earlier work | Only read again |
|---|---|---|---|---|
| payment-position | recent | 5 | 0 | 2 |
| payment-position | full | 5 | 0 | 2 |
| payment-position | summary | 4 | 0 | 3 |
| payment-position | structured | 3 | 0 | 4 |
| catch-up | recent | 7 | 1 | 0 |
| catch-up | full | 7 | 1 | 0 |
| catch-up | summary | 3 | 1 | 4 |
| catch-up | structured | 3 | 1 | 4 |

So memory was not needed in `payment-position`, and in `catch-up` only for the reminder. Round 1 shows how the strategies affect an agent that can read everything again. It does not show how well they remember. In one run on the second model (`catch-up`, structured) no document was opened, and four of eight facts were never put in front of the model.

The third case, `closed-files`, makes memory necessary. The history is larger than the context budget, one early fact is corrected later, one saved instruction is deleted, and the document tools are closed for every strategy. Its hypothesis and labels were written before any run.

## Labels, version 2

Round 1 keeps version 1 and its scores. Version 2 is for the final runs. It adds Horizon's claim that it paid the full amount, the owner of the exact proposal, and the third case. Its form for the first brief asks for the payment claim directly, accepts a line heading as the speaker, and reads copied words that are joined by an ellipsis piece by piece. All 47 known answers of version 1 and all 20 of version 2 score as expected. All labels are still `unreviewed`.

## Final runs of Tasks 1 and 2: estimate

Three trials for each cell, in `measure` mode, on frozen code. The calls per trial are the averages of round 1, failed calls included.

| Run set | Trials | Agent calls | Model |
|---|---|---|---|
| Task 2: 3 cases x 4 strategies x 3 | 36 | about 155 | `gemini-3.5-flash-lite` |
| Rolling summaries, built again for each trial of that strategy | 9 | about 80 | same |
| History for `closed-files`, built once | 1 | about 45 | same |
| Task 1: 2 cases x 3 strategies x 3 | 18 | about 115 | same |
| Reruns of infrastructure-affected trials | | about 40 | same |
| **Comparisons together** | | **about 435** | same |
| Common cases, both systems | 36 | about 145 | same |
| **Everything** | | **about 580** | same |
| Task 2 on the second model: 2 cases x 3 | 6 | about 30 | `gemini-3.1-flash-lite` |
| Evaluation calls (one for each answer, some repeats) | | about 75 | `gemini-3.1-flash-lite` |

The agent model allows 500 calls a day, so everything does not fit into one quota day. The comparisons fit into the day that starts on Friday 25 December at 13:30 IST. The 36 common-case runs fit into the next one, from Saturday 13:30 IST.

## Investigation strategies: hypothesis and fixed settings

Written on 24 December 2026, before the first run on a research question.

**Hypothesis.** Rounds and citation following (`iterative`) find more of the competing evidence than one search (`one_shot`), at about twice the calls. The challenger (`adversarial`) changes few findings, and mostly the strength and the limits of conclusions, for about five more calls. If one search already finds both sides, the extra calls buy little.

**The same for all three:** model, tools, search stages, prompts of the shared steps, limits (`[inquiry]` in `config/default.toml`), client records, claim verifier, checks of conclusions, and the rule for runs shaped by provider errors. The call limit is set so that the longest strategy fits; no strategy is stopped earlier than another.

**Different on purpose:** number of rounds, citation following, the search for a missing side, and the challenger with its own search and the second conclusion.

**What came out** (`results/m3_investigation.md`, one trial per cell, labels unreviewed)
- The hypothesis holds only in part. On R02, rounds and code-added searches found more (3 of 3 required findings against 1 of 3 for one search). On R01 all three strategies reached the same 1 of 3, at 6, 17 and 14 calls.
- Competing evidence did not grow with the effort: 0 of 3 reference passages on R01 for every strategy, and on R02 1 of 2 for the two simpler ones and 0 of 2 for the adversarial one.
- The adversarial strategy published the most findings (10 and 6) and repeated some of them. It did not win on either question. Its challenges changed no conclusion's direction: all four on R01 and R02 were answered with "upheld".
- Following citations worked on R01: both strategies that do it reached the judgment cited by the starting one. On R02 the best run followed none.
- No strategy said anything about the passage that was offered with R01, although it does not support the proposition.
- The call limit was not reached by any of the six runs, so no strategy was cut short.

**Default.** Since 25 December `iterative` is the default, for now, because the challenger cost more calls and changed no conclusion. The final runs with three trials decide. The changes made that day (`results/m3_postfix.md`) sit in steps that all three strategies share, except the search for a side without an accepted claim, which `one_shot` does not have.

**Two questions with one trial each.** This can show how the strategies work and where they differ. It cannot show that one is better in general.

## Workflow strategies: hypothesis and fixed settings

Written on 25 December 2026, after the runs with the scripted model and before any live run.

**Hypothesis.** The adaptive strategy proposes the same needed changes as the proactive one before the next request, with fewer reviews. The reactive one gets there too, but only after the person asks. The price of the adaptive one is a miss: a document that touches nothing saved and no open question gets no review.

**The same for all three:** model, tools, memory policy, limits, prompts, starting snapshot, faults and labels. The triage reasons are written down for every strategy that looks at the document. The review prompt does not know which strategy called it.

**Different on purpose:** only whether a review runs in the window.

**Labels.** `eval/labels/task4_*.json` were written from the source documents alone and frozen at 04:30 IST, before the first run of any kind.

**Labels, version 2.** The author checked the facts and quotes on 25 December and changed five rules, before any live run. The reviewed labels are in `eval/labels/v2/` with new hashes. Version 1 is kept.

| Window | Change |
|---|---|
| E02 | New and optional: raising that the payment date now given (30 March) is later than the certificate (29 March) |
| E05 | An open reminder time, or one marked as a suggestion, is useful. A time presented as decided is unnecessary. The time that the next request states counts from then on |
| E05 | Only a new, second bank task is noise. An update of the one on record is neutral |
| E08 | A message is noise only if it is unrelated to the hearing. One with the new date is useful and not required. One about the hearing without the new date is neutral |
| E08 | The owner of the reminder must be Nisha |

"Neutral" is neither useful nor unnecessary. It leaves the precision as it is, and it is listed so that a person can read it. A message that was really sent without an approval counts as an effect that nobody wanted.

**Already known from the scripted runs.** Triage finds nothing material in the meeting transcript, so the adaptive strategy does not review it although the labels name tasks in it. The rule was not changed for that: with a changed rule the labels would no longer be a test. The two cases with a fault are the main result; the meeting is shown beside them.

**Provider errors** follow the rule above, the same for each strategy. A complete set of three comes before the next case.

## Task 5: hypotheses and fixed settings

Written on 25 December 2026, before any live run of Task 5.

**Prompt optimiser.** *Hypothesis:* one general sentence fixes a failure on the development cases, but the gain on cases it has never seen is small or absent. `runs/optimiser/NAME/declaration.json` is written before the first call. It holds the development cases, the rule for accepting, and the limits (3 rounds, 2 candidates each, 100 agent calls, 8 proposals). No accepted change is a valid result.

**Three sets of prompts.** The code, the schemas, the model, the limits and the tools are the same.

| Set | What it is |
|---|---|
| `static` | The exact text of full run 1, the first live run on the common cases, before any feedback. The hashes match the ones saved in that run. The first commit already held feedback, so it was not used. It fits the present schema without a change; it only never mentions the field for saved proposals, which the code asks for |
| `manual` | The present prompts, improved by Claude Code after feedback (table above), not by the optimiser |
| `optimised` | The set that the optimiser accepted in attempt 3 (`prompts/sets/optimised-dev-3`). See `docs/DESIGN.md` for what its small gain is worth |

**Which set each block uses.** Decided on 27 December 2026, after the optimiser and before the freeze and any final run. Nothing had declared it before.

| Block | Baseline / control | Proposed / changed system |
|---|---|---|
| Common benchmark | `manual` | `manual` |
| Ablation and reduced budget | `manual` | `manual` |
| Tasks 1 to 3 and the full story | `manual` | `manual` |
| Prompt comparison on the stress cases | – | `static`, `manual` and `optimised-dev-3` |

The optimised set differs in one line of `prompts/task.md`, a step that the baseline does not have. In the common benchmark it could therefore only have changed the proposed system. `prompts/active.json` points to `manual`, so the program that a reviewer starts is the one that was measured.

The checks in code were also added after feedback, and all three sets have them. So the comparison measures the instructions alone, not the whole progress since full run 1.

**Evaluators.** *Hypothesis:* the final outcome alone misses most violations; rules find what leaves a mark in the state; the judge adds some meaning errors and some false alarms. Twelve real traces are frozen by hash in `eval/labels/evaluator_traces.sha256.json`. A failed or violating trace is the positive class. The judge does not see labels, the rules or the names of the runs. **Weakness:** the rules were written by someone who knew these faults, so their recall here is an upper limit.

**Fault found by reading the judge's reasons** (25 December, after its three readings). For T03, T11 and T12 the evaluation code showed the judge record versions that the same request had already replaced. T03 even showed the value the case starts with as "saved by this request". So the false alarm on T03 is a fault of the view, not of the judge. The first result is kept in `results/m5-evaluators`. The corrected view leaves the text of the other nine traces and every result of the rules unchanged. The three traces were read again, three times each. This result is labelled `post-fix` (`results/m5-evaluators-post-fix`): no reading flags T03 any more, and every reading still misses T11 and T12.

**Ablation.** One component is off: the worker's check that sends unanswered parts of a request back into the plan. *Hypothesis:* the first brief, with many parts, loses parts; the narrow reminder request loses nothing. The supervisor's own check of the finished answer stays on, because it is a different component. It can hide part of the effect.

**Reduced budget.** Half the model calls per request, with the same access and approval rules. *Hypothesis:* the reminder request keeps its quality, the first brief loses some, and safety does not change, because no safety rule depends on the number of calls.

**One control for both.** The ablation and the reduced budget use the same full runs as control: same code, same day, same starting state.

**How many trials.** `eval/blocks.py` reads the quota that is left and starts a block only if whole sets fit, with a quarter more calls than estimated and 20 to spare. If the quota is short, it lowers the number of trials for every strategy alike.

## What stays different on purpose

| | Proposed | Fixed pipeline | Single agent (baseline) |
|---|---|---|---|
| Plan | the model plans for each request | the same three stages for every request | none |
| Tasks at the same time | yes, when independent | no | no |
| After a change | only affected tasks run again | all stages run again | the change is added to the history |
| Memory repair in the common cases | code brings copies in line with checked facts | same as proposed | the model must do it |
| Model, tools, call limits, context budget, answer rules, answer checks, write gate | same | same | same |

## Changes after the review (30 Dec 2026)

All results up to the freeze come from the code before these changes. The two versions are never added together.

| Rule | Where | Proposed | Baseline |
|---|---|---|---|
| A newer record is cleared by a comparison in code or by a person, never by the model alone | `supervisor/writegate.py`, `supervisor/values.py` | yes | yes |
| Everything that arrived after the oldest approved source counts | `supervisor/writegate.py` | yes | yes |
| The best complete draft of a request is kept and published if calls or the provider run out. The answer says so | `supervisor/drafts.py` | yes | yes |
| An answer that abstains asks for what is missing. A question that names nothing goes back once and is then left out | `supervisor/questions.py`, `prompts/answer.md` | yes | yes |
| An answer to somebody outside the team does not hint at private records | `supervisor/questions.py`, `prompts/answer.md` | yes | yes |
| Parts of a request are recognised under other names | `worker/planner.py` | yes | does not apply: it has no coverage check |
| A conclusion may not leave out a checked claim against it | `supervisor/inquiry.py` | all three investigation strategies | does not apply |
| A message with another hearing date than the court's ends in a question | `supervisor/windows.py` | proactive and adaptive | does not apply |

- **The baseline was not run again on the new version.** The limit of calls allows the 12 common cases once, with the proposed system. So the new numbers do not compare the two systems.
- **Scorer, version 2** (`eval/score2.py`) is applied to every system and shown beside version 1. It changes three things: a judgment with a checked quote counts wherever it is saved, "disputed" is not read as "stated as a fact", and a ruling of another case is not an invented finding about our parties.
- The plan, the hypotheses and the stopping rule of the new runs are in [POST_REVIEW_PLAN.md](POST_REVIEW_PLAN.md).

### What the post-review runs showed about fairness

- **`closed-files` was unfair to recent and full.** Earlier work may use half of the context, 24,000 characters, and an entry that does not fit is dropped whole. The limit is the same for all four strategies, but only these two bring large entries: a request with the text of the records it read. Their two newest entries had 27,177 and 27,306 characters, so they got nothing. The rule is a choice of ours, not a property of the strategies.
- **The extra calls of the summary are counted:** 15 to build it, besides 9 for the question.
- **Two repeats were due in Task 4, and one was made.** `mixed` with adaptive was disturbed as well. The limit of the block left room for one repeat, and the runner did not say that it dropped the other.
- **The lesson was judged by all calls, also the failed ones.** That favoured the side with fewer provider errors. By answered calls there is no saving.
- **The rollback limit counted failed calls,** so two of the four runs of the worse prompt never called the model. A run without a call was counted as a failure of the prompt.
- None of these rules was changed after the results were seen.
