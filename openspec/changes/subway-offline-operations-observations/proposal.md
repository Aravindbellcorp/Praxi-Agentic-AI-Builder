# Bounded offline Operations source observations
24 November 2026 Asia/Calcutta. Reuse consolidated mapping/P0, existing ontology
organization-layer records (Operations enum unavailable; no contract changes),
Sales numeric/auth/fingerprint, query Decimal arithmetic, bounded XML and Budget.
No canonical stores, statistical cohort/LFL rules, deployment or source connections.

Scope: sales_master.xlsx Actual/AOP plus actual_master.xlsx/aop_master.xlsx Sheet1,
original snapshot pins, first512 data rows (Excel2–513) each. Sales consumes Month,
FY, Store Code, Status, Type, Cohort, LFL, Split, Store Days, Traffic; P&L consumes
Month, FY, Store Code, Store Days, Traffic. Preserve optional missing/null states;
invalid types, missing required sourceStore/month or incompatible schema stop.
No financial amounts/revenue/COGS/ratios read into projections. Full workbook bytes
hashed, consumed fields checked across candidate scope only. SourceFY observed,
not rederived; exact typed store label private, original worksheet row identity.
Sales versus P&L Traffic, Actual versus AOP, and finance database generations stay
separate. UEM undated overlapping blocks explicitly excluded; no fabricated dates.

Deterministic selection: group candidates by Month, rawFY fingerprint and exact
classification-state fingerprint, sort groups, choose at most24 evenly spaced group
ranks including endpoints, first12 physical rows each. No quality-based filtering,
normalization or key deduplication. State counts and hashed classification populations
reported, never labels or numeric amounts. Exact selected rows/periods/ranks recorded.
Summation of two direct source fields only, no ratios or operational policy inference;
raw source units and input populations retained, missing/null withholds sum.

One complete consumed-field preflight with45s/64,000,000bytes, then at most one
acceptance with ONE45s deadline and exactly two full2048-candidate passes. Member
2MiB, reads64KiB, helper8MiB/decode4MiB reservations, original50,000doc limit;
selected pages<=12rows and256KiB. Source/hash/schema/code/independence/bound failures
stop; no fallback/retry. Independent stdlib XML/Fraction reader owns source decisions,
selection, attributes, identities, population counts and sums; never projector results
as expectations. Synthetic fault gates before any source preflight/acceptance.

Seven new files only: workflow_api/operations_observation_projection.py,
scripts/validate_subway_operations_observations.py,
tests/test_operations_observation_projection.py, this proposal.md, tasks.md,
specs/subway-offline-operations-observations/spec.md, and
.local/gap-evidence-20261124/subway-operations-observation-v1/VALIDATION-REPORT.json.
All existing files/receipts byte-preserved, including composed Procurement label,
73,728 matches/27 disagreements and Sales/Finance acceptance.

Focused privacy check: only Finance task artifacts and task-associated workspace
logs, against amounts from the already implicated workbook-profile, in memory.
Never print matched tokens; source evidence profiles are pre-existing authorized
sensitive evidence, not sanitized outputs. No unrelated data or external/Codex log
scope. Report limits honestly; no deletion/redaction of historical receipts.

Acceptance: independent exact raw attributes/types, field/version/source provenance,
row identities, raw calendar/FY, deterministic rank/population/sums; synthetic null,
missing/duplicates/invalids/date/version/tenant/revocation/cross-source/privacy faults;
Procurement/Sales/Finance compatibility, guarded regressions, contracts, strict
OpenSpec and protected hashes. All22 business decisions remain unresolved. No
Registry/runtime/query/contract/customer/Simpsons change or integration/next domain.
