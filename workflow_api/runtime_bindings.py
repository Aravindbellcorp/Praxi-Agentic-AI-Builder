"""Application-owned callbacks injected into the generic execution runtime.

Only this composition layer resolves API/business dependencies. The runtime
selects fixed callback attributes; persisted data cannot add or replace hooks.
"""
from importlib import import_module
from types import MappingProxyType

_BINDINGS = MappingProxyType({'business_composition__verify_composition': ('workflow_api.business_composition', 'verify_composition'), 'business_preparation__verify_workflow_pin': ('workflow_api.business_preparation', 'verify_workflow_pin'), 'checked_execution__assignments': ('workflow_api.checked_execution', 'assignments'), 'checked_execution__attest': ('workflow_api.checked_execution', 'attest'), 'checked_execution__attested': ('workflow_api.checked_execution', 'attested'), 'checked_execution__record_consent': ('workflow_api.checked_execution', 'record_consent'), 'composition_execution__CompositionGuard': ('workflow_api.composition_execution', 'CompositionGuard'), 'composition_execution__analysis_schema': ('workflow_api.composition_execution', 'analysis_schema'), 'composition_execution__verify_action': ('workflow_api.composition_execution', 'verify_action'), 'execution_actions__action_for': ('workflow_api.execution_actions', 'action_for'), 'execution_actions__check_frozen': ('workflow_api.execution_actions', 'check_frozen'), 'execution_actions__completed': ('workflow_api.execution_actions', 'completed'), 'execution_actions__observed': ('workflow_api.execution_actions', 'observed'), 'execution_actions__params': ('workflow_api.execution_actions', 'params'), 'execution_actions__preflight': ('workflow_api.execution_actions', 'preflight'), 'execution_actions__validate_content': ('workflow_api.execution_actions', 'validate_content'), 'execution_actions__verify': ('workflow_api.execution_actions', 'verify'), 'execution_preferences__snapshot': ('workflow_api.execution_preferences', 'snapshot'), 'investigation_agents__packet': ('workflow_api.investigation_agents', 'packet'), 'readiness__enforce': ('workflow_api.readiness', 'enforce'), 'resource_limits__CapacityDeferred': ('workflow_api.resource_limits', 'CapacityDeferred'), 'resource_limits__ResourceControls': ('workflow_api.resource_limits', 'ResourceControls'), 'service__ApiFailure': ('workflow_api.service', 'ApiFailure'), 'worker_control__LeaseHeartbeat': ('workflow_api.worker_control', 'LeaseHeartbeat'), 'workflow_adaptive__controlled': ('workflow_api.workflow_adaptive', 'controlled'), 'workflow_adaptive__drive': ('workflow_api.workflow_adaptive', 'drive'), 'workflow_adaptive__effective': ('workflow_api.workflow_adaptive', 'effective'), 'workflow_adaptive__initialize': ('workflow_api.workflow_adaptive', 'initialize'), 'workflow_queries__QueryClarification': ('workflow_api.workflow_queries', 'QueryClarification'), 'workflow_queries__QueryPending': ('workflow_api.workflow_queries', 'QueryPending')})


class RuntimeBindings:
    __slots__ = ()

    def __getattr__(self, name):
        try:
            module, attribute = _BINDINGS[name]
        except KeyError:
            raise AttributeError(name) from None
        return getattr(import_module(module), attribute)

    @staticmethod
    def delegation_policy(workflow, master, children):
        from .delegation_policy import policy
        return policy(workflow, master, children)

    @staticmethod
    def requires_automation_check(connector, node):
        return (connector.external_write or getattr(connector, 'durable_query', False)
                or node.get('tool_id') in {'subway_query', 'subway_documents'})

    @staticmethod
    def correctable_query_output(action, error):
        return bool(action and action['capability_id'] in {'data.plan_query', 'subway.plan_query'}
                    and getattr(error, 'invalid_model_output', False))
