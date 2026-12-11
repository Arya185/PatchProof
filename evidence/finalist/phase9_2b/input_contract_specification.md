Phase 9.2B corrected fixtures: six newly constructed benign fixtures and the corrected input contract.

INPUT CONTRACT (experimental input-context improvement; identical for P0 and P1). The frozen controllers show the model only: constraint id/status/statement/expected/preconditions/evidence ids and
evidence id/digest/trust/text. In Phase 9.2 E2 none of those carried the approved module path, so every specification failed at the module stage. The contract is therefore carried INSIDE those
existing fields (no verifier code is modified): approved module, approved symbol (the only callable specifications may call), applicability, evidence document name, evidence length in code points,
exact half-open offsets of the relevant evidence text, and required preconditions. It never states the oracle rule to use, the expected output, or any value absent from the public evidence.

## Fields (as rendered in the constraint's statement, expected_behavior and preconditions)
- Approved module path, approved symbol (the only callable a specification may call), applicability (which symbol the constraint covers).
- For each evidence block: its id, document name, length in code points, and the exact half-open offsets [start, end) of the relevant text (deterministically derived from the evidence).
- Required preconditions.
- Supported expression types are NOT repeated: each condition's native prompt lists its own grammar.

## Not provided
The rule to use, the expected output beyond what the public evidence itself says, or any pre-built specification. Spans and module identity are *given as facts*; the model must still choose rule, inputs, grounding fields and assertion, and nothing is corrected automatically.

## Why this is needed
The frozen controllers show the model only constraint id/status/statement/expected/preconditions/evidence ids and evidence id/digest/trust/text. Phase 9.2 E2 omitted the module path from all of them, so 12/12 specifications failed at the module stage.

## Caveat
The contract is an input-context improvement, so differences between E2 and Phase 9.2B cannot be attributed to the verifier alone, and supplying offsets means span-computation ability is not tested here.
