# Single synthetic client-package integration
24 November 2026 Asia/Calcutta. User explicitly approved one test-only vertical
slice, not activation. Seven-file scope: workflow_api/ontology_package_adapter.py,
tests/test_ontology_package_integration.py, tests/fixtures/ontology-package-integration-v1.json,
this proposal.md, tasks.md, specs/ontology-package-integration/spec.md and
.local/gap-evidence-20261124/ontology-package-integration-v1/VALIDATION-REPORT.json.

One explicit operation: Sales Actual Store Days observations and existing source-
specific sum over one bounded synthetic partition (<=12 physical worksheet rows).
Use ClientPackages + BusinessComposition + actual Registry assignments + existing
PackageEvidenceConnector + GraphRunner/RuntimeService + unchanged Sales adapter.
A thin provider/connector in the new file checks exact fixed operation/binding,
current authority, ephemeral fixture ownership, fixture/source/version/code pins,
physical row identity and bounded evidence. No live DataSources connection grant.
Synthetic origin/instance fixture hash remain separate from real-source definition
pins and original adapter identities; never count synthetic values as source evidence.

Use existing package records.values mappings to preserve versioned source/instance
provenance, observation states, units, definition/calculation lineage, exact selected
population and explicit test_only scope. Numeric answers are required mappings;
missing/null/invalid/unavailable answers yield needs_input and diagnostics. Coverage
conclusion_ready means transport/technical readiness only, not business approval,
complete population, canonical KPI, join grant or resolved business decisions.
Do not expose unused Revenue/Traffic/ratios/private fixture labels in planner,
model or persisted artifacts. Runtime receives only approved synthetic Store Days.

Temporary test WorkflowStore only. Existing package publication/provider injection
is permitted only inside test harness, not customer stores or startup. Deterministic
planner/model/authentication fixtures exercise actual authorization primitives;
never replace Registry grants, runtime authorization or tenant checks with mocks.
No generic free-form questions, other scenarios/domains, new infrastructure/tables,
shared schemas/core modules, real workbooks/archives, external model/source calls,
source registration, current customer config, Simpsons or demo/historical routing
changes. Preserve historical receipts and known query-envelope baseline defect.

Acceptance: positive full path + independent arithmetic/provenance expectations;
unknown/cross-scenario/source/canonical requests denied; stale package/source/code/
fixture pins, forged manifests, revoked permissions/source and absent providers fail
closed; duplicate values preserve physical occurrences but repeated physical IDs deny;
missing/null states retain diagnostics. Inspect all temporary DB rows/files, planner
and model contexts, logs and receipts for private canaries/unused values. Run domain,
package/composition/Registry/runtime/Simpsons/routing regressions, contracts/OpenSpec,
resource accounting and protected hashes. Stop after synthetic integration evidence.
