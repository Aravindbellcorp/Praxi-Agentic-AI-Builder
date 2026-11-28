"""Durable execution boundary; persisted data never supplies authority."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import re
import time
from uuid import uuid4

from jsonschema import Draft202012Validator
from registry.contracts import schema, validate
from registry.safety import reject_secrets


class RuntimeFailure(Exception):
    def __init__(self, code, message, status=409):
        super().__init__(message)
        self.code, self.status = code, status


TRANSITIONS = {
    'queued': {'running', 'failed', 'blocked', 'cancelled'},
    'running': {'paused_for_approval', 'completed', 'failed', 'blocked', 'cancelled'},
    'paused_for_approval': {'running', 'rejected', 'failed', 'blocked', 'cancelled'},
    'completed': set(), 'failed': set(), 'rejected': set(), 'blocked': set(), 'cancelled': set(),
}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


class RuntimeService:
    """Inject trusted current auth into every worker invocation, never from storage."""
    def __init__(self, workflows, clock=time.time, observer=None):
        self.observer = observer
        # Trusted launcher policy, never accepted from workflow metadata/inputs.
        self.enforce_usage_budgets = True
        self.workflows, self.store, self.clock = workflows, workflows.store, clock
        with self.store.transaction() as db:
            db.execute('CREATE TABLE IF NOT EXISTS runtime_runs (workspace TEXT, run_id TEXT PRIMARY KEY, workflow_id TEXT, version INTEGER, subject TEXT, retry_key TEXT, fingerprint TEXT, document TEXT NOT NULL, UNIQUE(workspace, subject, retry_key))')
            db.execute('CREATE INDEX IF NOT EXISTS runtime_runs_workspace_workflow ON runtime_runs(workspace, workflow_id)')
            db.execute("CREATE INDEX IF NOT EXISTS runtime_runs_pending ON runtime_runs(json_extract(document,'$.status')) WHERE json_extract(document,'$.status') IN ('queued','running','paused_for_approval')")
            db.execute('CREATE TABLE IF NOT EXISTS runtime_trace_exports (observer TEXT, sequence INTEGER, PRIMARY KEY(observer, sequence))')
            db.execute('CREATE TABLE IF NOT EXISTS runtime_events (sequence INTEGER PRIMARY KEY AUTOINCREMENT, workspace TEXT, run_id TEXT, document TEXT NOT NULL)')
            db.execute('CREATE INDEX IF NOT EXISTS runtime_events_workspace_run_sequence ON runtime_events(workspace,run_id,sequence)')
            db.execute('CREATE TABLE IF NOT EXISTS runtime_action_effects (workspace TEXT, run_id TEXT, action_key TEXT, state TEXT NOT NULL, reference TEXT NOT NULL, document TEXT NOT NULL, PRIMARY KEY(workspace,run_id,action_key))')
        from .memory import WorkingMemory, ExperienceMemory
        from .recovery import RecoveryService
        self.working_memory = WorkingMemory(self)
        self.experience_memory = ExperienceMemory(self)
        self.recovery = RecoveryService(self)
        from .governance import GovernancePolicy
        self.governance = GovernancePolicy(self)

    @staticmethod
    def authorize(auth, permission, roles):
        # Lifecycle-only context is not part of the canonical auth contract.
        # It remains available for exact Registry assignment reconstruction.
        validate({k: v for k, v in auth.items() if k not in
                  {'_registry_assignment_subject', '_registry_approval_auth'}}, 'auth')
        if (auth['decision'] != 'allow' or permission not in auth['permissions'] or
                not set(auth['roles']) & set(roles) or not all(auth['subject'].values())):
            raise RuntimeFailure('OPERATION_NOT_AUTHORIZED', 'The current subject cannot perform this runtime operation.', 403)

    def revision(self, db, workflow_id, version, auth, allow_superseded=False):
        self.authorize(auth, 'workflow.execute', {'admin', 'builder'})
        workspace = auth['subject']['workspace_id']
        if not isinstance(workflow_id, str) or type(version) is not int or version < 1:
            raise RuntimeFailure('INVALID_REVISION', 'An exact workflow ID and version are required.', 400)
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='lifecycle_tombstones'").fetchone() and db.execute('SELECT 1 FROM lifecycle_tombstones WHERE workspace=? AND workflow_id=?',(workspace,workflow_id)).fetchone():
            raise RuntimeFailure('WORKFLOW_DELETED','Deleted workflows cannot execute.',410)
        document = self.store.get(db, workspace, workflow_id, version)
        if document is None:
            raise RuntimeFailure('WORKFLOW_NOT_FOUND', 'The workflow revision was not found.', 404)
        attested = self.workflows.runtime_hooks.checked_execution__attested
        checked_run=document['status']=='validated' and attested(db,document,auth)
        if ((not checked_run and document['status'] not in {'approved', 'published'}) or
                document['metadata'].get('validation_state') != 'validated' or
                (not checked_run and not document['metadata'].get('approved_by')) or
                document['metadata'].get('workspace_id') != workspace):
            raise RuntimeFailure('REVISION_NOT_APPROVED', 'Execution requires a reviewed, approved revision.')
        # A newer draft does not change this approved revision. A newer approved
        # revision supersedes manual execution until the release contract is reviewed.
        rows = db.execute('SELECT document FROM revisions WHERE workspace=? AND workflow_id=? AND version>?', (workspace, workflow_id, version)).fetchall()
        if not allow_superseded and any(json.loads(row[0])['status'] in {'approved', 'published'} for row in rows):
            raise RuntimeFailure('STALE_REVISION', 'A newer approved revision exists.')
        selection=document.get('metadata',{}).get('ontology_selection_id')
        if selection:
            ontology=getattr(getattr(getattr(self.workflows,'database_workflows',None),'manager',None),'ontology_foundation',None)
            if ontology is None:raise RuntimeFailure('ONTOLOGY_UNAVAILABLE','Ontology service unavailable.',503)
            try:ontology.validate_selection(db,auth,selection)
            except Exception as exc:
                ApiFailure = self.workflows.runtime_hooks.service__ApiFailure
                if isinstance(exc,ApiFailure):raise RuntimeFailure(exc.code,str(exc),exc.status) from None
                raise
        verify_workflow_pin = self.workflows.runtime_hooks.business_preparation__verify_workflow_pin
        ApiFailure = self.workflows.runtime_hooks.service__ApiFailure
        try:
            verify_workflow_pin(db,auth,document)
            verify_composition = self.workflows.runtime_hooks.business_composition__verify_composition
            verify_composition(db,auth,document)
        except ApiFailure as exc:raise RuntimeFailure(exc.code,str(exc),exc.status) from None
        self.workflows.validate_document(document)
        if document.get('metadata',{}).get('validation_report'):
            enforce = self.workflows.runtime_hooks.readiness__enforce
            try:enforce(self.workflows,document,auth,db)
            except ApiFailure as exc:raise RuntimeFailure(exc.code,str(exc),exc.status) from None
        reject_secrets(document)
        if checked_run:
            assignments = self.workflows.runtime_hooks.checked_execution__assignments
            grants=assignments(self,db,document,auth)
        else:grants = self.workflows.registry_adapter.execution_assignments(document, auth)
        actual = {(g['agent_id'], g['tool_id']) for g in grants}
        expected = ({(a['agent_id'],t['tool_id']) for a in document['agents'] for t in document['tools'] if t['capability'] in a['capabilities']} if checked_run else {(a['agent_id'], t) for a in document['agents'] for t in a['allowed_tool_ids']})
        if actual != expected:
            raise RuntimeFailure('ASSIGNMENT_MISMATCH', 'Approved tools do not match current exact registry grants.', 403)
        # A release keeps grants bound to its publisher while recording the
        # automation subject on the run. Manual runs retain exact caller binding.
        assignment_subject = auth['subject']['subject_id']
        if allow_superseded:
            assignment_subject = self.workflows.registry_adapter._assignment_auth(auth)['subject']['subject_id']
        for grant in grants:
            if (grant['authorization_state'] not in ({'authorized','pending_approval'} if checked_run else {'authorized'}) or
                    grant['subject_id'] != assignment_subject or grant['workspace_id'] != workspace or
                    grant['workflow_id'] != workflow_id or grant['workflow_version'] != version):
                raise RuntimeFailure('ASSIGNMENT_MISMATCH', 'An assignment is outside this execution binding.', 403)
        return document, grants

    @staticmethod
    def validate_inputs(workflow, inputs):
        if not isinstance(inputs, dict):
            raise RuntimeFailure('INVALID_INPUT', 'Execution inputs must be an object.', 400)
        fields = workflow['inputs']
        contract = {'type': 'object', 'properties': {f['name']: {'type': f['type']} for f in fields},
                    'required': [f['name'] for f in fields if f['required']], 'additionalProperties': False}
        if list(Draft202012Validator(contract).iter_errors(inputs)):
            raise RuntimeFailure('INVALID_INPUT', 'Execution inputs do not satisfy workflow fields.', 400)
        reject_secrets(inputs)

    def execution_revision(self, db, run, auth):
        approved, grants = self.revision(db, run['workflow_id'], run['workflow_version'], auth, run.get('release_bound', False))
        if digest(approved) != run['workflow_digest']:
            raise RuntimeFailure('REVISION_CHANGED', 'The approved revision changed after execution was queued.')
        effective = self.workflows.runtime_hooks.workflow_adaptive__effective
        workflow = effective(run, approved)
        if approved['status']=='validated':
            workflow=deepcopy(workflow)
            for agent in workflow['agents']:
                agent['allowed_tool_ids']=sorted(g['tool_id'] for g in grants if g['agent_id']==agent['agent_id'])
        self.governance.check_run(db, run, workflow)
        return workflow, grants

    def create_run(self, request, auth, *, on_created=None, expected_digest=None, coalesce=False):
        # Trusted in-process persistence hook; never accepted from an API payload.
        return self._create_run(request, auth, allow_superseded=False, on_created=on_created, expected_digest=expected_digest,coalesce=coalesce)

    def create_checked_run(self, request, auth, *, expected_digest):
        return self._create_run(request,auth,False,expected_digest=expected_digest,coalesce=True,checked_digest=expected_digest)

    def create_automation_run(self, request, auth, *, on_created=None):
        """Trusted lifecycle entry point for a job pinned to an immutable release."""
        return self._create_run(request, auth, allow_superseded=True, on_created=on_created)

    def _create_run(self, request, auth, allow_superseded, on_created=None, expected_digest=None,coalesce=False,checked_digest=None):
        self.authorize(auth, 'workflow.execute', {'admin', 'builder'})
        key = request.get('idempotency_key')
        if not isinstance(key, str) or not re.fullmatch(r'[a-zA-Z0-9_-]{8,128}', key):
            raise RuntimeFailure('INVALID_IDEMPOTENCY_KEY', 'Use a retry key of 8–128 safe characters.', 400)
        payload = request['payload']
        if set(payload) - {'workflow_id', 'workflow_version', 'inputs'}:
            raise RuntimeFailure('INVALID_REQUEST', 'Execution payload contains unsupported fields.', 400)
        fingerprint = digest(payload)
        workspace, subject = auth['subject']['workspace_id'], auth['subject']['subject_id']
        with self.store.transaction() as db:
            # Authorize even retries; an idempotent result is not a fresh grant.
            if checked_digest is not None:
                attest = self.workflows.runtime_hooks.checked_execution__attest
                candidate=self.store.get(db,workspace,payload.get('workflow_id'),payload.get('workflow_version'))
                attest(self,db,candidate,auth,checked_digest)
            workflow, _ = self.revision(db, payload.get('workflow_id'), payload.get('workflow_version'), auth, allow_superseded)
            self.validate_inputs(workflow, payload.get('inputs', {}))
            if expected_digest is not None and digest(workflow)!=expected_digest:
                raise RuntimeFailure('REVISION_CONFLICT','Workflow changed during Run checks. Refresh and run the current revision.',409)
            row = db.execute('SELECT fingerprint, document FROM runtime_runs WHERE workspace=? AND subject=? AND retry_key=?', (workspace, subject, digest(key))).fetchone()
            if row:
                if row[0] != fingerprint:
                    raise RuntimeFailure('IDEMPOTENCY_KEY_REUSED', 'The retry key identifies different execution inputs.')
                existing = json.loads(row[1])
                if on_created is not None:on_created(db, deepcopy(existing))
                return self.public(existing)
            if coalesce:
                active=db.execute("SELECT fingerprint,document FROM runtime_runs WHERE workspace=? AND subject=? AND workflow_id=? AND version=? AND json_extract(document,'$.status') IN ('queued','running','paused_for_approval') ORDER BY rowid DESC LIMIT 1",(workspace,subject,workflow['workflow_id'],workflow['version'])).fetchone()
                if active:
                    if active[0]!=fingerprint:raise RuntimeFailure('RUN_ALREADY_ACTIVE','A run with different inputs is already active.',409)
                    return self.public(json.loads(active[1]))
            if controls:=getattr(self,'resource_controls',None):controls.admit(db,workspace)
            if validator := getattr(self, 'execution_validator', None):
                validator(workflow, auth, db)
            from shared.operational_logging import current_log_context
            run = dict(run_id='run_' + uuid4().hex, workflow_id=workflow['workflow_id'], workflow_version=workflow['version'],
                       status='queued', approvals=[], state_version=0, effect_identity_version=2, result_reference_version=1, timing_mode='active-v1', agent_timing_version=1, inactive_seconds=0, workflow_digest=digest(workflow), workspace_id=workspace, subject_id=subject,
                       inputs=deepcopy(payload.get('inputs', {})), outputs={}, node_states={}, edge_states={}, usage={},
                       created_at=self.clock(), correlation_id=current_log_context().get('correlation_id') or 'corr_' + uuid4().hex, trace_reference='trace_' + uuid4().hex,
                       request_id=request['request_id'], release_bound=allow_superseded)
            snapshot = self.workflows.runtime_hooks.execution_preferences__snapshot
            run['execution_preferences'] = snapshot(db,auth,workflow)
            run['governance_policy'] = self.governance.read(db, workspace)
            initialize = self.workflows.runtime_hooks.workflow_adaptive__initialize
            initialize(run, workflow)
            previous=db.execute("SELECT document FROM runtime_runs WHERE workspace=? AND subject=? AND workflow_id=? AND version=? AND json_extract(document,'$.status') IN ('failed','blocked') ORDER BY rowid DESC LIMIT 1",(workspace,subject,workflow['workflow_id'],workflow['version'])).fetchone()
            if previous:
                from .recovery import failure_feedback
                hints=failure_feedback(json.loads(previous[0]))
                if hints:run['previous_failure_feedback']=hints
            selection=workflow.get('metadata',{}).get('ontology_selection_id')
            if selection:
                ontology=self.workflows.database_workflows.manager.ontology_foundation
                ontology.bind(db,auth,selection,workflow['workflow_id'],workflow['version'],run['run_id'])
            db.execute('INSERT INTO runtime_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                       (workspace, run['run_id'], run['workflow_id'], run['workflow_version'], subject, digest(key), fingerprint, json.dumps(run)))
            self.event(db, run, 'run.queued', {'status': 'queued'})
            if on_created is not None:on_created(db, deepcopy(run))
            return self.public(run)

    @staticmethod
    def public(run):
        result = {key: deepcopy(run[key]) for key in ('run_id', 'workflow_id', 'workflow_version', 'status', 'approvals', 'correlation_id', 'trace_reference')}
        if run.get('adaptive'):
            a = run['adaptive']
            result['adaptive'] = {k:deepcopy(a[k]) for k in ('objective','status','revision','turns','assessment','pending_wait','decisions','revisions','blocker','deterministic_limitations') if k in a}
        return result

    def expire_runs(self):
        """Expire queued, active and approval-waiting work, including live leases."""
        expired = []
        # Most polling ticks have no expiration to commit. Inspect them without
        # monopolizing SQLite's only writer, then recheck each candidate fresh.
        with self.store.transaction(write=False) as db:
            rows = db.execute("SELECT document FROM runtime_runs WHERE json_extract(document,'$.status') IN ('queued','running','paused_for_approval')").fetchall()
            for row in rows:
                run = json.loads(row[0])
                workflow = self.store.get(db, run['workspace_id'], run['workflow_id'], run['workflow_version'])
                if not workflow:
                    continue
                try:
                    self.check_deadlines(run, workflow)
                except RuntimeFailure:
                    expired.append((run['workspace_id'], run['run_id']))
        for workspace, run_id in expired:
            with self.store.transaction() as db:
                row = db.execute('SELECT document FROM runtime_runs WHERE workspace=? AND run_id=?' + (' FOR UPDATE' if getattr(db,'write',False) else ''), (workspace, run_id)).fetchone()
                if row is None:
                    continue
                run = json.loads(row[0])
                if run['status'] not in {'queued','running','paused_for_approval'}:
                    continue
                workflow = self.store.get(db, workspace, run['workflow_id'], run['workflow_version'])
                if not workflow:
                    continue
                try:
                    self.check_deadlines(run, workflow)
                except RuntimeFailure as error:
                    run['error_code'] = error.code
                    run['lease_until'] = 0
                    for approval in run.get('approvals', []):
                        if approval['status'] == 'pending':
                            approval.update(status='timed_out', allowed_decisions=[])
                    self.event(db, run, 'run.timeout', dict(error_code=error.code))
                    self.transition(db, run, 'blocked')

    def cancel_run(self, run_id, auth):
        with self.store.transaction() as db:
            run = self.load(db, run_id, auth, 'workflow.execute')
            if run['subject_id'] != auth['subject']['subject_id'] and 'admin' not in auth['roles']:
                raise RuntimeFailure('SUBJECT_MISMATCH', 'Only the execution owner or an administrator can stop this run.', 403)
            if run['status'] in {'queued', 'running', 'paused_for_approval'}:
                run['cancellation'] = dict(requested_at=self.clock(), requested_by=auth['subject']['subject_id'], reason='user_requested')
                for approval in run.get('approvals', []):
                    if approval['status'] == 'pending':
                        approval.update(status='rejected', allowed_decisions=[])
                run['lease_until'] = 0
                self.event(db, run, 'run.cancellation_requested', dict(actor_id=auth['subject']['subject_id'], reason='user_requested'))
                self.transition(db, run, 'cancelled')
            return self.public(run)

    def _record_revoked_invocation(self, run_id, auth, worker, claim_token):
        # Trusted invocation bookkeeping must survive revocation of the actor.
        # The opaque worker/claim token still fences which invocation may stop.
        with self.store.transaction() as db:
            row = db.execute('SELECT document FROM runtime_runs WHERE workspace=? AND subject=? AND run_id=?',
                (auth['subject']['workspace_id'], auth['subject']['subject_id'], run_id)).fetchone()
            if row is None:
                return
            current = json.loads(row[0])
            owns = (current['status'] in {'queued', 'running'} and current.get('adaptive', {}).get('claim', {}).get('token') == claim_token) if claim_token else self.owns_execution(current, worker)
            if owns:
                current['error_code'] = 'OPERATION_NOT_AUTHORIZED'
                current['lease_until'] = 0
                self.event(db, current, 'runtime.denied', dict(error_code='OPERATION_NOT_AUTHORIZED'))
                self.transition(db, current, 'blocked')

    def invoke_guarded(self, run_id, auth, worker, invoke, *, agent=None, kind='model', adapter=None, reference=None, claim_token=None, tool_node=None, effect_schema=None, invocation_inputs=None, invocation_schema=None, result_schema=None, invocation_step=None, invocation_id=None, parent_invocation_id=None):
        from .execution_control import guarded_call, model_limits_required, policy_resolver, retry_reserver
        def check():
            current_auth = auth
            if authenticate := getattr(self, 'authenticate_current', None):
                current_auth = authenticate(auth['subject']['workspace_id'], auth['subject']['subject_id'])
                if current_auth is None or current_auth['subject'] != auth['subject']:
                    raise RuntimeFailure('OPERATION_NOT_AUTHORIZED', 'Execution authority was revoked.', 403)
            with self.store.transaction(write=False) as db:
                run = self.load(db, run_id, current_auth, 'workflow.execute')
                owns = (run['status'] in {'queued', 'running'} and run.get('adaptive', {}).get('claim', {}).get('token') == claim_token) if claim_token else self.owns_execution(run, worker)
                if not owns:
                    import logging
                    from shared.operational_logging import log_event
                    log_event(logging.getLogger(__name__),'execution.ownership.rejected',level=logging.WARNING,status='fenced',run_id=run_id,workspace_id=run['workspace_id'],correlation_id=run['correlation_id'],error_code='EXECUTION_STOPPED')
                    raise RuntimeFailure('EXECUTION_STOPPED', 'Execution was stopped or its lease changed.')
                workflow, current_grants = self.execution_revision(db, run, current_auth)
                self.check_deadlines(run, workflow, agent)
                self.governance.check_run(db, run, workflow)
                if tool_node is not None:
                    from .graph import GraphRunner
                    self.governance.check_tool(run, workflow, tool_node, adapter, {}, GraphRunner.params(tool_node, run, workflow, now=self.clock()))
            return run, workflow
        try:
            run, workflow = check()
        except RuntimeFailure as error:
            if error.code == 'OPERATION_NOT_AUTHORIZED':
                self._record_revoked_invocation(run_id, auth, worker, claim_token)
            raise
        timeout = self.governance.invocation_timeout(run, workflow, agent, kind)
        if kind == 'tool':
            timeout = min(timeout, getattr(adapter, 'timeout', float('inf')))
        cancel_method = getattr(adapter, 'cancel_invocation', None)
        cancel = (lambda: cancel_method(reference)) if callable(cancel_method) else None
        unvalidated_invoke = invoke
        def revalidate_dispatch():
            if kind != 'tool':return
            current_auth = auth
            if authenticate := getattr(self, 'authenticate_current', None):
                current_auth = authenticate(auth['subject']['workspace_id'], auth['subject']['subject_id'])
            if current_auth is None or current_auth.get('subject') != auth['subject']:
                raise RuntimeFailure('OPERATION_NOT_AUTHORIZED', 'Execution authority was revoked.', 403)
            with self.store.transaction(write=False) as db:
                saved=self.load(db,run_id,current_auth,'workflow.execute')
                reviewed,grants=self.execution_revision(db,saved,current_auth)
                runner=getattr(self,'tool_runner',None)
                if runner is None:raise RuntimeFailure('CONNECTOR_NOT_CONFIGURED','The common tool executor is unavailable.',503)
                runner.prepare_tool(saved,reviewed,grants,tool_node,current_auth)
        def original_invoke():
            revalidate_dispatch()
            import logging
            from shared.operational_logging import log_event
            log_event(logging.getLogger(__name__), 'execution.provider.dispatch', status='running', component=kind)
            return unvalidated_invoke()
        invoke = original_invoke
        from .graph import GraphRunner
        def current_grants_for_contract():
            with self.store.transaction(write=False) as db:
                current = self.load(db, run_id, auth, 'workflow.execute')
                return self.execution_revision(db,current,auth)[1]
        action_key = None
        def receipt_output(row, *, same_invocation=False):
            # The journal is authoritative only for this exact invocation and schema.
            try:
                receipt = json.loads(row[2])
                output = receipt['output']
                valid = ((not same_invocation or row[1] == reference) and digest(output) == receipt['output_sha256']
                         and effect_schema is not None
                         and not list(Draft202012Validator(effect_schema).iter_errors(output)))
            except (KeyError, TypeError, ValueError):
                valid = False
            if not valid:
                raise RuntimeFailure('ACTION_RECEIPT_INVALID', 'The saved action receipt is invalid or belongs to another invocation.')
            reject_secrets(output)
            return output
        if kind == 'tool' and getattr(adapter, 'external_write', False):
            from .graph import GraphRunner
            params = GraphRunner.params(tool_node, run, workflow, now=self.clock())
            payload_digest = digest(params)
            legacy_key = digest(dict(tool_id=tool_node['tool_id'], params=params, workflow_digest=run['workflow_digest']))
            action_key = (digest(dict(run_id=run_id, step_id=tool_node['node_id'], tool_id=tool_node['tool_id'],
                                      workflow_digest=run['workflow_digest']))
                          if run.get('effect_identity_version') == 2 else legacy_key)
            def invoke():
                check()
                with self.store.transaction() as db:
                    row = db.execute('SELECT state,reference,document FROM runtime_action_effects WHERE workspace=? AND run_id=? AND action_key=?', (run['workspace_id'], run_id, action_key)).fetchone()
                    if row:
                        saved = json.loads(row[2])
                        if saved.get('payload_digest', payload_digest if run.get('effect_identity_version') != 2 else None) != payload_digest:
                            raise RuntimeFailure('INVOCATION_PAYLOAD_CONFLICT', 'Operation identity has a different authorized input.')
                        if run.get('effect_identity_version') != 2 and row[1] != reference:
                            raise RuntimeFailure('ACTION_OUTCOME_UNKNOWN', 'Legacy effect belongs to a different step; reconcile before continuing.')
                        if row[0] == 'completed':
                            return receipt_output(row)
                        raise RuntimeFailure('ACTION_OUTCOME_UNKNOWN', 'This exact action was already submitted. Reconcile its provider outcome before retrying.')
                    db.execute('INSERT INTO runtime_action_effects VALUES (?,?,?,?,?,?)', (run['workspace_id'], run_id, action_key, 'submitted', reference, json.dumps(dict(payload_digest=payload_digest, operation_id=action_key))))
                output = original_invoke()
                if effect_schema is None or list(Draft202012Validator(effect_schema).iter_errors(output)):
                    raise RuntimeFailure('ACTION_EFFECT_UNVERIFIED', 'The submitted action did not return a valid receipt.')
                reject_secrets(output)
                with self.store.transaction() as db:
                    db.execute('UPDATE runtime_action_effects SET state=?,document=? WHERE workspace=? AND run_id=? AND action_key=? AND reference=?', ('completed', json.dumps(dict(output=output, output_sha256=digest(output), payload_digest=payload_digest, operation_id=action_key)), run['workspace_id'], run_id, action_key, reference))
                    stored = json.loads(db.execute('SELECT document FROM runtime_runs WHERE workspace=? AND run_id=?', (run['workspace_id'], run_id)).fetchone()[0])
                    stored['uncertain_effects'] = [item for item in stored.get('uncertain_effects', []) if item.get('effect_reference') != reference]
                    self.event(db, stored, 'action.receipt_recorded', dict(effect_reference=reference, action_key=action_key, outcome='confirmed'))
                    self.save(db, stored)
                return output
        def reserve_correction():
            if 'max_retries' not in self.governance.effective(run)['limits']:
                return
            check()
            with self.store.transaction() as db:
                saved = self.load(db, run_id, auth, 'workflow.execute')
                owns = (saved['status'] in {'queued', 'running'} and saved.get('adaptive', {}).get('claim', {}).get('token') == claim_token) if claim_token else self.owns_execution(saved, worker)
                if not owns:
                    raise RuntimeFailure('EXECUTION_STOPPED', 'The run no longer owns this correction.')
                reviewed, _ = self.execution_revision(db, saved, auth)
                from .graph import GraphRunner
                GraphRunner(self).reserve(db, saved, reviewed, agent, {'retries': 1})
                self.save(db, saved)
        retry_marker = retry_reserver.set(reserve_correction)
        policy_marker = policy_resolver.set(lambda: self.governance.effective(run))
        marker = model_limits_required.set('max_tokens' in self.governance.effective(run)['limits'])
        from .search_diagnostics import current_search, SearchDiagnostic
        search_diagnostic = SearchDiagnostic(supervised=True) if kind=='tool' and tool_node is not None and tool_node.get('tool_id')=='supplier_web_search' else None
        diagnostic_marker = current_search.set(search_diagnostic)
        if search_diagnostic is not None:
            previous_cancel = cancel
            def cancel():
                search_diagnostic.stop()
                if previous_cancel is not None:previous_cancel()
        try:
            import logging
            from shared.operational_logging import operation
            with operation(logging.getLogger(__name__), kind + '.invocation',
                           run_id=run_id, workspace_id=run['workspace_id'], request_id=run.get('request_id'),
                           correlation_id=run['correlation_id'], step_id=(tool_node or {}).get('node_id', run.get('current_node_id')),
                           invocation_id=run.get('node_invocations', {}).get((tool_node or {}).get('node_id', run.get('current_node_id')), reference), operation_id=action_key,
                           payload_digest=digest(params) if kind == 'tool' and action_key else None,
                           attempt=run.get('retry_attempts', {}).get((tool_node or {}).get('node_id', run.get('current_node_id')), 0) + 1):
                if kind not in {'model', 'tool'}:
                    return guarded_call(check, invoke, timeout=timeout, timeout_code=kind.upper() + '_TIMEOUT', cancel=cancel)
                from .executors import AgentExecutor, ToolExecutor, request
                step = invocation_step or (tool_node or {}).get('node_id') or run.get('current_node_id') or 'reasoning'
                iid = invocation_id or run.get('node_invocations', {}).get(step) or reference or 'invoke_'+uuid4().hex
                if iid in run.get('execution_contracts', {}):
                    parent_invocation_id = parent_invocation_id or iid
                    iid = 'invoke_'+uuid4().hex
                inputs = invocation_inputs if invocation_inputs is not None else (GraphRunner.params(tool_node, run, workflow, now=self.clock()) if kind == 'tool' else {})
                if kind == 'tool':
                    grant = next((g for g in current_grants_for_contract() if g['tool_id']==tool_node['tool_id'] and (not tool_node.get('agent_id') or g['agent_id']==tool_node['agent_id'])), None)
                    if grant is None:raise RuntimeFailure('TOOL_ISOLATION_DENIED', 'A current exact tool grant is required.', 403)
                    identity, version = grant['tool_id'], grant['tool_version']
                    expected_input, expected_output = grant['input_schema'], grant['output_schema']
                else:
                    identity = agent['agent_id'] if agent else 'workflow_evaluator'
                    version = digest(agent) if agent else run['workflow_digest']
                    expected_input = invocation_schema or (agent['input_schema'] if agent and invocation_inputs is not None else {'type':'object'})
                    expected_output = result_schema or (agent['output_schema'] if agent else {'type':'object'})
                envelope = request(kind='tool' if kind=='tool' else 'agent', auth=auth,
                    run_id=run_id, step_id=step, invocation_id=iid, registered_id=identity,
                    registered_version=version, inputs=inputs,
                    limits={'timeout_seconds':timeout, 'governance':self.governance.effective(run)['limits'], **({'agent':agent['limits']} if agent else {})},
                    attempt=run.get('retry_attempts', {}).get(step,0)+1,
                    parent_invocation_id=parent_invocation_id or run.get('invocation_parents', {}).get(step),
                    operation_id=action_key or digest([run_id,step,identity,run['workflow_digest']]),
                    source_lineage={k:workflow['metadata'][k] for k in ('ontology_selection_id','account_graph_pin','client_package_pin','knowledge_pin','subway_dataset_contract','source_contract') if k in workflow.get('metadata',{})})
                upstream = {edge['source']:run.get('node_invocations',{}).get(edge['source'])
                            for edge in workflow['edges'] if edge['target']==step
                            and run.get('edge_states',{}).get(edge['edge_id'])=='selected'}
                envelope['source_lineage']['upstream_invocations'] = upstream
                envelope['source_lineage']['external_write'] = bool(getattr(adapter,'external_write',False)) if kind=='tool' else False
                if not envelope['parent_invocation_id'] and len(upstream)==1:
                    envelope['parent_invocation_id'] = next(iter(upstream.values()))
                def persist(stage, document):
                    with self.store.transaction() as db:
                        saved = self.load(db,run_id,auth,'workflow.execute')
                        if claim_token:
                            owned = saved.get('adaptive',{}).get('claim',{}).get('token')==claim_token and saved['status'] in {'queued','running'}
                        else:owned = self.owns_execution(saved,worker)
                        if not owned:
                            if stage=='started':raise RuntimeFailure('EXECUTION_STOPPED','Invocation ownership changed.')
                            return
                        entry = saved.setdefault('execution_contracts',{}).setdefault(iid,{})
                        entry['request' if stage=='started' else 'result'] = deepcopy(document)
                        if stage=='started':entry['started_at']=self.clock()
                        else:entry['ended_at']=self.clock()
                        self.event(db,saved,'execution.'+stage,dict(step_id=step,invocation_id=iid,
                            parent_invocation_id=envelope['parent_invocation_id'],attempt=envelope['attempt'],
                            operation_id=envelope['operation_id'],executor=envelope['kind'],
                            registered_id=envelope['registered_id'],registered_version=envelope['registered_version'],
                            provider_id=(grant.get('provider_id') or getattr(adapter,'definition',{}).get('provider_id')) if kind=='tool' else (agent or {}).get('model',{}).get('provider'),
                            model_id=(agent or {}).get('model',{}).get('model_id'),
                            status=document.get('status','started'),input_digest=envelope['input_digest'],
                            input_ref=envelope['input_ref'],output_ref=document.get('output_ref'),
                            error_code=(document.get('error') or {}).get('code'),
                            started_at=entry['started_at'],ended_at=entry.get('ended_at'),
                            duration_ms=(document.get('source_lineage',{}).get('execution_timing') or {}).get('duration_ms'),
                            upstream_invocations=upstream))
                        self.save(db,saved)
                executor = ToolExecutor if kind=='tool' else AgentExecutor
                return executor.execute(envelope,inputs,
                    lambda: guarded_call(check, invoke, timeout=timeout, timeout_code=kind.upper()+'_TIMEOUT', cancel=cancel),
                    authorize=check,input_schema=expected_input,output_schema=expected_output,persist=persist)
        except RuntimeFailure as error:
            if (error.code=='TOOL_TIMEOUT' and kind=='tool' and tool_node is not None
                    and tool_node.get('tool_id')=='supplier_web_search'
                    and not getattr(adapter,'external_write',True)
                    and timeout>=getattr(adapter,'timeout',float('inf'))):
                # Only the read connector's own cap expired. Recheck authority and
                # deadlines; stricter governance/cancellation must never be relabeled.
                check()
                failure=RuntimeFailure('SEARCH_UNAVAILABLE', 'Public search unavailable. Retry the search through existing recovery; completed work is preserved.',503)
                search_diagnostic.update(timeout_boundary='connector',final_reason='connector_deadline' if search_diagnostic.snapshot()['attempts'] else 'connector_deadline_before_backend')
                failure.provider_diagnostic=search_diagnostic.snapshot()
                raise failure from None
            if error.code == 'TOOL_TIMEOUT' and action_key is not None:
                with self.store.transaction(write=False) as db:
                    receipt = db.execute('SELECT state,reference,document FROM runtime_action_effects WHERE workspace=? AND run_id=? AND action_key=?', (run['workspace_id'], run_id, action_key)).fetchone()
                if receipt and receipt[0] == 'completed':
                    output = receipt_output(receipt, same_invocation=True)
                    # Receipt confirmation never overrides cancellation, revoked
                    # access, changed pins, a lost lease or an exhausted budget.
                    check()
                    return output
            if (error.code=='TOOL_TIMEOUT' and kind=='tool' and timeout>=getattr(adapter,'timeout',float('inf'))
                    and not getattr(adapter,'external_write',True)
                    and getattr(adapter,'durable_query',False) and callable(getattr(adapter,'pending_job',None))):
                # A completed dispatch can outlive the caller's deadline. Yield the
                # same durable job, including a completed result, never another read.
                check()
                from .graph import GraphRunner
                job=adapter.pending_job(GraphRunner.params(tool_node,run,workflow,now=self.clock()),reference)
                if job is not None:
                    QueryPending = self.workflows.runtime_hooks.workflow_queries__QueryPending
                    raise QueryPending(job) from error
            if error.code == 'OPERATION_NOT_AUTHORIZED':
                self._record_revoked_invocation(run_id, auth, worker, claim_token)
            # Preserve unknown external outcomes even after cancellation fenced the worker.
            if getattr(adapter, 'external_write', False):
                with self.store.transaction() as db:
                    stored = json.loads(db.execute('SELECT document FROM runtime_runs WHERE workspace=? AND run_id=?', (run['workspace_id'], run_id)).fetchone()[0])
                    receipt = db.execute('SELECT state,reference FROM runtime_action_effects WHERE workspace=? AND run_id=? AND action_key=?', (run['workspace_id'], run_id, action_key)).fetchone()
                    if not receipt or receipt[0] == 'completed':
                        raise
                    original_reference = receipt[1]
                    self.event(db, stored, 'action.reconciliation_required', dict(error_code=error.code, effect_reference=original_reference, outcome='unknown'))
                    if not any(item.get('effect_reference') == original_reference for item in stored.get('uncertain_effects', [])):
                        stored.setdefault('uncertain_effects', []).append(dict(effect_reference=original_reference, outcome='unknown'))
                    self.save(db, stored)
            raise
        finally:
            current_search.reset(diagnostic_marker)
            retry_reserver.reset(retry_marker)
            policy_resolver.reset(policy_marker)
            model_limits_required.reset(marker)
            if agent and run.get('agent_timing_version')==1:
                from .timing import end_agent
                with self.store.transaction() as db:
                    saved=json.loads(db.execute('SELECT document FROM runtime_runs WHERE workspace=? AND run_id=?',(run['workspace_id'],run_id)).fetchone()[0])
                    if saved.get('worker')==worker:
                        end_agent(saved,agent['agent_id'],self.clock())
                        self.save(db,saved)

    def owns_execution(self, run, worker):
        """An owner token is executable authority only while its lease is live."""
        return (run['status'] == 'running' and run.get('worker') == worker
                and run.get('lease_until', 0) > self.clock())

    def check_deadlines(self, run, workflow, agent=None):
        now = self.clock()
        policy = self.governance.effective(run)
        limit = min(workflow['execution_policy']['limits']['timeout_seconds'], policy['limits'].get('timeout_seconds', float('inf')))
        from .timing import elapsed, agent_elapsed
        if elapsed(run,now) >= limit:
            raise RuntimeFailure('RUN_TIMEOUT', 'The workflow duration budget is exhausted.')
        if agent and agent_elapsed(run,agent['agent_id'],now) >= agent['limits']['timeout_seconds']:
            raise RuntimeFailure('AGENT_TIMEOUT', 'The agent execution duration budget is exhausted.')

    def load(self, db, run_id, auth, permission='runs.view'):
        self.authorize(auth, permission, {'admin', 'builder', 'viewer', 'approver'} if permission == 'runs.view' else {'admin', 'builder'})
        row = db.execute('SELECT document FROM runtime_runs WHERE workspace=? AND run_id=?' + (' FOR UPDATE' if getattr(db,'write',False) else ''), (auth['subject']['workspace_id'], run_id)).fetchone()
        if row is None:
            raise RuntimeFailure('RUN_NOT_FOUND', 'The run was not found in this workspace.', 404)
        return json.loads(row[0])

    def event(self, db, run, event_type, details):
        # Details are application-created metadata, never provider/input content.
        reject_secrets(details)
        previous = db.execute('SELECT MAX(sequence) FROM runtime_events WHERE workspace=? AND run_id=?',
                              (run['workspace_id'], run['run_id'])).fetchone()[0] or 0
        details = {'event_schema_version': 1, 'scope_sequence': previous + 1,
                   'step_id': details.get('step_id') or details.get('node_id'),
                   'status': details.get('status') or event_type.rsplit('.', 1)[-1], **details}
        invocation_id = details.get('invocation_id')
        if event_type in {'node.completed', 'node.failed'} and invocation_id:
            outcomes = run.setdefault('invocation_outcomes', {})
            if invocation_id in outcomes:
                raise RuntimeFailure('INVALID_INVOCATION_TRANSITION', 'This invocation already has a terminal outcome.')
            outcomes[invocation_id] = 'failed' if event_type == 'node.failed' else 'completed'
        event = dict(event_id='evt_' + uuid4().hex, run_id=run['run_id'], workflow_id=run['workflow_id'],
                     workflow_version=run['workflow_version'], timestamp=datetime.fromtimestamp(self.clock(), timezone.utc).isoformat(),
                     source='runtime', event_type=event_type, details={**details, 'correlation_id': run['correlation_id'], 'trace_reference': run['trace_reference'], 'workspace_id': run['workspace_id'], 'actor_id': details.get('actor_id', run['subject_id'])})
        Draft202012Validator(schema('run_status')['properties']['run_event']).validate(event)
        db.execute('INSERT INTO runtime_events(workspace, run_id, document) VALUES (?, ?, ?)', (run['workspace_id'], run['run_id'], json.dumps(event)))
        import logging
        from shared.operational_logging import log_event
        log_event(logging.getLogger(__name__), event_type, status='pending_commit',
                  run_id=run['run_id'], workspace_id=run['workspace_id'], request_id=run.get('request_id'),
                  correlation_id=run['correlation_id'], step_id=details.get('node_id') or details.get('step_id'),
                  invocation_id=details.get('invocation_id'), attempt=details.get('attempt'),
                  parent_invocation_id=details.get('parent_invocation_id'),duration_ms=details.get('duration_ms'),
                  error_code=details.get('error_code'), operation_id=details.get('operation_id') or details.get('action_key'),
                  state_version=run.get('state_version', 0))

    def transition(self, db, run, target):
        if target not in TRANSITIONS[run['status']]:
            raise RuntimeFailure('INVALID_RUN_TRANSITION', 'The requested run transition is not legal.')
        from .timing import transition
        transition(run,target,self.clock())
        run['status'] = target
        if target in {'completed', 'failed', 'blocked', 'cancelled', 'rejected'}:
            run['finished_at'] = self.clock()
        if run.get('adaptive',{}).get('kind')=='workflow-investigation' and target in {'failed','blocked','cancelled','rejected'}:
            run['adaptive']['status']=target
        if target in {'failed','blocked','cancelled','rejected'}:
            from .query_parallel import stop_queries
            stop_queries(db,run)
        if target in {'completed','failed','blocked','cancelled','rejected'}:
            from .recovery import evaluate_run
            workflow = self.store.get(db, run['workspace_id'], run['workflow_id'], run['workflow_version']) or {'nodes': []}
            run['outcome_evaluation'] = evaluate_run(run, workflow, self.clock())
            if graph:=getattr(self.workflows,'account_graph',None):graph.record_execution(db,run,workflow)
        self.event(db, run, 'run.' + target, {'status': target, **({'started_at':run['created_at'],'ended_at':run['finished_at'],
            'duration_ms':max(0,(run['finished_at']-run['created_at'])*1000),'error_code':run.get('error_code')} if 'finished_at' in run and target in {'completed','failed','blocked','cancelled','rejected'} else {})})
        self.save(db, run)

    @staticmethod
    def save(db, run):
        reject_secrets(run)
        version = run.get('state_version', 0)
        candidate = {**run, 'state_version': version + 1}
        changed = db.execute(
            "UPDATE runtime_runs SET document=? WHERE run_id=? AND workspace=? AND COALESCE(CAST(json_extract(document,'$.state_version') AS BIGINT),0)=?",
            (json.dumps(candidate), run['run_id'], run['workspace_id'], version))
        if changed.rowcount != 1:
            raise RuntimeFailure('STALE_RUN_STATE', 'Run state changed; reload before updating.', 409)
        run['state_version'] = version + 1

    def get_run(self, run_id, auth):
        with self.store.transaction(write=False) as db:
            from .history import public_run
            return public_run(self, db, self.load(db, run_id, auth), auth)

    def list_runs(self, auth, limit=100, status=None, **filters):
        from .history import runs
        return runs(self, auth, limit=limit, status=status, **filters)

    def list_approvals(self, auth, pending_only=False, limit=100):
        self.authorize(auth, 'runs.view', {'admin', 'builder', 'viewer', 'approver'})
        workspace = auth['subject']['workspace_id']
        with self.store.transaction(write=False) as db:
            rows = db.execute('SELECT document FROM runtime_runs WHERE workspace=? ORDER BY rowid DESC LIMIT ?', (workspace, min(max(int(limit), 1), 500))).fetchall()
        items = []
        for row in rows:
            run = json.loads(row[0])
            for approval in run.get('approvals', []):
                if not pending_only or approval.get('status') == 'pending':
                    items.append({**approval, 'run_id': run['run_id']})
        return {'items': items, 'total': len(items), 'has_more': False, 'next_cursor': None}

    def events(self, run_id, auth, limit=100, after_sequence=0):
        from .history import events
        return events(self, run_id, auth, limit, after_sequence)

    def monitoring(self, auth, **options):
        from .history import monitoring
        return monitoring(self, auth, **options)

    def export_traces(self, observer_id='default', limit=100):
        """Export committed events. Export failure never permits a side effect.

        Export is at least once on a crash after delivery, with event_id for
        consumer deduplication. No uncommitted run events reach the exporter.
        """
        if self.observer is None:
            return 0
        with self.store.transaction(write=False) as db:
            rows = db.execute('SELECT sequence, document FROM runtime_events WHERE sequence NOT IN (SELECT sequence FROM runtime_trace_exports WHERE observer=?) ORDER BY sequence LIMIT ?', (observer_id, limit)).fetchall()
        exported = 0
        for sequence, document in rows:
            try:
                self.observer.export(json.loads(document))
            except Exception as error:
                self.telemetry_health=dict(state='degraded',last_success=getattr(self,'telemetry_health',{}).get('last_success'),
                    last_error='TELEMETRY_EXPORT_FAILED',exception_type=type(error).__name__,delivery='unconfirmed')
                import logging
                from shared.operational_logging import log_event
                log_event(logging.getLogger(__name__),'telemetry.export.failed',level=logging.WARNING,status='degraded',error_code='TELEMETRY_EXPORT_FAILED',exception_type=type(error).__name__)
                break
            with self.store.transaction() as db:
                db.execute('INSERT OR IGNORE INTO runtime_trace_exports VALUES (?, ?)', (observer_id, sequence))
            exported += 1
        if exported:
            self.telemetry_health=dict(state='ready',last_success=self.clock(),last_error=None,delivery='adapter_acknowledged')
        return exported

    def diagnostics(self, auth):
        """Workspace counts only; identifiers belong in authorized logs/traces."""
        self.authorize(auth,'runs.view',{'admin'})
        workspace=auth['subject']['workspace_id']
        with self.store.transaction(write=False) as db:
            counts={state:count for state,count in db.execute("SELECT json_extract(document,'$.status'),COUNT(*) FROM runtime_runs WHERE workspace=? GROUP BY json_extract(document,'$.status')",(workspace,)).fetchall()}
            stale=db.execute("SELECT COUNT(*) FROM runtime_runs WHERE workspace=? AND json_extract(document,'$.status')='running' AND COALESCE(CAST(json_extract(document,'$.lease_until') AS DOUBLE PRECISION),0)<=?",(workspace,self.clock())).fetchone()[0]
            effects=db.execute("SELECT COUNT(*) FROM runtime_action_effects WHERE workspace=? AND state!='completed'",(workspace,)).fetchone()[0]
            pending=db.execute("SELECT COUNT(*) FROM runtime_events WHERE workspace=? AND sequence NOT IN (SELECT sequence FROM runtime_trace_exports WHERE observer='default')",(workspace,)).fetchone()[0]
            retries=db.execute("SELECT COUNT(*) FROM runtime_events WHERE workspace=? AND json_extract(document,'$.event_type')='node.retry'",(workspace,)).fetchone()[0]
        observer_health=self.observer.diagnostics() if callable(getattr(self.observer,'diagnostics',None)) else {}
        return dict(run_counts=counts,stale_leases=stale,unconfirmed_effects=effects,retry_events=retries,
            persistence_engine='postgresql' if self.store.database is not None else 'sqlite',
            process_metrics_scope='process', database_metrics=dict(getattr(self.store,'metrics',{})),
            telemetry=dict(getattr(self,'telemetry_health',{}),pending_durable_events=pending,**observer_health))
