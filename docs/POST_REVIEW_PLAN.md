# Plan of the post-review runs

Written on 30 December 2026, before any of these runs. An independent AI reviewer had found faults in the version `final-freeze`. They were fixed on the branch `post-review`. These runs measure what the fixes do with the real model.

**What these runs are not.** They are not an unseen test. The cases were known when the fixes were written. No result of them replaces a final result. They get columns of their own and the label "post-review".

## Fixed for all blocks

- The code, prompts, settings, labels and scorers of the record `results/post-review/frozen.json` (tag `final-freeze-2`). Nothing starts if a frozen file has changed.
- Agent: `gemini-3.5-flash-lite`, thinking level medium, the prompts `manual`. Reader for scoring: `gemini-3.1-flash-lite`, on its own quota.
- The mode `measure`: every answer is fetched live, and none is reused.
- Lessons are off everywhere except in block b.
- The label files stay as they are. All labels of these runs were written by Claude and are unreviewed. The Task 4 labels for the new case repeat the reviewed ones for the documents of E05.

## Blocks, in their order

| Block | Cases and trials | Expected calls | Limit of answered calls | Minutes |
|---|---|---|---|---|
| a. Regression | the 12 common cases, proposed system, 1 trial | 72 | 90 | 6 |
| b. Lesson | 1 lesson from a real failed run, 1 other request, with and without it, 2 trials each | 32 | 60 | 6 |
| c. Memory | a new long history, then `closed-files` with 4 strategies, 1 trial | 68 | 100 | 12 |
| d. First brief | `first-brief`, adaptive, 3 trials | 42 | 60 | 6 |
| e. Task 4 | `quiet` and `mixed`, proactive and adaptive, 1 trial | 54 | 80 | 8 |
| f. Rollback | 2 cases, active and worse prompts, 2 trials each | 32 | 48 | 4 |
| a to f | | **300** | | **42** |
| g. Task 4 again | the second trial of e, only if a to f are complete and it fits | 54 | 80 | 8 |

**All blocks together send at most 450 requests**, answered or not. The minutes are for a provider that answers normally.

## Hypotheses, checks and what would disprove them

**a. Regression.** *The fixes broke nothing.* Check: the supplied `check.py`. Expected: 12 of 12. Every failed case is reported with its cause. This is one trial, so 12 of 12 does not show that the version is better. The baseline is not run again.

**b. Lesson.** *A lesson from a failed request helps with a different one.*
- Source: `cmp-first-brief-adaptive-structured-ce86`, a final run. Its first brief was sent back because parts of the request were not named in its own words, and it ended without an answer.
- The model writes the lesson from the log of steps. Nobody edits it. Code refuses facts of the matter.
- Code picks the request: the first of `payment-position`, `catch-up`, `hearing-reminder` that the trigger words fit. If none fits after 3 requests to the model, the block ends with "no lesson could be tested", and that is the result.
- Kept or removed: by the declared rule in `src/vaidh/lessons.py`. It removes a lesson that did harm. It keeps one without a gain too, and says so.
- Helped means: more correct items with the lesson in both trials, or the same with fewer corrections or calls in both trials. Anything else is "no gain shown".

**c. Memory.** *When the documents are closed, structured memory keeps the early facts, and recent history loses them.* This is the hypothesis that was written on 24 December in the label file, unchanged. Expected: structured 4 of 4. It is disproved if structured scores no better than recent or full, or if it states the deleted instruction. A history with a failed step is not used. The runner repeats the failed step.

**d. First brief.** *The fixed planner no longer loses a finished brief.* Checks: no run ends without an answer. No brief that names all parts is sent back for missing parts. Items correct with both scorers, beside the four final attempts (7/10, 6/10 and two spoiled by the provider). A higher score alone does not show that the planner improved, because three trials are few and the case was known.

**e. Task 4 with documents that do not matter.** *Adaptive finds the same needed changes as proactive with fewer calls.* `quiet` holds four ordinary messages that change nothing. `mixed` holds the three documents of E05 between the same four messages. Checks: needed changes found before the next request, unnecessary proposals, needless reviews, calls in the window, and one effect after the crash. Disproved if adaptive misses a needed change that proactive finds, or saves no call. The words that make adaptive look at a document are fixed in code and are not changed after the run.

**f. Rollback.** *The acceptance rule rejects a prompt that does harm.* The deliberately worse instruction is the one of the optimiser, unchanged. The two new cases hold an open point that a good answer must name. Checks: the rule rejects the worse prompt because a check that passed before now fails, and the old prompt is active again. If the worse prompt passes, or the active one fails too, the case does not separate them, and this is reported.

## Provider errors

- After an error the runner waits 1, 2, 5 and then 10 minutes at a time, and tests the provider with one short request. It starts the next run only after an answer. After about two hours it stops, and the same command goes on later.
- An error does not use up the limit of a block. It does count against the 450.
- A run that errors shaped is kept, marked and made once more. The rule for this is the one of [FAIRNESS.md](FAIRNESS.md), and it does not look at the strategy or the score.

## Stopping rule

1. The blocks run in the order a to g. A block starts a set only if the whole set, with a quarter for errors, fits in what is left of the 450 and of the day.
2. If it does not fit, the work stops after the last complete set. No half of a comparison is reported as a comparison.
3. No block is run again because of its result. A fault of ours found on the way is reported, and the block is marked.
4. If block a fails a case because of a fix, the later blocks still run, and the fault is reported.
5. Every result is reported, good or bad.

## Commands

```
uv run python -m eval.post_review plan
uv run python -m eval.post_review go
uv run python -m eval.post_review status
```

`go` starts all blocks, or goes on where it stopped. Ctrl+C stops it at any time.

## Not measured here

- The changes to the investigation: no block of these runs covers them. On the saved runs, the new code would have changed the strength of one conclusion of 50 (`results/post-review/investigation_replay.md`).
- Whether the real model can be talked into calling a new court order "not material". Code now decides without it, and the tests force that answer.
