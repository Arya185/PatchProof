# PatchProof

> Green tests don't always mean correct code.

Evidence-Guided Adversarial Verification for
Autonomous Software Repair.

Built for Infer-a-thon — Agentic Engineering Track.

## Workflow

Localise, repair, challenge and verify historical
software bugs using an evidence-guided agent.

## Input

Real GitHub issues and historical repository snapshots
from SWE-bench Verified.

## Action

Retrieve behavioural evidence using Superlinked SIE,
generate candidate patches and execute restricted
engineering tools.

## Proof

Validate candidate repairs through regression tests,
behavioural counterexamples and mutation-informed
verification.

## Proposed Technical Contribution

Evidence-Guided Counterexample Verification (ECV):

- Semantic evidence retrieval using SIE
- Provenance-aware evidence selection
- Behavioural counterexample generation
- Mutation-informed patch verification
- Human approval and restricted execution
- Reproducible evaluation

## Benchmark

Three historical SymPy cases from SWE-bench Verified:

- sympy__sympy-20590
- sympy__sympy-18199
- sympy__sympy-12419

## Development Tools

- Python
- Superlinked SIE
- SWE-bench
- Docker
- Kiro

## Status

Under active development.

Benchmark cases have been selected and extracted.
Live SIE integration, autonomous repair and
experimental verification are pending.
# PatchProof
