## ADDED Requirements

### Requirement: Pinned offline real-snapshot validation
The driver SHALL decode only the approved hash-pinned Finance V2 archive's four
allowlisted BSON members, immediately retain only technical reference fields, and
select the smallest complete eligible single-PO component within the approved caps.
It SHALL NOT use databases, network, source registration or persistent real fixtures.

#### Scenario: Complete bounded component
- **WHEN** the pinned snapshot has an eligible component with all seven predicates
- **THEN** actual reference sets, multiplicities and issues are checked independently from raw projected records

#### Scenario: Incompatible or over-budget input
- **WHEN** the archive/schema/identity/projection is incompatible or no complete component fits
- **THEN** validation stops with safe codes without partial success or scope expansion

### Requirement: Versioned evidence and private output
The existing helper SHALL preserve v1 and add closed v2 actual-slice and derived-test
origins. It SHALL retain full typed source/snapshot/parent identity and original
definition evidence separately from new instance checks. Outputs SHALL contain only
approved technical metadata and safe issues. Current trusted authority and exact
owned manifests SHALL be required before lookup and return.

#### Scenario: Real versus derived evidence
- **WHEN** actual references and mutated negative cases are checked
- **THEN** only real matches count as actual evidence and derivatives remain test_only

#### Scenario: Foreign or unresolved references
- **WHEN** references are foreign, absent, dangling, ambiguous, unsupported or misparented
- **THEN** they are denied or retained as safe distinct issues without fabricated targets

### Requirement: Existing builder preservation
The implementation SHALL remain within the approved six-file allowlist and one
sanitized receipt. Existing P1-A tests, shared contracts, strict joins, Registry,
runtime, customer configuration, deployed workflows and source connections SHALL
remain unchanged. No production or full-ontology readiness SHALL be inferred.

#### Scenario: Acceptance and stop
- **WHEN** B01-B16, all twelve P1-A cases and applicable guarded regressions finish
- **THEN** exact results and known baseline failures are reported and work stops before P1-C

### Requirement: Compact owned phases and bounded peak accounting
The revised driver SHALL preserve all occurrences in one compact technical index,
retain duplicate-target multiplicity and complete top-level closure, and release
bulk ownership before helper and independent oracle phases. It SHALL keep the
64,000,000-byte cap, include growth/decode/helper/instrumentation reservations and
trace peaks, report exact safe numerical diagnostics, and enforce one overall
45-second deadline across production and oracle passes.

#### Scenario: Synthetic gate before real execution
- **WHEN** synthetic correctness, privacy and memory cases have passed
- **THEN** only one revised production pass and one separately counted independent oracle reread may execute

#### Scenario: Bound or independent comparison failure
- **WHEN** accounting is uncertain, the cap/deadline is exceeded, multiplicity is lost or the oracle disagrees
- **THEN** execution stops without fallback, extra scans or acceptance claim and preserves the original blocked receipt

### Requirement: Independent oracle memory correction
The correction SHALL change only the test-local oracle representation and lifetimes,
retain independent raw-reference/DFS decisions and original complete selection, and
leave production accounting, cap, deadline, source pins and helper unchanged.

#### Scenario: Independent packed graph
- **WHEN** the oracle constructs complete duplicate-preserving adjacency from its own source reread
- **THEN** packed storage replaces redundant Python containers without dropping any occurrence or unresolved selector

#### Scenario: One guarded correction attempt
- **WHEN** synthetic correctness, memory and fault-injection cases pass
- **THEN** at most one two-pass actual validation runs, both previous blocked receipts remain recoverable byte-for-byte, and any gate failure stops without retry
