## ADDED Requirements

### Requirement: Source-qualified offline sales observations
The adapter SHALL project only twelve pinned Actual worksheet rows and seven approved
fields, preserving physical identity, exact typed values, source dates, quality states
and source-specific metric/scenario/definition provenance. It SHALL reuse existing
ontology and query primitives without changing shared contracts or source registration.

#### Scenario: Unsupported identity or source
- **WHEN** authority, ownership, snapshot, source scenario, schema or row bounds fail
- **THEN** reject safely before exposing any observation

### Requirement: Explicit scoped formula lineage
ADS/ADT/APC SHALL use the reviewed Sales definitions and exact effective slice with
separate numerator/denominator manifests. Missing/invalid/zero-denominator inputs SHALL
remain explicit. Stored ratios SHALL remain distinct from calculated slice ratios.

#### Scenario: Incomplete population
- **WHEN** results cover only the approved physical prefix
- **THEN** report incomplete full-source coverage without deduplication or invented store identity

### Requirement: Independent private validation
One guarded two-reader validation SHALL compare every projected value and date with an
independent source reread and compare ratios to exact rational calculations. It SHALL
retain the 45-second/64,000,000-byte limits and serialize no raw business values.

#### Scenario: Acceptance or stop
- **WHEN** a source, privacy, resource or independent comparison gate fails
- **THEN** preserve a safe blocked receipt without retry or expanded scope

### Requirement: Preserve existing accepted evidence
Procurement acceptance and protected customer/runtime/contracts SHALL remain unchanged.
Actual/AOP/UEM, historic/current Finance and Operations/reporting policies SHALL NOT be
silently equated or promoted through this isolated implementation.

#### Scenario: Boundaries
- **WHEN** unsupported domains, scenarios or business bridges are requested
- **THEN** return unsupported semantics and stop before live builder integration
