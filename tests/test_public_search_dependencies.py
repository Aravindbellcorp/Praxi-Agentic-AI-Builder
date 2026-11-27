"""Missing SDKs are setup failures, never transient provider outages or ready adapters."""
from copy import deepcopy
import builtins
from types import SimpleNamespace
import pytest
from runtime.supplier_search import SEARCH, PAGE, SupplierSearchConnector
from runtime.search_worker import search_request
from runtime.executors import ToolExecutor
from runtime.service import RuntimeFailure
from tests.test_workflow_readiness import context
from workflow_api.readiness import assess


def test_missing_dependency_stops_before_any_provider_dispatch(monkeypatch):
    monkeypatch.setattr('importlib.util.find_spec',lambda name:None if name=='ddgs' else object())
    monkeypatch.setattr('runtime.supplier_search.backend_search',lambda *a:pytest.fail('Missing dependency reached provider'))
    connector=SupplierSearchConnector(SEARCH)
    assert not connector.adapter_readiness()['ready']
    assert SupplierSearchConnector(PAGE).adapter_readiness()['ready']
    with pytest.raises(RuntimeFailure) as error:
        connector.execute(None,{},'test',0)
    assert error.value.code=='SEARCH_DEPENDENCY_UNAVAILABLE'


def test_worker_does_not_hide_missing_dependency_as_backend_error(monkeypatch):
    original=builtins.__import__
    def importing(name,*args,**kwargs):
        if name=='ddgs':raise ModuleNotFoundError('PRIVATE installation path')
        return original(name,*args,**kwargs)
    monkeypatch.setattr(builtins,'__import__',importing)
    result=search_request(dict(backend='yahoo',timeout=1))
    assert result['outcome']=='dependency_unavailable' and 'PRIVATE' not in str(result)


def test_missing_dependency_is_not_reported_as_ready_adapter(monkeypatch):
    monkeypatch.setattr('importlib.util.find_spec',lambda name:None)
    definition=deepcopy(SEARCH);definition['availability']='enabled'
    registry=SimpleNamespace(list_tools=lambda auth:{'status':200,'data':{'items':[{'tool_id':SEARCH['tool_id'],'version':1,'definition':definition}]}})
    runner=SimpleNamespace(runtime=SimpleNamespace(workflows=SimpleNamespace(registry=registry)),connectors={SEARCH['tool_id']:SupplierSearchConnector(SEARCH)})
    item=ToolExecutor.adapters(runner,{})[0]
    assert item['status']=='disabled' and item['error_code']=='ADAPTER_DEPENDENCY_UNAVAILABLE'


def test_workflow_readiness_blocks_local_setup_failure(context):
    service,workflow,auth=context
    tool_id='registered_read'
    workflow['tools']=[dict(tool_id=tool_id)]
    service.runtime_runner=SimpleNamespace(connectors={tool_id:SimpleNamespace(adapter_readiness=lambda:dict(ready=False))})
    with service.store.transaction(write=False) as db:report=assess(service,workflow,auth,db)
    assert not report['ready']
    assert any(i['blocking'] and i['resource']==tool_id and 'runtime dependency' in i['problem'] for i in report['issues'])


def test_installed_search_profile_can_construct_all_declared_sdk_backends():
    # Detect missing production profiles even when behavioral tests mock transports.
    from ddgs import DDGS
    from ddgs.engines import ENGINES
    from runtime.supplier_search import SEARCH_BACKENDS
    with DDGS(timeout=1):pass
    assert SupplierSearchConnector(SEARCH).adapter_readiness()['ready']
    assert all(b=='bing_rss' or b in ENGINES['text'] for b in SEARCH_BACKENDS)
