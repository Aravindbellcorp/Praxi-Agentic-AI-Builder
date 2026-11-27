# Finance offline tasks

- [x] Inspect consolidated Finance sources, grains, raw fiscal/store fields and reporting phases.
- [x] Define seven-new-file allowlist, bounded complete preflight and acceptance before code.
- [x] Implement thin Finance adapter and bounded validator using existing primitives.
- [x] Pass synthetic correctness, independence, privacy, source isolation and bound gates.
- [x] Execute one complete candidate-schema preflight and stop if incompatible.
- [x] If compatible, execute one independently calculated two-pass actual acceptance.
- [x] Run compatibility/regressions/contracts/OpenSpec/protected-file checks.
- [x] Record exact coverage, results, exclusions, business dependencies and stop.

Validated 24 November 2026 Asia/Calcutta. This is bounded Finance workbook
acceptance only; no whole-source or canonical KPI acceptance is claimed.

Actual execution:
- Synthetic gates before source reads: 75 passed (38.35s), then the pinned
  reporting sign-configuration AST regression passed (0.43s). No reporting import.
- Candidate schema preflight: 1 passed; 1,024 rows / 10,240 consumed fields;
  all observed, no missing/null/invalid fields. Gate 4.731s, peak 8,210,175 bytes.
- One real two-pass acceptance: 1 passed; gate 9.769s, peak 16,799,578 bytes.
  Exactly 1,024 candidate rows per production/oracle pass. Independent stdlib
  XML/Fraction comparisons verified 249 physical identities and dimension tuples,
  1,743 observations, 88 raw/signed base results and 66 ratios in 22 partitions.
- Combined Finance, Sales and Procurement compatibility: 295 passed,
  14 explicitly source/slow-case deselected, two existing deprecation warnings,
  121.96s. This suite includes all 76 Finance synthetic cases together.
- Guarded regressions: 57 passed, 10 subtests passed; one known baseline failure
  test_other_bindings_are_never_reinterpreted[dependency] (1.51s), unchanged.
- Protected preservation: 67,205 existing files unchanged, none missing;
  20,788 Simpsons files included. All four prior acceptance receipt hashes match.

Acceptance phase seconds / accounted peak bytes:
- pins: 0.039437 / 2,221,118
- production_candidates (including private projection): 5.273654 / 14,398,303
- independent_candidates: 3.879648 / 16,799,578
- independent_comparison: 0.575120 / 12,753,806

Actual selected coverage: 10 Month/FY partitions, 105 rows, 735 observations,
40 aggregates and 30 ratios; June 2022–March 2023. AOP: 12 partitions, 144 rows,
1,008 observations, 48 aggregates and 36 ratios; April 2026–March 2027.
Candidate rows 2–513 only; 407 Actual / 368 AOP rows schema-checked but unselected.
Later 19,426 Actual / 8,772 AOP rows were not schema-checked. Actual April 2023–
October 2026 excluded. No full month/store population, cross-source comparison,
canonical store/Traffic/FY/currency/KPI policy, database generation bridge, final
margin/variance/sign transformations, or business-decision closure is claimed.
All actual selected values/results were observed/calculated; missing/null/invalid,
zero-denominator and duplicate cases are synthetic evidence only. All 22 decisions
remain explicitly unresolved. No retries, deployment, integration or next increment.
