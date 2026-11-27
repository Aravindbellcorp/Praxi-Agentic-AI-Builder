# Static-evidence tasks — approved grant, blocked reader compatibility

- [x] Inspect existing package/runtime/source boundaries and accepted sanitized evidence.
- [x] Identify the pinned Sales Actual May2023 rows8–13, population and formula.
- [x] Receive explicit operator grant for that exact scope and approved aggregate-only temporary persistence.
- [x] Check grant enforceability before any real workbook/source access.
- [x] Demonstrate existing production/oracle reader incompatibility on an in-memory synthetic workbook.
- [ ] Implement a compatible row-isolated real-static operation (blocked; no approved compatible reader).
- [ ] Perform one independently checked real integration execution (not attempted).
- [x] Record the precise blocker and stop without widening scope, retry, publication or deployment.

Three diagnostic assertions pass: production projects unapproved rows2–7; independent oracle projects unapproved rows2–7; buffered worksheet read includes synthetic row14. Both return rows2–13, not just the authorized8–13. This proves the proposed existing prefix-reader reuse is incompatible; post-read filtering is insufficient. Only synthetic in-memory data was used. Diagnostics elapsed0.020s, peak5,438,051 accounted bytes, unchanged45s/64M budget. No aggregate or new source-validation evidence exists.

Only these three OpenSpec artifacts and one new sanitized ROW-SCOPE-REPORT.json are changed/added. No application or test code changes. The prior VALIDATION-REPORT.json and all other historical receipts remain untouched. Shared contracts and strict scoped OpenSpec validation are checked separately; full real-source and wider integration regressions are not claimed or rerun at this stop gate.

The next work depends on a compatible authorized row-isolated read path or explicitly clarified transport-scanning permission. The operator's grant itself remains approved; no repeat approval of its existing permitted fields/owner is sought. No automatic continuation follows this blocked result.
