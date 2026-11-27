"""Focused process cleanup, outer diagnostics, and real graph read recovery."""
import json,sys,subprocess,time,threading
from copy import deepcopy
from types import SimpleNamespace
import pytest
from runtime.service import RuntimeFailure,RuntimeService
from runtime.supplier_search import SupplierSearchConnector,SEARCH,backend_search
from runtime.search_diagnostics import SearchDiagnostic,current_search
from runtime.execution_control import _execution_check,invocation_deadline
from tests.test_search_recovery import search,result
from tests.test_search_deadline import runtime,AUTH
from tests.test_connected_action_plans import connected,composition,investigation,retrieval,knowledge,reference,generation,foundation,auth,release,action,bind,compile_run,advance,complete,stored


def test_stalled_primary_leaves_budget_for_fallback(search,monkeypatch):
    connector,clock=search;seen=[]
    def backend(inputs,name,deadline,diag):
        seen.append((name,deadline-clock[0]))
        if name=='bing_rss':
            clock[0]=deadline
            raise RuntimeFailure('SEARCH_BACKEND_TIMEOUT','attempt expired')
        return dict(rows=result())
    monkeypatch.setattr('runtime.supplier_search.backend_search',backend)
    assert connector.execute(None,dict(query='public',region='in-en',max_results=1),'e',clock[0]+30)['results']
    assert [v[0] for v in seen]==['bing_rss','yahoo'] and seen[0][1]<=9 and seen[1][1]>0


def test_expired_outer_records_no_dispatch(search,monkeypatch):
    connector,clock=search;calls=[];diag=SearchDiagnostic();m=current_search.set(diag);d=invocation_deadline.set(clock[0])
    monkeypatch.setattr('runtime.supplier_search.backend_search',lambda *a:calls.append(1))
    try:
        with pytest.raises(RuntimeFailure):connector.execute(None,dict(query='public',region='in-en',max_results=1),'e',clock[0]+30)
    finally:current_search.reset(m);invocation_deadline.reset(d)
    assert not calls and diag.snapshot()['final_reason']=='deadline_exhausted'


def test_sdk_process_timeout_is_killed_and_reaped(monkeypatch):
    real=subprocess.Popen;children=[]
    def launch(*args,**kwargs):
        child=real([sys.executable,'-c','import time; time.sleep(10)'],**kwargs);children.append(child);return child
    monkeypatch.setattr(subprocess,'Popen',launch)
    with pytest.raises(RuntimeFailure) as caught:
        backend_search(dict(query='generic public',region='in-en',max_results=1),'auto',time.monotonic()+.15,SearchDiagnostic())
    assert caught.value.code=='SEARCH_BACKEND_TIMEOUT' and children[0].poll() is not None


def test_cancellation_kills_and_reaps_sdk(monkeypatch):
    real=subprocess.Popen;children=[];diag=SearchDiagnostic()
    def launch(*args,**kwargs):
        child=real([sys.executable,'-c','import time; time.sleep(10)'],**kwargs);children.append(child);return child
    monkeypatch.setattr(subprocess,'Popen',launch)
    timer=threading.Timer(.15,diag.stop);timer.start()
    try:
        with pytest.raises(RuntimeFailure) as caught:
            backend_search(dict(query='generic public',region='in-en',max_results=1),'auto',time.monotonic()+3,diag)
        assert caught.value.code=='EXECUTION_STOPPED' and children[0].poll() is not None
    finally:timer.cancel()


def test_outer_timeout_preserves_started_attempt():
    rt,adapter=runtime(.04,.04);release=threading.Event()
    def invoke():
        current_search.get().append(dict(backend='auto',round=1,outcome='started',elapsed_seconds=0))
        release.wait(1)
    try:
        with pytest.raises(RuntimeFailure) as caught:
            RuntimeService.invoke_guarded(rt,'r',AUTH,'worker',invoke,kind='tool',adapter=adapter,tool_node=dict(node_id='search',tool_id='supplier_web_search'))
        assert caught.value.provider_diagnostic['attempts'][0]['backend']=='auto'
        assert caught.value.provider_diagnostic['final_reason']=='connector_deadline'
    finally:release.set()


@pytest.mark.parametrize('limit,always_fail',[(2,False),(1,True),(0,True)])
def test_real_graph_recovers_only_search_preserving_internal_and_approvals(connected,monkeypatch,limit,always_fail):
    f=connected
    tool=deepcopy(SEARCH);tool['availability']='enabled'
    policy=deepcopy(f.registry._policy);policy.version+=1;policy.approved_providers.add(tool['provider_id']);policy.agent_permissions.update(tool['permission_scopes']);policy.remaining_quota[tool['tool_id']]=30
    for actor in (f.x.a,f.x.current):
        actor['permissions']=sorted(set(actor['permissions'])|set(tool['permission_scopes']));actor['scopes']=sorted(set(actor['scopes'])|set(tool['permission_scopes']))
    assert f.registry.update_policy(policy,f.x.a)['status']==200
    assert f.registry.register_tool(tool,f.x.a)['status']==200
    f.connectors[tool['tool_id']]=SupplierSearchConnector(tool)
    calls=[]
    def provider(inputs,backend,deadline,diag):
        calls.append(backend)
        if always_fail or len(calls)<=3:return dict(outcome='timeout')
        return dict(rows=result())
    monkeypatch.setattr('runtime.supplier_search.backend_search',provider)
    req=deepcopy(f.request);req['request_key']='search_recovery_'+str(limit)+str(always_fail)
    from workflow_api.action_bindings import SCHEMA
    req['constraints']=dict(max_actions=16,max_seconds=SCHEMA['properties']['constraints']['properties']['max_seconds']['maximum'],max_llm_calls=32,max_tool_calls=16,max_retries=limit)
    req['user_values'].update(public_query='general procurement approval best practices',region='in-en',count=1)
    search=action('public','tool.supplier_web_search',[bind('literal','query','public_query'),bind('literal','region','region'),bind('literal','max_results','count')],['read'])
    search['budget'].update(max_retries=limit,max_tool_calls=limit+1)
    req['action_plan']['actions'].insert(1,search)
    req['action_plan']['actions'][2]['depends_on'].append('public')
    _,w,rid=compile_run(f,req)
    first=advance(f,rid);before=stored(f,rid)
    assert before['node_states']['read']=='completed'
    saved=deepcopy(before['action_instances']['read'])
    if limit:
        previous_clock=f.runtime.clock
        f.runtime.clock=lambda:previous_clock()+2
        assert first['status']=='running' and len(before['recovery_history'])==1
        assert before['node_states'].get('public') is None
        assert not f.http.sent and f.http.write_count==0
        if always_fail:
            last=advance(f,rid);d=stored(f,rid)
            assert last['status']=='failed' and d['error_code']=='SEARCH_UNAVAILABLE'
            assert len(d['recovery_history'])==limit and len(calls)==3*(limit+1)
            assert d['search_diagnostics']['public']['attempts']
        else:
            done=complete(f,w,rid);d=stored(f,rid)
            assert done['status']=='completed',d
            assert len(f.http.sent)==1 and f.http.write_count==1
            assert d['outcome_evaluation']['recovery_attempts']==1
            assert d['outcome_evaluation']['recovery_success']
    else:
        assert first['status']=='failed' and not before.get('recovery_history')
        d=before
    assert d['action_instances']['read']==saved
    assert all(a['status']=='approved' for a in d['approvals'])
