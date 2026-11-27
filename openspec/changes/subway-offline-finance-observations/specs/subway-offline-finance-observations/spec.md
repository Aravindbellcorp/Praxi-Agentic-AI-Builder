## ADDED Requirements

### Requirement: Versioned source-specific Finance observations
The Finance adapter SHALL reuse existing ontology/auth/numeric/query primitives and
preserve exact source row/snapshot, source labels, Month/raw FY, native values, signs,
quality states and Finance-specific definitions. PL_ACTUAL/PL_AOP, Sales Traffic,
old/new finance generations SHALL remain distinct without unsupported joins or KPIs.

#### Scenario: Deterministic physical partitions
- **WHEN** compatible pinned candidate rows2–513 are supplied
- **THEN** independently validate first12 occurrences per source Month/FY population and retain duplicate source occurrences

### Requirement: Complete bounded preflight before acceptance
One separate preflight SHALL verify every consumed field and row in both512-row
candidate windows, including shared strings, period/type/identity and numeric states.
Whole-workbook schema SHALL remain explicitly excluded where resource scope prevents it.

#### Scenario: Incompatible or over-bound input
- **WHEN** source pins/schema/privacy/accounting/time bounds fail
- **THEN** retain an incomplete safe receipt and stop without coercion, fallback or retry

### Requirement: Independent source reporting phases
Raw observations, raw sums, configured signed base and Finance ratio phases SHALL
remain distinct with exact populations, source-code evidence and explicit null/error/
zero-denominator states. Source report behavior SHALL NOT become canonical KPI policy.

#### Scenario: Actual-source comparison
- **WHEN** a compatible preflight precedes one two-pass acceptance
- **THEN** independent XML/Fraction calculations compare identities, periods/FY, provenance, raw values, sign phases and all results under one45-second64MB gate

### Requirement: Existing evidence and runtime preservation
All accepted Sales/Procurement receipts and existing customer/shared contract/runtime
files SHALL remain unchanged; the isolated extension SHALL create only its seven
allowlisted files and SHALL stop before integration, Operations or another increment.

#### Scenario: Protected boundary
- **WHEN** compatibility and preservation are checked
- **THEN** retain known unrelated baseline failures and report unresolved22 business decisions without deployment
