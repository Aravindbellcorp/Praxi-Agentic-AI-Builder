# Sales AOP observation increment

Extend the existing Sales adapter, driver and independent test oracle with a closed
SALES_AOP profile; preserve default SALES_ACTUAL output byte-for-byte. No separate
framework, runtime, Registry, API, storage, connector or shared contract change.

Source: sales_master.xlsx SHA256
5944be59f2a0660c6e81da3bbeae9d42e2d795af1ab12206d0a7a045eea95adc;
worksheet AOP, xl/worksheets/sheet3.xml; mapping SHA256
df730690d46a86f63e7a121d42506791d835b710b458bec4956aa5f7ae131a2f.
Scenario SALES_AOP, kind plan, monthly dates April 2025–March 2026. Grain is the
original physical worksheet row; business keys repeat (732 normalized extras,
660 full-label/month extras in consolidated evidence). No key deduplication, store
crosswalk or Actual comparison/reconciliation. Signed and fractional plans remain.

One bounded streaming preflight checks all 17,082 mapped AOP data rows, row/cell
positions, unique required headers, worksheet relationship, 1900 date system, date
encoding/month grain/coverage, and all six numeric columns: Revenue, Traffic, Store
Days, stored ADS/ADT/APC. Source scenario is bound by pinned worksheet, not inferred
from values; there is no invented row scenario field. Do not retain store/name/code,
person/channel values or source financial values in diagnostics. Missing cell versus
present blank/null versus unsupported/formula values remain distinct. Material schema
incompatibility, unsupported precision or unexpected rows/periods stops acceptance.
Preflight is a separately reported schema gate (45 seconds/64,000,000 bytes), not a
partition of acceptance. One preflight scan only; no automatic retry.

If synthetic tests and preflight pass, one independent two-reader acceptance checks
exactly rows 2–13 (12 identities/periods, 72 numeric observations, 3 calculations).
That entire acceptance has ONE 45-second deadline, 64,000,000 accounted bytes, two
<=2 MiB prefix reads, <=256 KiB private output. Metadata <=64 KiB; streaming native
parser reserve 4 MiB; helper admission 8 MiB. The preflight input ceiling is the
unchanged 64 MB expanded-input bound, with no retained full-sheet index/fixture.

Reuse reviewed Sales ADS/ADT/APC definitions pl:F1475/F1493/F1511 already bound to
AOP in mapping; source-specific AOP field IDs and provenance, no canonical KPI or
Traffic equivalence. Independently parse original XML with stdlib, calculate exact
Fraction expected values, compare against existing Decimal38 query arithmetic with
1e-36 relative/absolute tolerance. Stored ratios remain direct observations distinct
from ratio-of-sums. Null/missing/invalid inputs withhold dependent calculations;
zero denominators stay explicit, not fabricated business zero. Retain signs, units
as source-assumed/report-labeled and currency unknown. All 22 decisions remain open.

Exact seven-file allowlist:
- workflow_api/sales_observation_projection.py
- scripts/validate_subway_sales_observations.py
- tests/test_sales_observation_projection.py
- this proposal.md
- tasks.md
- specs/subway-offline-sales-aop/spec.md
- .local/gap-evidence-20261123/subway-sales-aop-v1/VALIDATION-REPORT.json

Preserve Sales Actual receipt SHA256
3944f6ede70eba41c4ccbdad87c7e7d3961a365a5c50321622a1a04b5b1179be,
and Procurement receipt SHA256
95ba6640fe1ec8b607bbed2cab13ceb07580835f6a6578ef5f22f14acd4643cc.
Keep its RECEIPT-BOUND COMPOSED ACCEPTANCE — NOT MONOLITHIC ACCEPTANCE label,
73,728 matches and 27 reverse-only disagreements. Keep all prior receipts byte-exact.
Acceptance includes legacy Actual golden-output equivalence; new AOP null/missing,
unsupported types/formulas, duplicate row rejection, equal-valued row retention,
authority/tenant/source-scenario rejection, denominator and independent fault cases;
existing compatibility/regressions/contracts/OpenSpec and protected-file hashes.
Stop on schema/privacy/pin/budget/oracle failure without source retry. No Finance,
Operations, UEM, live reads, deployment or next increment in this task.
