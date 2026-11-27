"""No network: bounded fallback, delayed retry, diagnostics and read-only recovery."""
import threading,time
from copy import deepcopy
from types import SimpleNamespace
import pytest
from runtime.supplier_search import SupplierSearchConnector,SEARCH
from runtime.service import RuntimeFailure
from runtime.recovery import classify
from runtime.graph import GraphRunner


@pytest.fixture
def search(monkeypatch):
    class Search(SupplierSearchConnector):search_lock=threading.Lock();next_search=0
    # No rate/backoff sleeps in isolated tests; use the real guarded thread path.
    clock=[100.]
    monkeypatch.setattr('runtime.supplier_search.time.monotonic',lambda:clock[0])
    monkeypatch.setattr('runtime.supplier_search.time.sleep',lambda n:clock.__setitem__(0,clock[0]+max(n,.001)))
    return Search(SEARCH),clock


def sdk(monkeypatch,fn):
    def backend(inputs,backend,deadline,diagnostic):
        try:
            rows=fn(SimpleNamespace(timeout=max(.1,deadline-time.monotonic()-.25)),inputs['query'],dict(backend=backend))
            return dict(rows=rows)
        except TimeoutError:
            return dict(outcome='timeout')
    monkeypatch.setattr('runtime.supplier_search.backend_search',backend)


def result():return [{'title':'Public guide','href':'https://example.org/guide','body':'Public snippet'}]


def test_temporary_failure_uses_bounded_fallback(search,monkeypatch):
    connector,clock=search;calls=[]
    def fn(client,q,kw):
        calls.append((kw['backend'],client.timeout))
        if len(calls)==1:raise TimeoutError('PRIVATE diagnostic must not persist')
        return result()
    sdk(monkeypatch,fn)
    output=connector.execute(None,dict(query='public procurement',region='in-en',max_results=3),'test',clock[0]+30)
    assert output['results'][0]['url']=='https://example.org/guide'
    assert [c[0] for c in calls]==['bing_rss','yahoo'] and 4<calls[0][1]<=15
    assert connector.timeout==SEARCH['timeout_seconds']==30


def test_connector_uses_one_bounded_round_recovery_is_durable(search,monkeypatch):
    connector,clock=search;calls=[]
    sdk(monkeypatch,lambda client,q,kw:calls.append(kw['backend']) or [])
    with pytest.raises(RuntimeFailure) as caught:
        connector.execute(None,dict(query='general advice',region='in-en',max_results=1),'test',clock[0]+30)
    assert caught.value.code=='SEARCH_UNAVAILABLE'
    assert calls==['bing_rss','yahoo','brave']


def test_exhaustion_records_three_sanitized_attempts(search,monkeypatch,caplog):
    connector,clock=search
    def fn(*_):raise TimeoutError('PRIVATE raw query/credential')
    sdk(monkeypatch,fn)
    with pytest.raises(RuntimeFailure) as caught:connector.execute(None,dict(query='PRIVATE raw query',region='in-en',max_results=1),'test',clock[0]+30)
    error=caught.value;assert error.code=='SEARCH_UNAVAILABLE'
    attempts=error.provider_diagnostic['attempts']
    assert len(attempts)==3 and all(a['outcome']=='timeout' for a in attempts)
    assert 'PRIVATE' not in str(error.provider_diagnostic)+caplog.text
    classified=classify(error.code,source='supplier_web_search')
    assert classified['retry_eligible'] and not classified['human_intervention']
    assert not classify(error.code,external_write=True)['retry_eligible']


def test_fallback_does_not_spend_a_durable_retry(search,monkeypatch):
    from runtime.execution_control import retry_reserver
    connector,clock=search;calls=[]
    sdk(monkeypatch,lambda *args:(calls.append(1) or []))
    marker=retry_reserver.set(lambda:pytest.fail('Recovery belongs to the durable graph'))
    try:
        with pytest.raises(RuntimeFailure) as caught:
            connector.execute(None,dict(query='public advice',region='in-en',max_results=1),'test',clock[0]+30)
        assert caught.value.code=='SEARCH_UNAVAILABLE'
    finally:retry_reserver.reset(marker)
    assert len(calls)==3


def test_exhausted_deadline_never_calls_sdk(search,monkeypatch):
    connector,clock=search;calls=[];sdk(monkeypatch,lambda *args:calls.append(1))
    with pytest.raises(RuntimeFailure) as caught:connector.execute(None,dict(query='public',region='in-en',max_results=1),'test',clock[0])
    assert caught.value.code=='SEARCH_UNAVAILABLE' and not calls


@pytest.mark.parametrize('write',[False,True])
def test_adaptive_failure_preserves_completed_reads_and_only_recovers_read_search(write):
    nodes=[dict(node_id='search',kind='tool',tool_id='supplier_web_search')]
    workflow=dict(nodes=nodes,metadata=dict(connected_action_plan=dict(actions=[dict(action_id='search',capability_id='search')]),connected_contracts=dict(search=dict(side_effect='write' if write else 'read'))),execution_policy={})
    events=[];saved=[]
    rt=SimpleNamespace(clock=lambda:100,store=SimpleNamespace(get=lambda *args:workflow),event=lambda db,run,t,details:events.append(t),save=lambda db,run:saved.append(deepcopy(run)),transition=lambda db,run,state:run.update(status=state))
    runner=GraphRunner.__new__(GraphRunner);runner.runtime=rt
    run=dict(run_id='test',workflow_id='w',workflow_version=1,workspace_id='client',status='running',current_node_id='search',node_states=dict(read='completed',search='executing'),adaptive=dict(kind='workflow-investigation',execution_permission='search'),action_instances=dict(read=dict(state='completed',output={'count':7}),search=dict(state='executing')))
    before=deepcopy(run['action_instances']['read'])
    runner.fail(None,run,'SEARCH_UNAVAILABLE')
    assert run['action_instances']['read']==before and run['node_states']['read']=='completed'
    assert run['status']==('failed' if write else 'running')
    assert ('adaptive.action_rejected' in events)==(not write)
