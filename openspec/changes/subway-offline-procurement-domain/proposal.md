# Isolated Procurement/Approvals domain extension

User authorizes an offline read-only development increment, with narrowing for safety.
Reuse the P1-A/P1-B helper, typed identity, source ownership callbacks, evidence
sidecar, fingerprint/version primitives and existing Budget. No ontology store is
constructed: OntologyFoundation construction writes tables and is excluded.
Existing ontology_model cannot represent Approvals or mapping tiers; retain these
in a private versioned sidecar, not shared-contract extensions or a second resolver.

Implement metadata-only projections for PR/lines/allocations, reservations, movements,
PO charges and received charges, alongside existing PO/GRN and approval records.
Support REL0060/61/65/70/78/151/158/159/161/162/165/166 plus the original seven.
No amounts, names, statuses, document bodies, actor/store IDs or arbitrary payload.
No budget-line, budget, store, ledger, item-master, currency or accounting traversal.
Finance generations remain separate; only finance_v2 bindings admitted for the new
version. Requests and cycles remain separate concepts; PR -> many POs is preserved.

Real validation is narrowed to the complete technical PR-to-PO reference population
and PR containment/reservation/movement/PO-charge observations in four collections:
purchaseorders, purchaserequests, budgetreservations, allocationmovements. Existing
P1-B GRN/approval evidence is preserved, not re-certified by this run. New PR approval
and receipt-charge links get synthetic regression coverage only; their real validation
is deferred. No whole expanded seven-collection or complete business-model claim.
The pinned archive authenticates the new members. Expected sizes/counts use prior profiles; production records member hashes, independently checked on reread. No previously recorded member hash is invented.
One production scan plus one independent test-local reread, no fallback or retries.
64,000,000 accounted bytes, 45 seconds overall, 50,000 documents/pass; helper unchanged
25 output records, 50 descriptors, 256 KiB input, depth 2. Full population checks
use sequential bounded local neighborhoods, never truncate a neighborhood to fit.
Unrepresentable neighborhoods are counted unsupported, not claimed complete.

Exact file boundary:
- workflow_api/procurement_reference_preview.py (same resolver, private catalog parameter)
- workflow_api/procurement_domain_projection.py (pinned v3 catalog and projection adapter)
- scripts/validate_subway_procurement_domain.py (bounded offline projection/scan)
- tests/test_procurement_domain_projection.py (synthetic and opt-in actual-source oracle)
- tests/test_procurement_reference_snapshot.py (B16 historical helper pin becomes v1/v2 compatibility assertion; original receipt unchanged)
- this proposal, tasks.md, specs/subway-offline-procurement-domain/spec.md
- .local/gap-evidence-20261123/subway-procurement-domain-v1/VALIDATION-REPORT.json

No other application/configuration/workflow/shared contract/Registry/runtime/compiler
changes. Existing normalization failure remains unrelated and unfixed.

## Implementation and acceptance boundary

The code-owned v3 catalog contains 19 original definitions; v1/v2 catalogs and
contract shapes stay intact. Private v3 containment selectors add original occurrence
index so repeated native keys and repeated array observations do not collapse.
The existing resolver performs authority, evidence, matching and traversal; no new
query engine or authorization service exists. The reusable workflow_api projector
accepts only seven named Finance V2 members and technical fields. The driver validates
only the four-member subset above. Approval, GRN and charge projector behavior is
synthetic-tested; no additional members were opened by the new actual attempt.

One real attempt stopped DOMAIN_SCHEMA_INCOMPATIBLE before independent validation.
No retry occurred. Review of existing Nested grains metadata then exposed a projector
mistake: StoreAllocation uses allocationId, not _id. That error was corrected and
synthetic-tested without a source reread. The generic blocked receipt does not record
a field/ordinal, so that mistake is not asserted to be the sole actual failure cause.
The final source adapter remains unaccepted against real data. A receipt-existence
gate prevents accidental re-execution of this attempt. No larger limit or smaller
partial component was used to claim success.

B16's historical helper byte assertion was replaced with legacy version/catalog/limit
assertions because this increment explicitly authorizes extending that helper. All
other P1-B synthetic tests and all twelve unchanged P1-A cases pass. Historical P1-B
receipts remain intact; no old actual-source orchestration was rerun.

## Authorized schema-preflight correction (next isolated validation)

The user explicitly authorizes resolving the source-schema blocker: one bounded
schema-only pass of the same four members, then, only if fully compatible and after
synthetic gates, one guarded production pass and one independent oracle reread.
Preflight has its own unchanged 64,000,000-byte/45-second Budget, with separately
reported pass/work counts; production plus oracle retain one overall 45-second
Budget. This is an explicit additional schema preflight, not a hidden validation
retry or a time reset between production and oracle. No extra source pass/fallback.

Exact modification allowlist: workflow_api/procurement_domain_projection.py (only
source-evidenced schema corrections, if needed), scripts/validate_subway_procurement_domain.py,
tests/test_procurement_domain_projection.py, this proposal, tasks.md, and the existing
spec.md, plus the existing sanitized VALIDATION-REPORT.json. No helper/P1-B test or
shared application file changes. Prior report UTF-8 and SHA256 must remain embedded
byte-for-byte, including its original failed receipt; prior P1-B report untouched.

Preflight checks every consumed field and container (including excluded approval
selectors within the four members), types, required/optional/missing/null states,
native value representability, array occurrence ranges and duplicate-key behavior.
It also observes the legacy allocation _id assumption independently of allocationId.
No raw values/locators/records are logged or persisted. Source identity and occurrence
multiplicity are never normalized or deduplicated. Unresolved assumptions stop the
sequence. New actual receipt must retain per-phase peaks, progress and safe failure
codes even on failure. Existing one-shot gate is replaced only for this authorized
attempt, pinned to a successful schema receipt; no automatic subsequent retry.

## Schema correction validation outcome

The authorized preflight passed across all 7,156 documents / 16,282,427 expanded
bytes. The historical incompatible requirement is now source-confirmed:
finance_v2.purchaserequests.items[].allocations[]._id was required as a string by
the initial projector but is absent in all 994 allocation objects. allocationId is
present as a nonempty representable string in all 994, with no null/absent values.
No duplicates occur within a physical PR line or globally in this snapshot; this is
an observation, not a future uniqueness constraint. Physical identity still includes
full PR/line parent identity and original array index. The already-corrected projector
needed no further change. All other consumed identity/selector/container assumptions
passed; required and optional status remains technical, not invented business policy.
The old generic receipt does not provide the historical exception's exact document
ordinal; no such locator has been reconstructed or emitted.

One real production pass plus independent reread passed. Nine predicate populations
agreed, including 1,796 verified-reference observations and 25,483 supported
containment observations; tiers were not promoted. All 28,706 null selectors remain
explicitly null, not fabricated edges. No missing/dangling/ambiguous observations
occurred in these nine populations. PR arrays have up to eight PO occurrences,
and the selected complete 14-record/17-descriptor component has two distinct POs.
All 168 (14 roots x 3 depths x 2 structural modes x 2 predicate groups) helper
comparisons passed against independently calculated source truth. No component was
truncated: 291 exceeded record bounds and 5,573 lacked required component shape.
Only the selected complete component was helper-traversed; population counts are
independent technical reference checks, not full helper traversal of every source.

Preflight: 4.456 seconds, 6,925,379-byte accounted peak. Validation: 22.840 seconds,
49,657,397-byte accounted peak. One overall validation Budget covered production,
oracle and helper; metadata JSON was validated before bulk tuples under that same
Budget to avoid overlapping decoder temporaries. Tracing/native reservations and
instrumentation accounting were preserved; the original Budget/helper were untouched.
Preflight and validation passes are separately reported: three authorized source
passes total, 48,847,281 expanded bytes. No further source execution occurred.

Final verification: 82 synthetic/compatibility cases passed; schema preflight and
actual validation each passed once. Guarded regressions retain the one independently
known baseline normalization failure (57 passed, 10 subtests passed). Shared contracts
and scoped strict OpenSpec passed. No source schema assumption remains unresolved
inside the four-member scope. This accepts bounded offline reference validation only;
new PR approval/history and received-charge links remain synthetic-only. No builder
integration or production readiness is asserted.
