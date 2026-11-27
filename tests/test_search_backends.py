"""Prevent silent SDK auto substitution and exercise the isolated worker boundary."""
from copy import deepcopy
import pytest
import ddgs
from ddgs.engines import ENGINES
from runtime.supplier_search import SEARCH_BACKENDS
from runtime.search_worker import search_request
from runtime.service import RuntimeFailure
from tests.test_search_recovery import search, result


@pytest.mark.parametrize('backend', ['auto', 'bing', 'removed_backend'])
def test_unavailable_alias_never_constructs_sdk(monkeypatch, backend):
    monkeypatch.setattr(ddgs, 'DDGS', lambda **kw: pytest.fail('Unsupported engine reached SDK'))
    response = search_request(dict(backend=backend, query='public guidance', region='in-en', max_results=1, timeout=2))
    assert response == dict(outcome='backend_unavailable')


def test_disabled_primary_falls_back_without_auto_dispatch(search, monkeypatch):
    connector, clock = search
    monkeypatch.setattr('runtime.supplier_search.SEARCH_BACKENDS', ('yahoo','brave','duckduckgo'))
    registry = dict(ENGINES['text']); registry.pop('yahoo')
    monkeypatch.setitem(ENGINES, 'text', registry)
    calls = []
    class SDK:
        def __init__(self, **kw): pass
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def text(self, query, **kw):
            calls.append(kw['backend']); return result()
    monkeypatch.setattr(ddgs, 'DDGS', SDK)
    monkeypatch.setattr('runtime.supplier_search.backend_search', lambda inputs, backend, deadline, diag: search_request(dict(inputs, backend=backend, timeout=1)))
    output = connector.execute(None, dict(query='public guidance', region='in-en', max_results=1), 'test', clock[0]+30)
    assert output['results'] and calls == ['brave']


def test_available_sequence_uses_current_registry():
    assert 'auto' not in SEARCH_BACKENDS and 'bing' not in SEARCH_BACKENDS
    assert all(name=='bing_rss' or name in ENGINES['text'] for name in SEARCH_BACKENDS)


def test_worker_provider_failure_is_sanitized(monkeypatch):
    class SDK:
        def __init__(self, **kw): raise TimeoutError('PRIVATE provider body')
    monkeypatch.setattr(ddgs, 'DDGS', SDK)
    assert search_request(dict(backend='yahoo', timeout=1))['outcome'] == 'timeout'


def test_all_missing_engines_fail_without_sdk_dispatch(search, monkeypatch):
    connector, clock = search
    monkeypatch.setattr('runtime.supplier_search.SEARCH_BACKENDS', ('yahoo','brave','duckduckgo'))
    monkeypatch.setitem(ENGINES, 'text', {})
    monkeypatch.setattr(ddgs, 'DDGS', lambda **kw: pytest.fail('Unsupported engine reached SDK'))
    monkeypatch.setattr('runtime.supplier_search.backend_search', lambda inputs, backend, deadline, diag: search_request(dict(inputs, backend=backend, timeout=1)))
    with pytest.raises(RuntimeFailure) as caught:
        connector.execute(None, dict(query='public guidance', region='in-en', max_results=1), 'test', clock[0]+30)
    assert caught.value.code == 'SEARCH_UNAVAILABLE'
    assert all(a['outcome']=='backend_unavailable' for a in caught.value.provider_diagnostic['attempts'])
