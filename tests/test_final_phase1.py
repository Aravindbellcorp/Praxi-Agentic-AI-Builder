"""Focused final stabilization checks; disposable stores and no providers."""
from contextlib import contextmanager
from copy import deepcopy
import sqlite3
from types import SimpleNamespace
import pytest
from workflow_api.storage import WorkflowStore, configured_store
from workflow_api.investigation_jobs import InvestigationJobs
from runtime.graph import GraphRunner
from runtime.service import RuntimeFailure, digest
from runtime.recovery import evaluate_run


def test_live_database_requires_explicit_existing_approved_schema(tmp_path):
    path=tmp_path/'live.sqlite'
    env={'BUILDER_DATABASE_REQUIRE_EXISTING':'1','BUILDER_DATABASE_EXPECTED_PATH':str(path)}
    with pytest.raises(ValueError):configured_store(None,env,path)
    with pytest.raises(ValueError):configured_store(str(path),env,path)
    assert not path.exists()
    WorkflowStore(path)
    with pytest.raises(ValueError):configured_store(str(path),env,path)
    with sqlite3.connect(path) as db:db.execute('CREATE TABLE runtime_runs (document TEXT)')
    backend=configured_store(str(path),env,path);worker=configured_store(str(path),env,path)
    assert backend.path==worker.path==str(path)
    with pytest.raises(ValueError):configured_store(str(tmp_path/'other.sqlite'),env,path)
    path.unlink()
    with pytest.raises(sqlite3.OperationalError):
        with backend.transaction():pytest.fail('Missing approved database cannot be recreated')
    assert not path.exists()


def test_idle_investigation_poll_is_readonly_and_recovers_current_health(tmp_path):
    store=WorkflowStore(tmp_path/'jobs.sqlite');worker=InvestigationJobs(SimpleNamespace(store=store),lambda w,o:None)
    exc=RuntimeError('private provider response must never be logged')
    worker._failure(exc);historical=deepcopy(worker.health['last_failure'])
    original=store.transaction;writes=[]
    @contextmanager
    def transaction(*,write=True):
        if write:writes.append(True)
        with original(write=write) as db:yield db
    store.transaction=transaction
    assert worker.poll() is False and writes==[]
    assert worker.health['state']=='idle' and worker.health['last_error'] is None
    assert worker.health['last_failure']==historical
    assert 'private' not in str(historical)


def test_worker_poll_failure_diagnostics_and_persistent_health(tmp_path,monkeypatch):
    store=WorkflowStore(tmp_path/'jobs.sqlite');worker=InvestigationJobs(SimpleNamespace(store=store),lambda w,o:None)
    def fail():raise ValueError('secret source contents')
    monkeypatch.setattr(worker,'tick',fail)
    for _ in range(3):assert worker.poll() is False
    assert worker.health['state']=='unavailable'
    detail=worker.health['last_failure']
    assert detail['exception_type']=='ValueError' and detail['function_name']=='fail' and detail['failure_timestamp']
    busy=sqlite3.OperationalError('locked');busy.code='DATABASE_BUSY';busy.retryable=True
    worker._failure(busy)
    assert worker.health['state']=='deferred' and worker.health['last_failure']['retryable'] is True


def result_run():
    value={'value':1}
    return dict(run_id='run-a',workspace_id='tenant-a',result_reference_version=1,
        inputs={},outputs={'producer':value},node_states={'producer':'completed'},node_invocations={'producer':'inv-a'},
        output_references={'producer':dict(workspace_id='tenant-a',run_id='run-a',step_id='producer',invocation_id='inv-a',schema_version='execution-invocation-v1',output_digest=digest(value))})


@pytest.mark.parametrize('change',['skipped','failed','missing','mutated','tenant','invocation'])
def test_invalid_result_reference_stops_before_dispatch(change):
    run=result_run();node={'node_id':'consumer','configuration':{'input_mapping':{'value':'outputs.producer.value'}}}
    assert GraphRunner.params(node,run)=={'value':1}
    if change in ('skipped','failed'):run['node_states']['producer']=change
    elif change=='missing':run['output_references'].clear()
    elif change=='mutated':run['outputs']['producer']['value']=2
    elif change=='tenant':run['output_references']['producer']['workspace_id']='tenant-b'
    else:run['output_references']['producer']['invocation_id']='fabricated'
    with pytest.raises(RuntimeFailure):GraphRunner.params(node,run)


def test_evidence_and_business_outcome_remain_separate():
    run=dict(status='completed',node_states={},created_at=0,task_checkpoints={'one':{'result':{'coverage':{'conclusion_ready':False}}}})
    workflow={'description':'read-only report','nodes':[]}
    result=evaluate_run(run,workflow,1)
    assert result['execution_status']=='completed' and result['achieved_outcome']=='partial'
    assert result['evidence_validity'] is False and result['business_outcome']=='not_verified'
    assert result['business_rule_validity']=='not_evaluated'
    assessment=dict(assessment_id='assessment',coverage={'population_assessment_complete':True},report={
        'evidence_hashes':{'dataset':'hash'},'results':[dict(rule_id='approved-rule',record_sha256='digest',missing_facts=['source date'])],
        'readiness':{'missing_rules':['required-rule']}})
    run['task_checkpoints']['one']['result']=assessment
    result=evaluate_run(run,workflow,1)
    assert result['evidence_validity'] is True and result['business_rule_validity']=='evaluated_with_gaps'
    assert result['business_outcome']=='qualified' and result['achieved_outcome']=='partial'
    assessment['coverage']['population_assessment_complete']=False
    assert evaluate_run(run,workflow,1)['evidence_validity'] is False


def test_static_dependency_requires_existing_preceding_producer():
    from planner.validation import validate_output_mappings
    from planner.errors import PlannerFailure
    workflow={'agents':[], 'edges':[], 'nodes':[
        {'node_id':'producer','kind':'tool','tool_id':'read'},
        {'node_id':'consumer','kind':'tool','tool_id':'use','configuration':{'input_mapping':{'value':'outputs.producer.value'}}}]}
    outputs={'read':{'type':'object','properties':{'value':{'type':'integer'}}}}
    with pytest.raises(PlannerFailure) as failure:validate_output_mappings(workflow,outputs)
    assert failure.value.code=='OUTPUT_DEPENDENCY_ORDER_INVALID'
    workflow['edges']=[{'source':'producer','target':'consumer'}]
    validate_output_mappings(workflow,outputs)
    workflow['nodes'][1]['configuration']['input_mapping']['value']='outputs.missing.value'
    with pytest.raises(PlannerFailure) as failure:validate_output_mappings(workflow,outputs)
    assert failure.value.code=='OUTPUT_PRODUCER_NOT_FOUND'


@pytest.mark.parametrize('nested',[False,True])
@pytest.mark.parametrize('fault',[None,'digest','tenant','partial','failed','unreceipted','checkpoint'])
def test_connected_query_evidence_requires_complete_scoped_receipt(nested,fault):
    value=dict(query_id='query-1',scope={'workspace_id':'tenant-a','owner_id':'owner'},
               coverage=dict(complete_scan=True,aggregate_complete=True,has_more=False,returned_rows=1,total_result_rows=1))
    source=dict(sources=[{'dataset_id':'authorized-dataset'}],rows=[{'count':2}])
    if nested:value['result']=source
    else:value.update(source)
    if fault=='tenant':value['scope']['workspace_id']='tenant-b'
    if fault=='partial':value['coverage']['has_more']=True
    run=dict(run_id='run-a',workspace_id='tenant-a',subject_id='owner',created_at=0,status='completed',
             outputs={'read':value},node_states={'read':'failed' if fault=='failed' else 'completed'},
             output_references={'read':dict(workspace_id='tenant-a',run_id='run-a',step_id='read',invocation_id='inv-a',output_digest=digest(value))},
             execution_contracts={'inv-a':dict(request={'kind':'tool'},result=dict(status='completed',workspace_id='tenant-a',run_id='run-a',step_id='read',output_digest=digest(value)))})
    run['task_checkpoints']={'read':{'result':{**deepcopy(value),'state':'completed'}}}
    if fault=='checkpoint':
        checkpoint=run['task_checkpoints']['read']['result']
        (checkpoint['result'] if nested else checkpoint)['rows'][0]['count']=99
    if fault=='digest':run['output_references']['read']['output_digest']='changed'
    if fault=='unreceipted':run['execution_contracts'].clear()
    result=evaluate_run(run,{'description':'Authorized grouped query','nodes':[{'node_id':'read','kind':'tool'}]},1)
    assert result['evidence_validity'] is (fault is None)
    assert result['business_outcome']==('supported' if fault is None else 'not_verified')
    assert result['business_rule_validity']=='not_evaluated'
