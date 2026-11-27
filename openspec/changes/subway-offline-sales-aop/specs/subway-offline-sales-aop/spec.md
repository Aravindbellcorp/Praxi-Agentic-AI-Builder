## ADDED Requirements

### Requirement: Source-qualified AOP planning observations
The existing Sales adapter SHALL support one closed SALES_AOP profile using the
pinned AOP worksheet, its mapped field IDs, planning scenario and physical row identity.
It SHALL preserve signed/fractional values, source units, monthly periods and formula
lineage, without Actual equivalence or business-key deduplication.

#### Scenario: Isolated bounded projection
- **WHEN** the authorized source supplies AOP rows 2–13
- **THEN** return 72 private observations and three explicitly slice-scoped calculations

### Requirement: Bounded schema preflight before acceptance
One separately bounded preflight SHALL check all 17,082 mapped AOP rows for every
required identity, period, scenario binding, numeric field and worksheet structure.
It SHALL keep missing, null and unsupported states distinct and report safe counts.

#### Scenario: Incompatible source
- **WHEN** pins, source schema, periods, precision, privacy or resource bounds fail
- **THEN** stop before acceptance without coercion, extra scans or automatic retry

### Requirement: Independent two-reader acceptance
One acceptance SHALL independently compare all twelve identities/periods, 72 values,
provenance and three exact rational calculations under one 45-second deadline and
64,000,000-byte accounting cap, with existing helper limits unchanged.

#### Scenario: Unresolved inputs and duplicate keys
- **WHEN** source cells are missing/null/unsupported, denominators zero or keys repeat
- **THEN** retain explicit states and physical occurrences, withhold affected results
  and reject duplicated physical positions without manufacturing identities or zeros

### Requirement: Existing behavior and evidence preservation
Default Sales Actual outputs, tests and its accepted receipt SHALL remain equivalent.
Procurement and customer/shared runtime/contracts SHALL remain unchanged.

#### Scenario: Unsupported scope
- **WHEN** callers request UEM, cross-scenario mixing, Finance, Operations or integration
- **THEN** reject or report unsupported coverage without expanding this increment
