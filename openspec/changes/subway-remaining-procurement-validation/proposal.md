# Remaining offline Procurement/Approvals reference validation

User authorizes the remaining supported paths only; no builder integration/deployment.
Reuse the existing catalog/helper and compact P1-B index, Budget and independent
raw-source oracle mechanisms. Preserve the accepted nine-population receipt byte-for-
byte. No new business types, source service, database, framework or shared contract.

Missing synthetic-only v3 paths: REL0065 PR/current cycle, REL0151 PR/previous cycles,
REL0162 GRN/received charge containment (supported derivation), REL0165 received
charge/own PO charge. Also verify full populations REL0064 PO/cycle, REL0066 GRN/PO,
REL0069 stage/cycle, REL0149 cycle/stage array, REL0160 GRN/receipt line containment
(supported derivation), REL0164 receipt line/own PO line. P1-B verified these latter
six only in a selected component; do not misrepresent that as prior full coverage.
REL0157/0161 remain validated context containment for PO line/charge identities.

Source members exactly: purchaseorders (14,888,692 bytes/5,892 documents), grns
(4,149,710/3,119), approvals (32,769,510/10,972), stages (7,910,464/21,863),
purchaserequests (958,964/219). Same archive pin; all member hashes pinned to accepted
P1-B/domain receipts. Per pass 60,677,340 bytes/42,065 documents; two-pass cumulative
121,354,680 bytes is work, not live memory. No separate preflight or extra source pass:
strict streaming technical schema admission plus independent reread. Source input
bound 64,000,000 bytes/50,000 documents per pass is unchanged. One overall 45-second
Budget for production + independent oracle + helper. Accounted memory cap 64,000,000;
25 helper records, 50 descriptors, 256 KiB input, depth 2 unchanged.

Add a small extension of base.Compact for PR approval/history and PO/GRN charges.
Keep original ordinals, array indices, types, missing/null selectors and every duplicate
occurrence; no source-wide duplicate row/node/pending graphs. Population counts and
opaque truth digests stream from technical columns. The independent test-only oracle
reuses existing P1-B raw tuple/duplicate-chain/DFS mechanics, not production decisions.
Release production bulk before independent reread, then oracle bulk before helper.

Select minimum complete components under the ten remaining plus two context predicates:
(1) PR current/history + stage observations, (2) PO/GRN lines/charges + cycles/stages.
Each must preserve all incoming references and all physical occurrences in this scoped
projection. PR lines/allocations, reservations/movements and PR-to-PO references are
covered by the preserved prior nine-population receipt, not silently recertified here.
No incomplete component is trimmed. Require union of matched witness predicates to
cover all ten remaining paths. Compare independent minimum component selection,
physical identities/provenance, multiplicities, optional states and stage-array/reverse
FK disagreement, with depth 0..2 and structural modes from witness document/cycle roots.

Private v3 manifest adds one code-owned selection token complete_remaining_paths_v1;
existing selection versions/fields remain valid. No Registry/runtime/ontology shared
schema changes. No arbitrary plugins, schemas or caller-controlled authority.

Exact eight-file allowlist:
- scripts/validate_subway_procurement_domain.py
- tests/test_procurement_domain_projection.py
- workflow_api/procurement_reference_preview.py (private manifest token only)
- workflow_api/procurement_domain_projection.py (code-owned token allowlist only)
- this proposal.md
- tasks.md
- specs/subway-remaining-procurement-validation/spec.md
- .local/gap-evidence-20261123/subway-procurement-domain-v1/VALIDATION-REPORT.json

Acceptance: synthetic schema/privacy/types/parent scope/duplicates/closure/bounds,
source-scale compact/oracle admission and independent fault injection before one real
attempt; all 82 existing synthetic/compatibility cases, applicable guarded regressions,
contracts/OpenSpec and protected-file checks. Prior one-shot actual tests are not rerun.
Keep the unrelated normalization failure separate and unfixed. Stop on uncertain
accounting, cap/time/schema/pin/privacy/identity/oracle failure; no retry, extra scan,
increased limit, truncated witness, new source/domain or integration.

## Mapping-completeness clarification before source execution

Full mapping review additionally identifies two supported history paths absent from
the old 19-entry catalog: REL0089 ApprovalCycle.previousApprovalId -> ApprovalCycle
(supersedes), and REL0152 PO.previousApprovalIds[] -> ApprovalCycle. They are included
in the user's explicitly requested remaining approval-history scope: same five source
members, existing concepts and private request shape, no resource/architecture change.
The private catalog gains only these two original pinned definitions/field paths;
the projector gains only their technical selectors. The preserved nine populations
and original 19 definitions remain unchanged. Twelve remaining predicates plus two
context containments are compared. Up to four minimum complete witnesses cover PR
history, replacement chains, PO history, and receipt charges; witness roots/modes are
bounded by the same 25 records/50 descriptors/depth 2/seven selected RELs per call.

The scope clarification does not admit REL0145 GRN approval (candidate), REL0090
approval configurations, REL0150 approval site/FinanceLocation, REL0163 embedded
approval document bodies, or budget-modification/vendor-map/invoice approval paths.
These require different sources, privacy projection or unresolved business authority;
no completeness of the entire 190-relationship mapping is claimed. All earlier
mentions of ten remaining predicates/two witnesses denote the initial catalog review;
this clarified twelve-predicate/four-witness scope is the final pre-execution boundary.

## Authorized performance correction

The user authorizes one targeted performance increment and one further guarded attempt
only after synthetic equivalence, privacy, memory and performance gates pass. Preserve
the deadline-blocked receipt byte-exact along with all earlier successful receipts.
Use synthetic profiling first; add safe elapsed phase/subphase timings in the existing
driver/test module, keeping base Budget/accounting/caps unchanged. Optimize only measured
hot paths and prove unchanged population counts, truth digests, duplicate-preserving
closure, full component membership and deterministic rankings against the independent
raw-source DFS oracle. No extra source passes or live operations are authorized.
The existing eight-file allowlist remains; no shared/helper/P1-B changes are expected.

Synthetic profiling measured 27.314 s with tracing/profiling: packed construction
13.672 s, population summary 10.100 s, selection 4.322 s. A second bounded profile
including accounting measured 20,000 checks / 10,000 invented projections: 3.126 s
in checks, of which 2.199 s was repeated inventory calculation. No real source was
read for profiling. Exact container capacities are now cached between successful
record additions or standalone native-key intern operations; tests compare every
byte/reservation against the old full inventory through dictionary/array growth.
The unchanged reader still admits decode + worst-case growth before each document
and checks traced peak/native buffers immediately after projection. Remove only the
redundant intervening post-projection call. The base Budget/formula is unchanged.

Other optimizations: direct typed column appends, no redundant selector staging lists,
reuse one JSON encoder (identical legacy bytes/digests), early predicate-bit eligibility
before materializing component lists, one ranking token per qualifying component, and
independent-oracle-only packed adjacency/match-mask reuse between its summary and DFS.
Oracle raw projection/matching/DFS remains independent from production. TimedBudget
adds elapsed phase/subphase telemetry without changing accounting, tracing lifetime,
cap or deadline. The isolated invented-data full two-phase reference workload improved
from 41.911 s (headroom gate failed) to 34.492 s (35 s headroom gate passed), peak
53,626,202 bytes, with 66 independently checked helper traversals. A prior concurrent
synthetic run also failed the headroom gate at 41.663 s and is not used as a clean
performance baseline. Synthetic timing does not establish real BSON/ZIP runtime.

## Approved receipt-bound completion mode

The user explicitly approves evidence composition. Preserve the SHA256-pinned current
report and its original twelve truth digests byte-exact. A new completion run shall
repeat both full five-member passes and all population counts, matching and closure,
but shall not regenerate historical population digests. Bind historical evidence to
archive/member, mapping/architecture, helper/catalog/base implementation, unchanged
projection/matching/selection ASTs and validation-contract versions. New control-flow
changes require synthetic full-mode/count-only equivalence and fault injection.

One overall 45-second Budget, 64,000,000-byte cap, exactly two passes and all helper
bounds remain. Independently reconcile stage channels, reproduce four complete minimum
witnesses/ranks and execute all 66 helper comparisons. Release each bulk index before
the next phase. On any gate failure stop without retry. Successful final outcome must
be labelled “RECEIPT-BOUND COMPOSED ACCEPTANCE — NOT MONOLITHIC ACCEPTANCE”. The old
monolithic deadline failures remain failures. Exact change list remains driver, test
module, this proposal/spec/tasks and sanitized report; helper/catalog/base/shared
contracts and customer/runtime files remain untouched. No persistent real fixtures.
