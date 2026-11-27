# Verified search backend fix — 27 November 2026

## Established failure and fix

The screenshot maps to workflow cw_ba4020acc3ffd07c22d3fb40, run run_c30bc57b00344532a05d3284f5fbed7a. Its persisted failure is SEARCH_UNAVAILABLE at research_public_checks after three timed-out engines on each of three recovery passes. Reconciliation query planning and assessment completed. No missing source data or delivery-provider failure is inferred.

The service executes .local/public-search-recovery-20261115/subway/app. Installed DDGS 9.16.0 explicitly disables bing and silently substitutes automatic fanout for unsupported aliases. The previous auto/bing/duckduckgo ordering therefore wasted bounded attempt budgets. The patch selects explicit yahoo/brave/duckduckgo; both source and release reject disabled engines before the SDK can substitute auto. Existing deployed process isolation/reaping, cancellation, input/privacy gates, canonical schemas and recovery limits remain unchanged.

## Verification

- Actual release search/recovery/deadline/process/privateness tests: 45 passed (test_search_recovery, test_search_backends, test_search_deadline, test_public_search_execution, test_public_research).
- Actual release Registry and knowledge/tenant isolation: 22 passed plus 10 subtests.
- Main checkout final search/backend/privacy/page-reader suite: 29 passed. The broader preceding suite also passed all seven Procurement DiscoveryTests; its one stale backend-name assertion was updated and passed in the final 29-test run. That original process had loaded the old assertion before the file was updated; its failure is retained in the session output, not counted as a green full-suite run.
- Canonical contracts validated in both environments. Strict scoped OpenSpec: valid, zero issues. git diff --check passed.
- Two real end-to-end public-only connector reads, using the deployed child environment and real worker, each returned three results from Yahoo in 1.163s and 1.668s. No company identifiers/data, model calls, Gmail, Calendar or Sheets actions were used.

## Activation and preservation

Backups and SHA256 manifests: .local/public-search-supported-backends-20261127/. Only the two runtime search files were changed in the running release. Test files were updated in isolation. Subway restarted successfully after confirming zero in-flight invocations. Service startup completed and loopback /session correctly returned 401 with workflow-api/subway identity headers. Worker heartbeat checked separately.

Subway PID changed from 498930 to 525620. Simpsons, frontend, shared backend and worker PIDs remained 498795, 809, 498799 and 498800 respectively. The original workflow revision and failed run document SHA256 values match before/after; no historical run was reset or replayed. No credentials, source records or UI were changed.

Automatic approval review rejected an authenticated public smoke check because it would send session cookies to a destination resolved by a helper. It was not executed or bypassed. Verification used a cookie-free unauthenticated loopback check and local persisted worker health instead; authenticated browser acceptance is not claimed.

## Limit

This removes the demonstrated disabled-alias/automatic-fanout defect. Internet providers can still rate-limit, reject or time out. Such failures remain explicit under existing bounded recovery; no empty/fabricated results are treated as success and no write is automatically replayed. The original historical failed run remains failed. New runs use the activated fix.
