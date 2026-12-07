// Types mirror the actual PatchProof API (docs/API.md, api-1.0 + api-1.1 /meta). Missing data is null, never zero.
export type Approval = { approval_required: boolean; approval_eligibility: string; risk_acknowledgement_required: boolean; verification_status: string; candidate_sha256: string | null; snapshot_sha256: string | null; export_available: boolean; reason: string };
export type JobSummary = {
  job_id: string; execution_state: string; recorded: boolean; source: string; repo_id: string | null; created_at: string | null; updated_at: string | null; failure: string | null;
  repair_outcome: string | null; ecv_decision: string | null; ecv_reasons: string[] | null; final_status: string | null; candidate_sha256: string | null; snapshot_sha256: string | null;
  approval: Approval; independent_correctness: { passed: boolean; scope: string } | null;
};
export type JobList = { total: number; offset: number; limit: number; jobs: JobSummary[] };
export type JobMeta = { job_id: string; description: string | null; description_summary: string | null; repository: string | null; resolved_commit: string | null; duration_s: number | null; created_at: string | null; recorded: boolean; mocked_inference: boolean | null };
export type Repo = { repo_id: string; status: "ACQUIRING" | "READY" | "FAILED"; canonical_url?: string; repo_name?: string; resolved_commit?: string; snapshot_sha256?: string; file_count?: number; source_bytes?: number; environment?: Record<string, unknown>; environment_status?: string | null; unsupported_reasons?: string[]; error?: string; detail?: string };
export type ApiEvent = { seq: number; type: string; at: string | null; data: Record<string, unknown> };
export type Health = { api: string; worker: { available: boolean; active_job: string | null; queued: number }; docker: { available: boolean }; product_protocol: { version: string; integrity: string; manifest_sha256: string | null } };
export type Capabilities = {
  repositories: { public_github: boolean; private: boolean; zip_upload: boolean; branch_tag_commit: boolean }; environment: { python: string; test_profile: string; pytest: boolean; third_party_dependencies: boolean; note: string };
  limits: Record<string, number>; jobs: { max_active: number; max_queued: number; repair_modes: string[]; action_mode: string }; verification: { ecv: boolean; independent_correctness: string };
  approval_export: { available: boolean; note?: string; scope?: string; explicit_human_approval_required?: boolean; risk_acknowledgement_for_abstain?: boolean; never_eligible?: string[]; hash_bound?: string[]; approval_expiry_minutes?: number; revocation?: boolean; export_requires_session_token_header?: boolean; patch_application?: boolean; automatic_commit_or_push?: boolean }; recorded_jobs: boolean; multi_tenant: boolean;
  api_version?: string; security?: { authentication: string; multi_user: boolean; audit: string; approval_state: string };
};
export type Evidence = {
  source: string; retrieval: { agent_evidence_items: number | null; measurements: string }; agent_evidence: { evidence_id: string; path: string | null; lines: (number | null)[]; provenance_group: string | null }[] | null;
  ecv_evidence: { evidence_id: string; provenance_group: string | null }[] | null; constraints: { constraint_id: string; required_preconditions?: string[]; evidence_ids?: string[]; behavioral_statement?: string }[] | null;
  precondition_coverage: { test_id: string; coverage: string; coverage_detail: string[]; semantic: string; semantic_reasons: string[] }[] | null; ecv_preparation: { status: string; reason: string | null; suite_id?: string } | null; correction: Record<string, unknown> | null;
};
export type Candidate = { exists: boolean; candidate_sha256: string | null; digest_verified?: boolean; diff: string | null; diff_truncated?: boolean; paths: string[]; public_tests: Record<string, unknown> | null; reproducer: string | null; label?: string };
export type Verification = {
  job_id: string; recorded: boolean; ecv_preparation: { status: string; reason: string | null } | null; frozen_suite: { digest: string | null; tests: { test_id: string; kind: string; strength: string | null }[] } | null; has_bug_reproducing_test: boolean | null;
  decision: string | null; reason_codes: string[] | null; required_constraints: { constraint_id: string; required_preconditions: string[] }[] | null; public_tests: Record<string, unknown> | null;
  mutation: Record<string, number | null> | null; mutation_status: string; independent_correctness: { passed: boolean; scope: string } | null; final_status: string | null;
};
export type AuditSection = { chain_valid: boolean; chain_note: string; events_total: number; events: { timestamp: string; component: string; action: string; decision: string; outcome: string; reason_code: string }[] } | null;
export type Audit = { product?: AuditSection; api?: AuditSection };
export type Usage = { requests: number | null; input_tokens: number | null; output_tokens: number | null; credits: number | null; duration_s: number | null; credit_note: string };
export type ApprovalStatus = {
  job_id: string; export_available: boolean; risk_acknowledgement_required: boolean; action: string;
  eligibility: { eligible: boolean; tier: string | null; reasons: string[]; facts: { ecv_decision: string | null; candidate_sha256: string | null; snapshot_sha256: string | null; public_tests_passed: boolean | null; audit_chain_valid: boolean | null; safely_denied_operations?: number; policy_violations?: number } };
  approval: { status: "NONE" | "ACTIVE" | "EXPIRED" | "REVOKED"; approval_id?: string; expires_at?: string; approved_at?: string; revoked_at?: string | null; ecv_decision?: string; risk_acknowledged?: boolean };
};

export type EngineInfo = { selector: "stable" | "successor"; protocol: string; implementation_digest: string; successor_validated_live?: boolean; label?: string; note?: string };
export type LineageCandidate = {
  attempt: number; candidate_sha256: string; parent_candidate_sha256: string | null; revision_trigger: string | null; public_status: string; ecv_decision: string; reason_codes: string[]; frozen_suite_digest: string | null;
  suite_digest_consistent?: boolean | null; mutation: { status?: string; attempted?: number | null; eligible?: number | null; public_killed?: number | null; combined_killed?: number | null; additional_ecv_only_kills?: number | null; surviving?: number | null } | null;
  budget: { generation_requests?: number | null; tool_calls?: number | null } | null;
};
export type Lineage = {
  available: boolean; engine?: string; reason?: string; label?: string; note?: string; candidates?: LineageCandidate[]; duplicate_candidates?: number; no_progress?: boolean; frozen_suite_digest?: string | null; verifier_generation_requests?: number | null;
  structural_expansion?: { added?: number | null; unresolved?: number | null; max_additional?: number; per_seed?: number; max_depth?: number } | null; specifications?: { spec_id: string; outcome: string; reason_codes: string[]; baseline_ok: boolean | null }[];
  coverage?: { required?: string[]; required_uncovered?: string[]; defect_required?: string[]; defect_uncovered?: string[] } | null; ecv_sandbox_executions?: number | null; unavailable?: string[];
};
