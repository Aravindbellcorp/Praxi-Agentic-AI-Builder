# Bounded offline procurement/approval reference preview (P1-A)

The approved synthetic P1-A increment tests source-qualified PO, receipt and approval
references without loading data into the application. Add one unwired helper in
workflow_api, one synthetic JSON fixture and one focused test module. Reuse existing
authentication identity checks, ApiFailure and deterministic fingerprint helpers.
Keep strict query joins and all shared schemas unchanged.

Only REL0064, REL0066, REL0069, REL0149, REL0157, REL0160 and REL0164 are supported.
Private sidecar v1 preserves typed tenant/source/snapshot/parent identity, definition
evidence and test-only instance provenance. No database, API, UI, tool, worker,
deployment, source connection, actual-row extraction or P1-B work is authorized.

Approved by the user explicitly for P1-A. Implementation/file scope is exactly the
three files above and this proposal, tasks.md and the capability spec. Previous
mapping/P0/proposal deliverables remain unchanged. Evidence/results are recorded in
tasks.md; transient test logs/preservation receipts go under /tmp only.
