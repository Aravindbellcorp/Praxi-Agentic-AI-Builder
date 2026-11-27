# Restore persisted Subway action approvals before readiness

The latest Subway run completed Sheets then blocked after email approval with WORKFLOW_READINESS_FAILED. The live Registry denies the completed Sheet binding with APPROVAL_REQUIRED although the saved approval remains valid. Readiness runs before persisted action consent restoration, and a cached denied grant prevents reconstruction.

Restore only verified unexpired persisted consent for exact current bindings before readiness. Keep all current role, scope, tool, policy, exact-payload and execution gates. Deploy only to the dedicated Subway release. Preserve completed effects and run history; never replay uncertain writes.
