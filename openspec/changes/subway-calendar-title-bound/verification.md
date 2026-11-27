# Subway Calendar title bound — verification

Activated on 27 November 2026 in the dedicated Subway release `.local/public-search-recovery-20261115/subway/app` only.

## Cause and change

Run `run_387a38bea73f468b8254e0851ea5e818` completed search, Sheets and Gmail, then blocked at `approve_create_calendar_review` with ACTION_INPUT_INVALID. Its generated report summary was 669 characters; the saved registered event.summary schema allows 200. The action bound that overview into the Calendar title despite a separate short prepared title being available.

`runtime/calendar_content.py` normalizes only oversized generated content.prepare titles for Subway Calendar creation. Both generated and output bindings require completed INFERRED content provenance. It prefers a nonempty title from that same content output, otherwise shortens the generated summary, taking maxLength from the registered schema rather than a hardcoded length or event string. Valid summaries and explicit inputs retain existing validation. The two-line hook in `runtime/action_plans.py` runs before schema validation and exact-payload approval, and the same resolver runs again before dispatch. Existing approval digests still protect the resolved payload.

Descriptions, event times, calendar selection, permissions, action journals, other connectors and other tenants are unchanged. The shared/main runtime source and other deployed clients were not patched. The release also contains the focused regression test file.

## Verification

- Original deployed resolver reproduces ACTION_INPUT_INVALID using the exact saved run, without invoking an agent or connector.
- Final candidate and deployed resolvers accept that same saved payload with its prepared title, preserving description, start/end and run data; no dispatch occurred.
- 21 final focused tests pass: long generated/output summaries, short-title selection, missing/empty/oversized titles, Unicode, schema bounds of 1/17/200, valid title preservation, explicit-input rejection, other workspace isolation, malformed whole-event rejection and unrelated invalid fields.
- Broader affected Calendar, communication, presentation, saved approval and connected-action suite: 126 passed, five failed (includes the original 19 focused cases; not additive with the final 21). All five failures were reproduced on unchanged deployed code. Calendar routing/natural communication baseline: 13 passed, four failed. Connected-action baseline: 45 passed, one failed. The existing fake-planner/readiness failures were not repaired or excluded by this narrow patch.
- Canonical contracts, strict scoped OpenSpec and syntax checks pass.

## Activation and preservation

Zero running/queued/pending runs were present before activation. Only Subway was stopped; original files were backed up, and the two runtime files plus the focused test were applied atomically per file. Subway restarted successfully. The activation verifier initially lacked host service-control privilege, then used noninteractive sudo. Its first health check parsed the API envelope incorrectly; verification was corrected and rerun without another restart.

Authenticated fixed-loopback session and worker-health checks returned 200, confirmed client-subway and an active current worker. Saved revisions, all original runtime run/effect rows, Google connections and defaults match preactivation hashes. Other service PIDs/states are unchanged. Source hashes confirm only the allowlisted existing runtime file changed; the helper and test are new. Rollback copies, exact-run probe, logs, source/state hashes and activation receipt are under `.local/subway-calendar-title-bound-20261127/`.

No workflow, model call, mail, spreadsheet or Calendar action was executed or retried. The old blocked run stays unchanged. New ordinary runs use the patch; rerunning a whole workflow can create another spreadsheet and email. Live Google event creation was not tested during this repair.
