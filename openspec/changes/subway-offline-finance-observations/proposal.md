# Source-specific Finance/P&L offline observations

Reuse existing ontology_model, Sales numeric projection, fingerprint codec, preview
fresh-authority/exact-source callbacks, query arithmetic, Sales bounded XML stream
and original Budget. A thin source-specific Finance adapter/driver/test module follows
existing Procurement/Sales domain pattern; no new framework or shared contract edit.
All existing files/receipts remain unchanged. Date:24 November2026 Asia/Calcutta.

Pinned sources from consolidated mapping:
- actual_master.xlsx SHA256 00a7b90ef47150fa283332908af3165505778b3620747cf631bf3737f784a6ce,
  Sheet1, PL_ACTUAL,19,938 data rows,107 columns; June2022–October2026. Raw physical
  worksheet row; observed normalized store-month unique, not canonical store identity.
- aop_master.xlsx SHA256 24d21b3f9fc7a5b18da55496fc9a55febe17a3b0b20772220c5457d6f33b3028,
  Sheet1, PL_AOP plan,9,284 rows,105 columns; April2026–March2027.132 normalized
  store-month extras remain mapping evidence; no deduplication/full-label coercion.
Neither workbook is the old/current Finance BSON database. Never join numeric IDs,
Finance to Sales Traffic, procurement to accounting, or scenario/store identities.

Complete schema preflight for ALL consumed fields over the proposed candidate scope:
exactly source rows2–513 in each workbook (512 candidates each), Month, raw FY,
Store Code, Revenue, Traffic, Store Days, stored ADS/ADT/APC and COGS. Validate workbook
sheet/date system/headers/shared-string references and every consumed cell/coordinate.
Keep missing/null/unsupported explicit. Required Month/Store Code incompatible stops;
FY remains a source observation with explicit missing state, never derive/reassign FY.
Original model source_types labels are not authority to truncate fractional numerics.

This is NOT full-workbook preflight: Actual XML expands to70,019,882 bytes, exceeding
unchanged64MB expanded input gate. Whole-workbook schema and later rows are excluded
rather than raising limits. Complete artifact hashes verified before each gate. Shared
strings streamed in <=64KiB reads under existing2MiB member bound; source labels remain
private in RAM and are never printed/persisted. Exact Store Code is retained privately
as typed source label; physical identity is owner+snapshot+workbook+worksheet+row.
Source-code labels never become an assigned canonical store ID.

One schema gate (45seconds/64,000,000 bytes) before one acceptance gate. Acceptance
has ONE45-second deadline, two production/oracle candidate passes, no retry/fallback.
Each pass reads each workbook worksheet prefix once plus shared-string members;
all member reads bounded2MiB, two512-row windows, original<=50,000-document cap.
First12 physical occurrences for each observed Month+raw FY state/value combination
form deterministic pages; no value-quality filter, no store deduplication. Every page
<=12 rows/84 numeric observations and <=256KiB private output. Existing4MiB decode,
8MiB helper reservations, tracing/instrumentation and scratch included unchanged.

Raw seven source measures remain separate from reporting results. Implement sums of
Revenue/Traffic/Store Days and configured negative-sum COGS using mapped PL_BASE_SIGNS
(E4d98cc5f8741; pl.py:364–374), explicitly raw_sum and signed_base phases, NOT -abs.
Revenue/Traffic/Store Days are not sign-flipped in the pinned reporting code. Then
Finance-specific ADS pl:F0087, ADT pl:F0093, APC pl:F0099 on that signed base. No Sales
formula aliases. Keep stored ratios distinct. Expose source guards-to-zero and helper
exception-to-zero as observed-code lineage; missing/invalid inputs and denominator0
produce established explicit withheld/zero_denominator states, not fabricated actual
matches or approved business zero. No other final-output sign transforms, margin/
variance/currency/benchmark policy or accounting bridges are executed/approved.

Independent stdlib XML/Fraction oracle re-reads original sources, independently
reproduces page selection, typed source labels/FY/months/identities, all raw values,
raw/signed aggregates and ratios. No production parser/numeric converter/matcher or
query evaluator used for expected values. Fractions exact; Decimal38 ratios tolerate
relative/absolute1e-36. Artifacts contain only counts, coverage, versions and hashes.
All22 business decisions remain unresolved; source units assumed/unknown currency.

Exact seven NEW files only:
- workflow_api/finance_observation_projection.py
- scripts/validate_subway_finance_observations.py
- tests/test_finance_observation_projection.py
- this proposal.md
- tasks.md
- specs/subway-offline-finance-observations/spec.md
- .local/gap-evidence-20261124/subway-finance-observation-v1/VALIDATION-REPORT.json

Synthetic correctness, privacy, authority/tenant/scenario/snapshot, type, fiscal,
population/sign/zero/null/duplicate and independent fault gates precede source reads.
Then one complete candidate preflight; stop for incompatible assumptions. If compatible,
one actual acceptance, existing Sales/Procurement compatibility, guarded regressions,
contracts/OpenSpec and protected-file hashes. Preserve existing known query-envelope
failure; no unrelated fixes. Preserve all accepted Actual/AOP/Sales coverage and
Procurement receipts, including composed-not-monolithic acceptance and archived stops.
No UEM/Operations, source registration, customer/service/storage/Registry/runtime/
planner/query/contract changes, UI/API/builder integration, deployment or next domain.
