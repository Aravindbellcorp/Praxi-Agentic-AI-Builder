"""Cached assignments refresh through authorization, never through copied grants."""
from copy import deepcopy
import time

import pytest

from registry import RegistryService
from tests.test_registry import agent, auth, policy, sheets
from workflow_api.registry_adapter import RegistryAdapter


def context(approval=False):
    service = RegistryService(policy())
    actor = auth(roles=['admin', 'approver'])
    tool = sheets()
    tool['approval_required'] = approval
    assert service.register_tool(tool, actor, 'cred_google_sheets')['status'] == 200
    definition = agent()
    record = service.register_agent(definition, actor)['data']['agent']
    binding = dict(workflow_id='workflow_one', workflow_version=1, agent_id=definition['agent_id'],
                   capability=tool['capability'], tool_id=tool['tool_id'],
                   input_schema=tool['input_schema'], output_schema=tool['output_schema'])
    adapter = RegistryAdapter(service, {definition['agent_id']: record}, [binding])
    ref = {k: deepcopy(v) for k, v in definition.items() if k not in ('name', 'retry_policy', 'guardrails')}
    workflow = dict(workflow_id='workflow_one', version=1, agents=[ref],
                    tools=[dict(tool_id=tool['tool_id'], capability=tool['capability'])], metadata={})
    return service, actor, tool, adapter, workflow


def test_same_agent_reregistration_refreshes_exact_binding():
    service, actor, tool, adapter, workflow = context()
    assert adapter.review(workflow, actor)['ready']
    original = adapter.execution_assignments(workflow, actor)[0]
    record = service.register_agent(agent(), actor)['data']['agent']
    adapter.agents[record['definition']['agent_id']] = record
    assert adapter.review(workflow, actor)['ready']
    current = adapter.execution_assignments(workflow, actor)[0]
    assert current['authorization_reference'] != original['authorization_reference']
    assert current['agent_version'] == record['version']
    assert current['tool_id'] == original['tool_id']


@pytest.mark.parametrize('change,reason', [('disabled', 'TOOL_UNAVAILABLE'),
                                         ('schema', 'SCHEMA_INCOMPATIBLE'),
                                         ('scope', 'MISSING_SCOPE'),
                                         ('policy', 'PROVIDER_NOT_AUTHORIZED')])
def test_refresh_preserves_current_restrictions(change, reason):
    service, actor, tool, adapter, workflow = context()
    assert adapter.review(workflow, actor)['ready']
    if change == 'policy':
        updated = service.trusted_policy_snapshot(actor)
        updated.version += 1
        updated.approved_providers.clear()
        assert service.update_policy(updated, actor)['status'] == 200
    else:
        if change == 'disabled': tool['availability'] = 'disabled'
        if change == 'schema': tool['input_schema'] = {'type': 'string'}
        assert service.register_tool(tool, actor, 'cred_google_sheets')['status'] == 200
        if change == 'scope': actor['scopes'] = []
    review = adapter.review(workflow, actor)
    assert not review['ready']
    assert reason in review['reason_codes']
    assert not adapter._grants


def test_new_revision_needs_its_own_approval():
    service, actor, tool, adapter, workflow = context(approval=True)
    assert not adapter.review(workflow, actor)['ready']
    pending = next(iter(adapter._pending_grants.values()))
    evidence = {pending['approval_fingerprint']: dict(reference='approval_original',
                expires_at=time.time()+60, approver=actor)}
    assert service.update_approval_evidence(evidence, actor)['status'] == 200
    assert adapter.review(workflow, actor)['ready']
    original = adapter.execution_assignments(workflow, actor)[0]
    assert service.register_tool(tool, actor, 'cred_google_sheets')['status'] == 200
    review = adapter.review(workflow, actor)
    assert not review['ready']
    assert review['items'][0]['authorization_state'] == 'pending_approval'
    assert 'APPROVAL_REQUIRED' in review['reason_codes']
    current = next(iter(adapter._pending_grants.values()))
    assert current['approval_fingerprint'] != original['approval_fingerprint']
    assert current['approval_reference'] is None
    assert not adapter._grants
