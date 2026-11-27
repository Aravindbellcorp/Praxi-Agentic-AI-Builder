# Phase 1 deployment and frontend acceptance

Use <https://praxi.bellcorpstudio.com/login>. A backend health check is not a full
browser acceptance pass. The November 27 release changes backend execution and
logging; the existing frontend build is retained.

## Record the environment first

Record the frontend build ID, backend release path, account/workspace, browser,
viewport, timestamp, workflow/run/query IDs and request ID. Use a separate results
sheet for each environment. PASS means observed, FAIL means incorrect, BLOCKED
means a missing prerequisite, and NOT RUN means untested. Preserve sanitized
screenshots and traces; remove cookies, credentials and customer data.

The full existing pack is [216 manual cases](whole-app-manual.md), with a
[results template](whole-app-results.csv). Its October source inventory is a
starting point: expand it for controls currently visible in the deployed build.
Do not mark the pack passed merely because these files exist.

## 1. Public frontend and account isolation

1. Open an incognito window. `/app` must send you to login; unauthenticated
   `/api/backend/session` must reject access.
2. Check empty/invalid login, valid login, refresh, new tab, direct route access,
   logout and browser Back after logout. Protected data must require a session.
3. Use separate browser profiles for operator, Simpsons and Subway. Confirm the
   displayed workspace and available sources match each account. A copied URL
   containing another client's workflow/run/source ID must not expose its data.
4. Visit Overview, Workflows, Agents, Integrations, Data Intelligence, Knowledge,
   Approvals, Runs, Monitoring, Governance and Settings as available to that role.
   Check each button, field, menu, dialog, empty state and disabled explanation.
5. Repeat on desktop and a narrow mobile viewport: navigation, scroll, graph zoom,
   dialogs, tables, keyboard Tab/Enter/Escape, visible focus and form errors.
   Check Console and Network for unexpected errors and failed requests.

## 2. Read-only business journeys

Use authorized test datasets. These prompts initiate model/analysis work and can
incur normal usage; deployment smoke checks do not submit them automatically.

**Simpsons:** “Find complaints with operating hours between 0 and 100 inclusive.
Calculate the count, minimum, maximum and average operating hours, and prepare an
evidence-backed report. Do not perform external actions.”

**Subway:** “Summarize purchase-order counts and values by status and currency
using the latest available authorized dataset. Prepare an evidence-backed report
without performing external actions.”

For each prompt, inspect selected source/dataset and freshness, plan, graph,
evidence, computed totals and final report. Independently calculate expected
results from the same authorized snapshot; keep currencies separate. Check null,
empty, partial-page and unavailable-source behavior. Refresh while pending and
after completion: IDs and durable results should remain stable. A historical
snapshot must not be described as current without supporting freshness evidence.

In Data Intelligence test connection discovery, metadata, relationships,
question clarification, plan review, read-only execution, pagination, query jobs,
cancel and restoration after refresh. No query should run before the required
review. Do not infer full-dataset totals from an incomplete detail page.

## 3. Workflow lifecycle, approvals and execution correctness

Run state-changing and failure-injection cases on an isolated test deployment
with dedicated provider resources and controlled recipients.

1. Create a `QA-<date>-<unique>` workflow. Edit nodes, mappings, edges, agents,
   tools and inputs; save, reopen and validate. Invalid graphs must explain the
   error. Open two tabs and verify a stale save cannot silently overwrite newer work.
2. Review the plan, approve/publish/activate where those controls exist, supply
   inputs and run. Confirm pending/running/completed/failed/blocked states agree
   between the graph, run details, timeline and Monitoring.
3. Force a controlled tool failure. The failed attempt must have one failed
   terminal event, without a completed event for the same invocation. A permitted
   retry has its own invocation and preserves completed upstream results.
4. For a test email/Calendar/Sheets action, inspect the exact payload preview.
   Reject it: no provider write. Approve it: only that payload is dispatched.
   Refresh or restart the staging worker and confirm a completed effect is not
   repeated. Two separate approved steps with identical values remain separate
   intended actions. Pending deadlines and current authority still apply.
5. Change upstream evidence after approval in a controlled backend fixture: the
   action must block instead of delivering content based on changed evidence.
   Leave the payload unchanged while time advances: a still-valid approval must
   reuse the frozen payload rather than regenerate content.
6. Test expired/revoked approval, insufficient role/scope, disabled tool, quota,
   provider timeout, unavailable source and cancellation. Check honest user-facing
   outcomes and recovery without duplicate side effects.
7. Test automation create/edit/pause/resume, timezone and next due time; run a
   short staging schedule and verify one intended run per occurrence. Test Google
   connection/OAuth/disconnect and procurement only with approved test resources.

## 4. Logs, recovery and release qualification

Operational files are `.local/logs/builder-<PID>.txt` relative to each backend's
release directory; the release `.local` links to its retained state directory.
Inspect the effective service WorkingDirectory to locate the correct directory.
Each line includes UTC date/time, severity, module, file/line and function, plus
available request/run/step/invocation correlation and an event/outcome. DB events
remain authoritative; a `pending_commit` log entry does not establish a commit.

Follow one run from API to planner to worker and connector. Check correlation,
failure code and retry identity. Confirm files rotate and are private. Raw
datasets, prompts, credentials and provider exception contents are not dumped
into the operational log; bounded source/output references and digests are used.

On staging, test worker/API restart, lost browser connection, refresh, restored
approval and unavailable providers. Perform load/soak and backup restoration as
separate measured checks; record duration, workload, failures and recovery. Only
call the frontend fully accepted when required manual cases, automated checks,
provider integration tests and recovery checks have recorded outcomes.

## Automated frontend checks without rebuilding the running site

The following tests repository source, not the retained deployed frontend build.
To qualify that exact build, use its recorded source and compatible test harness.
Use Node 22 and the supported repository Python environment. Ports 3100 and 8011
must be free. The standard Playwright config starts a fixture backend with real
connectors disabled and a fresh test database. Other `playwright.*.config.ts`
files have their own ports, environment names and fixture requirements; inspect
them before running their suites. A mock browser test does not prove a live
provider integration.

```bash
cd /home/raf/agentic-ai-builder
export PATH="$HOME/.nvm/versions/node/v22.23.3/bin:$PATH"
export PRAXI_QA_DIR="$(mktemp -d /tmp/praxi-frontend-qa.XXXXXX)"
mkdir "$PRAXI_QA_DIR/frontend"
tar -C frontend --exclude=node_modules --exclude=.next \
  --exclude=.npm-cache --exclude=.browser-cache --exclude=test-results \
  --exclude=playwright-report --exclude='.env*' -cf - . \
  | tar -C "$PRAXI_QA_DIR/frontend" -xf -
cd "$PRAXI_QA_DIR/frontend"
export BUILDER_LOGIN_SECRET="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
export BUILDER_ENVIRONMENT=test
export BUILDER_API_URL=http://127.0.0.1:8011
export BUILDER_E2E_FRONTEND_DIR="$PRAXI_QA_DIR/frontend"
export BUILDER_E2E_DATABASE_DIR="$PRAXI_QA_DIR/database"
npm ci
npm run typecheck
npm run lint
npm test
npm run build
PLAYWRIGHT_BROWSERS_PATH=/home/raf/agentic-ai-builder/frontend/.browser-cache \
  npx playwright install chromium
# Use the repository config so its Python fixture path resolves correctly.
npx playwright test --config /home/raf/agentic-ai-builder/frontend/playwright.config.ts
```

Run each command only if its prerequisite succeeds. Record actual passed,
failed and skipped counts, and preserve the isolated `test-results` artifacts.
The config resolves its browser cache beside the repository config. The repository
frontend must already have its locked test dependencies installed to resolve that
config's imports; the copied frontend has a separate install and build. Browser
system libraries must also be present. Older tests may need updated authentication fixtures or
feature-specific configuration; failures/skips must be investigated, never
treated as a successful full acceptance pass.
