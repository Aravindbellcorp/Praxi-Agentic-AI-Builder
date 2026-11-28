"""Verified recovery uses original payload authority and a separate invocation."""
from copy import deepcopy
import json
import pytest
from runtime.sheet_recovery import reconcile
from runtime.service import RuntimeFailure
from tests.test_connected_action_plans import (connected,composition,investigation,retrieval,knowledge,reference,generation,foundation,auth,release,compile_run,decide,stored,complete)


def blocked(f):
    _,w,rid=compile_run(f)
    first=f.runner.advance(rid,f.x.a)
    assert first['status']=='paused_for_approval'
    f.http.fail_verification=True;decide(f,w,first)
    assert f.runner.advance(rid,f.x.a)['status']=='blocked'
    saved=stored(f,rid)
    assert saved['error_code']=='ACTION_EFFECT_UNVERIFIED'
    f.http.fail_verification=False
    return w,rid,saved


def test_reconciliation_preserves_failed_attempt_and_returns_scoped_verified_result(connected):
    f=connected;w,rid,before=blocked(f)
    original=before['node_invocations']['sheet']
    assert before['invocation_outcomes'][original]=='failed'
    result=reconcile(f.runner,rid,f.x.a)
    assert result['resumed'] and result['run']['status']=='queued'
    after=stored(f,rid);verification=after['node_invocations']['sheet']
    assert original!=verification and after['invocation_outcomes'][original]=='failed'
    assert after['execution_contracts'][original]==before['execution_contracts'][original]
    contract=after['execution_contracts'][verification]
    assert contract['request']['parent_invocation_id']==original
    assert contract['result']['status']=='completed'
    assert contract['result']['source_lineage']['verification_only'] is True
    ref=after['output_references']['sheet']
    assert ref['invocation_id']==verification and ref['workspace_id']==f.x.a['subject']['workspace_id']
    assert ref['output_digest']==contract['result']['output_digest']
    assert complete(f,w,rid)['status']=='completed'
    assert len(f.http.books)==1 and len(f.http.sent)==1
    assert sum(c['method']=='POST' and c['url'].endswith('/spreadsheets') for c in f.http.calls)==1


@pytest.mark.parametrize('change',['missing','payload'])
def test_unverified_runtime_intent_cannot_reconcile_provider_journal(connected,change):
    f=connected;_,rid,before=blocked(f)
    with f.general.store.transaction() as db:
        if change=='missing':db.execute('DELETE FROM runtime_action_effects WHERE run_id=?',(rid,))
        else:
            row=db.execute('SELECT action_key,document FROM runtime_action_effects WHERE run_id=?',(rid,)).fetchone()
            value=json.loads(row[1]);value['payload_digest']='0'*64
            db.execute('UPDATE runtime_action_effects SET document=? WHERE run_id=? AND action_key=?',(json.dumps(value),rid,row[0]))
    calls=len(f.http.calls)
    with pytest.raises(RuntimeFailure) as error:reconcile(f.runner,rid,f.x.a)
    assert error.value.code==('ACTION_RECEIPT_INVALID' if change=='missing' else 'APPROVAL_ACTION_MISMATCH')
    assert len(f.http.calls)==calls and len(f.http.books)==1 and not f.http.sent
    assert stored(f,rid)['status']=='blocked'
