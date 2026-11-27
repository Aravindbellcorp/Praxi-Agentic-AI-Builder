"""Shared invocation boundary; owning runtimes retain scheduling and durable leases."""
from copy import deepcopy
import logging
import time
from jsonschema import Draft202012Validator
from registry.contracts import schema
from registry.safety import reject_secrets
from shared.operational_logging import log_context, log_event
from .service import RuntimeFailure, digest

CONTRACT_VERSION = 'execution-invocation-v1'
_CONTRACT = schema('execution')['$defs']
_log = logging.getLogger(__name__)


def adapter_readiness(adapter):
    """Optional server-owned local setup check; never dispatch provider work."""
    check = getattr(adapter, 'adapter_readiness', None)
    if not callable(check):
        return dict(ready=True, error_code=None)
    try:
        health = check()
        if isinstance(health, dict) and type(health.get('ready')) is bool:
            return dict(ready=health['ready'], error_code=None if health['ready'] else 'ADAPTER_DEPENDENCY_UNAVAILABLE')
    except Exception:
        pass
    return dict(ready=False, error_code='ADAPTER_READINESS_FAILED')


def request(*, kind, auth, run_id, step_id, invocation_id, registered_id,
            registered_version, inputs, limits, attempt=1, parent_invocation_id=None,
            operation_id=None, source_lineage=None):
    """Called with server-owned state, never a model-supplied task envelope."""
    return dict(schema_version=CONTRACT_VERSION, kind=kind,
        workspace_id=auth['subject']['workspace_id'], run_id=run_id, step_id=step_id,
        invocation_id=invocation_id, parent_invocation_id=parent_invocation_id,
        attempt=attempt, registered_id=registered_id, registered_version=str(registered_version),
        input_ref=run_id+':'+invocation_id+':input', input_digest=digest(inputs),
        authority_context=dict(subject_id=auth['subject']['subject_id'],
            permissions=sorted(auth.get('permissions', [])), scopes=sorted(auth.get('scopes', []))),
        limits=deepcopy(limits), operation_id=operation_id or digest([run_id,step_id,registered_id]),
        source_lineage=deepcopy(source_lineage or {}))


class InvocationExecutor:
    kind = None

    @classmethod
    def execute(cls, envelope, inputs, invoke, *, authorize, input_schema,
                output_schema, persist, select_output=lambda value: value):
        if (envelope.get('kind') != cls.kind or
                list(Draft202012Validator(_CONTRACT['request']).iter_errors(envelope))):
            raise RuntimeFailure('INVOCATION_CONTRACT_INVALID', 'The runtime invocation contract is invalid.')
        if digest(inputs) != envelope['input_digest']:
            raise RuntimeFailure('INVOCATION_PAYLOAD_CONFLICT', 'Invocation input integrity failed.')
        prefix = 'CONNECTOR' if cls.kind == 'tool' else 'AGENT'
        if list(Draft202012Validator(input_schema).iter_errors(inputs)):
            raise RuntimeFailure(prefix+'_INPUT_INVALID', 'Invocation input failed its registered schema.')
        reject_secrets(inputs)
        context = {k: envelope[k] for k in ('workspace_id','run_id','step_id','invocation_id',
                    'parent_invocation_id','attempt','operation_id')}
        with log_context(**context):
            started = time.monotonic()
            log_event(_log, 'execution.contract.validated', status='ready', component=cls.kind)
            authorize()
            persist('started', envelope)
            result = {k: deepcopy(envelope[k]) for k in ('schema_version','workspace_id','run_id',
                      'step_id','invocation_id','parent_invocation_id','attempt','operation_id','source_lineage')}
            result['source_lineage']['execution_timing'] = {'started_at': time.time()}
            def finish_timing():
                result['source_lineage']['execution_timing'].update(ended_at=time.time(),duration_ms=round((time.monotonic()-started)*1000,3))
            try:
                # A committed intent is not continuing execution authority.
                authorize()
                log_event(_log, 'execution.dispatch.started', status='running', component=cls.kind)
                value = invoke()
                authorize()
                output = select_output(value)
                if list(Draft202012Validator(output_schema).iter_errors(output)):
                    raise RuntimeFailure(prefix+'_OUTPUT_INVALID', 'Invocation output failed its registered schema.')
                reject_secrets(output)
                if isinstance(output, dict):
                    references = output.get('sources', [])
                    if isinstance(references, list):
                        result['source_lineage']['observed_sources'] = [
                            {key:item[key] for key in ('dataset_id','source_id','connection_id',
                             'metadata_revision','generation','read_at','version_id','knowledge_sha256') if key in item}
                            for item in references if isinstance(item,dict)]
                result.update(status='completed', output_ref=envelope['run_id']+':'+envelope['invocation_id']+':output',
                              output_digest=digest(output), error=None)
                finish_timing()
                Draft202012Validator(_CONTRACT['result']).validate(result)
                persist('result', result)
                log_event(_log, 'execution.result.validated', status='completed', component=cls.kind,
                          duration_ms=round((time.monotonic()-started)*1000,3))
                return value
            except Exception as error:
                code = getattr(error, 'code', 'INVOCATION_FAILED')
                # Durable query polling is a wait, not a successful/failed observation.
                waiting = type(error).__name__ == 'QueryPending'
                if waiting:code = 'QUERY_PENDING'
                from .retry_policy import eligible
                read_only=envelope.get('source_lineage',{}).get('external_write') is False
                result.update(status='waiting' if waiting else 'failed', output_ref=None,
                              output_digest=None, error=dict(code=code, retryable=eligible(code,retry_safe=read_only)))
                finish_timing()
                Draft202012Validator(_CONTRACT['result']).validate(result)
                persist('result', result)
                log_event(_log, 'execution.result.waiting' if waiting else 'execution.result.failed',
                          status=result['status'], error_code=code, component=cls.kind,
                          level=logging.INFO if waiting else logging.ERROR,
                          duration_ms=round((time.monotonic()-started)*1000,3))
                raise


class AgentExecutor(InvocationExecutor):
    kind = 'agent'


class ToolExecutor(InvocationExecutor):
    kind = 'tool'

    @staticmethod
    def prepare(runner, run, workflow, grants, node, auth):
        return _prepare_tool(runner, run, workflow, grants, node, auth)

    @staticmethod
    def adapters(runner, auth):
        from registry.operations import EXTERNAL
        response = runner.runtime.workflows.registry.list_tools(auth)
        if response['status'] != 200:
            raise RuntimeFailure('TOOL_METADATA_REQUIRED', 'Authorized tool metadata is required.', 403)
        items = []
        for record in response['data'].get('items', []):
            definition = record['definition']
            adapter = runner.connectors.get(record['tool_id'])
            enabled = definition['availability'] == 'enabled'
            compatible = (adapter is not None and callable(getattr(adapter, 'invoke', None))
                          and callable(getattr(adapter, 'reservation', None))
                          and type(getattr(adapter, 'external_write', None)) is bool)
            operation = EXTERNAL.get(definition['capability'])
            scoped = callable(getattr(adapter, 'external_write_for_workflow', None))
            health = adapter_readiness(adapter)
            if compatible and operation and not scoped and (operation[1] != 'read') != adapter.external_write:
                compatible = False
            ready = enabled and compatible and health['ready']
            error_code = ('TOOL_NOT_ENABLED' if not enabled else
                          ('ADAPTER_INCOMPATIBLE' if adapter is not None else 'CONNECTOR_NOT_CONFIGURED') if not compatible else
                          health['error_code'])
            items.append(dict(tool_id=record['tool_id'], version=record['version'],
                status='ready' if ready else 'disabled', error_code=error_code,
                external_write=getattr(adapter, 'external_write', None) if compatible and not scoped else None,
                effect_classification='workflow-scoped' if scoped else 'static'))
        return items


def validate_registration(config):
    seen = set()
    for item in config.get('tools', []):
        definition = item['definition']
        key = definition['tool_id']
        if key in seen:
            raise RuntimeFailure('DUPLICATE_TOOL_REGISTRATION', 'Tool identifiers must be unique during startup.')
        seen.add(key)


def _prepare_tool(self, run, workflow, grants, node, auth):
    runtime = self.runtime
    if node['tool_id'] in runtime.governance.effective(run)['restricted_tools']:
        raise RuntimeFailure('TOOL_RESTRICTED', 'This tool is restricted by workspace policy.', 403)
    eligible = [g for g in grants if g['tool_id'] == node['tool_id'] and (not node.get('agent_id') or g['agent_id'] == node['agent_id'])]
    if len(eligible) != 1:
        raise RuntimeFailure('TOOL_ISOLATION_DENIED', 'Tool execution requires one exact authorized agent binding.', 403)
    grant = eligible[0]
    if grant['authorization_state']!='authorized':
        raise RuntimeFailure('APPROVAL_REQUIRED','The exact tool assignment has not been authorized.',403)
    agent = next(a for a in workflow['agents'] if a['agent_id'] == grant['agent_id'])
    if grant['tool_id'] not in agent['allowed_tool_ids']:
        raise RuntimeFailure('TOOL_ISOLATION_DENIED', 'The tool is not assigned to this agent.', 403)
    if any(required not in {a['approval_gate_id'] for a in workflow['approval_gates']} for required in agent['approval_requirements']):
        raise RuntimeFailure('APPROVAL_REQUIRED', 'Agent approval requirements are not represented by gates.', 403)
    passed = {a['gate_id'] for a in run.get('approval_evidence', [])}
    if set(agent['approval_requirements']) - passed:
        raise RuntimeFailure('APPROVAL_REQUIRED', 'The assigned agent requires an approved gate.', 403)
    connector = self.connectors.get(grant['tool_id'])
    if connector is None:
        raise RuntimeFailure('CONNECTOR_NOT_CONFIGURED', 'No authorized connector adapter is configured.', 503)
    bind_context = getattr(connector, 'bind_context', None)
    if callable(bind_context):
        connector = bind_context(workflow, run, auth, node)
    bind_workflow = getattr(connector, 'bind_workflow', None)
    if callable(bind_workflow):
        connector = bind_workflow(workflow)
    bind_run = getattr(connector, 'bind_run', None)
    if callable(bind_run):
        connector = bind_run(workflow, run)
    if binder := getattr(runtime.workflows, 'bind_google_connector', None):
        connector = binder(connector, workflow, run, auth, grant)
    direct = grant['tool_id'] in self.direct_write_tools and grant.get('approval_required') is False
    expected_action = run.get('approval_context', {}).get('action_digest')
    context = run.get('approval_context', {})
    same_action = not context.get('policy_review') or context.get('node_id') == node['node_id']
    if connector.external_write and same_action and expected_action and expected_action != self.action_digest(node, run, workflow):
        raise RuntimeFailure('APPROVAL_ACTION_MISMATCH', 'The approved external action no longer matches the requested action.', 403)
    discovery_auth = {k: v for k, v in auth.items() if k not in
                      {'_registry_assignment_subject', '_registry_approval_auth'}}
    discovery = runtime.workflows.registry.list_tools(discovery_auth)
    tools = discovery['data'].get('items', []) if discovery['status'] == 200 else []
    record = next((t for t in tools if t['tool_id'] == grant['tool_id'] and t['version'] == grant['tool_version']), None)
    if record is None:
        raise RuntimeFailure('TOOL_METADATA_REQUIRED', 'Current authorized tool metadata is required.', 403)
    from registry.operations import EXTERNAL
    operation = EXTERNAL.get(record['definition']['capability'])
    if operation and (operation[1] != 'read') != connector.external_write:
        raise RuntimeFailure('ADAPTER_EFFECT_MISMATCH', 'Adapter effects do not match the registered operation.', 503)
    # The Registry bounds the adapter's configured transport timeout. The
    # guarded invocation separately enforces the *remaining* run/agent time;
    # elapsed setup must not make equal configured limits incompatible.
    if getattr(connector, 'timeout', float('inf')) > record['definition']['timeout_seconds']:
        raise RuntimeFailure('TOOL_TIMEOUT_EXCEEDED', 'The connector timeout exceeds its accepted policy.', 403)
    params = self.freeze_inputs(node, run, workflow,now=self.runtime.clock())
    if list(Draft202012Validator(grant['input_schema']).iter_errors(params)):
        raise RuntimeFailure('CONNECTOR_INPUT_INVALID', 'Connector inputs do not meet the assignment schema.', 400)
    runtime.governance.check_tool(run, workflow, node, connector, record['definition'], params)
    if connector.external_write and (not workflow['execution_policy'].get('allow_external_writes') or (not passed and not direct)):
        raise RuntimeFailure('APPROVAL_REQUIRED', 'External writes require workflow policy and run approval.', 403)
    automation=getattr(runtime.workflows,'automation',None)
    if automation and run.get('automation_reference') and runtime.workflows.runtime_hooks.requires_automation_check(connector, node):
        with runtime.store.transaction(write=False) as db:automation.check_action(db,auth,run,workflow,node,params)
    if workflow.get('metadata',{}).get('connected_action_plan'):
        preflight = self.runtime.workflows.runtime_hooks.execution_actions__preflight
        preflight(connector,params)
    reservation = connector.reservation(grant)
    reservation['tool_calls'] = max(1, reservation.get('tool_calls', 0))
    reservation['estimated_cost_usd'] = max(record['definition']['estimated_cost']['per_call'], reservation.get('estimated_cost_usd', 0))
    return connector, grant, agent, params, reservation

