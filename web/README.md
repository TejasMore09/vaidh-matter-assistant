# VAIDH web app

A static Next.js app for the matter assistant. It has two modes: **recorded** plays saved runs with no
backend, **live** talks to the API.

Needs Node 22 or later. Run these from `web/`.

## Recorded mode, no backend

```
npm ci
npm run build
npm run serve          # http://127.0.0.1:4173
```

## Live mode

The API serves the built app, from the repository root:

```
uv run vaidh api       # http://127.0.0.1:8765
```

For development, with the API running, `npm run dev` serves http://localhost:3000 and talks to
`http://127.0.0.1:8765`. Set `NEXT_PUBLIC_API_BASE` to use another address.

The mode is chosen with the switch in the header, or `?mode=recorded` / `?mode=live`. Without either,
the app is live if the API answers.

The screens are Workspace (`/`), Ask (`/ask/`), Live run, Approvals, Break it, Investigation, Time
travel and Experiments. Experiments shows `results/results.csv` and `results/SUMMARY.md` as they were at
the last build.

## New recordings

One command, with the API's Python environment in `.venv` (`uv sync`):

```
npm run rerecord -- STORY INVESTIGATION [WINDOW]
```

Each is a run folder, or a name under `runs/`. WINDOW (the story run if left out) is a run with a
reviewed window; it feeds Time travel and Break it. The command checks the runs (saved, finished, not
being worked on, audit chain intact, holding what each screen needs), records copies of them into
`recordings/`, rebuilds, and opens every screen as every person. If a check fails, nothing changes.
Break it is recorded by breaking one more copy with the stand-in model; no model is called.

`recordings/` wins over `docs/fixtures`. Delete it to go back to the fixtures. Results need no new
recording: `npm run build` reads them again.

## Real runs in live mode, without a model

From the repository root, after `npm run build` in `web/`:

```
.venv\Scripts\python.exe -B web\scripts\serve_runs.py live-story-2 inv-R03-adversarial-180439
```

It serves copies of those runs with the stand-in model on http://127.0.0.1:8765. With it running,
`npx playwright test -c playwright.real.config.ts` (from `web/`) checks every screen as each person.

## Checks

```
npm run lint
npm run typecheck
npm test               # unit tests
npm run build          # the tests below use web/out
npm run test:e2e       # Playwright, on the installed Edge (set PW_CHANNEL to change)
npm run test:smoke     # every screen as every person, over whatever was recorded
npm run screenshots    # writes screenshots/, and checks accessibility
```

## Notes

- `src/lib/api/schema.d.ts` is generated from `docs/openapi.json`. `public/fixtures/` (one file for
  each person) and `public/results/` are made from the recordings and `results/`. All before each build.
- `test:e2e` uses its own frozen recording (`tests/fixtures/`), so it keeps passing after `rerecord`.
  `screenshots` names records of the current recordings and may need new names after it.
- Raw runs linked from Experiments are plain files in the build. The screen shows the links to the team
  of the matter only, but anyone with an address can open the file.
- `scripts/fix-export.mjs` runs after the build. On Windows, Next writes some export files as nested
  folders, which made every navigation a full reload.
- API gaps and workarounds are in `API_REQUESTS.md`.
