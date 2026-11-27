## ADDED Requirements

### Requirement: One test-only ontology capability through existing builder
The integration SHALL reuse ClientPackages, BusinessComposition, Registry,
PackageEvidenceConnector, RuntimeService, GraphRunner, WorkflowStore and Sales
observation projection for one bounded synthetic Sales Actual Store Days operation.

#### Scenario: Explicit supported operation
- **WHEN** a current authorized test actor executes the pinned operation
- **THEN** independently expected observations and sum retain original physical identity, units, lineage and exact selected-population scope

### Requirement: Evidence and authorization remain distinct
The provider SHALL preserve fixture test_only instance origin separately from source
definition pins, require fresh trusted identity and ephemeral fixture access, and
SHALL NOT turn an offline manifest into a registered source or join grant.

#### Scenario: Incomplete source or answer
- **WHEN** evidence is missing, null, invalid or unavailable
- **THEN** answer is absent, diagnostics are explicit and coverage is needs_input without fabricated numbers

#### Scenario: Unsupported or stale authority
- **WHEN** operation, scenario, source, tenant, owner, package, code or manifest differs or permission is revoked
- **THEN** execution fails closed without widening the read

### Requirement: Private bounded test execution only
The integration SHALL use a temporary existing store, deterministic transports,
unchanged resource/schema limits, and SHALL preserve every existing customer,
connection, workflow, routing rule and historical receipt.

#### Scenario: Final acceptance artifacts
- **WHEN** synthetic integration and regression checks finish
- **THEN** only sanitized results are retained, private payloads and unused values are absent from contexts/logs/artifacts, and work stops before publication or deployment
