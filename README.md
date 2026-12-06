# PatchProof

> Green tests don't always mean correct code.

**Evidence-Guided Adversarial Verification for Autonomous Software Repair** — Infer-a-thon, Agentic Engineering track.

PatchProof will repair real historical repository bugs and challenge apparently successful repairs
with independently grounded behavioural evidence, executable counterexamples and mutation-informed
verification (proposed technique: *Evidence-Guided Counterexample Verification*, ECV). Novelty of ECV
is **provisional and unclaimed**; no benchmark results exist yet (no repair has been independently graded).

**Current state: Phase 3 (ECV) implemented.** Independent frozen-suite verification with mutation adequacy and deterministic ACCEPT/REJECT/ABSTAIN; 458 tests pass; synthetic scenarios all behave as specified; one live historical smoke (`sympy__sympy-20590`): ECV REJECTed one candidate and ABSTAINed on another; **no official grading, no ACCEPT, no claim of benefit** — see [docs/PHASE3_STATUS.md](docs/PHASE3_STATUS.md).

**Phase 3.1 (ECV protocol v1.1)**: semantic/oracle validity gate, frozen evidence classes, declarative mutation operators and a frozen protocol (`results/phase3_1/`); synthetic validation only, original Phase 3 results untouched, no official grading — see [docs/PHASE3_1_STATUS.md](docs/PHASE3_1_STATUS.md) and [docs/ECV_PROTOCOL_V1_1.md](docs/ECV_PROTOCOL_V1_1.md).

**Earlier state: Phase 2.1 (stabilised autonomous repair).** One autonomous SIE run on `sympy__sympy-20590` produced a **publicly verified** candidate (frozen reproducer passes; 74 public tests pass; sha256 `8acc7e50…`). This is public verification only — **not** SWE-bench resolved, **not** held-out graded, one run only. See [docs/PHASE21_STATUS.md](docs/PHASE21_STATUS.md); earlier Phase 2 attempts without these changes did not verify ([PHASE2_STATUS](docs/PHASE2_STATUS.md)).

**Phase 1 (infrastructure) summary:** Phase 1 results: 167 tests pass (84 unit, 72 security, 11 integration incl. 3 live SIE); live SIE verified with `BAAI/bge-m3` (embedding) and `Qwen/Qwen3-Reranker-0.6B` (reranking); gold-patch *infrastructure validation* resolved for all three SymPy cases (reference patches in the official harness, **not** PatchProof repairs). Latencies are preliminary smoke tests (n=2). Full ECV counterexample generation and mutation testing are NOT implemented (Phase 3). See [docs/PHASE1_STATUS.md](docs/PHASE1_STATUS.md) for what is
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
patchproof doctor --live-sie       # REAL SIE auth + embedding + rerank (BLOCKED without a key; live verified 2x)
patchproof cases list | validate
patchproof cases prepare --case sympy__sympy-20590
patchproof sandbox build           # network-less repair sandbox image
patchproof evaluate gold --case sympy__sympy-20590   # infrastructure validation only
patchproof security demo           # simulated disallowed actions rejected before execution

# Phase 2
patchproof llm doctor --live                                   # live generation check
patchproof index build --case sympy__sympy-20590
patchproof retrieve --case sympy__sympy-20590 --query "..." --mode lexical|sie
patchproof repair   --case sympy__sympy-20590 --mode lexical|sie --run-id RUN   # NO held-out grading
patchproof run inspect --run-id RUN
patchproof metrics compare --runs RUN_A RUN_B
patchproof evaluate candidate --case sympy__sympy-20590 --run-id RUN --confirm-final   # separate, final, once

# Phase 3 (ECV)
patchproof ecv synthetic                       # synthetic scenarios, real sandbox, scripted verifier
patchproof ecv prepare --case ID --suite-id S  # freeze the suite BEFORE any candidate
patchproof ecv verify  --case ID --suite-id S --verification-id V --run-id RUN   # exit 0 ACCEPT / 10 REJECT / 20 ABSTAIN
patchproof ecv compare --case ID --verification-id V --b1-run RUN [--b0-run RUN0]
patchproof ecv report  --id all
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
[BENCHMARK_PROTOCOL](docs/BENCHMARK_PROTOCOL.md) · [RETRIEVAL_DESIGN](docs/RETRIEVAL_DESIGN.md) ·
[PHASE1_STATUS](docs/PHASE1_STATUS.md) · [PHASE2_STATUS](docs/PHASE2_STATUS.md) · [PHASE21_STATUS](docs/PHASE21_STATUS.md) · [PHASE21_DIAGNOSTICS](docs/PHASE21_DIAGNOSTICS.md) · [ECV_ARCHITECTURE](docs/ECV_ARCHITECTURE.md) · [ECV_PROTOCOL](docs/ECV_PROTOCOL.md) · [PHASE3_STATUS](docs/PHASE3_STATUS.md) ·
[DECISIONS](docs/DECISIONS.md)
