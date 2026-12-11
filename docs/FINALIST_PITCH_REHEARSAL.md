# Refined mentor script for rehearsal (approx. 825 spoken words)

Target pace about 130 words per minute including pauses and screen actions: **6:15-6:30**, leaving **30-45 seconds in reserve** of the 7:00 slot. **No spoken rehearsal has been performed**; the owner will rehearse with a stopwatch in Phase 9.7 and should adjust cuts from the "omit if late" lines below. The existing seven-minute and five-minute scripts (`docs/FINALIST_PITCH_7MIN.md`) are unchanged.

Only five headline comparisons are spoken: (1) 227/227 public tests vs independently unresolved, (2) 0/8 vs 8/8 scripted documentation oracles, (3) 2/6 vs 5/6 constructed mutants, (4) Recall@5 0.875 (BM25) vs 1.000 (SIE embeddings), (5) MRR 0.803 (full pipeline) vs 0.823 (BM25). Everything else lives in the dashboard (Research Lab → Finalist Evidence) and `docs/FINALIST_MENTOR_QA.md`.

Setup: Presentation Mode at `http://localhost:5173/#/present/1` (or offline static build `http://127.0.0.1:4173/#/present/1`). Keys: Right = next scene, Esc = exit. Everything on screen is recorded evidence.

| Clock | Section | Screen |
|---|---|---|
| 0:00 | Hook and problem | scene 1 |
| 0:40 | Product and Superlinked's role | scene 2 |
| 1:20 | Recorded product demonstration | scene 3 |
| 3:00 | Verification, mutation, documentation oracles | scene 4 |
| 4:15 | Retrieval comparison | scene 5 |
| 5:10 | Limits and abstention | scene 6 |
| 5:50 | Value and roadmap | scene 7 |
| 6:15-6:30 | End; 30+ s reserve | stay on scene 7 |

## 0:00 Hook and problem (scene 1)
**Say:** "A historical candidate passed all two hundred and twenty-seven public tests and still failed independent correctness evaluation. This is a real SymPy bug. An AI agent wrote the patch, the test suite was green, and an independent harness marked it unresolved. If the only gate is the test suite you already have, that patch ships. PatchProof is built for this gap. It builds its own independent checks from the repository's documentation, tests and issue text, and when it cannot verify a repair, it says so and a human decides. On this case, its verifier rejected the patch."
**Omit if late:** "This is one case, so it motivates the design; it is not a success rate."

## 0:40 Product and Superlinked's role (scene 2)
**Say:** "The workflow: import a repository, retrieve evidence, extract behavior constraints, build checks, let an agent propose a patch in a sandbox, run the checks, and reach a decision: accept, reject, or abstain. Then a human approves, with an explicit risk acknowledgement. Superlinked has a precise role. SIE embeddings and a reranker sit over a keyword search to choose which files and tests the agent and the verifier see. The key rule is separation: the checks come from evidence, not from the patch, so a wrong patch cannot grade itself. And abstain is a real answer, not a failure: it tells a reviewer exactly where to look."
**Omit if late:** the last sentence.

## 1:20 Recorded product demonstration (scene 3)
**Say:** "This is a recorded replay of a real local run on a tiny fixture: a median function that is wrong for even-length lists. Nothing here is live.
Here is the repository import and its snapshot hash. Here is the evidence the system retrieved: the implementation, its tests, and its documentation. Here are the extracted constraints, even-length and odd-length median, with their preconditions.
This is the candidate patch: for even lengths, average the two middle values. It was frozen before verification, and you can see its hash, so nobody can change it after the checks are built. The public tests pass.
Now the verifier. It froze three regression tests, but none reproduces the bug, so a required constraint is not covered. The decision is abstain. In plain terms: the tests passed, but the independent evidence cannot certify the patch, so the system does not claim it is correct.
Three of three constructed mutants were killed. The sandbox had no network, a read-only root and no Docker socket, and the audit trail is hash-chained and verifies.
Finally, the approval. A human did approve an export in this run. That approval has expired; we did not renew it, and nothing is exported today."
**Screen:** scroll scene 3 one card at a time, about 10 seconds each.
**Omit if late:** the mutants-and-sandbox paragraph.
**If the screen fails:** "The recorded run is the same story: checks passed, the verifier abstained, a human made the final call."

## 3:00 Verification, mutation, documentation oracles (scene 4)
**Say:** "Three things we added after selection. First, documentation examples as verification oracles. The old verifier had six narrow rules, and almost nothing in real documentation matched them. The new version parses one literal documentation example statically, never executing it, and compares exact values. On scripted fixtures that took usable documentation oracles from zero of eight to eight of eight. Second, it fails closed: twenty-three of twenty-three invalid inputs were rejected, tampering was blocked, and a documentation example alone can never certify a repair, because it only protects existing behavior. Third, mutation checks: on constructed fixtures with deliberately minimal public tests, public tests detected two of six mutants; adding documentation regression tests detected five of six. That is a demonstration of the mechanism, not a real-world improvement. And honestly, on a real SymPy snapshot only about one point three five percent of documentation examples fit this grammar, and that is a static count, not verified coverage."
**Omit if late:** the "fails closed" sentence and the census sentence (keep "not real-world").

## 4:15 Retrieval comparison (scene 5)
**Say:** "We measured Superlinked's contribution on a small, honest proxy: find a public function from a masked documentation sentence, twenty-four queries. Keyword search alone had recall at five of zero point eight seven five. Adding SIE embeddings reached one point zero. The full pipeline with the reranker did not beat keyword search on MRR: zero point eight zero three against zero point eight two three, so we report that too. Keyword search already ranked the target first in eighteen of twenty-four queries, so this is ceiling-limited, and retrieving a definition is not the same as repairing a bug."
**Omit if late:** the last two clauses after "we report that too".

## 5:10 Limits and abstention (scene 6)
**Say:** "On real repositories, we ran a prospective campaign: three SymPy cases, two candidates independently graded, one resolved. The verifier never reached a candidate in those runs, so its effectiveness is not estimable. In controlled live-model tests it produced usable documentation oracles with zero incorrect acceptances, but on constructed fixtures where we supplied the module and evidence locations, and the new version showed no advantage on the shared grammar. We also disclosed and excluded an unauthorized test-isolation incident; validation now runs with no credentials and no network, and no further paid experiments will be run."
**Omit if late:** the incident sentence (keep it ready for Q&A).

## 5:50 Value and roadmap (scene 7)
**Say:** "Today PatchProof is a repair assistant that shows its evidence, can say 'I cannot certify this', and keeps a human in control. Next: retrieval tests with weaker keyword overlap, verification on frozen suites for real cases, richer kinds of checks, and letting the model find evidence locations itself. All of this is recorded evidence you can open in the dashboard. Green tests don't always mean correct code."

## Cuts, in order, if you are behind schedule
1. Mutants-and-sandbox paragraph (scene 3). 2. Census sentence and "fails closed" sentence (scene 4). 3. Incident sentence (scene 6). 4. Retrieval trailing clauses (scene 5). Never cut: the 227 hook, "recorded replay", "abstain", "did not beat keyword search", "not estimable".

## Fallback wording
Dashboard down: switch to the offline static build and say "same recorded evidence". Both down: play the existing video and narrate the same sections. Spoken only: "I will walk through the recorded evidence verbally; the numbers are in our submission."
