# PatchProof: seven-minute finalist pitch (mentoring round, Sat 12 Dec 2026, 18:00-22:00 IST)

Style: confident engineering talk, plain language, lead with the problem, the product and the innovation. Do not recite every experiment. Every number below is recorded evidence (see `dashboard` → Research Lab → Finalist Evidence, or Presentation Mode). Spoken script is about 1,000 words (6 min 30 s to 6 min 45 s at ~150 words per minute).

**Setup before you start:** dashboard open at `http://localhost:5173/#/present/1` (Level A) or `http://127.0.0.1:4173/#/present/1` (Level B, offline static build). Browser zoom 100-110 %. Presentation Mode keys: Right/Left = next/previous scene, Esc = exit. Nothing on screen runs live.

| Time | Section | Scene / screen |
|---|---|---|
| 00:00-00:40 | Problem and hook | Presentation scene 1 |
| 00:40-01:25 | Solution and architecture | scene 2 |
| 01:25-03:15 | Product demonstration (recorded replay) | scene 3 |
| 03:15-04:30 | Technical innovation | scene 4 |
| 04:30-05:35 | Superlinked integration and comparison | scene 5 |
| 05:35-06:20 | Independent evaluation, safety, limitations | scene 6 |
| 06:20-06:45 | Closing and roadmap | scene 7 |
| 06:45-07:00 | Buffer | (stay on scene 7) |

---

## 00:00-00:40 Problem and hook  (scene 1)
**Screen:** scene 1, "227 / 227 public tests passed".
**Say:**
"Green tests don't always mean correct code. This is a real SymPy bug from SWE-bench, case 20590. An AI repair agent produced a patch, and it passed all two hundred and twenty-seven public tests. An independent harness still marked it unresolved. If your only check is the test suite you already have, that patch ships. PatchProof is built for exactly this gap. It is an evidence-guided repair assistant: before it trusts a candidate patch, it builds its own independent checks from the repository's documentation and issue text, and when it cannot verify a repair, it says so and hands the decision to a human. On this case its verifier rejected that patch."
**Checkpoint:** 00:40.
**Evidence:** Finalist Evidence §1; `finalist.json` groups.g1.historical_20590.
**Optional (omit if late):** "This is one case, one run per arm, so it motivates the design; it is not a success rate."

## 00:40-01:25 Solution and architecture  (scene 2)
**Screen:** scene 2 pipeline strip. Point left to right.
**Say:**
"Here is the pipeline. First, repository evidence: we index the repo and retrieve with BM25 plus Superlinked SIE embeddings and reranking. Second, we extract behavior constraints, each grounded in cited evidence. Third, an independent verifier freezes its tests before it ever sees the candidate. Fourth, a repair agent works in a restricted sandbox with no network. Fifth, the candidate meets the public tests, the frozen suite and a mutation check. Sixth, a deterministic policy decides: accept, reject, or abstain. And last, a human approves with an explicit risk acknowledgement. The key design rule is separation: the checks are built from evidence, not from the candidate patch, so a wrong patch cannot grade itself. Abstain is a first-class result, not a failure."
**Checkpoint:** 01:25.
**Evidence:** `docs/ECV_ARCHITECTURE.md`; scene 2.
**Optional:** drop "restricted sandbox with no network" detail.

## 01:25-03:15 Product demonstration  (scene 3, recorded replay)  [110 s]
**Screen:** scene 3. Scroll slowly; each step 10-12 s. Label on screen: RECORDED REPLAY.
**Say:**
"This is a recorded replay of a real local run on a tiny controlled fixture, a median function that is wrong for even-length lists. Nothing here is live, and I will say so each time.
Step one, the repository import: public GitHub repo, resolved commit, snapshot hash. Step two, retrieval: seven evidence items, the median implementation, its tests and docs, ranked by the SIE reranker. Superlinked embeddings and the reranker decide which files and tests the agent and the verifier get to see. Step three, constraints extracted from that evidence: even-length and odd-length median behavior, with their preconditions.
Step four, the candidate patch. A small change: for even lengths, average the two middle values. It was frozen before verification, and you can see its hash.
Step five, public tests pass. Step six, the verifier: it froze three regression tests, but none reproduces the bug, so the required constraint is not fully covered. The decision is ABSTAIN. In plain terms: the public tests passed, but the independent evidence did not cover the bug, so we do not claim the patch is correct. The system is saying: I cannot certify this.
Step seven, mutation: three of three constructed mutants were killed, by the public tests and by the verifier. Step eight, the safety record: the sandbox had no network, a read-only root and no Docker socket, and the audit hash chain verifies, so the trail is tamper-evident.
Last, the approval. A human did acknowledge the risk and approve an export. That approval has expired, we did not renew it for today, and nothing new is being exported in this demo."
**Checkpoint:** 03:15 (if past 03:35, skip steps 7-8 detail).
**Evidence:** `finalist.json` replay; job `job_5bfd5d5ac54fdca5`; Finalist Evidence §5 replay panel.
**Optional:** omit the mutation sentence; shorten the safety sentence to "sandboxed, audited".
**Fallback wording (screen fails):** "I'll describe the same recorded run: the checks all passed, the verifier abstained, and a human made the final call."

## 03:15-04:30 Technical innovation  (scene 4)  [75 s]
**Screen:** scene 4, three cards, then the bottom paragraph.
**Say:**
"Three ideas. First, documentation examples as oracles. Our verifier used six narrow rule forms and almost nothing in real documentation matched them. Version 0.4 adds a strict, static parser for documentation examples: one literal call, one literal answer, never executed as code. On scripted fixtures that took us from zero of eight usable oracles to eight of eight. Why this matters: documentation is where intended behavior is most often written down, and a literal example is the least ambiguous form of it. The parser never executes documentation text; it checks the grammar and compares exact values and types. Second, fail closed: twenty-three of twenty-three invalid inputs were rejected, four of four tampering attempts blocked, and missing defect coverage means abstain, because a documentation example alone can never certify a repair. Third, a mutation check: on constructed fixtures with deliberately minimal public tests, public tests caught two of six mutants; adding documentation regression tests caught five of six.
Honest scope: on a real SymPy snapshot only about one point three five percent of documentation examples fit this grammar, and that is a static count, not verified coverage."
**Checkpoint:** 04:30.
**Evidence:** Finalist Evidence §2; `groups.g2`, `g3`, `g4`.
**Optional:** drop the mutation sentence; drop the census sentence only if you immediately say "static count, not coverage" elsewhere.

## 04:30-05:35 Superlinked integration and comparison  (scene 5)  [65 s]
**Screen:** scene 5 table.
**Say:**
"Superlinked SIE is in our retrieval path: embeddings and reranking over a BM25 candidate pool. We measured its contribution on a small, honest proxy: find a public function definition from a masked documentation sentence, twenty-four queries, one SymPy corpus. BM25 alone got recall at five of zero point eight seven five. Adding SIE embeddings got one point zero, with MRR rising from zero point eight two three to zero point eight eight two. The full pipeline with the reranker did not do better than BM25 on MRR, zero point eight zero three, so we report that too. The embedding calls are shared between the two conditions and the reranker adds one call per query. BM25 already ranked the target first in eighteen of twenty-four queries, so this is a ceiling-limited proxy, and retrieving a definition is not the same as repairing a bug. The takeaway: embeddings help when lexical ranking is weak; the reranking stage needs more work."
**Checkpoint:** 05:35.
**Evidence:** Finalist Evidence §4; `groups.g6`.
**Optional:** drop the last sentence.

## 05:35-06:20 Independent evaluation, safety and limitations  (scene 6)  [45 s]
**Screen:** scene 6.
**Say:**
"On real repositories we ran a prospective campaign: three SymPy cases, two candidates independently graded, one resolved, one not, and one case with no candidate. In none of those runs did the verifier get far enough to evaluate a candidate, so we do not estimate its effectiveness. That is exactly the gap version 0.4 targets, and in controlled live-model tests it produced usable documentation oracles where the old version produced none, with zero incorrect acceptances. But those used constructed fixtures where we supplied the facts. We also disclose an unauthorized test-isolation incident that cost about twelve hundred reported credits; it is excluded from every result, and validation now runs with no credentials and no network."
**Checkpoint:** 06:20.
**Evidence:** Finalist Evidence §1, §3, §5; `docs/PHASE9_INCIDENT_REPORT.md`.
**Optional:** drop the incident sentence if time is short (keep it ready for Q&A).

## 06:20-06:45 Closing and roadmap  (scene 7)  [25 s]
**Screen:** scene 7.
**Say:**
"PatchProof today is a repair assistant that shows its evidence, can say 'I cannot certify this,' and keeps a human in control, with recorded safety validation, thirty-seven of thirty-seven checks. Next: retrieval tests with weaker lexical overlap, prospective verifier evaluation with frozen suites, and letting the model locate evidence spans itself. Because green tests don't always mean correct code."
**Checkpoint:** 06:45. Stop; leave scene 7 on screen for the buffer.

---

## If you are running late
- At 03:35 (product demo overrunning): skip mutation and safety steps; say only "ABSTAIN, a human decides".
- At 04:40: cut the mutation sentence in innovation and the census sentence.
- At 05:50: cut the Superlinked takeaway sentence; keep the three numbers (recall, MRR, "reranker did not beat BM25").
- Never cut: the 227/227 hook, "recorded replay" label, "ABSTAIN", "reranking did not beat BM25", "not estimable".

## Fallback if a screen fails
1. Dashboard won't load: switch to Level B (`http://127.0.0.1:4173`, see runbook) and say "same recorded evidence, offline build".
2. Both fail: play the existing video `video-output/PatchProof_Inferathon_Final_Demo.mp4` (Level C) and narrate the same sections; use screenshots in `evidence/finalist/phase9_5/screenshots/`.
3. Spoken-only: "I'll walk through it verbally: the evidence is recorded, the numbers are in our submission."

---

# Five-minute compressed version (about 700 words, ~5 min at 140-150 wpm)

| Time | Section | Scene |
|---|---|---|
| 00:00-00:35 | Hook | 1 |
| 00:35-01:05 | Architecture | 2 |
| 01:05-02:30 | Recorded product replay | 3 |
| 02:30-03:30 | Innovation | 4 |
| 03:30-04:20 | Superlinked | 5 |
| 04:20-04:50 | Evidence, limits | 6 |
| 04:50-05:00 | Closing | 7 |

**00:00 (scene 1):**
"Green tests don't always mean correct code. This is a real SymPy bug, case 20590. An AI repair agent's patch passed all 227 public tests, and an independent harness still marked it unresolved. PatchProof builds its own independent checks from the repository's documentation, tests and issue text, and its verifier rejected that patch. If your only gate is the test suite you already have, that patch ships. When PatchProof cannot verify a repair, it says so, abstains, and a human decides."
**00:35 (scene 2):**
"The pipeline: evidence retrieval with BM25 plus Superlinked SIE embeddings and reranking; behavior constraints grounded in cited evidence; independent tests frozen before the candidate exists; a repair agent in a sandbox with no network; public tests, the frozen suite and a mutation check; a deterministic accept, reject or abstain; and human approval with an explicit risk acknowledgement. The checks come from evidence, not from the patch, so a wrong patch cannot grade itself."
**01:05 (scene 3):**
"This is a recorded replay of a real local run on a tiny median fixture. Nothing is live. We see the repository import and snapshot hash, seven retrieved evidence items, the extracted constraints with their preconditions, and the candidate diff, frozen before verification. Public tests pass. The verifier froze three regression tests, but none reproduces the bug, so a required constraint is uncovered and the decision is ABSTAIN: the evidence does not let us certify the patch. Three of three mutants were killed, the sandbox had no network, and the audit chain verifies. A human approved an export earlier; that approval has expired, we did not renew it, and nothing new is exported today. Superlinked embeddings and the reranker chose which files and tests the agent and the verifier saw; the whole run used six provider requests on a toy repository, so it is a demonstration of the workflow, not a benchmark."
**02:30 (scene 4):**
"Version 0.4 adds strict documentation-example oracles: one literal call, one literal answer, never executed as code. On scripted fixtures, usable documentation oracles went from zero of eight to eight of eight. Twenty-three of twenty-three invalid inputs fail closed, four of four tampering attempts are blocked, and missing defect coverage gives abstain, because a documentation example alone never certifies a repair. Why documentation: it is where intended behavior is most often written down, and a literal example is the least ambiguous form of it. On constructed mutants with minimal public tests, public tests caught two of six; with documentation regression tests, five of six. On a real SymPy snapshot only about 1.35 percent of documentation examples fit this grammar. That is static compatibility, not verified coverage."
**03:30 (scene 5):**
"On a 24-query retrieval proxy, finding a public function definition from a masked documentation sentence, BM25 got recall at five of 0.875. SIE embeddings reached 1.0, and MRR rose from 0.823 to 0.882. The full pipeline with the reranker did not beat BM25 on MRR, 0.803, so we report that too. The embedding calls are shared between the two conditions and the reranker adds one call per query. BM25 already ranked the target first in 18 of 24 queries, so this is a ceiling-limited proxy and not a repair result."
**04:20 (scene 6):**
"Prospectively, on three real SymPy cases, two candidates were independently graded, one resolved, one not, and one case had no candidate. The verifier never reached a candidate in those runs, so its effectiveness is not estimable. In controlled live-model tests on constructed fixtures, only the new verifier produced usable documentation oracles, with zero incorrect acceptances, but we supplied the facts. We also disclose an unauthorized test-isolation incident of about 1,260 reported credits: it is excluded from every result, the authorized experiments used about 4,600 reported credits in total, reported credits are not verified charges, and all validation now runs with no credentials and no network. The experimental campaign is closed."
**04:50 (scene 7):**
"PatchProof is a repair assistant that shows its evidence, can say 'I cannot certify this,' and keeps a human in control. The recorded security validation passed thirty-seven of thirty-seven checks. Next: retrieval tests with weaker lexical overlap, prospective verification with frozen suites, and letting the model find evidence spans and modules itself. Green tests don't always mean correct code."
