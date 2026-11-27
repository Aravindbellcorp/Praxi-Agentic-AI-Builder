"""Read-search deadlines and recovery stay distinct from governance and writes."""
from contextlib import contextmanager
from types import SimpleNamespace
from threading import Event
import time,json,importlib.util
import pytest
from runtime.execution_control import guarded_call,invocation_deadline
from runtime.service import RuntimeFailure,RuntimeService
from runtime.recovery import classify
from tests.test_search_recovery import search,sdk,result
from tests.test_calendar_action_routing import automation,google_setup,connected,composition,investigation,retrieval,knowledge,reference,generation,foundation,auth,release


def test_nested_guard_inherits_deadline_and_resets_parent():
    before=time.monotonic();seen=[]
    def outer():
        first=invocation_deadline.get();time.sleep(.01)
        return guarded_call(lambda:None,lambda:seen.append(invocation_deadline.get()) or first,timeout=5,timeout_code='INNER_TIMEOUT')
    outer_deadline=guarded_call(lambda:None,outer,timeout=1,timeout_code='OUTER_TIMEOUT')
    assert seen==[outer_deadline] and before<outer_deadline<=before+1.1
    assert invocation_deadline.get() is None


def test_setup_time_consumes_search_budget(search,monkeypatch):
    connector,clock=search;calls=[];sdk(monkeypatch,lambda *args:calls.append(1) or result())
    marker=invocation_deadline.set(clock[0]+2)
    try:
        with pytest.raises(RuntimeFailure) as caught:connector.execute(None,dict(query='public guidance',region='in-en',max_results=1),'read',clock[0]+30)
    finally:invocation_deadline.reset(marker)
    assert caught.value.code=='SEARCH_UNAVAILABLE' and not calls


def test_sdk_bound_accounts_for_enclosing_deadline(search,monkeypatch):
    connector,clock=search;timeouts=[]
    sdk(monkeypatch,lambda client,*args:timeouts.append(client.timeout) or result())
    marker=invocation_deadline.set(clock[0]+9)
    try:assert connector.execute(None,dict(query='public guidance',region='in-en',max_results=1),'read',clock[0]+30)['results']
    finally:invocation_deadline.reset(marker)
    assert 0<timeouts[0]<=5


AUTH=dict(subject=dict(workspace_id='test',subject_id='owner'),permissions=[],scopes=[])

def runtime(timeout,adapter_timeout):
    run=dict(status='running',inputs={},outputs={},workspace_id='test',correlation_id='search-test',workflow_digest='fixture');workflow=dict(metadata={},edges=[])
    grants=[dict(tool_id=tool,tool_version=1,agent_id='reader',input_schema={'type':'object'},output_schema={}) for tool in ['supplier_web_search','another_read']]
    class Store:
        @contextmanager
        def transaction(self,**kwargs):yield None
    policy=SimpleNamespace(check_run=lambda *a:None,check_tool=lambda *a:None,effective=lambda *a:dict(limits={}),invocation_timeout=lambda *a:timeout)
    rt=SimpleNamespace(store=Store(),load=lambda *a:run,owns_execution=lambda *a:True,execution_revision=lambda *a:(workflow,grants),event=lambda *a:None,save=lambda *a:None,tool_runner=SimpleNamespace(prepare_tool=lambda *a:None),check_deadlines=lambda *a:None,governance=policy,clock=time.monotonic)
    adapter=SimpleNamespace(timeout=adapter_timeout,external_write=False)
    return rt,adapter

@pytest.mark.parametrize('tool,governance_short,expected',[
    ('supplier_web_search',False,'SEARCH_UNAVAILABLE'),
    ('supplier_web_search',True,'TOOL_TIMEOUT'),
    ('another_read',False,'TOOL_TIMEOUT'),
])
def test_outer_connector_timeout_is_search_recovery_only(tool,governance_short,expected):
    rt,adapter=runtime(.02 if governance_short else .04,.04);release=Event()
    try:
        with pytest.raises(RuntimeFailure) as caught:
            RuntimeService.invoke_guarded(rt,'r',AUTH,'worker',lambda:release.wait(2),kind='tool',adapter=adapter,tool_node=dict(node_id='search',tool_id=tool))
        assert caught.value.code==expected
        if expected=='SEARCH_UNAVAILABLE':assert caught.value.provider_diagnostic['timeout_boundary']=='connector'
    finally:release.set()
    assert invocation_deadline.get() is None


def test_cancellation_is_never_relabelled_as_search_unavailability():
    rt,adapter=runtime(.08,.08);release=Event();alive=[True]
    rt.owns_execution=lambda *a:alive[0]
    def invoke():alive[0]=False;return release.wait(1)
    try:
        with pytest.raises(RuntimeFailure) as caught:RuntimeService.invoke_guarded(rt,'r',AUTH,'worker',invoke,kind='tool',adapter=adapter,tool_node=dict(node_id='search',tool_id='supplier_web_search'))
        assert caught.value.code=='EXECUTION_STOPPED'
    finally:release.set()


def test_legacy_timeout_is_retryable_only_for_read_search():
    f=classify('TOOL_TIMEOUT',source='supplier_web_search');assert f['retry_eligible'] and not f['human_intervention'] and f['category']=='search_unavailable'
    assert not classify('TOOL_TIMEOUT',source='supplier_web_search',external_write=True)['retry_eligible']
    from runtime.recovery import CODES
    assert classify('TOOL_TIMEOUT',source='another_tool')['category']==CODES.get('TOOL_TIMEOUT','tool_execution_failure')


@pytest.mark.skipif(importlib.util.find_spec('tests.test_source_free_research') is None,reason='Tenant source-free planner fixture is not included in this preserved source variant.')
@pytest.mark.parametrize('explicit',[False,True])
def test_new_search_draft_discloses_retry_allowance_and_respects_explicit_zero(automation,monkeypatch,explicit):
    from tests import test_source_free_research as existing
    monkeypatch.setattr(existing,'SimpleNamespace',lambda **kw:SimpleNamespace(**kw,review_requirements=lambda *_:dict(covered_requirements=[],issues=[])))
    if explicit:
        from workflow_api import action_plans
        from workflow_api.action_bindings import SCHEMA
        original=action_plans.prepare
        def prepare(composition,auth,body,**kwargs):
            return original(composition,auth,{**body,'constraints':dict(max_actions=16,max_seconds=SCHEMA['properties']['constraints']['properties']['max_seconds']['maximum'],max_llm_calls=32,max_tool_calls=16,max_retries=0)},**kwargs)
        monkeypatch.setattr(action_plans,'prepare',prepare)
    existing.test_source_free_search_calendar_planning(automation,'complete')
    with automation.general.store.transaction(write=False) as db:
        doc=json.loads(db.execute('SELECT document FROM business_compositions ORDER BY rowid DESC LIMIT 1').fetchone()[0])
    plan=doc['action_plan'];search=next(a for a in plan['actions'] if a['action_id']=='search');event=next(a for a in plan['actions'] if a['action_id']=='event')
    allowance=0 if explicit else min(2,automation.registry._policy.agent_limits['max_retries'])
    assert search['budget']['max_retries']==allowance and plan['constraints']['max_retries']==allowance
    assert search['budget']['max_tool_calls']>=1+allowance
    assert event['budget']['max_retries']==0 and event['budget']['max_tool_calls']==1


def test_expired_parent_deadline_does_not_dispatch():
    calls=[];marker=invocation_deadline.set(time.monotonic()-1)
    try:
        with pytest.raises(RuntimeFailure) as caught:guarded_call(lambda:None,lambda:calls.append(1),timeout=5,timeout_code='INNER_TIMEOUT')
        assert caught.value.code=='INNER_TIMEOUT' and not calls
    finally:invocation_deadline.reset(marker)


def test_search_sdk_guard_preserves_parent_cancellation(search,monkeypatch):
    from runtime.execution_control import _execution_check
    connector,clock=search;stopped=[False];calls=[]
    def check():
        if stopped[0]:raise RuntimeFailure('EXECUTION_STOPPED','Cancelled')
    def fn(*args):calls.append(1);stopped[0]=True;return result()
    sdk(monkeypatch,fn);marker=_execution_check.set(check)
    try:
        with pytest.raises(RuntimeFailure) as caught:connector.execute(None,dict(query='public guidance',region='in-en',max_results=1),'read',clock[0]+30)
        assert caught.value.code=='EXECUTION_STOPPED' and len(calls)==1
    finally:_execution_check.reset(marker)


@pytest.mark.parametrize('supervised,expected_checks', [(False,4),(True,2)])
def test_subprocess_wait_avoids_duplicate_supervisor_checks(monkeypatch,supervised,expected_checks):
    from runtime import supplier_search
    from runtime.search_diagnostics import SearchDiagnostic
    import subprocess
    checks=[]
    class Process:
        returncode=0
        stdin=stdout=SimpleNamespace(close=lambda:None)
        calls=0
        def communicate(self,**kwargs):
            self.calls+=1
            if self.calls<3:raise subprocess.TimeoutExpired('worker',.1)
            return json.dumps({'rows':[]}),''
        def poll(self):return 0
        def wait(self,**kwargs):return 0
    monkeypatch.setattr('subprocess.Popen',lambda *a,**kw:Process())
    monkeypatch.setattr('runtime.execution_control.check_execution',lambda:checks.append(1))
    result=supplier_search.backend_search({},'bing_rss',time.monotonic()+5,SearchDiagnostic(supervised=supervised))
    assert result['rows']==[] and len(checks)==expected_checks


@pytest.mark.parametrize('arrival,accepted',[(100.04,True),(100.06,False)])
def test_provider_deadline_uses_observed_arrival_before_authority_validation(monkeypatch,arrival,accepted):
    from runtime.supplier_search import backend_search
    from runtime.search_diagnostics import SearchDiagnostic
    clock=[100.];checks=[]
    class Process:
        returncode=0
        stdin=stdout=SimpleNamespace(close=lambda:None)
        def communicate(self,**kwargs):
            clock[0]=arrival
            return json.dumps({'rows':[], '_received_at':0}),''
        def poll(self):return 0
        def wait(self,**kwargs):return 0
    def check():checks.append(clock[0]);clock[0]+=.02
    monkeypatch.setattr('subprocess.Popen',lambda *a,**kw:Process())
    monkeypatch.setattr('runtime.execution_control.check_execution',check)
    monkeypatch.setattr('runtime.supplier_search.time.monotonic',lambda:clock[0])
    if accepted:
        result=backend_search({},'bing_rss',100.05,SearchDiagnostic(supervised=True))
        assert result['_received_at']==arrival and clock[0]>100.05 and len(checks)==2
    else:
        with pytest.raises(RuntimeFailure) as caught:backend_search({},'bing_rss',100.05,SearchDiagnostic(supervised=True))
        assert caught.value.code=='SEARCH_BACKEND_TIMEOUT' and len(checks)==1


def test_supervised_subprocess_is_still_killed_on_authority_revocation(monkeypatch):
    from runtime.supplier_search import backend_search
    from runtime.search_diagnostics import SearchDiagnostic
    from runtime.execution_control import InvocationCapacity
    import subprocess
    started=Event();reaped=Event();diagnostic=SearchDiagnostic(supervised=True)
    class Process:
        returncode=None
        stdin=stdout=SimpleNamespace(close=lambda:None)
        def communicate(self,**kwargs):
            started.set();time.sleep(.01)
            raise subprocess.TimeoutExpired('worker',.01)
        def poll(self):return self.returncode
        def kill(self):self.returncode=-9
        def wait(self,**kwargs):reaped.set();return self.returncode
    process=Process()
    monkeypatch.setattr('subprocess.Popen',lambda *a,**kw:process)
    def check():
        if started.is_set():raise RuntimeFailure('OPERATION_NOT_AUTHORIZED','Revoked')
    with pytest.raises(RuntimeFailure) as caught:
        guarded_call(check,lambda:backend_search({},'bing_rss',time.monotonic()+2,diagnostic),
            timeout=2,timeout_code='TOOL_TIMEOUT',cancel=diagnostic.stop,capacity=InvocationCapacity(1))
    assert caught.value.code=='OPERATION_NOT_AUTHORIZED'
    assert diagnostic.stopped.is_set() and process.returncode==-9 and reaped.wait(.5)
