## ADDED Requirements

### Requirement: Truthful execution
The runtime SHALL commit one terminal outcome per invocation attempt and reject stale state saves.

#### Scenario: Recovery branch
- **WHEN** an invocation fails and selects an error edge
- **THEN** its node remains failed and emits no completion event for that attempt

### Requirement: Frozen operations
The runtime SHALL dispatch the authorized frozen payload and distinguish operation identity from its digest and attempts.

#### Scenario: Identical intentional operations
- **WHEN** two different steps submit identical inputs
- **THEN** they have separate effect identities while retries retain their original identity

#### Scenario: Approved evidence changes
- **WHEN** persisted upstream evidence changes after a connected action's inputs are frozen
- **THEN** execution is denied without resolving or dispatching a replacement payload

### Requirement: Safe diagnostics
The application SHALL log correlated bounded metadata to configurable process-specific rotating text files and expose dispatch failures.

#### Scenario: Dispatch exception
- **WHEN** a worker encounters an unexpected exception
- **THEN** health and logs record the failure without provider input or secrets

### Requirement: Owned dataset resolution
Overview SHALL resolve the objective source before validating dataset selection and retain its source contract.

#### Scenario: Foreign selection
- **WHEN** a selected dataset does not belong to the resolved tenant catalogue
- **THEN** selection is denied
