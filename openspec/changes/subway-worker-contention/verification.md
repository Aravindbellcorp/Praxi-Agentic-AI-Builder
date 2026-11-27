# Verification — 25 November 2026

Deployed only registry/service.py and workflow_api/registry_adapter.py as a minimal
patch against the dedicated live Subway copy. Existing deployment-specific adapter
changes were retained. Rollback files and an online SQLite backup are under
`.local/subway-worker-contention-20261125T051803Z/`.

Registry process-local diagnostics now retain the latest 1,000 decisions by
default, with retention_limit/discarded_count in the diagnostic response. This is
an explicit recent window, not a durable full audit archive. Run/event history is
unchanged. Tool restriction resolution uses one fresh snapshot per discovery;
discovery is reused only within a single adapter review. Assignment revalidation,
current permissions and subsequent policy changes still apply.

Checks completed:

- 24 Registry tests passed, including bounded history/copy isolation, fresh policy
  restrictions, one discovery per review and stale assignment denial.
- All 24 also passed through unittest with imports explicitly pinned to the live
  Subway deployment.
- Two runtime cancellation/deadline regression tests passed.
- Shared contract schemas/fixtures passed; git diff --check passed.
- The optional five-module regression sweep was stopped before completion for
  responsiveness. Its initial new test fixture failure was corrected, and the
  focused suite rerun successfully; this sweep is not claimed as passing. Its
  interruption also caused a pytest teardown error.

Subway restarted gracefully, PID 812 → 283664. RSS dropped from 46,043,016 KiB to
401,884 KiB at the final observation. Current worker heartbeat was active and fresh.
All five BEGIN IMMEDIATE/rollback probes succeeded (0.0002–1.13 seconds), without
changing data. No database/worker error messages appeared in the observed log
window starting 05:19 UTC. This is a short recovery observation, not a long soak.

The latest saved runtime run, run_d7054d361f0a4d928dc3cacacffa1425, is completed
with no error code; the next two recent runs are also completed. The two latest
planning jobs were already cancelled and were not requeued. No uncertain action
was manually replayed or approval bypassed. Credentials and source records were
not changed. Other services were not restarted.

OpenSpec CLI was not available on PATH; no CLI validation is claimed.
