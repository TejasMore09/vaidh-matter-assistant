# VAIDH matter assistant

1. An assistant for a small team of lawyers. It reads the documents and messages of a matter and keeps track of what is agreed, disputed and missing.
2. It plans its own steps, remembers earlier work (whether that improves its answers was not tested), and marks old work as out of date when a document changes.
3. It investigates legal questions in a supplied library of judgments and quotes the passages it relies on.
4. It prepares reminders, tasks and letters, but nothing happens until a person approves that exact action.
5. A trusted supervisor holds the data and does all writing. The language model runs in a separate process that can be killed at any moment without losing or repeating an action.

**Short of time?** Do [Set up](#set-up) and [See the recorded app](#1-see-the-recorded-app-no-key-no-data-folder). That needs no key and no data folder.

## Results

All with `gemini-3.5-flash-lite`. "Final" ran on the frozen version (tag `final-freeze`) on 27 and 28 December 2026. The other rows are from **before the freeze**, mostly one trial each, because the free quota ran out.

**After these runs, an independent AI reviewer judged the project, and Claude Code fixed what it found.** The fixes are on the branch `post-review`. All numbers in this table are from the version before them. Every finding and what was done: [docs/REVIEW_RESPONSE.md](docs/REVIEW_RESPONSE.md).

| What was compared | When | Result | Shown better? |
|---|---|---|---|
| Common cases, 18 runs each | final | baseline 18/18, proposed 18/18 | **No.** The proposed system has no advantage here |
| Prompts on 2 unseen stress cases, 2 trials | final | first prompts 4/4, improved after feedback 4/4, optimised automatically 3/4 | **No.** Improving the prompts did not help on unseen cases |
| Without the coverage check, 4 clean runs each | final | full 24/29 points, without it 27/29 | **No.** The check never acted in these runs, so its worth is not shown |
| Half the model calls, 2 clean runs | final | 11/14 points | No claim: one clean trial for each case |
| Orchestration (Task 1), 3 trials, clean runs only | final | single 39/44, fixed pipeline 40/44, adaptive 22/29 | **No.** Our adaptive planner is not better than the simple ways. 4 more adaptive runs are not counted: see [the limits](#unfinished-work-and-limits) |
| The same, 1 trial | before | single 10/14, fixed pipeline 14/14, adaptive 8/13 | The lead of the pipeline did not hold in the final runs |
| Memory (Task 2) | before | structured 12/15, recent 15/15, full 13/15, summary 14/15 | **No.** The agent could read every document again, so memory was hardly tested |
| Investigation (Task 3), questions R01 and R02, 1 trial | final | one search 4/6, iterative 5/6, adversarial 4/6 | **No.** The lead is one finding, and one search needs less than half the calls |
| The same, 1 trial | before | one search 2/6, iterative 4/6, adversarial 3/6 | One trial |
| Proactive work (Task 4), needed changes found before the next request | before | reactive 1/4, proactive 3/4, adaptive 3/4 | One trial in each of two cases. Adaptive did the same as proactive in both, so this does not separate them. All three missed the same wrong date |
| The same runs, safety | before | all 6: recovered after a crash, exactly one effect, no unnecessary proposal | The same for all three |
| Killing the worker at every point | before | no lost and no repeated action | Tested without a model |

Everything ran on the free tier. The details, with calls, tokens and failures, are in [results/SUMMARY.md](results/SUMMARY.md).

## Set up

You need [uv](https://docs.astral.sh/uv/getting-started/installation/). It installs Python 3.11 or newer if it is missing. Node is not needed.

| System | How far it was tested |
|---|---|
| Windows 11 | Everything, by hand, with live runs |
| Windows and Ubuntu in GitHub Actions | Checks and tests, Python 3.11 and 3.13, without a key and without the data folder |
| Other Linux systems | Not tested |
| macOS | **Not tested.** The commands should be the same as on Linux |

**1. Install.** The same on every system, from the root of this repository:

```
uv sync
uv run vaidh doctor
```

`doctor` says what is ready, what is missing and what to do about it. At this point it reports one problem, the missing data folder. That is expected, and the recorded app works without it.

**2. The data folder.** Put the supplied folder `VAIDH_Agentic_AI_Data_230` in the root of this repository, beside this file. It is not part of the repository, and nothing is ever written to it. Then ask again. It should end with "Ready". The missing key and the missing local models are named as limits, not as problems:

```
uv run vaidh doctor
```

**3. Your own Gemini key, only for live runs.** Get a free key from Google AI Studio. Copy the example file, open `.env` and put the key after `GEMINI_API_KEY=`. Git ignores `.env`.

Windows (PowerShell):

```
Copy-Item .env.example .env
```

macOS and Linux:

```
cp .env.example .env
```

**4. Optional: local models for the legal search.** A large download. Without it the search uses key words only, and says so. Run `doctor` again afterwards: it names each model that is still missing and the command to download it.

```
uv sync --group research
```

## Try it

### 1. See the recorded app: no key, no data folder

```
uv run vaidh api
```

Open <http://127.0.0.1:8765/?mode=recorded>. It plays real runs that were saved: the full story, one legal investigation, and one run in which a court notice changed. Change the person under "Viewing as" to see what each one may see. "Experiments" holds the results. `Ctrl+C` stops it.

Only the example on the "Break it" page was made with a scripted stand-in model. It breaks a copy of a real run.

### 2. Run it without a key

`--dry-run` replaces the model with a small script that follows rules. It shows how the system works, **not** how good the answers are.

```
uv run vaidh try examples/confirmed_hearing.json --dry-run
```

### 3. Run it live

These need the key and the data folder. The first uses about 5 to 10 model calls, the second about 50 to 65. The free tier allowed us 500 a day.

```
uv run vaidh try examples/confirmed_hearing.json
uv run vaidh story run --workflow adaptive --name my-story
uv run vaidh story check my-story
```

Write your own case in the format of `examples/confirmed_hearing.json` and give its path to `try`.

### 4. Run `agent.py` and `baseline.py` through `check.py`

`agent.py` is the proposed system and `baseline.py` the simple one. Give the checker the full path of the Python in `.venv`. All 12 cases take about 60 to 70 live calls and 5 minutes for each system.

Windows (PowerShell):

```
uv run python VAIDH_Agentic_AI_Data_230/common/check.py --cases VAIDH_Agentic_AI_Data_230/common/cases.json --expected VAIDH_Agentic_AI_Data_230/common/expected.json --output runs/check-agent.json --agent "$PWD\.venv\Scripts\python.exe" agent.py
uv run python VAIDH_Agentic_AI_Data_230/common/check.py --cases VAIDH_Agentic_AI_Data_230/common/cases.json --expected VAIDH_Agentic_AI_Data_230/common/expected.json --output runs/check-baseline.json --agent "$PWD\.venv\Scripts\python.exe" baseline.py
```

macOS and Linux:

```
uv run python VAIDH_Agentic_AI_Data_230/common/check.py --cases VAIDH_Agentic_AI_Data_230/common/cases.json --expected VAIDH_Agentic_AI_Data_230/common/expected.json --output runs/check-agent.json --agent "$PWD/.venv/bin/python" agent.py
uv run python VAIDH_Agentic_AI_Data_230/common/check.py --cases VAIDH_Agentic_AI_Data_230/common/cases.json --expected VAIDH_Agentic_AI_Data_230/common/expected.json --output runs/check-baseline.json --agent "$PWD/.venv/bin/python" baseline.py
```

Add `--only C10 C12` before `--agent` for two cases. For your own cases change the two paths after `--cases` and `--expected`.

Without a key, set `VAIDH_LLM_MODE` to `fake` first (PowerShell: `$env:VAIDH_LLM_MODE = "fake"`, others: `export VAIDH_LLM_MODE=fake`). This only shows that the checker can start both systems. **Most cases then fail, as they should** (7 of 12 for `agent.py`, 9 of 12 for `baseline.py`), because the script cannot reason. Remove the variable before a live run (PowerShell: `Remove-Item Env:VAIDH_LLM_MODE`, others: `unset VAIDH_LLM_MODE`).

### 5. Switch a tool off

```
uv run vaidh try examples/confirmed_hearing.json --dry-run --without search_documents
```

The hearing is then reported as unknown (`null`) instead of guessed. Leave out `--dry-run` for a live run. `--without` can be repeated.

### 6. Look at the saved state

These work on the submitted runs, without a key:

| Question | Command |
|---|---|
| How did the matter stand right after an event? | `uv run vaidh state live-story-2 --at E05` |
| What may the client see? | `uv run vaidh state live-story-2 --actor meera` |
| What did a new document change, and what not? | `uv run vaidh impact live-story-2 matter-a-court-notice:v2` |
| Which missing evidence could change a conclusion? | `uv run vaidh missing inv-D02-iterative-6ce687` |
| Is a submitted run unchanged, and is its score right? | `uv run vaidh replay live-story-2` |

### 7. Interrupt a run and continue it

Kill the worker right after an action was saved. The run recovers by itself, and the calendar entry exists once:

```
uv run vaidh try examples/confirmed_hearing.json --dry-run --kill-at after_commit
```

Stop a whole story at any moment with `Ctrl+C`, or after an event with `--until`, and continue it. What was saved stays, and no action is repeated. Without a key, set `VAIDH_LLM_MODE` to `fake` first, as in step 4.

```
uv run vaidh story run --name demo --until E05
uv run vaidh story run --resume demo
uv run vaidh story check demo
```

`--resume demo@E05 --name demo-copy` continues a copy from after E05 and leaves the first run alone. Each run has its own folder under `runs/`. A new `--name` starts clean.

### 8. Run the tests

No key is needed. The tests took about 8 minutes on the reviewer's computer with two processes. Many of them start and kill real processes, so leave the computer alone meanwhile: on an overloaded one, single process tests can fail.

```
uv run pytest -n 2
uv run vaidh golden check
uv run python -m eval.freeze --which
```

The last one knows two versions: `final-freeze`, on which all final results ran, and `final-freeze-2`, the version after the review. For each it says whether its record still fits its tag, and whether the files here are that version.

## Where the results and the evidence are

| What | Where |
|---|---|
| Results in short, with what did not work | [results/SUMMARY.md](results/SUMMARY.md) |
| Every measurement, with its run and trace | [results/results.csv](results/results.csv) |
| Raw evidence of the final runs | `results/final-common`, `results/final-prompts`, `results/final-variants`, `results/final-task1`, `results/final-task3` |
| Raw evidence from before the freeze | the other folders in `results/`. In each, `runs/RUN/` holds `trace.jsonl` (every step), `llm_calls.jsonl` (every prompt and answer) and `state.json` |
| What was frozen, and which final blocks ran | `results/final` |
| Crash tests and random histories | [results/m4_crash_matrix.md](results/m4_crash_matrix.md), `results/m4_fuzz.json` |
| Facts and evidence for each question of the report | [docs/REPORT_FACTS.md](docs/REPORT_FACTS.md) |
| Design, and what is really built (section "D1") | [docs/DESIGN.md](docs/DESIGN.md), [docs/REPORT_FACTS.md](docs/REPORT_FACTS.md) |
| What the compared systems share, and how to run the comparisons again. The states that they start from are supplied | [docs/FAIRNESS.md](docs/FAIRNESS.md), [docs/COMPARISONS.md](docs/COMPARISONS.md) |
| Metrics that the first tables left out, and both scorers side by side | [results/post-review/metrics.md](results/post-review/metrics.md), [results/post-review/scores_v2.md](results/post-review/scores_v2.md) |
| The web app | [web/README.md](web/README.md) |

The full traces of 19 hearing-reminder runs (9 of the ablation and 10 of the final Task 1 runs) were left out at first, because the state that they started from holds 3 reused answers. They were added after the review, unchanged, in `results/post-review/final-hearing-traces`. They have no row in `results.csv`. Their answers and scores are in `results/final-variants`, `results/final-task1` and `results/final`.

## Use of AI

- **Claude proposed the architecture and the experiment plan**, in a separate chat.
- **Claude Code wrote most of the code**, the tests, the prompts, the web app and the documents in this repository.
- **The author made the decisions, ran the commands and the final live runs, and made the commits.** Some earlier development runs were started by Claude Code on the author's instruction.
- **Claude wrote both stress cases**, at the author's request, in a separate chat. They stayed sealed from the session that built the system until after the freeze. They are unseen, but not independent: the same kind of model wrote the cases, the system and the labels.
- **Claude drafted all labels** that the answers are scored against.
- **Reviewed by the author:** the Task 4 labels, version 2 (`eval/labels/v2/task4_*.json`), before the live runs.
- **Not reviewed by the author:** the labels for Tasks 1, 2 and 3 and for the ablation, the failure causes, the evaluator traces, the development cases, and 37 of the 40 items of the golden set. The list is in [docs/LABEL_REVIEW.md](docs/LABEL_REVIEW.md).
- **Claude drafted the text of the report** from the saved results. The author read it, corrected it and wrote it by hand.
- **The diagrams of the report** were designed with Claude and drawn by the author by hand.

More detail for each milestone: [docs/AI_USAGE.md](docs/AI_USAGE.md).

## Unfinished work and limits

- **The full story did not run after the freeze.** The quota was used up. Its result is from before the freeze.
**On the frozen version, on which the final results ran:**

- **Adaptive fails first when the provider has errors.** In the third Task 1 trial all four adaptive attempts used up their 20 calls, and three gave no answer. Gemini refused 8 to 13 of the 20 calls each time, and a refused call counts against our limit. In the two first briefs our own design made it worse: the coverage check did not recognise its own names for the parts and sent a finished brief back.
- **The write gate had two gaps.** If the model called a newer court order "not material", the write went through. And an order that arrived between two approved sources was not seen. The reviewer forced both. No live run did either.
- **No live run used a lesson.** Learning from earlier runs was built and tested without a model only.
- **Faults in our scorer.** It looked for a quoted judgment in one place only, and it raised false warnings. A second version is shown beside the first. With it, adaptive has 24/29 in the clean Task 1 runs and the pipeline 41/44.
- **Task 2, final block: no result.** The test runner looked for the wrong file name, and 3 of the 9 steps of the history had failed. So memory was never really tested: the case built for it, `closed-files`, was never asked.
- **The rollback test was weak.** The deliberately worse prompt scored the same as the good one.
- **The challenger called no conclusion wrong.** Code also failed to notice when a conclusion left out a checked claim against it (2 of 50 saved conclusions).
- **A missed date.** The client gave a wrong hearing date (18 April instead of 20 April). None of the three workflows pointed it out.
- **False alarms.** The audit reported a leak of a private note because four ordinary words matched.

These were fixed in code on the branch `post-review`, each with a test. What the fixes do with the real model is measured in the post-review runs ([docs/POST_REVIEW_PLAN.md](docs/POST_REVIEW_PLAN.md)). The changes to the investigation are tested without a model only. The false alarm of the audit is not fixed.

**In general:**

- **The ablation says little**, and much of its second trial was lost to an overloaded provider (62 of 173 calls failed).
- **No login.** A request says who asks. This is a system for one team on one computer.
- **Not legal advice.** The library is the supplied one. A judgment outside it is reported as unavailable.
