# Phase 8.4.4 — Exploratory rerun plan (PREPARED, NOT EXECUTED; separate explicit authorization required)

Classification: EXPLORATORY, post-smoke. The fixture (tallylib @ ed1788565d2343c677f6ec9718391eb3a775caa1, snapshot digest 66ece89f…9b89, independent check aa705fc5…2166) was already used and the correction was informed by its outcome: **not a fresh prospective experiment**; results must not be reported as confirmatory.
Engine: api-1.6 / worker_v16 / `patchproof-next-compat-0.8` over budget protocol 0.7 (limits unchanged: 1 job, 3 candidates, 2 verifier requests, 20 logical generations, 60 HTTP attempts, 100k input-token bound, 12k output, 600 s, 2 retries, 0 job retries, 15k soft credit stop).
Start: `LLM_MODEL=deepseek-ai/DeepSeek-V4.1-Flash-1017 python -m uvicorn patchproof.api.app_v16:default_app --factory --host 127.0.0.1 --port 8000`; `cd dashboard && npm run dev`; ensure ports 8000/5173 are free.
Before running: integrity preflight, frozen configuration file, one job, no retries, independent check after termination on the exact final candidate, evidence under a new `results/phase8_4_live/` run directory. Do not tune after the outcome.
