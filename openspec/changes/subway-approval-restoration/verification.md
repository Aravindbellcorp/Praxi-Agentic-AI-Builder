# Subway approval restoration — verification

Activated on 27 November 2026 in the dedicated Subway release only. The latest affected run is `run_f258c31cf37f46b8b6742847ce8544e6`; it and its completed spreadsheet are preserved. No original run was resumed or replayed.

## Cause and correction

The live Registry denied the already completed Sheet binding with APPROVAL_REQUIRED, while the saved Sheet and email action approvals remained valid. Runtime readiness ran before persisted action-consent reconstruction. A cached denied authorization also prevented the adapter from making a pending binding available for reconstruction. The original event journal retained only WORKFLOW_READINESS_FAILED, so the original reason in-memory Sheet evidence disappeared is not established.

Checked-run execution now restores verified saved consent before readiness. Only a cached binding failing specifically with APPROVAL_REQUIRED and having verified persisted consent can be reconstructed. Exact workflow/agent/tool/subject bindings, current tools/policy, reviewer authority, scopes, expiry and exact-payload checks remain authoritative. Other Registry failures are not discarded. Approved/published legacy execution keeps its prior ordering.

A second independently reproduced defect allowed approve_pending to replace unrelated unexpired Registry approval evidence. It now uses the Registry's existing merge operation. This path is a proven possible cause of lost evidence, not a claimed historical explanation of the live incident.

Two production files changed: `runtime/service.py` and `workflow_api/registry_adapter.py`. No connector implementation, contracts, timeouts, quotas, source bindings, Google account selection, exact-payload gates, or effect journals changed. One new test file was copied into the same isolated release.

## Validation

- Both new failure regressions fail against the original deployed source: cached approval loss blocks email/Calendar, and approving a separate workflow drops existing evidence.
- All 12 new regression cases passed against the candidate, in three disjoint groups (6 + 4 + 2). The initial scope fixture incorrectly removed a full URL instead of the Registry's short scope; it was corrected and all four remaining cases passed.
- Actual Registry/graph and fake Google transport complete Sheets → mail → separately approved Calendar exactly once, including loss of in-memory approval evidence twice. Completed Sheet output and model-call usage remain unchanged, and advancing a completed run does not repeat effects.
- Expired/mismatched consent, rejected decisions, unknown reviewers, revoked scopes/roles/approval permission, disabled tools, exhausted quota and changed exact email content prevent delivery.
- Affected existing Registry, execution controls, readiness, Run entry, selected Google account, receipt and workflow API suite: 157 passed plus 16 subtests. A staging-only missing docs example was corrected by copying the unchanged release docs before the final full run.
- Total distinct targeted cases: 169 passed plus 16 subtests. Canonical contract validation and strict scoped OpenSpec validation passed; AST/diff checks passed.
- Private online copy of the exact latest Subway store, with application lifespan/workers disabled: cached Sheet evidence loss reproduces not-ready, then the patched execution revision restores consent and passes. No model or connector was invoked.

## Activation and preservation

Zero active execution leases were present. Subway was stopped, source hashes checked, allowlisted files backed up and applied atomically, then started. Main PID changed from 530704 to 536738 at 11:44:10 UTC. Simpsons, shared backend, shared worker and frontend retained their original processes.

Fixed-loopback server-assertion checks passed for /session and /worker-health; the workspace is client-subway, current worker is active and RuntimeWorker is ready. Unauthenticated session access returns 401. Saved revisions, Google connections/defaults, all original runtime run records and all original runtime action-effect rows are byte-identical by ordered-row hashes. All other recorded runtime source files remain unchanged.

Private manifests, test logs, exact-run diagnostic results and rollback copies are under `.local/subway-approval-restoration-20261127/`. The main checkout's pre-existing search edits remain untouched.

## Boundaries

No real email, event or spreadsheet was created, updated or resent during this repair. Provider mutation acceptance is established by the controlled transport regression, not a new real Google write. The old blocked run remains historical and is not automatically restarted; refreshing it does not resume execution. A future normal execution uses the patched runtime, and its action approval gates still apply.
