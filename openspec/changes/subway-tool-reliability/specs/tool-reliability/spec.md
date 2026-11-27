## ADDED Requirements

### Requirement: Bounded search returns verified worker results
Public search SHALL preserve authority checks and cancellation while completing its subprocess protocol within reviewed deadlines. Provider/worker/guard phases SHALL have sanitized diagnostics. Unsupported providers and all-provider failures SHALL remain explicit.

#### Scenario: Real worker finishes before deadline
- **WHEN** an authorized public search worker returns valid HTTPS results inside its reviewed bound
- **THEN** the runtime accepts those results without replaying completed dependencies

#### Scenario: Search worker stalls or authority is revoked
- **WHEN** the worker misses its deadline or current authority is revoked
- **THEN** the worker is killed and reaped and late results confer no success

### Requirement: Google diagnostics respect exact ownership and resource scope
Diagnostics SHALL use the explicitly selected owned connection, check its operation scopes, perform read-only bounded probes, and distinguish configuration from actual connectivity and write acceptance. Diagnostics SHALL NOT create or send resources.

#### Scenario: Probe without explicit account or resource authority
- **WHEN** a probe lacks required owned connection or explicit resource scope
- **THEN** it returns a typed setup failure without substituting accounts or writing resources

### Requirement: Calendar approval preserves real prerequisites
Calendar planning SHALL retain explicit original timing and expose missing inputs separately from ordinary exact-action approval. Genuine unresolved requirements SHALL remain blocking.

#### Scenario: Calendar has complete reviewed timing and resources
- **WHEN** a Calendar plan has all required original timing/resource inputs
- **THEN** obsolete correction notes do not become missing-input blockers and exact action approval remains required

### Requirement: Delivery recovery never duplicates uncertain writes
Mail, Calendar and spreadsheet actions SHALL retain exact-action receipts and stop on uncertain external effects; a diagnostic SHALL NOT replay delivery.

#### Scenario: Provider effect is uncertain
- **WHEN** no valid exact provider receipt exists
- **THEN** the action remains reconciliation-only and no automatic resend or recreate occurs
