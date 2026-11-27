# Subway tool reliability — verification

## Result and scope

Implemented and activated for Subway alone on 27 November 2026. Eight allowlisted runtime files and nine test files were changed in the exact deployed release `.local/public-search-recovery-20261115/subway/app`. Other runtime checkouts, frontend assets, shared contracts and client services were not activated or modified by this change. The main checkout's earlier search edits were preserved.

## Reproduction and correction

The original post-fix run `run_9f1b1218683c4f7c9a46d3551acec754` failed `SEARCH_UNAVAILABLE` after all explicit SDK attempts timed out. An isolated copy of the application store reproduced the failure through actual runtime guards in 30.955 seconds. Direct worker execution after app construction returned three results in 1.586 seconds, whereas an immediate offline subprocess result took 12.651 seconds through guards. Profiling found repeated self-contained JSON-schema meta-validation and redundant Registry review within the current checks.

Successful structural schema checks now use a content-keyed LRU bounded to 128 entries of at most 64 KiB each. Mutation changes the key; rejected/reference-bearing schemas remain rejected. No permissions, roles, scopes, policies, quotas, approval grants or authorization decisions are cached. An unchanged same-review result is reused only when no approval evidence was updated. Existing fresh execution authority, cancellation, timeouts, budgets and source checks remain.

The RSS search path uses a fixed public Bing HTTPS endpoint with no redirects, a 1 MiB bound, entity/doctype rejection and actual parsed results. Yahoo and Brave SDK engines remain bounded fallbacks; unsupported aliases still cannot become auto fanout. Sanitized outcomes distinguish blocking/rate limiting/no results/provider failure. Worker timings persist without queries or provider bodies. The duplicated subprocess implementation was removed. The history allowlist now retains current Yahoo/Brave/RSS attempts; previously it silently dropped new engine diagnostics.

The actual Registry-bound connector `.invoke`, with privacy/input/output checks inside runtime guards on the private Subway copy, returned three real public results in 8.869 seconds; provider time was 0.373 seconds. No model call, saved user workflow replay or delivery action occurred. The original timeout limits were not raised.

## Google tools and receipts

Subway-only POST `/integrations/google/connections/{connection_id}/diagnostics` performs bounded read-only owned-account probes. It requires existing integration permissions, accepts only fixed provider/resource fields, checks exact scopes, uses the selected account and does not substitute another. Gmail verifies the authenticated profile; Calendar verifies event-list access with a metadata-only field mask; Sheets requires an explicit spreadsheet ID and reads its ID only. Every result retains `write_verified: false`; read success does not prove future writes.

Real provider reads on the selected saved connection using the private application copy passed: Gmail identity (0.577s), primary Calendar access (0.506s), and an existing Sheet from a completed workflow bound to that same account (0.851s). The supported token-refresh path ran only against the private copied store; live connection rows were preserved.

The Calendar approval failure was an incomplete fake planner missing the required request-review hook, not a confirmed production Calendar defect. The fixture now supplies that hook; missing real request assessments remain fail-closed. Procurement fixtures now align their state root and drain queued child work before asserting results, with cleanup registered even on setup failure. No production approval gate was removed.

Existing exact-action delivery journals, output verification and uncertain-write reconciliation were retained. No real mail, Calendar event or spreadsheet was created, updated or resent. The historical mail failure was not replayed.

## Tests

- Runtime authorization/revocation/cancellation/search recovery/tenant isolation suite: 94 passed, 10 subtests passed.
- Final Google/search parser/schema cache/Calendar/receipt suite excluding the separately run long integration: 58 passed, 6 subtests passed, one explicit deselection.
- That selected-account queued procurement and delivery integration passed separately, using fake providers. The diagnostic route test also passed in that two-test follow-up (overlaps the 58-test suite).
- Total distinct targeted cases: 153 passed plus 16 subtests. Earlier missing-file and stale fixture failures were corrected in the isolated test harness; no exclusion is counted as a pass.
- Canonical contracts valid; generated UI contracts match the copied release baseline; strict scoped OpenSpec valid with zero issues; diff and AST checks passed.

## Activation and preservation

Subway was stopped only after zero in-flight invocations, then the hashed candidate files were applied atomically and Subway started. PID changed from 525620 to 530704. Simpsons (498795), shared backend (498799), shared worker (498800) and frontend (809) retained their original processes.

Authenticated checks used the existing server-owned assertion only over fixed loopback `127.0.0.1:8021`, without public session cookies. `/session` and `/worker-health` returned 200 for client-subway; unauthenticated access returned 401. The deployed diagnostic route returned resource-required without a Google call when Sheet scope lacked an explicit resource; a foreign connection returned 404. Current worker heartbeat was active within four seconds.

All saved workflow revisions, Google connection rows/defaults and the three protected historical failed runs match their before/after hashes. No original run was reset or resumed. Rollback files, exact source/state/service manifests, public provider evidence and activation receipts are under `.local/subway-tool-reliability-20261127/`.

## Limits

External search availability is not guaranteed; keyless RSS/SDK providers can still reject requests or change. All-provider failure remains explicit and bounded. No authenticated public-browser smoke test or live provider mutation is claimed. Existing failed runs remain historical; an ordinary fresh user run uses the new implementation and retains its original approvals/budgets. The private-copy read probes establish current account/resource access, not mail delivery or future Calendar/Sheets write acceptance.
