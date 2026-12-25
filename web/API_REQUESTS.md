# What the web app would like from the API

Nothing here blocks a screen: each has a workaround, noted with it.

## Access

1. **Review records are scoped by the document only.** `GET /api/runs/{run}/state` returns every row of
   `reviews` for a document the person can read (`src/vaidh/supervisor/view.py`, the `"reviews"` list).
   So the client (Meera) receives the reviewer's `reason`, which in the recorded story says the change
   affects "the scheduled hearing reminder", a team record she cannot read. The reviews inside
   `/windows` are already filtered by their own visibility. *Now:* Workspace does not show review
   reasons, but the text still reaches the browser.

## Data the screens cannot get

2. **Answer-to-source mapping.** Each sentence or point of an answer with the sources it rests on.
   *Now:* `src/lib/citations.ts` works it out from the request's state.
3. **Approval state at a past event.** `state?event=` returns approvals without `state` and `reason`.
   *Now:* `approvalsAt` in `src/lib/approvals.ts` derives them from receipts and source versions. The
   server's own answer should replace this.
4. **The hearing as a record.** The confirmed hearing date and place are not stored as data. *Now:*
   Workspace takes them from the reminder proposal that cites the current court notice, else from what
   the latest request after the notice recorded, else it quotes the notice.
5. **What changed since a visit.** *Now:* the browser remembers the last step seen.

## Sandbox ("Break it")

6. **Proof that the original is unchanged** in the report (for example the original's state hash
   before and after). *Now:* live mode compares the step number and trace length itself.

## Types

7. `ConclusionEffect` has no `turn`, though the saved effect holds one.
8. Text written by the model can hold internal names (`matter-a-court-notice`, `sc-…`,
   `court_reasoning`). *Now:* `plainText` in `src/lib/titles.ts` puts them into words. Quotes are never
   changed.
