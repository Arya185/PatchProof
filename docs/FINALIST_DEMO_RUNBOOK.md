# Finalist demo runbook (recorded evidence; no live execution)

Everything shown is **recorded evidence**. Never click approve/export, never renew the expired approval, never run paid scripts, never restart servers without separate approval.

## Three fallback levels
| Level | What | Needs | URL |
|---|---|---|---|
| **A** | Local dashboard (existing Vite dev server, already running on :5173) | the running server | `http://localhost:5173/#/present/1` (Presentation) · `http://localhost:5173/#/research/finalist` (Finalist Evidence) |
| **B** | Static recorded-demo build served locally, **no backend, no internet** | Python 3 only | `http://127.0.0.1:4173/#/present/1` |
| **C** | Existing video and verified screenshots | a media player | `video-output/PatchProof_Inferathon_Final_Demo.mp4` (repo parent folder), `evidence/finalist/phase9_5/screenshots/`, `dashboard/qa-screenshots-*` |

The public Vercel deployment is a supplementary fallback and **does not contain the Phase 9 evidence** (not redeployed in Phase 9.5).

## Level A: local dashboard
Already running: Vite on `http://localhost:5173` (pid recorded at session start) and the API on `:8000`. Presentation Mode and the Finalist tab need only the static files under `/data`; the API is not used. Level A loads web fonts from Google Fonts (cosmetic; falls back to system fonts offline).
Check: `curl -s -o /dev/null -w "%{http_code}\n" http://localhost:5173/data/finalist.json` → `200`.

## Level B: offline static build
Prebuilt in `dashboard/dist-offline` (demo mode, external font import removed; no external URL in HTML/CSS).
```bash
cd <repo>                     # the PatchProof directory
python3 -m http.server 4173 --bind 127.0.0.1 -d dashboard/dist-offline
# open http://127.0.0.1:4173/#/present/1
```
Rebuild if the sources change (credential-free, network-denied):
```bash
python scripts/validate_isolated.py --cwd dashboard -- sh -c "env VITE_DEMO_MODE=true npx vite build --outDir dist-static --emptyOutDir"
python scripts/validate_isolated.py --allow-write dashboard/dist-offline -- python scripts/make_offline_static.py dashboard/dist-static dashboard/dist-offline
```
After rebuilding, **hard-reload the browser**: file names are content-hashed, but an unchanged name with new contents can be served from the browser cache (we saw exactly this once).
The page cannot be opened from `file://` (it fetches `/data/*.json` from the same origin); use the loopback server.

## Pre-flight (10 minutes before)
1. Start (or check) Level B; open `#/present/1`; press → through all 7 scenes; press `Esc` (returns to Finalist Evidence); `Home` returns to scene 1.
2. Open Level A in a second tab as the primary or backup; confirm 11 Research Lab tabs and the Finalist Evidence tab.
3. Browser zoom 100-110 %, hide bookmarks bar, close notifications; share the single browser window on Meet.
4. Confirm labels visible: scene 3 shows "RECORDED REPLAY"; header says "RECORDED EVIDENCE: nothing on these screens runs live".
5. Have the video (Level C) ready in a paused player and the screenshots folder open.

## Presentation mode
Routes: `#/present` (scene 1) and `#/present/N` (N = 1..7). Keys: Right/PageDown/Space/N = next, Left/PageUp/P = previous, Home/End, Esc = exit. Scenes: 1 problem, 2 solution, 3 recorded workflow (job `job_5bfd5d5ac54fdca5`), 4 innovation, 5 Superlinked, 6 real-world evaluation, 7 closing. Script: `docs/FINALIST_PITCH_7MIN.md`.

## If something breaks
| Symptom | Action |
|---|---|
| Blank page or unstyled page | hard reload; if still broken switch Level A ↔ B |
| Data error ("Finalist evidence unavailable") | check the server is up and `/data/finalist.json` returns 200; switch level |
| Level A server down | do **not** restart it; use Level B |
| Both A and B fail | play Level C video; narrate from the script |
| Screen share fails | read the spoken script; refer to the submission documents |

## Do not
- Start repair jobs, approve or export anything, or "renew" the expired approval for the demo.
- Run any script that needs provider credentials or network.
- Claim the Vercel site has the new evidence.

## Evidence for these claims
`evidence/finalist/phase9_5/screenshots/` (1440x900, 1280x800, 390x844), `validation_outputs/browser_validation.log` (no console errors, no overflow, no external requests, keyboard navigation verified), `isolation_verification.json`.
