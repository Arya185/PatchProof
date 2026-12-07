# Product threat model (Phase 7.2 scope: acquisition and isolation)

## Trust boundaries
1. **Acquisition** (trusted host process): runs only `git` with a hardened environment against a validated canonical GitHub remote. It parses repository metadata and file lists; it never imports, builds or executes repository content.
2. **Snapshot storage**: job-private, read-only after export, hash-recorded.
3. **Execution** (future): only inside the existing Docker sandbox with no network. Not part of this milestone.

## Risks and status
| Risk | Control | Status |
|---|---|---|
| Arbitrary URL, SSRF, other hosts/ports/credentials | strict `https://github.com/<owner>/<repo>` parse; canonical remote rebuilt; no `@ ? # % \ whitespace`; DNS result must be public | tested |
| DNS rebinding between check and fetch | not fully closed (check then connect) | open, low risk for github.com |
| Redirects, other protocols | `http.followRedirects=false`, `GIT_ALLOW_PROTOCOL=https` (widened only in tests) | config tested via spy; live redirect behavior not tested |
| Option injection via ref/URL | ref regex (no leading `-`, `..`, `@{`, `//`), URL fixed, `--` before positional args, argv arrays, no shell | tested |
| Credential leakage | no host env forwarded to git; private empty HOME; no global/system config; no credential helper; no askpass | tested |
| Hooks and filters | `core.hooksPath=/dev/null`; archive export only; LFS skip; no checkout | tested (hook and `setup.py` marker not executed) |
| Submodules, LFS | not fetched; gitlinks rejected | tested (gitlink) |
| Symlinks, special files | rejected from tree listing and again after extraction | tested |
| Path traversal, deep paths, `.git` entries | path rules plus tar `data` filter | tested |
| Huge repositories, zip-bomb-like trees | live size cap on the object store, file/size/count/depth limits, job disk cap | tested (limits); fetch size cap uses a 0.2 s polling interval, so a fast fetch can overshoot briefly |
| Cross-job and historical access | per-job 0700 dirs, canonical `require_inside`, storage root may not overlap `cases/ runs/ results/ trusted/ workspaces/ audit/` etc. | tested |
| Malicious repository code | not executed during acquisition; execution blocked until the sandbox phase | by design |
| Prompt injection from source text | not addressed yet (no model use in this phase) | open |
| Dependency scripts | never run; manifests parsed as text; unprovisioned dependencies reported as UNSUPPORTED_ENVIRONMENT | tested |
| Unauthorized patch export | not implemented yet | open |

## Known limits
- Git is trusted to parse fetched objects safely (`fetch.fsckObjects=true` is set).
- Preparer's tar extraction relies on the Python `data` filter.
- The system `git` binary version is not pinned.
- Resource limits protect disk, not CPU or memory of git itself.
- ZIP ingestion is absent, so no archive-specific protections exist or are claimed.

## Phase 7.3 additions
- **Credential boundary:** provider credentials are read only by the trusted controller process (`Settings`). The sandbox argv carries only the fixed `SAFE_ENV`; a real container test with a planted host secret confirmed it never appears inside. The `docker` CLI process inherits the host environment but is not repository code.
- **Mount preflight (`preflight_mounts`)** validates, before any repository test runs, that mounts are inside the job, no docker socket, network `none`, read-only root, capabilities dropped, non-root user, and only allowlisted environment variables. A first live attempt failed closed here because HOME was listed as a forbidden root while the project lives under HOME; the list now names credential directories (`.ssh`, `.aws`, `.gnupg`, `.config`, `.docker`, `.kube`, `.claude`) and relies on the job-only mount allow-list for everything else.
- **Prompt injection:** the existing prompts already label issue text, repository files and evidence as untrusted data, and actions are typed and policy-checked. The product layer adds only an informational scan (`scan_untrusted_text`) that flags override, shell, credential, VCS and policy-change phrases; it never alters content or grants permissions. Tests confirm that shell, raw-command, push, network, PR and external-modification actions and out-of-workspace reads are denied regardless of repository text, and that unknown actions fail parsing. **Prompt injection is not solved:** a model could still be steered to write a harmful but policy-legal edit, or to waste budget. Frozen prompts could not be changed, so instruction/data separation relies on the existing labels.
- **Budget:** shared token, request and time caps; a hard cap stops model calls before the limit is exceeded.
- **Remaining:** approval-bound export, per-job sandbox images for dependencies, API authentication, concurrent-job queueing.

## Phase 7.3.1B additions
- Corrective feedback is generated only from the schema and the current allowed-action set, so it cannot authorize an action the state or tool policy forbids. Rejected actions are never rewritten or executed. The invalid-action limit is unchanged.
- ECV correction happens inside `prepare`, before the suite is frozen and before any candidate exists, within the existing verifier-request cap; corrected specs must still pass the unchanged parent validators and the product coverage gate. A spec with an unmapped precondition is quarantined, never accepted.
- Verifier guidance contains only generic examples; it contains no fixture implementation and no independent checks.
- Diagnostics hold codes, counts, hashes and lengths; repository content is treated as sensitive and is not copied into them.
- Limits: keyword-based precondition mapping can both over-reject and, for novel phrasings, mis-map; coverage proves the declared predicates cover the mapped requirements on the literal inputs, not that the natural-language precondition is entailed.

## Phase 7.4 additions (API)
- Local-only: loopback bind, Host allowlist, explicit Origin allowlist, no wildcard CORS, per-process session token on every POST. A malicious web page cannot read the token (CORS) or POST without it. Other local processes of the same user can obtain the token; this is a single-user tool.
- Request bodies reject unknown fields, so users cannot set models, budgets, commands or paths. IDs are strictly validated and every path is resolved under the jobs directory.
- Worker isolation: separate process and session, allowlisted environment, job-scoped directories; sandbox containers still receive no credentials; no Docker socket mount.
- Cancellation only touches the job's own worker group and containers mounted from its directory; it is audited. In-flight provider requests cannot be recalled.
- Restart recovery never resumes paid inference; queued jobs are cancelled, interrupted jobs fail.
- Responses are sanitized: secret-looking strings and host paths are removed; transcripts, raw model replies and the audit `details` field are not served.
- Residual: no authentication beyond the local token, no rate limiting, docker container matching by mount path, event files grow until the job is deleted.

## Phase 7.6 additions (approval and export)
- Nothing the client sends about verification, tests or safety is trusted; only the expected hashes and acknowledgements are accepted, and unknown fields are rejected.
- Export reads the frozen candidate through a no-symlink job-scoped path, hashes the exact returned bytes and compares them with the approved hash, so a file swapped after approval is refused (TOCTOU is narrowed by the per-job lock and hashing the served bytes).
- Approval expires after one hour, is revocable, is bound to one job, snapshot and candidate, and never changes the ECV decision. ABSTAIN requires an explicit risk acknowledgement and is never relabelled.
- Recorded jobs get no approval records and no new audit events.
- Residual: the local session token is a capability, not authentication; any local process of the same user can read the artifacts directly; an authorized export is not proof of a successful save; the approval state file is not itself signed.
