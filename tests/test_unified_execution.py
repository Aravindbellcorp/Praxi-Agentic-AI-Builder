"""Common boundaries with deterministic providers and existing runtime fixtures."""
from copy import deepcopy
import pytest
from runtime.executors import AgentExecutor, ToolExecutor, request, validate_registration
from runtime.service import RuntimeFailure
from tests.test_execution_controls import tool_context


@pytest.mark.parametrize('executor', [AgentExecutor, ToolExecutor])
def test_contract_validation_authority_and_output(executor):
    auth={'subject':{'workspace_id':'workspace-a','subject_id':'owner'},'permissions':['data.read'],'scopes':[]}
    inputs={'value':1};records=[];calls=[];allowed=[True]
    envelope=request(kind=executor.kind,auth=auth,run_id='run-test',step_id='read',invocation_id='inv-1',
        registered_id='registered-reader',registered_version='1',inputs=inputs,limits={'timeout_seconds':1})
    contract={'type':'object','required':['value'],'properties':{'value':{'type':'integer'}},'additionalProperties':False}
    def authorize():
        if not allowed[0]:raise RuntimeFailure('OPERATION_NOT_AUTHORIZED','Revoked.',403)
    def call():calls.append(True);return {'value':2}
    def execute(**changes):
        return executor.execute(envelope,inputs,call,authorize=authorize,input_schema=contract,
            output_schema=contract,persist=lambda stage,doc:records.append((stage,deepcopy(doc))),**changes)
    assert execute()=={'value':2}
    assert records[-1][1]['status']=='completed'
    assert records[0][1]['authority_context']['subject_id']=='owner'
    allowed[0]=False
    with pytest.raises(RuntimeFailure):execute()
    assert len(calls)==1
    allowed[0]=True;inputs['value']='invalid'
    with pytest.raises(RuntimeFailure):execute()
    assert len(calls)==1


def test_graph_persists_shared_tool_contract_and_exact_input(tool_context):
    c=tool_context;rid=c.queue();pending=c.graph.advance(rid,c.auth)
    c.graph.decide(c.decision(pending,'approved'),c.approver())
    assert c.graph.advance(rid,c.auth)['status']=='completed'
    with c.store.transaction(write=False) as db:run=c.runtime.load(db,rid,c.auth)
    entries=[e for e in run['execution_contracts'].values() if e['request']['kind']=='tool']
    assert len(entries)==1
    item=entries[0]
    assert item['request']['registered_id']=='smtp_send_email'
    assert item['request']['input_digest']==run['frozen_inputs']['send_email']['payload_digest']
    assert item['result']['status']=='completed' and item['result']['output_digest']


def test_duplicate_registration_rejected():
    config={'tools':[{'definition':{'tool_id':'same'}},{'definition':{'tool_id':'same'}}]}
    with pytest.raises(RuntimeFailure) as error:validate_registration(config)
    assert error.value.code=='DUPLICATE_TOOL_REGISTRATION'


def test_declared_tool_mapping_type_mismatch_is_rejected():
    from planner.validation import validate_output_mappings
    from planner.errors import PlannerFailure
    workflow={'agents':[], 'nodes':[
        {'node_id':'source','kind':'tool','tool_id':'reader'},
        {'node_id':'target','kind':'tool','tool_id':'consumer',
         'configuration':{'input_mapping':{'value':'outputs.source.value'}}}]}
    outputs={'reader':{'type':'object','properties':{'value':{'type':'string'}}}}
    inputs={'consumer':{'type':'object','properties':{'value':{'type':'integer'}}}}
    with pytest.raises(PlannerFailure) as error:validate_output_mappings(workflow,outputs,inputs)
    assert error.value.code=='OUTPUT_MAPPING_TYPE_MISMATCH'


def test_workflow_scoped_adapter_discovery_does_not_misclassify_unbound_writes():
    from types import SimpleNamespace
    from workflow_api.procurement import ScopedConnector
    from connector_extension.mail import MailConnector
    from connector_extension.catalog import CATALOG
    definition=deepcopy(CATALOG['extension_mail_send'])
    definition['availability']='enabled';definition['approval_required']=False
    connector=ScopedConnector(MailConnector(definition,None),None)
    registry=SimpleNamespace(list_tools=lambda auth:{'status':200,'data':{'items':[
        {'tool_id':definition['tool_id'],'version':1,'definition':definition}]}})
    runner=SimpleNamespace(runtime=SimpleNamespace(workflows=SimpleNamespace(registry=registry)),
        connectors={definition['tool_id']:connector})
    status=ToolExecutor.adapters(runner,{})[0]
    assert status['status']=='ready' and status['effect_classification']=='workflow-scoped'
    assert status['external_write'] is None
    bound=connector.bind_workflow({'workflow_id':'saved','version':1,'metadata':{'workspace_id':'owner'}})
    assert bound.external_write is True and bound.definition['approval_required'] is True
