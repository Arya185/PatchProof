# Phase 5 status: dashboard (5, 5.1A, 5.1B, 5.1C)

Complete. See `docs/DASHBOARD.md` for commands and page descriptions.

## Tests
`tests/unit/test_dashboard_data.py`: 17 passed (input allowlist, traversal/absolute/symlink denial, missing artifact, invalid JSON, digest mismatch, output keys, secret and private-path exclusion, denominators, phase separation, NO_CANDIDATE vs UNRESOLVED, N/A false-acceptance, synthetic separation, dist inventory). TypeScript check and production build pass. Ruff clean on the new script and test.

## Browser inspection (headless gstack browse, production preview)
Viewports 1440x900, 1280x800, 390x844; all six tabs each; 18 screenshots in `dashboard/qa-screenshots/`. Findings and fixes:
- **Crash on load** (React error #310): the tab state hook sat after early returns. Moved above them. Console errors then 0.
- Horizontal overflow of 13 px on narrow Verification Lab (long reason codes): added `break-all`. Overflow 0 on all pages and viewports afterwards.
- Funnel bars not drawn in a screenshot taken mid-animation: disabled chart animation.
- Remembered tab survives reload; case buttons switch issue text; 18199 shows NO CANDIDATE. 0 failed requests, 0 console errors.
Not done: contrast was judged by eye only (no automated audit); screenshots of the final build were only partly reviewed (Overview, Verification Lab).

## Data isolation
`dashboard/dist` inventory: index.html, two assets, `data/dashboard.json` only; verified by test, not by SPA fallback. No evaluator, raw evaluation, patch, log or credential files.

## Integrity
`ecv protocol originals`: UNCHANGED (60 files). `ecv protocol verify`: ACTIVE_OK. Recovered outcome digest 618ee82a… verified. Phase 4 `official_outcomes.json` placeholder unchanged. No grading, paid calls, or commits.

## Phase 6.2A: PatchProof Obsidian redesign
Presentation-only black neumorphic restyle (tokens and `neu-*` classes in `dashboard/src/index.css`, sidebar navigation, featured 20590 panel, 535-test full-suite figure). Data, caveats and pages unchanged. Screenshots: `dashboard/qa-screenshots-obsidian/` (original `qa-screenshots/` kept as the earlier design record). Browser check: 6 pages x 3 viewports, 0 console errors, no horizontal overflow.
