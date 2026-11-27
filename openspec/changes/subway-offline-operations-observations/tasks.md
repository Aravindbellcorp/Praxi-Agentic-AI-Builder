# Operations offline tasks

- [x] Inspect mapped fields, existing primitives and representation limits; define allowlist.
- [x] Implement source-local adapter, bounded driver and independent oracle.
- [x] Pass synthetic schema, correctness, isolation, privacy and fault gates.
- [x] Run focused Finance persistence privacy check.
- [x] Run one consumed-field preflight; stop on incompatible assumptions.
- [x] Run one bounded two-pass independently calculated real acceptance.
- [x] Run compatibility, guarded regressions, contracts/OpenSpec and preservation.
- [x] Record exact coverage, exclusions, privacy limitations and stop.

Measured source evidence (24 November 2026 Asia/Calcutta):
- 90 synthetic/fault tests passed, 2 source cases deselected, 19.36s; two existing
  jsonschema deprecation warnings. Tests include independent Fraction/XML matching,
  classification hashes, >24-group rank spread, stale source/code/preflight bindings,
  duplicates, missing/nulls, invalid types, periods, source/tenant/revocation and privacy.
- One source preflight passed (pytest7.60s); gate7.210s, peak8,098,683 bytes.
  2,048 candidate rows /15,360 consumed fields; all observed, no incompatible types.
- One two-pass source acceptance passed (pytest14.74s); ONE gate14.321s,
  peak18,804,361 accounted bytes. Exactly2,048 rows/pass, no retry/extra source scan.
- Independently verified410 original row identities,1,625 observations (805 raw
  classification attributes +820 numeric observations),140 sums across70 pages.
  All selected observations observed and sums calculated. Real missing/null/invalid,
  zero and duplicate full-store/month examples are not claimed; those are synthetic.

Profile / pages / rows / observations / two-field sums:
- Sales Actual:24 /50 /350 /48;21 selected months, Apr2023–Sep2025 with gaps.
- Sales AOP:24 /111 /777 /48;all12 source months Apr2025–Mar2026, partial rows.
- P&L Actual:10 /105 /210 /20;Jun2022–Mar2023, partial rows.
- P&L AOP:12 /144 /288 /24;Apr2026–Mar2027, partial rows.
Each profile schema-checks source Excel2–513 only. Candidate-but-unselected rows:
462 /401 /407 /368 respectively. Later source rows30,063 /16,570 /19,426 /8,772
respectively unscanned; no full-month/store-population coverage is claimed.
Source/store/date/FY/classifications/scenarios remain private and source-local.
Sales candidate distinct raw states:Actual Cohort4,LFL2,Split2,Status3,Type3;
AOP Cohort6,LFL2,Split2,Status3,Type3. These are counts, not approved policy values;
selected individual-class coverage beyond matched rows is not inferred.

Phase seconds / accounted peaks:
- pins0.055721 /2,238,391 bytes
- production candidates including projections8.466000 /13,991,822 bytes
- independent candidates5.208859 /18,804,361 bytes
- independent comparison0.589386 /14,637,887 bytes
Expanded input:production5,401,352 bytes;oracle5,384,968 bytes.

Focused privacy check:Finance increment receipt (including embedded histories) was
checked against18 aggregate tokens from the implicated approved profile plus raw
store/amount payload structure. No matches/payloads found; no named Finance task
workspace log files found. Sensitive existing source profiles are excluded from
sanitized-output claims. Store labels were not re-enumerated; external conversation,
provider/Codex/service logs outside the approved workspace were not inspected.
No whole-environment erasure/absence claim; previous exposure acknowledgment retained.

Remaining22 decisions, canonical store episodes, LFL/cohort policy, fiscal definitions,
Sales/P&L Traffic equivalence and UEM applicability remain unresolved. Organization-
layer source records retain Operations scope in sidecar; adding Operations to shared
ontology domain enum requires separate approval. No deployment/integration/domain
follow-on or customer/workflow changes occurred.

Final compatibility:385 passed,16 source/slow-case deselected,2 existing warnings,
141.29s; includes all90 Operations synthetic tests plus Finance/Sales/P1-A/P1-B/domain.
No source test reruns; two separately enabled real gates each passed once.
Guarded Registry/planner/query regressions:57 passed,10 subtests passed,
1 known baseline failure test_other_bindings_are_never_reinterpreted[dependency],
1.52s; no unrelated fix. Shared contracts and strict OpenSpec checks pass.
Preservation baseline67,212 existing files unchanged,none missing;21,357 paths
containing Simpson included. Prior Procurement/Sales/Finance receipts and all source/
implementation pins byte-preserved. Exactly seven new allowlisted files.
