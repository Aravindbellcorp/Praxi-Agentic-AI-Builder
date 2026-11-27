"""Isolated deterministic checks: no provider credentials or live writes."""
from threading import Event
import time
import pytest
from runtime.execution_control import InvocationCapacity, guarded_call
from runtime.retry_policy import eligible, delay
from runtime.service import RuntimeFailure
from runtime.observability import OpenTelemetryObserver
from tests.test_execution_controls import context, tool_context


def test_timeout_retains_capacity_until_provider_settles():
    capacity=InvocationCapacity(1);started=Event();release=Event();settled=Event()
    def hang():
        started.set();release.wait(3);settled.set();return 1
    try:
        with pytest.raises(RuntimeFailure) as error:
            guarded_call(lambda:None,hang,timeout=.02,timeout_code='TOOL_TIMEOUT',capacity=capacity)
        assert error.value.code=='TOOL_TIMEOUT' and started.is_set()
        assert capacity.diagnostics()['outstanding_after_caller_exit']==1
        for _ in range(10):
            with pytest.raises(RuntimeFailure) as exhausted:
                guarded_call(lambda:None,lambda:pytest.fail('No extra dispatch'),timeout=1,timeout_code='TOOL_TIMEOUT',capacity=capacity)
            assert exhausted.value.code=='PROVIDER_CAPACITY_EXHAUSTED'
        assert capacity.diagnostics()['in_flight']==1
    finally:release.set()
    assert settled.wait(2)
    deadline=time.monotonic()+2
    while capacity.diagnostics()['in_flight'] and time.monotonic()<deadline:time.sleep(.001)
    assert guarded_call(lambda:None,lambda:2,timeout=1,timeout_code='TOOL_TIMEOUT',capacity=capacity)==2
    capacity.close()
    with pytest.raises(RuntimeFailure):guarded_call(lambda:None,lambda:3,timeout=1,timeout_code='TOOL_TIMEOUT',capacity=capacity)


@pytest.mark.parametrize('code',['INVALID_INPUT','OPERATION_NOT_AUTHORIZED','APPROVAL_REQUIRED','APPROVAL_REJECTED','APPROVAL_EXPIRED','BUDGET_EXHAUSTED','EXECUTION_STOPPED','ACTION_OUTCOME_UNKNOWN','SMTP_DELIVERY_UNCERTAIN','PERMANENT_PROVIDER_FAILURE'])
def test_non_retryable_failures_cannot_grant_replay(code):
    assert not eligible(code,retry_safe=True)


def test_backoff_is_bounded_and_provider_guidance_cannot_remove_ceiling(monkeypatch):
    monkeypatch.setenv('BUILDER_RETRY_BASE_SECONDS','2');monkeypatch.setenv('BUILDER_RETRY_MAX_SECONDS','8')
    assert delay(1,random_value=0)==1
    assert delay(3,random_value=1)==8
    assert delay(1,retry_after=6,random_value=0)==6
    with pytest.raises(RuntimeFailure) as guidance:delay(100,retry_after=100000,random_value=1)
    assert guidance.value.code=='RETRY_GUIDANCE_EXCEEDS_LIMIT'
    assert eligible('PROVIDER_RATE_LIMIT',retry_safe=True)
    assert not eligible('PROVIDER_RATE_LIMIT',retry_safe=True,external_write=True)


def test_observer_exports_measured_intervals_not_instant_events():
    spans=[]
    class Span:
        def end(self,**kwargs):spans[-1]['end']=kwargs['end_time']
    class Tracer:
        def start_span(self,name,**kwargs):spans.append(dict(name=name,**kwargs));return Span()
    observer=OpenTelemetryObserver(Tracer())
    event=dict(event_id='event',run_id='run',workflow_id='workflow',workflow_version=1,source='runtime',event_type='execution.result',timestamp='2026-11-27T00:00:00Z',details={})
    observer.export(event);assert spans==[]
    event['details']=dict(started_at=100,ended_at=102.5,invocation_id='attempt-1',attempt=1,output_ref='controlled:output',raw_payload='never exported')
    observer.export(event)
    assert spans[0]['end']-spans[0]['start_time']==2_500_000_000
    assert 'raw_payload' not in spans[0]['attributes']


def test_restart_preserves_completed_checkpoints_frozen_input_and_retry_budget(context):
    from runtime.service import RuntimeService
    from runtime.graph import GraphRunner
    c=context;rid=c.runtime.create_run(c.request(),c.auth)['run_id']
    assert c.graph.advance(rid,c.auth)['status']=='running'
    with c.store.transaction(write=False) as db:before=c.runtime.load(db,rid,c.auth)
    restarted=RuntimeService(c.workflows,clock=lambda:before['available_at']+.001)
    graph=GraphRunner(restarted,agents=c.graph.agents)
    assert graph.advance(rid,c.auth)['status']=='completed'
    with c.store.transaction(write=False) as db:after=restarted.load(db,rid,c.auth)
    assert after['frozen_inputs']==before['frozen_inputs']
    assert after['retry_attempts']==before['retry_attempts']
    assert after['usage']['workflow']['llm_calls']==2
    entries=[e for e in after['execution_contracts'].values() if e['request']['step_id']=='classify']
    assert [e['request']['attempt'] for e in entries]==[1,2]
    assert len({e['request']['operation_id'] for e in entries})==1
    assert len({e['request']['input_digest'] for e in entries})==1
    assert [e['result']['status'] for e in entries]==['failed','completed']
    events=restarted.events(rid,c.auth)['items']
    completed={nid for nid,state in before['node_states'].items() if state=='completed'}
    assert completed
    for nid in completed:
        assert after['outputs'][nid]==before['outputs'][nid]
        assert sum(e['event_type']=='node.completed' and e['details'].get('node_id')==nid for e in events)==1


def test_crash_after_intent_safely_blocks_without_guessing_remote_outcome(tool_context):
    from runtime.service import RuntimeService
    from runtime.graph import GraphRunner
    c=tool_context;rid=c.queue();paused=c.graph.advance(rid,c.auth)
    c.graph.decide(c.decision(paused,'approved'),c.approver())
    with c.store.transaction() as db:
        run=c.runtime.load(db,rid,c.auth)
        run['node_states']['send_email']='executing';run['current_node_id']='send_email';run['node_invocations']['send_email']='crashed'
        run['lease_until']=0
        c.runtime.event(db,run,'node.started',dict(node_id='send_email',invocation_id='crashed'))
        c.runtime.save(db,run)
    restarted=RuntimeService(c.workflows)
    assert GraphRunner(restarted,connectors=c.graph.connectors).advance(rid,c.auth)['status']=='blocked'
    assert not c.invocations
    assert restarted.recovery.inspect(rid,c.auth)['automatic_replay_allowed'] is False
