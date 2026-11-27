## ADDED Requirements

### Requirement: Operator-authorized static artifact consumption
The existing package adapter SHALL read real offline artifacts only after an explicit operator-owned exact allowlist and output/context/persistence scope are approved. Package metadata and offline validation receipts SHALL NOT independently confer source access.

#### Scenario: No approved artifact grant
- **WHEN** the package has a supported definition but no approved current artifact grant
- **THEN** real source access stops before open and no data reaches runtime or agent context

### Requirement: Bounded source-specific static operation
The first operation SHALL return only the source-specific Sales Actual Store Days sum for the exact independently accepted May2023 physical rows8–13. Original identity/provenance, units, states, formula version and incomplete coverage SHALL remain explicit. It SHALL use the existing composition, Registry, runtime, package connector and domain adapter.

#### Scenario: Authorized complete selected evidence
- **WHEN** the approved grant and all pins match and independent source calculation agrees within the original resource limits
- **THEN** only approved mapped fields enter the isolated existing WorkflowStore/runtime context with exact bounded provenance

### Requirement: Fail closed and preserve historical acceptance
Revocation, foreign scope, changed pins, unsupported input, uncertain accounting or a failed independent comparison SHALL stop without fallback or source retry. Historical receipts, source definitions, customer workflows, shared contracts and all22 unresolved business decisions SHALL remain unchanged.

#### Scenario: Gate failure
- **WHEN** any authority, evidence, privacy, resource or preservation gate fails
- **THEN** acceptance stays incomplete with sanitized diagnostics and no publication, deployment or domain expansion


### Requirement: Strict authorized row access before projection
The approved real operation SHALL access values only from physical rows8–13. The original rows2–13 prefix allowance SHALL NOT apply. Downstream selection or output redaction SHALL NOT authorize an upstream reader to process excluded row values.

#### Scenario: Existing prefix reader is incompatible
- **WHEN** the production or independent reader would process rows2–7 or unapproved buffered row payloads
- **THEN** the real-source operation stops before workbook access, keeps the artifact grant approved, and records incomplete acceptance without a retry or scope expansion
