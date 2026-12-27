# Commands of the comparisons

For running the experiments again. Those that call a model need a key, unless `VAIDH_LLM_MODE` is `fake`. What the compared systems share is in [FAIRNESS.md](FAIRNESS.md).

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

A set of prompts is chosen by `prompts/active.json`, or for one command by `VAIDH_PROMPT_SET` (`static`, `manual`, or an accepted optimised set).
