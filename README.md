# PatchProof

> Green tests don't always mean correct code.

**Evidence-Guided Adversarial Verification for Autonomous Software Repair** — Infer-a-thon, Agentic Engineering track.

PatchProof will repair real historical repository bugs and challenge apparently successful repairs
with independently grounded behavioural evidence, executable counterexamples and mutation-informed
verification (proposed technique: *Evidence-Guided Counterexample Verification*, ECV). Novelty of ECV
is **provisional and unclaimed**; no benchmark results exist yet.

**Current state: Phase 1 (infrastructure) only.** There is no repair agent, no counterexample
generator and no mutation engine yet. See [docs/PHASE1_STATUS.md](docs/PHASE1_STATUS.md) for what is
implemented, unit tested, integration tested, live verified and pending.

## Install

```bash
cd PatchProof
python3.12 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"            # package + pytest, pytest-cov, ruff
pip install "swebench==3.0.17"     # trusted evaluation harness (pinned; see requirements-lock.txt)
cp .env.example .env               # then fill in SIE_API_KEY (never commit .env)
```

## Commands

```bash
patchproof doctor                  # config, Docker, SWE-bench, registry checks
patchproof doctor --live-sie       # REAL SIE auth + embedding + rerank (BLOCKED without a key)
patchproof cases list | validate
patchproof cases prepare --case sympy__sympy-20590
patchproof sandbox build           # network-less repair sandbox image
patchproof evaluate gold --case sympy__sympy-20590   # infrastructure validation only
patchproof security demo           # simulated disallowed actions rejected before execution
```

## Tests

```bash
pytest tests/unit                  # unit
pytest tests/security              # security (Docker tests report BLOCKED if Docker is absent)
pytest tests/integration -rs       # integration; skips = BLOCKED = NOT verified
pytest --cov=patchproof
ruff check src tests
```

A skipped integration test is **never** evidence of success. Live-SIE tests are skipped (BLOCKED)
when `SIE_API_KEY` is absent.

## Docs

[ARCHITECTURE](docs/ARCHITECTURE.md) · [THREAT_MODEL](docs/THREAT_MODEL.md) ·
[BENCHMARK_PROTOCOL](docs/BENCHMARK_PROTOCOL.md) · [PHASE1_STATUS](docs/PHASE1_STATUS.md) ·
[DECISIONS](docs/DECISIONS.md)
