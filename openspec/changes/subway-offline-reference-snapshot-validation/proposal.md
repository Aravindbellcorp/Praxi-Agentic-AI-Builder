# P1-B offline reference snapshot validation

## Why
P1-A proves synthetic helper behavior only. The approved P1-B scope requires one
complete bounded PO component from the pinned offline Finance V2 archive, validated
against independently calculated raw technical references.

## What Changes
Extend the existing helper with closed v2 actual/derived modes and explicit archive,
member and instance provenance. Add one unwired offline driver and one acceptance
test module. Preserve v1, private reference-only output and existing limits.

## Impact
Exact allowlist: the existing helper, scripts/validate_subway_reference_snapshot.py,
tests/test_procurement_reference_snapshot.py and these three OpenSpec files. One
sanitized VALIDATION-REPORT.json under .local/gap-evidence-20261123/subway-p1b-validation-v1/
is permitted. No raw fixture, store, connection, registration, runtime/API/UI or
contract changes. Approval: user's explicit P1-B instruction, 23 November 2026.
The scope/acceptance documents in subway-p1a-review-p1b-proposal-v1 remain binding.

## Approved memory revision — 23 November 2026
The user explicitly approved MEMORY-OPTIMIZATION-PROPOSAL.md. Replace overlapping
representations with compact columns, shared lossless typed keys and multimap chains.
Release production bulk indexes before helper/oracle execution. Keep 64,000,000-byte
accounting, one 45-second overall deadline and one production scan plus independent
oracle reread. No fallback scans/retry. Synthetic B01–B16/memory cases precede any
real attempt. Preserve original blocked receipt exactly inside the sole report,
with revised-attempt results in a separate field. No helper edit is allowed by
this revision; newly discovered compatibility defects stop for review.

## Approved oracle-only correction — 23 November 2026
One oracle-memory correction and at most one guarded two-pass validation are
authorized. Production driver/accounting/helper stay byte-identical. Retain oracle
raw projections; replace tuple-key/list buckets, redundant node tuples and Python
adjacency lists with test-local member-separated duplicate chains and packed
adjacency columns. DFS and raw matching remain independently implemented. Preserve
all selectors, multiplicities, candidate ranking and byte eligibility. No tracing
overhead subtraction or trace clearing; retain the same Budget, cap and deadline.
Synthetic correctness/bound/fault tests gate the single real attempt. Prior two
blocked receipts are retained byte-for-byte; new outcome is a separate report field.
