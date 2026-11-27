## ADDED Requirements

### Requirement: Consolidated static artifact authority
Source payload access SHALL require explicit approval of the exact artifact annex, processing/output/persistence, tenant/revocation and multi-job policy. The previous May2023 slice grant SHALL NOT authorize broader access. Offline source descriptors SHALL NOT be treated as DataSources grants.

#### Scenario: Consolidated approval absent or revoked
- **WHEN** artifact approval is missing, stale, foreign or revoked
- **THEN** additional source access and evidence return stop before source open

### Requirement: Exhaustive deterministic coverage
All available approved populations SHALL be processed completely through existing mechanisms and bounded deterministic jobs. Every physical row, nested occurrence, source member and structural/withheld record SHALL have an explicit disposition. Counts/digests and supported calculations SHALL be independently checked for every partition and reconciled at source scope.

#### Scenario: Partial or unsupported coverage
- **WHEN** partitions remain unfinished, privacy exclusions apply or semantic fields/bridges are unsupported
- **THEN** source enumeration, validated business coverage and semantic limitations remain distinct without fabricated full acceptance

### Requirement: Governed existing-builder static queries
Supported operations SHALL reuse BusinessComposition, Registry grants, RuntimeService, PackageEvidenceConnector, existing adapters and storage. Source generations/identities/parents/grains/periods/scenarios/units/formula versions and evidence tiers SHALL retain meaning. All22 outstanding decisions SHALL remain unresolved.

#### Scenario: Supported full-population calculation
- **WHEN** complete relevant populations independently agree and current authority permits output
- **THEN** a bounded source-specific result includes exact input/exclusion populations, formula provenance and policy limitations

### Requirement: Privacy bounds and historical preservation
No new infrastructure/core schema/runtime, dynamic data, external models, customer activation or deployment SHALL occur. The requested multi-job policy SHALL require approval; existing per-job45seconds/64M limits remain and total resource use is reported. Historical receipts SHALL remain unchanged.

#### Scenario: Bound or correctness failure
- **WHEN** a job, privacy check, existing contract or code allowlist cannot be satisfied
- **THEN** processing stops without automatic retry, scope expansion, sample substitution or acceptance claim

### Requirement: Continuous bounded worksheet partitions
Worksheet validation SHALL use one continuous ZIP/XML stream per logical pass with deterministic physical-row jobs and complete source coverage. Initialization, partitions and reconciliation SHALL retain the45-second/64M bounds. Live parser allocations SHALL remain traced across jobs. Read-ahead/revisited bytes, row indices, source/worksheet/scenario identity and formula/cache differences SHALL be accounted explicitly.

#### Scenario: Complete Actual worksheet reconciliation
- **WHEN** synthetic boundary, source-scale resource, auth/privacy and independent semantic-equivalence gates pass
- **THEN** at most one separately initiated guarded Actual attempt processes every physical row once per logical pass, independently reconciles every partition and complete population, and emits sanitized counts, dispositions, hashes, periods, formula lineage, timing and memory evidence

#### Scenario: Boundary, source or bound failure
- **WHEN** an index is missing/duplicated, a pin/authority changes, XML/dates are incompatible, independent calculations disagree or a job exceeds its bounds
- **THEN** the attempt stops without retry, sample substitution, changed limits or population acceptance, and historical receipts remain immutable
