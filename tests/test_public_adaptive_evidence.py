"""Controlled public receipts and bounded recovery; no network or provider calls."""
from copy import deepcopy
from hashlib import sha256
from types import SimpleNamespace
import pytest
from runtime.service import digest
from runtime.supplier_search import SEARCH, PAGE
from workflow_api.workflow_adaptive import evidence, public_receipt, revision_correction_checkpoint
from tests.test_subway_autonomy import subway, engine, installed, start, decision, drain


@pytest.mark.parametrize('tenant',['simpsons','subway'])
@pytest.mark.parametrize('page',[False,True])
def test_scoped_public_receipts_are_evidence_with_explicit_content_limits(tenant,page):
    tool = PAGE if page else SEARCH
    output = dict(url='https://example.org/guide',text='Public guidance.',content_sha256=sha256(b'Public guidance.').hexdigest(),emails=[]) if page else dict(results=[dict(title='Guide',url='https://example.org/guide',snippet='Public guidance.')])
    item=dict(state='completed',verified_receipt=True,output=output,output_fingerprint=digest(output),provenance_type='ACTUAL')
    cid='tool.'+tool['tool_id']
    workflow=dict(metadata=dict(connected_action_plan=dict(actions=[dict(action_id='search',capability_id=cid)]),connected_contracts={cid:dict(side_effect='read',output_schema=tool['output_schema'])}))
    catalog=SimpleNamespace(catalog=lambda auth:{},demo_context=None)
    runtime=SimpleNamespace(workflows=SimpleNamespace(subway_queries=SimpleNamespace(for_workflow=lambda w,a:catalog)))
    run=dict(run_id='test',workspace_id='client-'+tenant,subject_id=tenant+'-client',adaptive=dict(revision=1),action_instances=dict(search=item))
    ev,limits=evidence(runtime,None,run,workflow,{})
    assert len(ev)==1 and next(iter(ev.values()))['valid']
    assert limits[0]['code']==('PUBLIC_PAGE_TEXT' if page else 'PUBLIC_SEARCH_SNIPPETS_ONLY')
    item['output_fingerprint']='changed'
    assert not next(iter(evidence(runtime,None,run,workflow,{})[0].values()))['valid']
    item['verified_receipt']=False
    assert evidence(runtime,None,run,workflow,{})[0]=={}


@pytest.mark.parametrize('mutation',['synthetic','fingerprint','empty','http','malformed','page_hash'])
def test_public_receipt_rejects_forged_or_unusable_results(mutation):
    page=mutation=='page_hash';tool=PAGE if page else SEARCH
    output=dict(url='https://example.org',text='text',content_sha256='0'*64,emails=[]) if page else dict(results=[dict(title='Guide',url='https://example.org',snippet='Text')])
    item=dict(output=output,output_fingerprint=digest(output),provenance_type='ACTUAL')
    if mutation=='synthetic':item['provenance_type']='SYNTHETIC'
    if mutation=='empty':output['results']=[]
    if mutation=='http':output['results'][0]['url']='http://example.org'
    if mutation=='malformed':output['results'][0].pop('snippet')
    if mutation!='fingerprint':item['output_fingerprint']=digest(output)
    else:item['output_fingerprint']='wrong'
    assert not public_receipt(item,dict(output_schema=tool['output_schema']),page)


@pytest.mark.parametrize('repeat',[False,True])
@pytest.mark.parametrize('malformed',[{},{'actions':[],'completion_criteria':[],'missing_inputs':[]}])
def test_malformed_recovery_gets_one_durable_correction_and_no_replay(subway,repeat,malformed):
    f=subway;calls=[]
    def evaluate(ctx,**_):
        calls.append(deepcopy(ctx))
        if 'read' in ctx['completed_actions'] and (repeat or not ctx.get('decision_feedback')):
            return decision(ctx,choice='replan',proposal=deepcopy(malformed))
        result=decision(ctx)
        if 'read' in ctx['completed_actions']:
            result['assessment']['requirements'][0].update(status='verified',evidence_ids=[k for k,v in ctx['evidence'].items() if v['valid']])
            result['assessment'].update(completion_eligible=True,gaps=[])
        return result
    rid,_,_=start(f,evaluate)
    run=drain(f,rid)
    assert run['status']==('blocked' if repeat else 'completed'), run.get('error_code')
    assert run['adaptive']['revision']==1 and run['adaptive']['revisions']==[]
    corrected=[ctx for ctx in calls if ctx.get('decision_feedback',{} ) and ctx['decision_feedback']['code']=='ADAPTIVE_REVISION_INVALID']
    assert len(corrected)==1
    runtime=f.service.runtime_runner.runtime
    events=runtime.events(rid,f.auth)['items']
    assert len([e for e in events if e['event_type']=='adaptive.revision_correction_scheduled'])==1
    failures=[e for e in events if e['event_type']=='adaptive.evaluation_failed']
    assert failures[0]['details']['validation_stage'] in ('proposal_shape','action_count')
    assert run['action_instances']['read']['state']=='completed'
    with f.service.store.transaction(write=False) as db:
        assert db.execute('SELECT COUNT(*) FROM subway_query_receipts').fetchone()[0]==1
    if repeat:assert run['error_code']=='ADAPTIVE_REVISION_INVALID'


def test_revision_integrity_failure_cannot_enable_correction():
    from runtime.service import RuntimeFailure
    assert revision_correction_checkpoint(RuntimeFailure('ADAPTIVE_REVISION_INVALID','integrity failure'),{}, {}) is None
