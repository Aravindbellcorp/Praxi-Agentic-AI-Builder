## ADDED Requirements

### Requirement: Bounded source-qualified reference preview
The helper SHALL operate only on a bounded synthetic in-memory sidecar, retain
typed tenant/source/snapshot/parent keys, and support only the seven approved
procurement/approval reference definitions. It SHALL have no runtime registration,
database, network, application startup or file I/O. Input limits SHALL be 256 KiB,
50 records and 50 descriptors; output SHALL be at most 25 records/50 edges/2 MB,
with explicit requested traversal depth at most two and no silent truncation.

#### Scenario: Validated connected fixture
- **WHEN** current trusted authority and owned pinned sources resolve a synthetic PO/receipt/approval reference
- **THEN** deterministic reference-only output retains exact evidence and opaque provenance with structural links separated

#### Scenario: Foreign or stale reference
- **WHEN** tenant, source, snapshot, native type or nested parent does not match validated authority/evidence
- **THEN** the helper denies access or reports a safe unresolved-reference state without a fabricated edge

### Requirement: Authority, evidence and privacy remain separate
The helper SHALL require current server authority and source authorization callbacks
before lookup and before returning; caller data SHALL NOT authorize itself. Candidate
and withheld evidence SHALL NOT become asserted reference edges. Structural
containment SHALL remain a separate channel. Outputs/errors SHALL exclude business
payloads, raw identifiers, personal/free text and provider exception contents.

#### Scenario: Optional or inconsistent references
- **WHEN** optional references are absent/dangling/ambiguous or stage arrays differ from reverse links
- **THEN** safe distinct issue codes preserve that uncertainty and no authoritative union is inferred

#### Scenario: Evidence promotion or revocation
- **WHEN** a candidate is labelled approved, a structural edge is presented as a verified FK, or authority is revoked before return
- **THEN** no promoted or unauthorized result is returned

### Requirement: Existing builder behavior is preserved
The implementation SHALL leave existing modules, shared contracts, strict query
joins, customer stores/configuration, source connections and workflows unchanged.
Acceptance SHALL use synthetic doubles, existing pure-code regression checks and
pre/post preservation hashes, without claiming full workflow or production safety.

#### Scenario: Offline acceptance
- **WHEN** the 12 focused P1-A tests and applicable existing regressions execute
- **THEN** no database/network/service startup occurs and only the approved six files are added
