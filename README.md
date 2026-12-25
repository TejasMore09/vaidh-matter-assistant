# VAIDH matter assistant

An assistant for a team of lawyers. It reads the documents and messages of a matter, remembers what is agreed and what is disputed, investigates legal questions in a supplied library, and prepares actions that a person must approve before anything happens.

A trusted supervisor holds the data, the access rules and the only way to write. The language model runs in a separate worker process that can be killed at any moment. The worker can only ask; the supervisor decides.

- Design: [docs/DESIGN.md](docs/DESIGN.md)
- Results in short: [results/SUMMARY.md](results/SUMMARY.md); every measurement: [results/results.csv](results/results.csv)
- What the compared systems share, and the hypotheses: [docs/FAIRNESS.md](docs/FAIRNESS.md)
- **Use of AI, reused work and what is unfinished: [docs/AI_USAGE.md](docs/AI_USAGE.md).** Most of the code, tests, labels and documents were written by Claude (Claude Code) from the author's instructions.

## Set up

Python 3.11 or newer and [uv](https://docs.astral.sh/uv/). Tested on Windows 11 and, in CI, on Ubuntu and Windows.

1. Put the supplied folder `VAIDH_Agentic_AI_Data_230/` in the root of this repository. It is not part of the repository, and it is never written to.
2. Install and check:

```
uv sync
uv run vaidh doctor
```

3. For live runs, copy `.env.example` to `.env` and add a free Google AI Studio key as `GEMINI_API_KEY`. `replay`, `state`, `impact`, `missing`, the crash matrix and all tests need no key.
4. Optional, for the full library search of the legal investigation: `uv sync --group research`. `doctor` names the local models that are missing and the command for each. Without them the search uses key words only.

## See it work

| What | Command |
|---|---|
| Local API, with the web interface if it is built | `uv run vaidh api` |
| The full story, live | `uv run vaidh story run --workflow adaptive --name my-story` |
| Check a finished story | `uv run vaidh story check my-story` |
| Score a submitted run again, offline | `uv run vaidh replay live-story-2` |
| The matter right after an event | `uv run vaidh state live-story-2 --at E05` |
| What a new document changed, and what it did not | `uv run vaidh impact live-story-2 matter-a-court-notice:v2` |
| Missing evidence that could change a conclusion | `uv run vaidh missing inv-D02-iterative-6ce687` |

## Your own case

A case in the format of the supplied common cases:

```
uv run vaidh try examples/confirmed_hearing.json
uv run vaidh try examples/confirmed_hearing.json --without search_documents
uv run vaidh try examples/confirmed_hearing.json --kill-at after_commit
uv run vaidh try examples/confirmed_hearing.json --strategy baseline
```

`--dry-run` uses a scripted stand-in model and no quota. The supplied checker runs the two systems through `agent.py` and `baseline.py`:

```
uv run python VAIDH_Agentic_AI_Data_230/common/check.py --cases CASES.json --expected EXPECTED.json --output OUT.json --agent .venv/Scripts/python.exe agent.py
```

On Linux and macOS the interpreter is `.venv/bin/python`. Give the checker an absolute path to it.

## Tests

| What | Command |
|---|---|
| All tests, without a model | `uv run pytest -n 2` |
| Kill the worker at every point | `uv run vaidh crash-matrix` |
| Random histories | `uv run vaidh fuzz --n 500 --seed 20261225` |
| The golden set against its sources | `uv run vaidh golden check` |
| Has anything changed since the freeze | `uv run python -m eval.freeze --check results/final/frozen.json` |

## Comparisons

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

## Continue or start again

- **Continue** an interrupted story: `uv run vaidh story run --resume my-story`. Everything that was committed stays, and no committed effect is repeated.
- **Continue a copy** from after an event: `uv run vaidh story run --resume my-story@E05 --name my-copy`.
- **Start clean:** run with a new `--name`. Each run has its own folder with its own database under `runs/`, so nothing carries over. Removing that one folder removes the run. The daily count of model calls is kept outside the runs on purpose.

## Limits

- One lawyer's team on one computer. There is no login: a request says who asks.
- Live runs use the free tier, so their number is small. The labels were written by an AI system and are unreviewed where a file says so.
- Not legal advice. The library is the supplied one, and a judgment outside it is reported as unavailable.
