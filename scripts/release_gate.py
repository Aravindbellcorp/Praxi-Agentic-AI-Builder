"""Mandatory, fail-closed stabilization gates; no deployment or provider writes."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

BACKEND_TESTS = [
    'tests/test_final_phase2.py', 'tests/test_phase2_reconciliation.py',
    'tests/test_action_evidence_references.py',
    'tests/test_final_phase1.py', 'tests/test_investigation_jobs.py',
    'tests/test_phase4_architecture.py', 'tests/test_phase4_persistence.py',
    'tests/test_unified_execution.py', 'tests/test_foundation_execution.py',
    'tests/test_phase3_reliability.py', 'tests/test_sqlite_writer_contention.py',
    'tests/test_registry_assignment_refresh.py', 'tests/test_manual_worker_authorization.py',
    'tests/test_phase4_reference.py',
    'tests/test_public_search_dependencies.py', 'tests/test_search_backends.py', 'tests/test_search_recovery.py', 'tests/test_search_rss.py', 'tests/test_search_deadline.py', 'tests/test_public_search_execution.py',
    'tests/test_execution_controls.py::test_cancel_requires_owner_or_admin_and_tenant',
    'tests/test_business_composition.py::test_cross_tenant_and_changed_control_graph_are_denied',
    'tests/test_integrated_procurement.py::IntegratedTests::test_master_cannot_skip_required_reviews',
    'tests/test_integrated_procurement.py::IntegratedTests::test_native_prompt_to_approved_sends_and_tracking',
    'tests/test_integrated_procurement.py::IntegratedTests::test_parent_disable_stops_coordinator',
    'tests/test_integrated_procurement.py::IntegratedTests::test_rejected_send_never_submits',
    'tests/test_integrated_procurement.py::IntegratedTests::test_unknown_send_is_frozen_and_not_replayed',
    'tests/test_overview_automation.py::test_registered_sheet_updates_remain_subject_to_explicit_update_intent',
    'tests/test_simpsons_recurring_queries.py::test_real_router_paraphrase_excludes_public_synthesis_from_internal_scope',
    'tests/test_durable_automation.py::test_daily_report_distinct_occurrences_fresh_reads_and_restart',
    'tests/test_durable_automation.py::test_crash_after_event_commit_recovers_leased_job_and_rejects_stale_worker',
    'tests/test_durable_automation.py::test_concurrent_due_ticks_and_workers_do_not_duplicate_occurrence',
    'tests/test_durable_automation.py::test_restart_after_completed_send_before_job_commit_never_resends',
    'tests/test_durable_automation.py::test_uncertain_gmail_send_is_not_retried_and_blocks_overlap',
    'tests/test_durable_automation.py::test_subscription_revocation_cancellation_and_cross_workspace',
]


def source_digest(root):
    """Hash distributable application/test inputs, never mutable local state."""
    entries = []
    for folder in ('runtime', 'workflow_api', 'planner', 'registry', 'shared', 'connector_extension', 'ontology', 'tests', 'scripts'):
        for path in sorted((root / folder).rglob('*')):
            if path.relative_to(root).as_posix() == 'runtime/release.json':
                continue
            if (path.is_file() and path.suffix in {'.py', '.json', '.ttl', '.yaml', '.yml', '.txt'}
                    and not {'__pycache__', '.pytest_cache', '.local'} & set(path.relative_to(root).parts)):
                entries.append([path.relative_to(root).as_posix(), hashlib.sha256(path.read_bytes()).hexdigest()])
    for path in sorted(root.glob('requirements*.txt')):
        entries.append([path.name, hashlib.sha256(path.read_bytes()).hexdigest()])
    return hashlib.sha256(json.dumps(entries, separators=(',', ':')).encode()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument('--evidence', type=Path, required=True)
    parser.add_argument('--architecture-only', action='store_true')
    parser.add_argument('--postgres', action='store_true')
    parser.add_argument('--frontend', action='store_true')
    parser.add_argument('--variant', choices=['canonical','shared','simpsons','subway'], default='canonical')
    args = parser.parse_args()
    root = args.root.resolve(); args.evidence.mkdir(parents=True, exist_ok=True, mode=0o700)
    result = dict(profile='architecture' if args.architecture_only else 'backend', passed=False,
                  checked_at=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  source_digest=source_digest(root), checks=[], variant=args.variant, not_applicable=[])
    selected_tests=list(BACKEND_TESTS)
    if args.variant in {'shared','subway'}:
        tenant_check='tests/test_simpsons_recurring_queries.py::test_real_router_paraphrase_excludes_public_synthesis_from_internal_scope'
        selected_tests.remove(tenant_check)
        result['not_applicable'].append({'test':tenant_check,'reason':'Simpsons-only planning module is absent from this preserved deployment variant.'})
    commands = [('architecture', [sys.executable, str(Path(__file__).with_name('check_architecture.py')), '--root', str(root)])]
    if not args.architecture_only:
        commands += [('contracts', [sys.executable, 'scripts/validate_contracts.py']),
                     ('dependencies', [sys.executable, '-m', 'pip', 'check']),
                     ('lock', [sys.executable, 'scripts/check_dependency_locks.py']),
                     ('backend', [sys.executable, '-m', 'pytest', '-q', *selected_tests, '--tb=short', '--disable-warnings'])]
        if args.postgres:
            if not os.environ.get('BUILDER_TEST_POSTGRES_DSN'):
                raise SystemExit('PostgreSQL gate requires an explicit isolated BUILDER_TEST_POSTGRES_DSN')
            commands += [('postgres', [sys.executable, '-m', 'pytest', '-q', 'tests/test_foundation_postgres.py', '--tb=short', '--disable-warnings'])]
        if args.frontend:
            commands += [('frontend-tests', ['npm', '--prefix', 'frontend', 'run', 'test', '--', 'src/features/builder/NodeTrace.test.tsx', 'src/features/runs/StopRun.test.tsx']),
                         ('frontend-types', ['npm', '--prefix', 'frontend', 'run', 'typecheck']),
                         ('frontend-lint', ['node', 'frontend/node_modules/eslint/bin/eslint.js', 'frontend/src/features/builder/NodeTrace.tsx', 'frontend/src/features/builder/trace-attempts.ts', 'frontend/src/features/builder/useWorkflowTrace.ts', 'frontend/src/features/builder/NodeTrace.test.tsx', 'frontend/src/domain/types.ts', '--config', 'frontend/eslint.config.js']),
                         ('frontend-build', ['npm', '--prefix', 'frontend', 'run', 'build'])]
    try:
        for name, command in commands:
            with (args.evidence / (name + '.log')).open('w') as log:
                status = subprocess.run(command, cwd=root, stdout=log, stderr=subprocess.STDOUT).returncode
            result['checks'].append(dict(name=name, command=command, exit_code=status))
            if status:
                raise RuntimeError('Critical release gate failed: ' + name)
        if result['source_digest'] != source_digest(root):
            raise RuntimeError('Source changed while release gates ran')
        result['passed'] = True
    except Exception as error:
        result['error'] = str(error)
    finally:
        (args.evidence / 'gate.json').write_text(json.dumps(result, indent=2))
    print(json.dumps({'passed': result['passed'], 'evidence': str(args.evidence / 'gate.json')}))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
