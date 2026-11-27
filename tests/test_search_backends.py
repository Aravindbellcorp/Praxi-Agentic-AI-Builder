"""Unavailable aliases must never become implicit DDGS auto fanout."""
from copy import deepcopy
import pytest
from ddgs.engines import ENGINES
from runtime.supplier_search import SEARCH_BACKENDS
from tests.test_search_recovery import search, sdk, result
from runtime.service import RuntimeFailure


def test_configured_backends_are_explicit_and_available():
    assert 'auto' not in SEARCH_BACKENDS and 'bing' not in SEARCH_BACKENDS
    assert all(name in ENGINES['text'] for name in SEARCH_BACKENDS)


def test_disabled_primary_is_skipped_before_sdk_dispatch(search, monkeypatch):
    connector, clock = search
    registry = dict(ENGINES['text']); registry.pop('yahoo')
    monkeypatch.setitem(ENGINES, 'text', registry)
    calls = []
    sdk(monkeypatch, lambda client, query, kw: calls.append(kw['backend']) or result())
    output = connector.execute(None, dict(query='public guidance', region='in-en', max_results=1), 'test', clock[0]+30)
    assert output['results'] and calls == ['brave']


def test_disabled_engines_never_dispatch_or_fabricate_results(search, monkeypatch):
    connector, clock = search
    monkeypatch.setitem(ENGINES, 'text', {})
    sdk(monkeypatch, lambda *args: pytest.fail('Disabled engine reached SDK'))
    with pytest.raises(RuntimeFailure) as caught:
        connector.execute(None, dict(query='public guidance', region='in-en', max_results=1), 'test', clock[0]+30)
    assert caught.value.code == 'SEARCH_UNAVAILABLE'
    assert all(a['outcome'] == 'backend_unavailable' for a in caught.value.provider_diagnostic['attempts'])
