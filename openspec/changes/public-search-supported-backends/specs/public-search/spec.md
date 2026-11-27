## ADDED Requirements

### Requirement: Explicit supported search engines
The public search connector SHALL use a bounded ordered sequence of explicit supported backends and SHALL NOT dispatch automatic fanout or a disabled alias. Unavailable engines SHALL be skipped or reported without allowing SDK automatic substitution. Existing time/call/retry ceilings SHALL remain enforced.

#### Scenario: Installed SDK disables an engine
- **WHEN** an explicit backend is absent from the installed engine registry
- **THEN** no SDK search is dispatched for that backend and the next bounded supported backend may run

#### Scenario: Primary stalls
- **WHEN** the first supported backend reaches its attempt deadline
- **THEN** the deployed process is killed and reaped and fallback retains its allocated budget

#### Scenario: Successful fallback
- **WHEN** a later supported backend returns valid public HTTPS results
- **THEN** results use the unchanged canonical output schema and completed internal work remains intact

#### Scenario: All public providers unavailable
- **WHEN** all approved bounded attempts fail
- **THEN** SEARCH_UNAVAILABLE remains explicit and existing bounded read recovery applies without replaying external writes
