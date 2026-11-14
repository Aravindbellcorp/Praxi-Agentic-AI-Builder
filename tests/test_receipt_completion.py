"""A committed receipt survives caller timeout; unknown writes are never retried."""
import json
from types import SimpleNamespace
import pytest
from tests.test_execution_controls import tool_context
from runtime.service import RuntimeFailure


@pytest.mark.parametrize('scenario', ['confirmed', 'unknown', 'hash', 'schema', 'reference', 'cancelled'])
def test_write_timeout_uses_only_valid_confirmed_receipt(tool_context, monkeypatch, scenario):
    c = tool_context
    rid = c.queue()
    paused = c.graph.advance(rid, c.auth)
    c.graph.decide(c.decision(paused, 'approved'), c.approver())
    worker = 'receipt_test'
    with c.store.transaction() as db:
        run = c.runtime.load(db, rid, c.auth)
        run.update(status='running', worker=worker, lease_until=c.runtime.clock()+120)
        c.runtime.save(db, run)
    node = next(n for n in c.workflow['nodes'] if n['kind'] == 'tool')
    reference = rid+':'+node['node_id']
    schema = {'type':'object', 'properties':{'message_id':{'type':'string'}}, 'required':['message_id'], 'additionalProperties':False}
    calls = []
    def invoke():
        calls.append(reference)
        return {'message_id':'offline_message'}
    def timeout(check, wrapped, **kwargs):
        if scenario != 'unknown':
            assert wrapped() == {'message_id':'offline_message'}
        if scenario in {'hash', 'schema', 'reference'}:
            with c.store.transaction() as db:
                row = db.execute('SELECT action_key,document FROM runtime_action_effects WHERE run_id=?', (rid,)).fetchone()
                receipt = json.loads(row[1])
                if scenario == 'hash': receipt['output_sha256'] = 'corrupt'
                if scenario == 'schema':
                    from runtime.service import digest
                    receipt['output'] = {'unexpected':True}
                    receipt['output_sha256'] = digest(receipt['output'])
                db.execute('UPDATE runtime_action_effects SET document=?,reference=? WHERE run_id=? AND action_key=?', (json.dumps(receipt), 'foreign' if scenario=='reference' else reference, rid, row[0]))
        if scenario == 'cancelled': c.runtime.cancel_run(rid, c.auth)
        raise RuntimeFailure('TOOL_TIMEOUT', 'Caller expired after provider response.')
    monkeypatch.setattr('runtime.execution_control.guarded_call', timeout)
    adapter = SimpleNamespace(external_write=True, timeout=120)
    def execute():
        return c.runtime.invoke_guarded(rid, c.auth, worker, invoke, kind='tool', adapter=adapter, reference=reference, tool_node=node, effect_schema=schema)
    if scenario == 'confirmed':
        assert execute() == {'message_id':'offline_message'}
        # Retrying the same exact invocation consumes the saved receipt only.
        assert execute() == {'message_id':'offline_message'}
    else:
        with pytest.raises(RuntimeFailure) as error: execute()
        assert error.value.code == ('ACTION_RECEIPT_INVALID' if scenario in {'hash','schema','reference'} else 'EXECUTION_STOPPED' if scenario=='cancelled' else 'TOOL_TIMEOUT')
    assert calls == ([] if scenario=='unknown' else [reference])


def test_protected_google_write_operation_budgets():
    from connector_extension.catalog import tools
    protected = [t for t in tools() if t['provider_id'] in {'gmail','google_calendar','google_sheets'} and t['approval_required']]
    assert protected and all(t['timeout_seconds']==120 and t['retry_policy']['max_retries']==0 for t in protected)
