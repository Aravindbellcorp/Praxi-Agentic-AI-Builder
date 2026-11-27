## ADDED Requirements

### Requirement: Generated Calendar titles obey the registered bound
Subway Calendar creation SHALL normalize oversized generated event summaries before schema validation and exact-payload approval using the registered summary maxLength. It SHALL prefer a nonempty title from the same completed content.prepare result, otherwise shorten the generated summary to the bound. Valid summaries, explicit inputs, descriptions and authority fields SHALL remain unchanged.

#### Scenario: Long report summary has a short prepared title
- **WHEN** a generated report summary exceeds the registered Calendar title bound
- **THEN** the same completed report's short title is used for the event summary before exact approval
- **AND** the prepared description and event times remain unchanged

#### Scenario: Generated title also exceeds the schema bound
- **WHEN** no suitable short generated title exists
- **THEN** the generated title is deterministically bounded using the registered schema limit

#### Scenario: Explicit input or another tenant
- **WHEN** an explicit title is invalid or execution belongs to another workspace
- **THEN** existing validation behavior is retained

#### Scenario: Preserve completed work
- **WHEN** the correction is deployed
- **THEN** saved workflows, approvals and completed deliveries are not rewritten or replayed
