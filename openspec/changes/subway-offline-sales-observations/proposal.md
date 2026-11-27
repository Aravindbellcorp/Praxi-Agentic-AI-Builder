# Source-specific Sales Actual observation slice

Implement one coherent Sales/Reporting increment using the consolidated mapping,
P0 IF05/IF06 shapes, existing ontology_model validation, source-owner authorization
patterns, fingerprint codec and strict scalar query engine. No new framework/storage.

Scope: pinned sales_master.xlsx SHA256
5944be59f2a0660c6e81da3bbeae9d42e2d795af1ab12206d0a7a045eea95adc,
Actual worksheet, exactly Excel rows 2–13 (12 physical rows, 72 direct observations;
smaller than the initially considered 25-row maximum to fit the default 100-observation
page bound). Whitelist Month, Revenue, Traffic, Store Days, stored ADS/ADT/APC only.
No store/name/person/channel payload. Identity is owner/workspace + full artifact hash
+ worksheet + original Excel row. Retain each occurrence; no store/month deduplication.

Project monthly-source date values and exact numeric XML text as typed observations;
missing/invalid stays explicit. Original numeric signs remain. Ratios over exactly this
physical slice use reviewed source Sales formula IDs pl:F1475/F1493/F1511 and the
existing restricted query expression evaluator. Independently verify all raw values
and exact rational reductions from a separately implemented stdlib XML reread, not production calculations.
Formula definitions are observed code, not approved business policy. Preserve source
zero-guard lineage but expose zero_denominator/withheld rather than invented business
zero. Raw stored ADS/ADT/APC are separate observations, never summed/averaged as these
ratio-of-sums results. INR is a report label/source assumption; no row currency claim.

Actual/AOP/UEM and PL/Sales metric definitions remain separate. SALES_ACTUAL only is
implemented. SALES_AOP has repeated full-label/month keys; SALES_UEM is undated and
block applicability unresolved. PL Actual/AOP/UEM have different bindings, Traffic and
sign phases. Operations daily/weekly facts, period-window/scale defects and subgroup
population issues remain descriptive evidence, not runnable business policy. Historic
and current Finance IDs/collections remain isolated; no Finance DB access or bridges.
All 22 business decisions remain unresolved. No reporting-code execution or bug fix.

Limits: existing CPython Budget, one 45-second deadline, 64,000,000 accounted bytes;
12 rows, 72 observations, three ratio results, <=256 KiB private output. No persisted
real fixture. XML streaming decode bounds checked before allocation, exactly two prefix
reads; hash complete artifact once. The explicit prefix is incomplete for the full
30,575-row worksheet; no global totals or complete store/month coverage is claimed.
Numeric outputs remain private in RAM behind fresh trusted authority/owned-source
callbacks; artifacts/logs contain only counts, quality states, pins and opaque hashes.

Exact seven-file list:
- workflow_api/sales_observation_projection.py
- scripts/validate_subway_sales_observations.py
- tests/test_sales_observation_projection.py
- this proposal.md
- tasks.md
- specs/subway-offline-sales-observations/spec.md
- .local/gap-evidence-20261123/subway-sales-observation-v1/VALIDATION-REPORT.json

Before real validation: synthetic identity/tenant/snapshot/revocation/type/missing/
zero-denominator/precision/source-scenario separation/privacy/bounds and oracle fault
injection gates. Then one guarded real prefix validation, independent field and ratio
comparisons; contracts/OpenSpec, applicable pure regressions and protected-file hashes.
Stop on source hash/schema/privacy/accounting/deadline/oracle failures, no automatic
retry or widened source slice. Preserve Procurement composed acceptance report byte-
exact, including 73,728 matches and 27 reverse-only disagreements and all old receipts.
No live integration or deployment. Next increment may separately assess AOP with exact
raw-key multiplicities; it is not automatically authorized here.

Implementation uses existing ontology_model record validation, existing restricted
Decimal query arithmetic and the preview helper's fresh-authority/exact owned-manifest
boundary. The validation callbacks are local acceptance doubles, not deployed IAM.
The independent reader uses stdlib ElementTree and Fraction instead of openpyxl:
this preserves exact XML numeric lexemes without binary-float conversion. Production
uses the already installed lxml streaming parser. Only ZIP decoding is shared.

Measured acceptance is the physical slice only: rows 2–13 cover April/May 2023. No
claim is made about source-wide totals, canonical stores, sales-channel completeness,
full months, approved KPI policies or reconciliation to P&L. The whole workbook hash
is checked, but business observations outside the fixed prefix are not decoded.

Existing evidence distinguishes source-specific coverage as follows:
- Sales Actual: monthly raw worksheet facts; six stored measures plus date implemented.
- Sales AOP: separate monthly scenario with repeated raw business keys; deferred.
- Sales UEM: undated benchmark blocks with unresolved applicability; deferred.
- Finance/P&L: separate Actual/AOP/UEM bindings, sign transformations and Traffic
  definitions; historic/current native identities remain separate and unread here.
- Operations: daily/weekly facts, period-window/scale and population exceptions remain
  evidence only; no Operations formulas or reporting-code defects are executed/fixed.
Next coherent proposal: a separately pinned Sales AOP physical slice using this same
adapter pattern, with independent raw-key multiplicity evidence and scenario-specific
formula lineage. That next increment is not started by this task.
