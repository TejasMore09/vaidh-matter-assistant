# Commands of the comparisons

For running the experiments again. They work on a clean copy of the repository: no run of your own is needed first. Those that call a model need a key, unless `VAIDH_LLM_MODE` is `fake`. What the compared systems share is in [FAIRNESS.md](FAIRNESS.md).

Add `VAIDH_LLM_MODE=measure` to the environment to send every call to the model, or `fake` for the scripted model. PowerShell: `$env:VAIDH_LLM_MODE = "fake"`.

| Comparison | Command |
|---|---|
| All blocks: what they need, and what fits today | `uv run python -m eval.blocks plan` |
| Run blocks in complete sets | `uv run python -m eval.blocks run task1 task2` |
| Task 1, orchestration | `uv run python -m eval.compare task1 --history live-story-2 --labels 2 --cases first-brief hearing-reminder --out OUT.json` |
| Task 2, memory | the same with `task2` and the cases `payment-position catch-up` |
| Task 3, investigation | `uv run python -m eval.investigate R01 --out OUT.json` |
| Task 4, reactive, proactive, adaptive | `uv run python -m eval.blocks run task4` |
| Ablation (no coverage check) and half the model calls | `uv run python -m eval.compare variants --history live-story-2 --labels 2 --cases first-brief hearing-reminder --out OUT.json` |
| Search with and without the metadata profile | `uv run python -m eval.retrieval_profiles` |
| Why a run failed | `uv run python -m eval.attribute eval/labels/failures.json` |
| Prompt optimiser | `uv run python -m eval.optimise NAME` |
| Four evaluators on the same traces | `uv run python -m eval.evaluators run --judge --out OUT.json` |
| Score saved answers | `uv run python -m eval.score score RUNS.json OUT.json` |
| Write the results table again | `uv run python -m eval.results` |

**The starting states are supplied.** The comparisons of Tasks 1, 2 and 4 start from states that two earlier live runs had saved. They are in `eval/states` as compressed database files, with their hashes. Each command unpacks what it needs. `uv run python -m eval.states` unpacks all of them. A run folder that exists already is never changed.

You can also build a state yourself with `uv run vaidh story run --name live-story-2`, or for Task 4 `uv run vaidh story run --name m3-story-to-e04 --until E04`. The model then writes a new history, so it will differ from the submitted one.

**Without a key.** With `VAIDH_LLM_MODE=fake` the scripted model answers. That shows that a command works, and says nothing about quality. Two things always need a key: `eval.score`, because a model reads the answers, and `--judge` of the evaluators.

**After the review**

| What | Command |
|---|---|
| The post-review blocks: calls, minutes, state | `uv run python -m eval.post_review plan` |
| All of them with the scripted model, in a folder of their own | `$env:VAIDH_RUNS = "$env:TEMP\vaidh-rehearsal"; uv run python -m eval.post_review rehearse` |
| Does the rule notice a harmful prompt? | `uv run python -m eval.rollback NAME` |
| One lesson, with and without it, on another request | `uv run python -m eval.lesson_transfer NAME` |
| Task 4 with documents that do not matter | `uv run python -m eval.task4 run mixed --from m3-story-to-e04 --workflow adaptive` |
| Both scorers on the saved answers | `uv run python -m eval.score2` |
| The results of the post-review runs | [REPORT_FACTS.md](REPORT_FACTS.md), points marked [post-review], and [results/SUMMARY.md](../results/SUMMARY.md) |
| The metrics that the first tables left out | `uv run python -m eval.metrics` |
| Which version is this? | `uv run python -m eval.freeze --which` |

`VAIDH_RUNS` moves the folder `runs/` somewhere else for one window of the terminal.

**Checked on 30 December 2026.** In a new folder with only the files of the repository and the supplied data, without a key and without any earlier run, these ended without an error with the scripted model: Task 1, Task 2, Task 3 (R01), Task 4 (all three strategies and the block `task4`), the ablation with the half budget, both retrieval profiles, the attribution, the optimiser, the evaluators and the results table. The results table came out the same, byte for byte.

A set of prompts is chosen by `prompts/active.json`, or for one command by `VAIDH_PROMPT_SET` (`static`, `manual`, or an accepted optimised set).
