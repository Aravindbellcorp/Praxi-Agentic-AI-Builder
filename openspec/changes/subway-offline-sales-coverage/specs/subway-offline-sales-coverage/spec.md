## ADDED Requirements

### Requirement: Deterministic bounded source partitions
The existing Sales adapter SHALL accept versioned, explicit physical-row partitions
with unchanged twelve-row/page limits. Actual/AOP selection SHALL independently retain
first twelve occurrences per observed month within rows2–513, never combine scenarios
or silently discard invalid observations. Default accepted projections SHALL remain
unchanged.

#### Scenario: Coverage extent
- **WHEN** bounded candidate windows are independently validated
- **THEN** manifests list actual rows/periods/scenarios/metrics versus schema-only and excluded coverage

### Requirement: Versioned source-specific reporting results
Dated partitions SHALL retain mapped ADS/ADT/APC and expose mapped Revenue/Traffic/
Store Days sums with exact population manifests and independent rational expectations.
Sales Traffic SHALL remain distinct from P&L, and source-code defects SHALL remain
versioned descriptive evidence rather than silently corrected policy.

#### Scenario: Incomplete or zero inputs
- **WHEN** selected observations are missing/null/unsupported or denominators zero
- **THEN** preserve explicit states and withhold affected results without invented zeros

### Requirement: Undated UEM block isolation
Mapped UEM blocks SHALL preserve physical block/row identity and missing/null periods,
exclude rows461–463 from facts and expose raw observations only. No cross-block total,
date, canonical store or approved benchmark applicability SHALL be invented.

#### Scenario: Unsupported benchmark interpretation
- **WHEN** dated UEM or combined-block/calculated UEM interpretation is requested
- **THEN** stop safely without promoting unsupported definitions

### Requirement: Independent single-gate acceptance and preservation
Exactly two three-member prefix passes SHALL independently reproduce selection and
compare all selected values, identities, provenance and results within one 45-second
64,000,000-byte gate and existing helper limits. Existing receipts, customers and
shared contracts/runtime SHALL remain unchanged.

#### Scenario: Failed evidence or bound
- **WHEN** any source, privacy, resource, multiplicity, lineage or oracle gate fails
- **THEN** retain incomplete safe evidence without automatic retry, extra passes or reduced selection
