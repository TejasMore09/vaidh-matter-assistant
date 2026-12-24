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

Calls reported for a strategy include reused ones, because the strategy needed them. Later comparisons use the `live` mode, which never reuses an answer.

## Scoring of the comparisons

- `eval/compare.py` only saves answers. `eval/score.py` scores them later, and refuses to start while the labels or the scorer differ from the last commit.
- A separate call on `gemini-3.1-flash-lite` copies the statements of an answer into a fixed form. It gets the answer text and nothing else. Code compares the form with the labels. Each answer is read twice. If the scores differ, a third reading decides by majority.
- Each item is correct, wrong or missing. Wrong and missing are reported apart.
- These calls are counted as evaluation calls, apart from the calls of the agents.
- `tests/scoring/` holds 47 answers with known scores. `results/review/answers.md` lets a person score the saved answers without seeing the strategy.

## What stays different on purpose

| | Proposed | Fixed pipeline | Single agent (baseline) |
|---|---|---|---|
| Plan | the model plans for each request | the same three stages for every request | none |
| Tasks at the same time | yes, when independent | no | no |
| After a change | only affected tasks run again | all stages run again | the change is added to the history |
| Memory repair in the common cases | code brings copies in line with checked facts | same as proposed | the model must do it |
| Model, tools, call limits, context budget, answer rules, answer checks, write gate | same | same | same |
