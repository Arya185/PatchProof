# Decisions

1. **Project root = `PatchProof/`.** That directory holds the venv, `cases/`, `scripts/` and its own
   `.git`. An older stray `../src/patchproof/registry.py` and empty `../tests/` in the parent
   directory were left untouched and are superseded by `PatchProof/src/patchproof/registry.py`.
2. **Index hygiene.** `.venv/`, `evaluator_private/`, `logs/` and `sie_models.json` had been staged in
   the inner repo. They were un-staged (`git rm --cached`; working files untouched) and a
   `.gitignore` was added. Nothing was committed.
3. **argparse CLI**, `requests`, `pydantic` — no Typer/httpx/LangChain/vector DB; fewer moving parts.
4. **SIE endpoints from official docs**: `GET /v1/models`, `POST /v1/encode/{model}`,
   `POST /v1/score/{model}`, Bearer auth, `Accept: application/json`. Default model IDs
   (`BAAI/bge-m3`, `BAAI/bge-reranker-v2-m3`) are the IDs used in the docs; they are validated
   against live discovery capabilities before use, and are configurable.
5. **Retries**: only 429 and 503 (plus timeouts/connection errors) are retried; max 3 retries;
   `Retry-After` honoured but capped at 60 s; 401/403 never retried.
6. **Sandbox image** `patchproof-sandbox:py39` (python:3.9-slim + mpmath + pytest) — SWE-bench uses
   Python 3.9 for SymPy. Built by a trusted command with network; run with none.
7. **Tests run on a read-only mount** of the candidate workspace; edits happen host-side through
   `apply_patch` only.
8. **Line count**: physical `.py` lines; total and non-test reported separately; the 50k claim is read
   from the measured number only.
9. **Held-out grading** is kept as a separate type that exposes no feedback channel.
10. `prepare_cases.py` now defaults private output to `../PatchProof-Evaluator/evaluator_private`
    (was `./evaluator_private`). Not re-run. Existing private files inside the repo tree are
    untouched; moving them is left to the user (see PHASE1_STATUS).
