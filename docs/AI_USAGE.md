# AI and reused-work disclosure

One entry per milestone. It says what AI tools produced, what was reused, and what was checked.

## M1: trusted core and common benchmark (24 Dec 2026)

**Tool.** Claude Code (Claude Opus 5.6) in one session, working from `docs/DESIGN.md` and a written milestone brief by the author.

**Produced by the AI**
- All code under `src/`, both adapters, the prompt files, the database schema, the tests, the CI file and this entry.
- The edits to sections 2, 3 and 11 of the design for the new model roles. The change itself was the author's decision.
- The choices listed under "Decisions made while building" below.

**Provided by the author**
- The approved design, the milestone order, the hard rules, and the model roles and limits.
- All commits. The AI did not run `git add`, `git commit` or `git push`.

**Reused work.** Libraries only: `google-genai`, `pydantic`, `python-dotenv`, `tzdata`; for development `pytest`, `pytest-xdist`, `hypothesis`, `psutil`, `ruff`, `pyright`. No agent framework, template or copied project code.

**Model used by the application.** `gemini-3.5-flash-lite` on the free tier, for every role in both systems.

**Use of scoring files**
- `common/expected.json`: field names and value types were printed once, without values. The public checker was then run during development, so its list of failed checks was visible.
- Three wording changes and one code change followed from checker feedback. All are general rules, but they were prompted by public cases, so the public scores are development scores and not a test on unseen data:
  1. After the dry run failed C11: an action without approval is proposed and reported, not dropped.
  2. After live run 1 failed C07 in both systems: a question that the records leave open is `abstained`, however well it is explained. The proposed system also sends "success with an empty value" back to the model once.
  3. After C11 failed on a repeat: an action not carried out for lack of approval is `needs_approval`, also when the request itself made it conditional. The planner is told how many calls its tasks can use.
  4. After live run 2 failed C09 in both systems: the proposed system reports the date of a proposal it saved from the saved action, instead of relying on the model to repeat it. This came after the last full run, so the full-run numbers do not include it.
- `research/reference_evidence.json` was not opened.

**Disclosed help for the model.** Every request sees the same catalogue of ten answer fields with neutral descriptions (`src/vaidh/core/catalogue.py`). Its names match the field names that the public checker scores.

**Slips**
- A secret scan was once run over the whole folder, so the scanner also read `.env`. Its output was redacted and showed only file names and rule names. Later scans covered only the files meant for git.

**Decisions made while building (not in the design)**
- *Limits.* The shared rate limiter is a SQLite file in `runs/`. Every attempt counts, including one the provider refuses. Both systems use thinking level `medium` and no sampling settings. A run stops itself after 165 s.
- *Records.* Earlier sessions are stored as records with transcript-level authority. Saved memory with no recorded source ranks as signed. A record can replace another only within one matter and with at least equal authority. A record with no stated visibility is `matter_shared`.
- *Write gate.* A newer record of equal authority that no approver has reviewed blocks a write, even if it turns out to be unrelated. An approval without an action ID gets one derived from the approval ID. Memory can be deleted only by trusted code; there is no tool for it.
- *Answers.* A value must appear inside its quote. The proposed system gets one correction, then the value is withheld and the outcome becomes `abstained`. The baseline has no such check.
- *Memory repair.* In the proposed system, code brings saved values and artifacts in line with checked facts. The baseline must do this through the model.
- *Modes.* A `record` mode reuses identical recorded calls. Replayed calls are reported apart from live ones.
- *Isolation.* The worker has no key and no database handle. Python audit hooks block SQLite and the scoring files inside it. This is not an operating-system sandbox.
