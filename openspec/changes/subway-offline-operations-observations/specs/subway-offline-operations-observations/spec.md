## ADDED Requirements

### Requirement: Source-local Operations observations
The adapter SHALL reuse existing ontology organization-layer primitives, source/auth,
query and version mechanisms, preserve typed store labels, raw classifications,
period/FY roles and separate Sales/P&L Traffic and Actual/AOP observations.

#### Scenario: Supported dated row
- **WHEN** a pinned candidate row has compatible consumed fields
- **THEN** original values and states retain worksheet/row/snapshot provenance without canonical store or LFL policy inference

#### Scenario: Unsupported identity or source
- **WHEN** a source, tenant, type, period or version is incompatible
- **THEN** projection stops without joins, coercion or integration

### Requirement: Bounded independent source acceptance
Preflight SHALL check every consumed field in Excel rows2–513 for all four profiles.
Acceptance SHALL use two2048-row passes, one45-second deadline,64,000,000-byte cap,
original helper limits and independent raw-source expectations for ranked partitions,
identities, attributes, states, populations and two direct-field sums.

#### Scenario: Independent bounded partitions
- **WHEN** synthetic/fault gates and preflight pass
- **THEN** one source acceptance validates deterministic complete selected pages and reports selected versus schema-only and excluded coverage

#### Scenario: Failure or privacy uncertainty
- **WHEN** pins, accounting, deadline, schema, independence or comparison fails
- **THEN** an incomplete receipt is retained without retry or weakened acceptance

### Requirement: Existing evidence and privacy preservation
The increment SHALL preserve all prior receipts/files, unresolved decisions and
source-local scenario meanings, inspect only Finance-associated workspace artifacts
and logs for the previous exposure, and persist no source amounts or store labels.

#### Scenario: Final evidence
- **WHEN** checks finish
- **THEN** actual counts, coverage, resource measurements, tests and focused privacy findings are reported separately from synthetic claims and work stops
