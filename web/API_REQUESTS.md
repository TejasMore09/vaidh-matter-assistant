# What the web app would like from the API

Nothing here blocks a screen: each has a workaround, noted with it.

## Data the screens cannot get

1. **Text of library judgments.** `GET /api/runs/{run}/library/{document_id}?version=` returning the
   text, so a judgment citation can open with the passage highlighted like a matter document.
   *Now:* only the recorded passage is shown.
2. **The tools of a run.** A list for "Switch off a tool". *Now:* the names are written into
   `src/lib/break.ts`.
3. **Budget limits.** Model calls, tool calls, seconds and tokens per request, for each kind of request.
   *Now:* calls come from the trace, 900 seconds is copied from `config/default.toml`, tokens show no limit.
4. **Answer-to-source mapping.** Each sentence or point of an answer with the sources it rests on.
   *Now:* `src/lib/citations.ts` works it out from the request's state.
5. **Approval state at a past event.** `state?event=` returns approvals without `state` and `reason`.
   *Now:* `approvalsAt` in `src/lib/approvals.ts` derives them from receipts and source versions. The
   server's own answer should replace this.

## Sandbox ("Break it")

6. **Send a message again as a fault of its own**, so duplicate delivery can be shown. Today one of
   `kill_worker_at`, `disable_tool` or `amend_document` is required.
7. **Proof that the original is unchanged** in the report (for example the original's state hash
   before and after). *Now:* live mode compares the step number and trace length itself.

## Types

8. **Typed response schemas** for the open objects in `docs/openapi.json` (proposals, approvals,
   state, impact, windows, investigations, sandbox report). *Now:* written by hand in
   `src/lib/api/types.ts`, so a change in the API is not caught by the type check.

## Recorded fixtures

9. A run with **parallel tasks and a replan**. The story run has neither, so the graph's parallel and
   replanned states are covered by unit tests only.
10. A **trace of a sandbox copy**, and a before/after record of the original.
11. A recorded **switched-off tool**.
12. In `investigation_run.json`, `run` is a plain string; elsewhere it is a run object.
    *Now:* the recorded mode accepts both.
