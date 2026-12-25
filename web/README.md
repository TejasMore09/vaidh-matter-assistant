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

## Checks

```
npm run lint
npm run typecheck
npm test               # unit tests
npm run build          # the tests below use web/out
npm run test:e2e       # Playwright, on the installed Edge (set PW_CHANNEL to change)
npm run screenshots    # writes screenshots/, and checks accessibility
```

## Notes

- `src/lib/api/schema.d.ts` is generated from `docs/openapi.json`; `public/fixtures/` is copied from
  `docs/fixtures/`. Both happen before each build.
- `scripts/fix-export.mjs` runs after the build. On Windows, Next writes some export files as nested
  folders, which made every navigation a full reload.
- API gaps and workarounds are in `API_REQUESTS.md`.
