"""Phase 1 invariants with isolated stores and controlled providers only."""
from copy import deepcopy
import json
import logging
from pathlib import Path
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from runtime import RuntimeFailure
from runtime.graph import GraphRunner
from runtime.worker import RuntimeWorker
from shared.operational_logging import configure_logging, log_context, log_event
from tests.test_execution_controls import context, tool_context


def test_worker_dispatch_exception_is_visible_and_recovers(context, monkeypatch, caplog):
    run = context.runtime.create_run(context.request(), context.auth)
    original = context.graph.advance
    def broken(*args):
        raise RuntimeError('password=synthetic-private-value')
    monkeypatch.setattr(context.graph, 'advance', broken)
    worker = RuntimeWorker(context.graph, lambda *_: context.auth)
    with caplog.at_level(logging.INFO):
        assert worker.drain() == []
    assert worker.health['state'] == 'degraded'
    assert worker.health['failed'] == 1 and worker.health['advanced'] == 0
    assert worker.health['last_error'] == 'RUNTIME_DISPATCH_FAILED'
    from workflow_api.worker_control import WorkerSupervisor, health
    supervisor=WorkerSupervisor(context.store,[worker])
    assert supervisor.acquire()
    component=next(c for c in health(context.store,context.auth['subject']['workspace_id'])['components'] if c['name']=='RuntimeWorker')
    assert component['state']=='degraded' and component['failed']==1
    supervisor.release()
    records = [r for r in caplog.records if getattr(r, 'event', '') == 'worker.dispatch.failed']
    assert records and records[-1].run_id == run['run_id']
    assert 'synthetic-private-value' not in caplog.text
    monkeypatch.setattr(context.graph, 'advance', original)
    worker.drain()
    assert worker.health['state'] == 'ready'


def test_frozen_approved_payload_is_dispatched_without_reresolving(tool_context, monkeypatch):
    c = tool_context
    from runtime import action_plans
    calls = []
    original = action_plans.params
    def changing(workflow, node, run, *, now=None):
        if node['node_id'] == 'send_email':
            calls.append(now)
            return dict(to='approved@example.com', subject='Prepared '+str(len(calls)), body='Offline only')
        return original(workflow, node, run, now=now)
    monkeypatch.setattr(action_plans, 'params', changing)
    dispatched=[]
    invoke=c.connector.invoke
    c.connector.invoke=lambda grant, params, ref: (dispatched.append(deepcopy(params)), invoke(grant,params,ref))[1]
    run_id=c.queue();paused=c.graph.advance(run_id,c.auth)
    with c.store.transaction(write=False) as db:
        saved=c.runtime.load(db,run_id,c.auth)
        payload=deepcopy(saved['frozen_inputs']['send_email']['payload'])
    assert payload['subject']=='Prepared 1'
    c.graph.decide(c.decision(paused,'approved'),c.approver())
    assert c.graph.advance(run_id,c.auth)['status']=='completed'
    assert dispatched==[payload] and len(calls)==1


def test_frozen_input_survives_clock_and_retry_and_detects_corruption():
    run=dict(inputs={'value': 1}, outputs={})
    node=dict(node_id='read',configuration={'input':{'value':1}})
    assert GraphRunner.freeze_inputs(node,run,now=1)=={'value':1}
    node['configuration']['input']['value']=2
    assert GraphRunner.freeze_inputs(node,run,now=999)=={'value':1}
    run['frozen_inputs']['read']['payload']['value']=3
    with pytest.raises(RuntimeFailure, match='integrity'):
        GraphRunner.params(node,run)


def prepare_effect(c):
    run_id=c.queue();paused=c.graph.advance(run_id,c.auth)
    c.graph.decide(c.decision(paused,'approved'),c.approver())
    assert c.graph.advance(run_id,c.auth)['status']=='completed'
    with c.store.transaction() as db:
        run=c.runtime.load(db,run_id,c.auth)
        run.update(status='running',worker='test-owner',lease_until=c.runtime.clock()+60)
        c.runtime.save(db,run)
    node=next(n for n in c.workflow['nodes'] if n['node_id']=='send_email')
    with c.store.transaction(write=False) as db:
        run=c.runtime.load(db,run_id,c.auth)
        workflow,grants=c.runtime.execution_revision(db,run,c.auth)
    return run_id,node,workflow,next(g for g in grants if g['tool_id']==node['tool_id'])


def test_frozen_connected_inputs_reject_changed_dependency():
    workflow = {'metadata': {'connected_action_plan': {'actions': [
        {'action_id': 'send', 'depends_on': ['report']}]}}}
    node = {'node_id': 'send', 'configuration': {'input': {'body': 'Approved'}}}
    run = {'inputs': {}, 'outputs': {'report': {'body': 'Approved'}},
           'action_instances': {'report': {'output': {'body': 'Approved'}}}}
    # Exercise the integrity boundary independently of connected binding generation.
    from runtime.service import digest
    run['frozen_inputs'] = {'send': {'payload': {'body': 'Approved'},
        'payload_digest': digest({'body': 'Approved'}),
        'dependency_digest': GraphRunner.dependency_digest(node, run, workflow)}}
    run['outputs']['report']['body'] = 'Changed'
    with pytest.raises(RuntimeFailure, match='dependency integrity'):
        GraphRunner.params(node, run, workflow)


def test_same_operation_reuses_receipt_and_payload_conflict_is_denied(tool_context):
    c=tool_context;run_id,node,workflow,grant=prepare_effect(c)
    def forbidden():raise AssertionError('Completed effect must never replay')
    def invoke():
        return c.runtime.invoke_guarded(run_id,c.auth,'test-owner',forbidden,kind='tool',adapter=c.connector,
            reference=run_id+':send_email',tool_node=node,effect_schema=grant['output_schema'])
    assert invoke()=={'message_id':'offline_message'}
    with c.store.transaction() as db:
        run=c.runtime.load(db,run_id,c.auth)
        run['frozen_inputs'].pop('send_email')
        c.runtime.save(db,run)
    changed=deepcopy(node);changed['configuration']['input']['subject']='Different payload'
    with pytest.raises(RuntimeFailure) as error:
        c.runtime.invoke_guarded(run_id,c.auth,'test-owner',forbidden,kind='tool',adapter=c.connector,
            reference=run_id+':send_email',tool_node=changed,effect_schema=grant['output_schema'])
    assert error.value.code=='INVOCATION_PAYLOAD_CONFLICT'
    assert len(c.invocations)==1


def test_unknown_effect_is_not_replayed(tool_context):
    c=tool_context;run_id,node,workflow,grant=prepare_effect(c)
    with c.store.transaction() as db:
        db.execute("UPDATE runtime_action_effects SET state='submitted' WHERE run_id=?",(run_id,))
    with pytest.raises(RuntimeFailure) as error:
        c.runtime.invoke_guarded(run_id,c.auth,'test-owner',lambda: pytest.fail('uncertain replay'),kind='tool',
            adapter=c.connector,reference=run_id+':send_email',tool_node=node,effect_schema=grant['output_schema'])
    assert error.value.code=='ACTION_OUTCOME_UNKNOWN'


def test_stale_save_rejects_state_and_rolls_back_event(context):
    c=context;run_id=c.runtime.create_run(c.request(),c.auth)['run_id']
    with c.store.transaction(write=False) as db:
        first=c.runtime.load(db,run_id,c.auth);stale=deepcopy(first)
    with c.store.transaction() as db:
        first['marker']='first';c.runtime.save(db,first)
    with pytest.raises(RuntimeFailure) as error:
        with c.store.transaction() as db:
            c.runtime.event(db,stale,'test.stale',{})
            stale['marker']='stale';c.runtime.save(db,stale)
    assert error.value.code=='STALE_RUN_STATE'
    with c.store.transaction(write=False) as db:
        assert c.runtime.load(db,run_id,c.auth)['marker']=='first'
    assert all(e['event_type']!='test.stale' for e in c.runtime.events(run_id,c.auth)['items'])


def assert_concurrent_save(c):
    run_id=c.runtime.create_run(c.request(),c.auth)['run_id']
    barrier=Barrier(2)
    def write(index):
        with c.store.transaction(write=False) as db:run=c.runtime.load(db,run_id,c.auth)
        barrier.wait(timeout=5)
        try:
            with c.store.transaction() as db:
                run['marker']=index;c.runtime.save(db,run)
            return 'saved'
        except RuntimeFailure as e:return e.code
    with ThreadPoolExecutor(max_workers=2) as pool:out=list(pool.map(write,[1,2]))
    assert sorted(out)==['STALE_RUN_STATE','saved']


def test_concurrent_snapshots_have_only_one_winner(context):
    assert_concurrent_save(context)


def test_logging_correlates_and_redacts_without_raw_payloads(tmp_path):
    path=configure_logging({'BUILDER_LOG_DIR':str(tmp_path),'BUILDER_LOG_MAX_BYTES':'2048','BUILDER_LOG_BACKUPS':'2'})
    logger=logging.getLogger('runtime.test')
    with log_context(request_id='req-safe',workspace_id='workspace-safe',run_id='run-safe'):
        log_event(logger,'test.safe',status='completed',input_ref='artifact-safe',record_count=3,
                  error_code='password=synthetic-private-value',payload={'private':'tenant-value'})
        logger.exception('Bearer synthetic-private-token')
    content=path.read_text()
    assert all(v in content for v in ('req-safe','workspace-safe','run-safe','artifact-safe','record_count=3','[REDACTED]'))
    assert 'test_foundation_execution.py' in content
    assert 'synthetic-private' not in content and 'tenant-value' not in content and 'Traceback' not in content
    assert path.stat().st_mode & 0o777 == 0o600
    # Each child selects its own PID file; their rotation never shares this sink.
    code='from shared.operational_logging import configure_logging; import sys; print(configure_logging({"BUILDER_LOG_DIR":sys.argv[1]}))'
    child=subprocess.run([sys.executable,'-c',code,str(tmp_path)],capture_output=True,text=True,check=True)
    assert Path(child.stdout.strip())!=path
    for _ in range(80):log_event(logger,'test.rotation',request_id='r'*128)
    rotated=list(tmp_path.glob(path.name+'*'))
    assert len(rotated)<=3
    assert all(p.stat().st_mode & 0o777 == 0o600 for p in rotated)


def test_legacy_completed_receipt_is_preserved_and_cross_step_reuse_blocks(tool_context):
    from runtime.service import digest
    c=tool_context;run_id,node,workflow,grant=prepare_effect(c)
    with c.store.transaction() as db:
        run=c.runtime.load(db,run_id,c.auth)
        run.pop('effect_identity_version')
        params=GraphRunner.params(node,run,workflow)
        legacy_key=digest(dict(tool_id=node['tool_id'],params=params,workflow_digest=run['workflow_digest']))
        row=db.execute('SELECT document FROM runtime_action_effects WHERE run_id=?',(run_id,)).fetchone()
        historical=json.loads(row[0]);historical.pop('payload_digest');historical.pop('operation_id')
        db.execute('UPDATE runtime_action_effects SET action_key=?,document=? WHERE run_id=?',(legacy_key,json.dumps(historical),run_id))
        c.runtime.save(db,run)
    def invoke(n,reference):
        return c.runtime.invoke_guarded(run_id,c.auth,'test-owner',lambda: pytest.fail('legacy replay'),kind='tool',
            adapter=c.connector,reference=reference,tool_node=n,effect_schema=grant['output_schema'])
    assert invoke(node,run_id+':send_email')=={'message_id':'offline_message'}
    other=deepcopy(node);other['node_id']='another_step'
    with pytest.raises(RuntimeFailure) as error:invoke(other,run_id+':another_step')
    assert error.value.code=='ACTION_OUTCOME_UNKNOWN'
    assert len(c.invocations)==1


def test_request_correlation_and_api_startup(context,tmp_path):
    from fastapi.testclient import TestClient
    from workflow_api.main import create_app
    app=create_app(context.workflows,dev_auth=True,roles=['admin'],runtime_enabled=True,
                   start_workers=False,planning_worker_enabled=False,logging_env={'BUILDER_LOG_DIR':str(tmp_path)})
    with TestClient(app) as client:
        response=client.get('/session',headers={'x-request-id':'req-startup','x-correlation-id':'corr-startup'})
        assert response.status_code==200
        assert response.headers['x-request-id']=='req-startup'
    content=''.join(p.read_text() for p in tmp_path.glob('*.txt'))
    assert 'req-startup' in content and 'corr-startup' in content and 'api.request.completed' in content
    with log_context(correlation_id='corr-inherited'):
        run=context.runtime.create_run(context.request(),context.auth)
    assert run['correlation_id']=='corr-inherited'


def test_worker_does_not_count_unchanged_dispatch_as_progress(context,monkeypatch):
    run=context.runtime.create_run(context.request(),context.auth)
    monkeypatch.setattr(context.graph,'advance',lambda *_:run)
    worker=RuntimeWorker(context.graph,lambda *_:context.auth)
    assert worker.drain()==[]
    assert worker.health['advanced']==0 and worker.health['deferred']==1


def test_forked_logging_uses_child_file(tmp_path):
    import os
    path=configure_logging({'BUILDER_LOG_DIR':str(tmp_path)})
    child=os.fork()
    if child==0:
        log_event(logging.getLogger('runtime.fork'),'test.child',run_id='run-child')
        os._exit(0)
    _,status=os.waitpid(child,0)
    assert status==0
    child_path=tmp_path/f'builder-{child}.txt'
    assert 'run-child' in child_path.read_text()
    assert 'run-child' not in path.read_text()


def test_frozen_payload_does_not_bypass_live_plan_deadline():
    node=dict(node_id='read',configuration={'input':{'value':1}})
    run=dict(inputs={},outputs={})
    GraphRunner.freeze_inputs(node,run,now=0)
    workflow=dict(metadata=dict(connected_action_plan=dict(constraints=dict(deadline='1970-01-01T00:00:01Z'),actions=[])))
    assert GraphRunner.params(node,run,workflow,now=0)=={'value':1}
    with pytest.raises(RuntimeFailure) as error:
        GraphRunner.params(node,run,workflow,now=2)
    assert error.value.code=='ACTION_DEADLINE_EXCEEDED'


def test_duplicate_terminal_attempt_is_rejected(context):
    c=context;run_id=c.runtime.create_run(c.request(),c.auth)['run_id']
    details=dict(node_id='step-test',invocation_id='invocation-test',error_code='CONTROLLED_FAILURE')
    with c.store.transaction() as db:
        run=c.runtime.load(db,run_id,c.auth)
        c.runtime.event(db,run,'node.failed',details)
        c.runtime.save(db,run)
    with pytest.raises(RuntimeFailure) as error:
        with c.store.transaction() as db:
            run=c.runtime.load(db,run_id,c.auth)
            c.runtime.event(db,run,'node.completed',details)
    assert error.value.code=='INVALID_INVOCATION_TRANSITION'
    events=c.runtime.events(run_id,c.auth)['items']
    assert [e['event_type'] for e in events if e['details'].get('invocation_id')=='invocation-test']==['node.failed']
