# Deterministic Sales/Reporting coverage increment

Reuse the current adapter, XML driver, independent test oracle, ontology primitives,
authority callbacks and Decimal38 evaluator. Preserve default Actual/AOP outputs and
all historical receipts. No parallel framework, infrastructure, shared contracts or
live integration. All 22 decisions remain open; Sales Traffic is not P&L Traffic.

One acceptance, one 45-second deadline and unchanged 64,000,000-byte accounting cap.
Exactly two workbook projection passes, each opening Actual, AOP and UEM once (three
members per pass), each member limited to the established 2 MiB prefix envelope.
Hash the complete pinned workbook once before decoding; no rescans/retries/fallback.
Reuse original workbook SHA 5944be59f2a0660c6e81da3bbeae9d42e2d795af1ab12206d0a7a045eea95adc,
mapping/architecture/report-code pins and three accepted receipts. No financial values,
store labels/codes/people/channels retained in artifacts. Private page <=256 KiB and
<=12 physical rows / 72 numeric observations; no existing resource-limit increase.

Candidate selection fixed before source execution:
- Actual: Excel rows 2–513 only (512 candidates). First 12 physical occurrences for
  each observed source month, in original row order. Source range April 2023–Jan 2026.
- AOP: rows 2–513 only, same independent per-month rule. Source range April 2025–
  March 2026; planning scenario separate from Actual.
- UEM: stream rows 2–495 once; selected before_subtotal rows 2–25, selected
  after_subtotal rows 464–487, two twelve-row pages per block. No date is assigned.
  Blocks map to source-specific SALES_UEM_BEFORE_SUBTOTAL/AFTER_SUBTOTAL identities;
  block provenance is not an approved benchmark version. Structural rows461–463
  receive only safe schema-state counts, never business facts. No overlapping block
  sum, no UEM calculated metrics: mapped Sales formula bindings are Actual/AOP only.

The bounds deliberately exclude later workbook rows; periods not reached by this
candidate window remain unvalidated. No representative/complete-month/global totals
claim. Deterministic rules do not seek only clean values or convenient records.
Selected missing/null/invalid cells stay explicit and withhold dependent results.
Physical row identity is never deduplicated; no store/business-key resolution. Historic
732 normalized/660 full-label AOP key extras remain mapping evidence, not newly counted.
Synthetic duplicate-position, repeated-value and missing/invalid cases supplement real
source state comparisons; derivatives never become actual-source evidence.

Each dated page validates six raw measures and independently checks ADS/ADT/APC plus
three newly exposed, source-specific reporting reductions: Store Days pl:F1547,
Revenue pl:F1549, Traffic pl:F1555. Freeze exact mapped formula versions/evidence and
bind every result to its exact source scenario/rows and matching population manifests.
Use exact Fraction expectations from a separate stdlib source parse, tolerance 1e-36
for Decimal38 calculated ratios; raw observations compare exactly. No use of production
selection, identity codec, numeric converter or arithmetic in expected values.
Version observed reporting defects (source guards return zero; Sales/P&L Traffic
non-equivalence; cohort/Amex label not achieved; percentage fraction-versus-points
behavior) as a pinned evidence ledger, not corrected formula implementations.

Use existing mapped UEM six fields and Month header with absent/blank values required;
retain separate missing/null states, raw signed/fractional numeric lexemes, source units
assumed and unknown currency. Project observations only after exact block bounds.
Any dated UEM, changed header/schema, source pin, memory/deadline or oracle mismatch
stops safely without narrowing selection, extra source pass or acceptance claim.

Exact seven-file allowlist:
- workflow_api/sales_observation_projection.py
- scripts/validate_subway_sales_observations.py
- tests/test_sales_observation_projection.py
- this proposal.md
- tasks.md
- specs/subway-offline-sales-coverage/spec.md
- .local/gap-evidence-20261123/subway-sales-coverage-v1/VALIDATION-REPORT.json

Acceptance: legacy golden/default behavior; independent selection/values/periods/
provenance/lineage/population and all six dated metrics; block isolation and structural
exclusion; missing/null/unsupported, repeated identities/values, zero denominators,
authority/tenant/scenario, privacy/bounds, fault injection. Synthetic gates precede
one real run. Then applicable existing compatibility/regressions/contracts/OpenSpec
and protected-file hashes. No Finance, Operations, UI/API or next increment.
