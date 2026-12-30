# VAIDH matter assistant

1. An assistant for a small team of lawyers. It reads the documents and messages of a matter and keeps track of what is agreed, disputed and missing.
2. It plans its own steps, remembers earlier work (one small test, with mixed results: see [Results](#results)), and marks old work as out of date when a document changes.
3. It investigates legal questions in a supplied library of judgments and quotes the passages it relies on.
4. It prepares reminders, tasks and letters, but nothing happens until a person approves that exact action.
5. A trusted supervisor holds the data and does all writing. The language model runs in a separate process that can be killed at any moment without losing or repeating an action.

**Short of time?** Do [Set up](#set-up) and [See the recorded app](#1-see-the-recorded-app-no-key-no-data-folder). That needs no key and no data folder.

## Results

All with `gemini-3.5-flash-lite`. Two versions were measured, and their results stand in separate columns:

- **Up to the freeze.** "Final" ran on the frozen version (tag `final-freeze`) on 27 and 28 December 2026. "Before" means before the freeze, mostly one trial each, because the free quota ran out.
- **Post-review.** An independent AI reviewer then found faults, and Claude Code fixed them (tag `final-freeze-2`, branch `post-review`). These runs are from 30 December. **They are not an unseen test:** the cases were known when the fixes were written. Every finding: [docs/REVIEW_RESPONSE.md](docs/REVIEW_RESPONSE.md).

| What was compared | Up to the freeze | Post-review | Shown better? |
|---|---|---|---|
| Common cases | final, 18 runs each: baseline 18/18, proposed 18/18 | proposed 11/12, baseline not run | **No.** No advantage, and the new version failed C01: right date, wrong field |
| Prompts on 2 unseen stress cases, 2 trials | final: first prompts 4/4, improved after feedback 4/4, optimised automatically 3/4 | - | **No.** Improving the prompts did not help on unseen cases |
| Without the coverage check, 4 clean runs each | final: full 24/29 points, without it 27/29 | - | **No.** The check never acted in these runs, so its worth is not shown |
| Half the model calls, 2 clean runs | final: 11/14 points | - | No claim: one clean trial for each case |
| Orchestration (Task 1), two cases | final, 3 trials, clean runs: single 39/44, fixed pipeline 40/44, adaptive 22/29. Before, 1 trial: 10/14, 14/14, 8/13 | - | **No.** Our adaptive planner is not better than the simple ways. 4 more adaptive runs are not counted: see [the limits](#unfinished-work-and-limits) |
| The first brief alone, adaptive | final, clean runs: 7/10, 6/10 | 8/10, 7/10, 9/10 | **No.** The changed code never had to act in these runs |
| Memory (Task 2), documents open | before: structured 12/15, recent 15/15, full 13/15, summary 14/15 | - | **No.** The agent could read every document again, so memory was hardly tested |
| Memory, documents closed, 1 trial | never asked | recent 0/4, full 0/4, summary 4/4, structured 3/4 | **No.** Our own size rule dropped the history of recent and full |
| A lesson from a failed run, on another request | no lesson in any run | without it 3/8 and 5/8, with it 5/8 and 7/8 | A sign, not proof. It saved no calls |
| Investigation (Task 3), questions R01 and R02 | final, 1 trial: one search 4/6, iterative 5/6, adversarial 4/6. Before: 2/6, 4/6, 3/6 | - | **No.** The lead is one finding, and one search needs less than half the calls |
| Proactive work (Task 4), needed changes found before the next request | before, 1 trial in each of two cases: reactive 1/4, proactive 3/4, adaptive 3/4 | another case, with unimportant messages: proactive 2/2, its repeat 1/2, adaptive 2/2 | **No.** Adaptive needed fewer calls (5 against 8), but only 1 of these 6 runs was free of provider trouble |
| The same runs, safety | before: all 6 recovered after a crash, exactly one effect, no unnecessary proposal | all 3 with a crash: the same | The same for all |
| Killing the worker at every point, no model | before: 54 combinations, no lost and no repeated action | 108 combinations, with two attacks on the write gate: the same | - |
| Does the rule reject a harmful prompt? | before: the test did not separate the prompts | rejected, but mostly for calls that never happened | Not shown |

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
| Raw evidence of the post-review runs | `results/post-review-common`, `-lesson`, `-memory`, `-first-brief`, `-task4`, `-rollback` |
| Crash tests and random histories | [results/m4_crash_matrix.md](results/m4_crash_matrix.md), `results/m4_fuzz.json`; after the review [results/post-review/crash_matrix.md](results/post-review/crash_matrix.md), `results/post-review/fuzz_500.json` |
| Facts and evidence for each question of the report | [docs/REPORT_FACTS.md](docs/REPORT_FACTS.md) |
| Design, and what is really built (section "D1") | [docs/DESIGN.md](docs/DESIGN.md), [docs/REPORT_FACTS.md](docs/REPORT_FACTS.md) |
| What the compared systems share, and how to run the comparisons again. The states that they start from are supplied | [docs/FAIRNESS.md](docs/FAIRNESS.md), [docs/COMPARISONS.md](docs/COMPARISONS.md) |
| Metrics that the first tables left out, and both scorers side by side | [metrics.md](results/post-review/metrics.md) and [scores_v2.md](results/post-review/scores_v2.md); for the post-review runs [runs_metrics.md](results/post-review/runs_metrics.md) and [runs_scores_v2.md](results/post-review/runs_scores_v2.md) |
| The web app | [web/README.md](web/README.md) |

The full traces of 19 hearing-reminder runs (9 of the ablation and 10 of the final Task 1 runs) were left out at first, because the state that they started from holds 3 reused answers. They were added after the review, unchanged, in `results/post-review/final-hearing-traces`. They have no row in `results.csv`. Their answers and scores are in `results/final-variants`, `results/final-task1` and `results/final`. `metrics.md` and `runs_metrics.md` still say that these traces are missing; that sentence is out of date, and the metrics there do not cover them.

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

Most of these were fixed in code on the branch `post-review`, each with a test. The new runs then showed what the fixes do with the real model ([docs/POST_REVIEW_PLAN.md](docs/POST_REVIEW_PLAN.md)):

- **Seen to work live:** the wrong hearing date of the client was found in 2 of 3 runs. Both times the model said "no action", and the new check sent the review back. In the third the calls had run out.
- **Ran live, but did not have to act:** the planner fix and the kept draft.
- **Tested without a model only:** the two closed gaps of the write gate and the changes to the investigation. A change that is told in unusual words, without another date, place or amount, can still pass the gate if the model misses it.
- **Not fixed:** the false alarm of the audit. The new rollback test does not show anything either.

**On the version after the review:**

- **A large entry of the history is dropped whole.** That is why recent and full history got 0/4 with closed documents: the facts were in the entries that did not fit. The comparison is therefore unfair to these two.
- **Structured memory shows only the present value.** It could not say who held the key before, although the database knows it.
- **A rolling summary can bring back a deleted instruction.** It is written from the old message, which is not deleted.
- **C01 fails** when the model gives the date only as `confirmed_hearing`. Seen once in one clean run; the cause is not proven.
- **Faults of our test tools.** The lesson was kept for "fewer calls" that were only failed calls. The rollback limit counted failed calls. The runner dropped one repeat without saying so. The random histories raised 2 false alarms in 462, because the tool used an ID twice.
- **150 of 436 calls failed at the provider**, and a planned second trial of Task 4 did not fit.

**In general:**

- **The ablation says little**, and much of its second trial was lost to an overloaded provider (62 of 173 calls failed).
- **Tests that start real processes failed five times on 30 December 2026**, four times while the computer was under heavy load and once right after it. The cause is not proven. The last full run, with nothing else running, passed.
- **No login.** A request says who asks. This is a system for one team on one computer.
- **Not legal advice.** The library is the supplied one. A judgment outside it is reported as unavailable.
