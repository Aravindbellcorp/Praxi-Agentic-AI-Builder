## ADDED Requirements

### Requirement: Restore saved action consent before readiness
The runtime SHALL restore and revalidate existing unexpired exact-binding action approvals before evaluating readiness for a previously checked workflow. Cached approval failures SHALL NOT prevent verification of persisted consent. Other assignment failures SHALL remain blocked.

#### Scenario: Sheet completed before email approval
- **WHEN** the Sheet effect is completed and its in-memory approval evidence is unavailable while valid persisted consent and a saved email approval exist
- **THEN** readiness succeeds after restoring consent and the Sheet effect is not invoked again
- **AND** email and Calendar retain their separate exact-payload gates

#### Scenario: Authority is no longer valid
- **WHEN** consent expires, the reviewer loses authority, the workflow changes, or the tool/policy becomes unauthorized
- **THEN** no missing consent is invented and dispatch remains blocked

#### Scenario: Tenant deployment
- **WHEN** the fix is activated
- **THEN** only the Subway backend is restarted and other tenants and saved effects remain unchanged
