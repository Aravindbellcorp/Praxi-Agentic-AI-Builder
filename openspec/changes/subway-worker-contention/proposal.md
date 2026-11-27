# Bound Registry worker overhead

Subway's running service reports SQLite contention in planning/runtime workers and
has grown to roughly 44 GiB RSS. Stack samples show repeated full Registry discovery
and readiness validation during execution checkpoints. Registry decisions retain
full assignment/schema snapshots indefinitely in an in-memory list.

Bound the ephemeral Registry decision window, disclose eviction, and resolve the
effective tool restrictions once per discovery operation. Reuse discovery within
one adapter review only; subsequent reviews and assignment revalidation must still
observe current policy, permissions, revocations and tool registrations.

Validate with focused Registry/runtime tests and contract validation. Deploy only
the small verified patch to the dedicated Subway service, retaining rollback copies.
Restart Subway gracefully to release accumulated memory. Do not replay uncertain
actions, change credentials, or modify source records or other tenant services.
