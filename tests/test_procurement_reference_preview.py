"""Twelve approved P1-A cases: synthetic data, no stores, networks or startup."""
from copy import deepcopy
import hashlib
import importlib
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys

import pytest

from workflow_api import procurement_reference_preview as model
from workflow_api.data_query_engine import join_rows
from workflow_api.data_relationships import fingerprint
from workflow_api.service import ApiFailure

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / 'tests/fixtures/procurement-reference-preview-v1.json'


@pytest.fixture(autouse=True)
def no_external_io(monkeypatch):
    def denied(*args, **kwargs):
        raise AssertionError('P1-A attempted database/network/service I/O')
    monkeypatch.setattr(sqlite3, 'connect', denied)
    monkeypatch.setattr(socket.socket, 'connect', denied)
    monkeypatch.setattr(socket, 'create_connection', denied)
    import psycopg
    import pymongo
    from workflow_api.storage import WorkflowStore
    monkeypatch.setattr(psycopg, 'connect', denied)
    monkeypatch.setattr(pymongo, 'MongoClient', denied)
    monkeypatch.setattr(WorkflowStore, '__init__', denied)


def data():
    return json.loads(FIXTURE.read_text())


def auth(customer='subway'):
    return {'subject': {'workspace_id': 'client-' + customer, 'subject_id': customer + '-client'},
            'roles': ['viewer'], 'permissions': ['tools.read'],
            'scopes': ['workspace:read'], 'decision': 'allow'}


def seal(d):
    for source_key, source in d['sources'].items():
        keys = {model.record_identity(d['sources'][r['source']], r) for r in d['records'] if r['source'] == source_key}
        source['snapshot_sha256'] = fingerprint({
            'records': [r for r in d['records'] if r['source'] == source_key],
            'relationships': [r for r in d['relationships'] if r['subject_ref'] in keys]})
    d['integrity_sha256'] = fingerprint({k: v for k, v in d.items() if k != 'integrity_sha256'})
    return d


def refs(d):
    return {r['provenance']['locator'].split('/')[-1]: model.record_identity(d['sources'][r['source']], r) for r in d['records']}


def rekey(d):
    """Fixture-only rekey after deliberate identity changes; not production parsing."""
    original = data()
    old = refs(original)
    replace = {}
    for r in d['records']:
        label = r['provenance']['locator'].split('/')[-1]
        if r['parent'] in replace:
            r['parent'] = replace[r['parent']]
        if label in old:
            replace[old[label]] = model.record_identity(d['sources'][r['source']], r)
    for r in d['relationships']:
        r['subject_ref'] = replace.get(r['subject_ref'], r['subject_ref'])
        if r['target']:
            r['target']['parent'] = replace.get(r['target']['parent'], r['target']['parent'])
    return seal(d)


def request(d, label='po-a', **overrides):
    return {'root_record_ref': refs(d)[label], 'selected_REL_ids': sorted(model._DEFINITIONS),
            'include_structural': True, 'max_depth': 2, 'max_records': 25, **overrides}


def run(d=None, req=None, user=None, resolver=None, access=None):
    d = d if d is not None else data()
    user = user if user is not None else auth()
    owned = {s['connection_id']: deepcopy(s) for s in d['sources'].values()}
    def resolve(workspace, subject):
        return deepcopy(user) if (workspace, subject) == tuple(user['subject'][k] for k in ('workspace_id', 'subject_id')) else None
    def source(current, cid):
        if cid not in owned or current['subject'] != user['subject']:
            raise ApiFailure('DATA_SOURCE_NOT_FOUND', 'Not found.', 404)
        return deepcopy(owned[cid])
    return model.preview(user, resolver or resolve, access or source, d, req or request(d))


def failure(call, code=None, status=None):
    with pytest.raises(ApiFailure) as caught:
        call()
    if code:
        assert caught.value.code == code
    if status:
        assert caught.value.status == status
    assert str(caught.value) == 'The offline reference preview could not be validated.'
    return caught.value


def test_p1a_01_trusted_authority_and_both_tenant_directions():
    d = data()
    for user in [None, {}, {**auth(), 'decision': 'deny'}, {**auth(), 'permissions': []}, {**auth(), 'scopes': []}]:
        failure(lambda: model.preview(user, lambda *_: user, lambda *_: pytest.fail('source accessed'), d, request(d)), status=403)
    failure(lambda: model.preview(auth(), None, lambda *_: pytest.fail('source accessed'), d, request(d)), status=403)
    failure(lambda: run(resolver=lambda *_: auth('simpsons')), status=403)
    for customer, foreign in [('subway', 'simpsons'), ('simpsons', 'subway')]:
        fixture = data()
        s = fixture['sources']['finance']
        s.update(customer_id=customer, workspace_id='client-'+customer, owner_id=customer+'-client')
        rekey(fixture)
        assert run(fixture, user=auth(customer))['origin'] == 'synthetic_fixture'
        failure(lambda: run(fixture, user=auth(foreign), access=lambda *_: pytest.fail('foreign source accessed')), status=404)
        failure(lambda: run(fixture, user=auth(customer), access=lambda *_: None), status=404)
        # A sidecar connection ID cannot authorize itself even if its hash is valid.
        s['connection_id'] = 'foreign-source'
        seal(fixture)
        failure(lambda: run(fixture, user=auth(customer), access=lambda *_: False), status=404)
    failure(lambda: run(d, request(d, tenant='simpsons')))
    failure(lambda: run(d, request(d, root_record_ref='0'*64)), status=404)
    bad=data();bad['relationships'][0]['target']['source']='simpsons-source';seal(bad)
    failure(lambda: run(bad),status=404)
    failure(lambda: run(d, access=lambda *_: (_ for _ in ()).throw(RuntimeError('PRIVATE_CANARY'))), status=404)


def test_p1a_02_full_typed_identity_no_cross_snapshot_collision():
    d = data();record = d['records'][0];source = d['sources']['finance']
    baseline = model.record_identity(source, record)
    for key in ['customer_id', 'workspace_id', 'owner_id', 'source_instance_id', 'snapshot_id', 'schema_version', 'transform_version', 'identity_version']:
        assert model.record_identity({**source, key: source[key]+'-other'}, record) != baseline
    variants = [{'type':'integer','value':'1'}, {'type':'string','value':'1'},
                {'type':'uuid','value':'00000000-0000-0000-0000-000000000001'},
                {'type':'objectid','value':'0'*24}, {'type':'composite','value':[{'type':'integer','value':'1'}]}]
    assert len({model.record_identity(source, {**record,'native_key':v}) for v in variants}) == len(variants)
    for key in [{'type':'integer','value':True}, {'type':'boolean','value':True},
                {'type':'integer','value':'01'}, {'type':'integer','value':'-0'}, {'type':'string','value':''}]:
        bad=data();bad['records'][0]['native_key']=key;seal(bad)
        failure(lambda: run(bad))
    changed=data();changed['sources']['finance']['snapshot_id']='another-snapshot';rekey(changed)
    failure(lambda: run(changed, request(d)), status=404)
    assert refs(d)['line-a'] != refs(d)['line-b']


def test_p1a_03_connected_seven_definitions_and_exact_provenance():
    d=data();out=run(d);ids=refs(d)
    assert {r['record_ref'] for r in out['record_refs']} == set(ids.values())- {ids['po-b'],ids['line-b']}
    all_edges=out['verified_edges']+out['structural_edges']
    assert {e['REL_id'] for e in all_edges} == set(model._DEFINITIONS)
    assert len(out['verified_edges']) == 7 and len(out['structural_edges']) == 2
    for e in all_edges:
        definition=model._DEFINITIONS[e['REL_id']]
        assert e['definition_evidence_tier']==definition[3]
        assert e['definition_evidence_refs']==[definition[4]]
        assert e['definition_validation_extent_ref']==model._DEFINITION_HASHES[e['REL_id']]
        assert e['predicate']==definition[2]
        assert e['instance_validation_basis']=='synthetic_fixture' and e['assertion_scope']=='test_only'
        original=next(r for r in d['relationships'] if r['REL_id']==e['REL_id'] and r['subject_ref']==e['subject_ref'] and r['target']['native_key']==next(x['native_key'] for x in d['records'] if model.record_identity(d['sources'][x['source']],x)==e['object_ref']))
        assert e['provenance_ref']==fingerprint(original['provenance'])
    assert out['reference_issues']==[]
    assert out['source_snapshot_pins']==[fingerprint(d['sources']['finance'])]
    assert out['mapping_sha256']==d['mapping_sha256']
    assert out['architecture_sha256']==d['architecture_sha256']
    assert run(d,request(d,include_structural=False))['structural_edges']==[]
    assert out['completeness']=='complete_for_requested_fixture_traversal_only'


def test_p1a_04_receipt_to_own_parent_line_only():
    d=data();ids=refs(d)
    edge=next(r for r in d['relationships'] if r['REL_id']=='REL0164')
    edge['target']['parent']=ids['po-b'];seal(d)
    out=run(d,request(d,'received-line'))
    assert not any(e['REL_id']=='REL0164' for e in out['verified_edges'])
    assert any(i['code']=='parent_mismatch' for i in out['reference_issues'])
    d=data();d['records'][2]['parent']='0'*64;seal(d)
    failure(lambda: run(d),'REFERENCE_PARENT_INVALID')
    d=data();edge=next(r for r in d['relationships'] if r['REL_id']=='REL0164');edge['target']['parent']=None;seal(d)
    out=run(d,request(d,'received-line'))
    assert any(i['code']=='ambiguous' for i in out['reference_issues'])


def test_p1a_05_absent_dangling_ambiguous_distinct_and_no_promotion():
    observed=[]
    for mode in ['absent','dangling','ambiguous']:
        d=data()
        if mode=='ambiguous':
            edge=next(r for r in d['relationships'] if r['REL_id']=='REL0164');edge['target']['parent']=None;label='received-line'
        else:
            edge=next(r for r in d['relationships'] if r['REL_id']=='REL0064');label='po-a'
            if mode=='absent':edge['target']=None
            else:edge['target']['native_key']={'type':'integer','value':'999'}
        seal(d);out=run(d,request(d,label))
        assert any(i['code']==mode for i in out['reference_issues'])
        assert not any(e['REL_id']==edge['REL_id'] and e['subject_ref']==edge['subject_ref'] for e in out['verified_edges'])
        assert edge['definition_evidence_tier']=='verified_reference'
        observed.append(mode)
    assert len(set(observed))==3


def test_p1a_06_stage_array_and_reverse_membership_not_unioned():
    d=data();ids=refs(d)
    d['relationships']=[r for r in d['relationships'] if not (r['REL_id']=='REL0149' and r['target']['native_key']['value']=='6')];seal(d)
    out=run(d,request(d,'cycle'))
    assert any(e['REL_id']=='REL0069' and e['subject_ref']==ids['stage-b'] for e in out['verified_edges'])
    assert not any(e['REL_id']=='REL0149' and e['object_ref']==ids['stage-b'] for e in out['verified_edges'])
    assert {'subject_ref':ids['cycle'],'REL_id':'REL0149','code':'array_reverse_disagreement'} in out['reference_issues']


def test_p1a_07_evidence_tiers_not_status_or_foreign_key_authority():
    for tier in ['candidate','withheld']:
        d=data();edge=d['relationships'][0];edge['instance_evidence_tier']=tier
        if tier=='withheld':edge['target']=None
        seal(d);out=run(d,request(d,selected_REL_ids=['REL0064']))
        assert out['verified_edges']==[] and out['structural_edges']==[]
        assert out['reference_issues'][0]['code']==tier
        edge['approved']=True;seal(d);failure(lambda: run(d))
    d=data();e=next(r for r in d['relationships'] if r['REL_id']=='REL0157');e['instance_evidence_tier']='verified_reference';seal(d)
    failure(lambda: run(d),'REFERENCE_EVIDENCE_INVALID')
    d=data();d['relationships'][0]['definition_evidence_tier']='supported_derivation';seal(d)
    failure(lambda: run(d),'REFERENCE_EVIDENCE_INVALID')
    d=data();d['relationships'][0]['definition_evidence_refs']=['invented'];seal(d)
    failure(lambda: run(d),'REFERENCE_EVIDENCE_INVALID')
    d=data();d['relationships'][0]['assertion_scope']='production';seal(d)
    failure(lambda: run(d),'REFERENCE_EVIDENCE_INVALID')
    d=data();d['relationships'][0]['definition_validation_extent']['cardinality']='invented';seal(d)
    failure(lambda: run(d),'REFERENCE_EVIDENCE_INVALID')


def test_p1a_08_reference_only_no_sensitive_payload_or_error(caplog):
    d=data()
    canary='SYNTHETIC_PRIVATE_CANARY_123'
    for r in d['records']:
        r['payload']={'customer_name':canary,'vendor_name':canary,'status':canary,'amount':123,'comments':canary,'document':{'token':canary}}
    seal(d);out=run(d)
    text=json.dumps(out)
    assert canary not in text and canary not in caplog.text
    assert not any(k in text for k in ['customer_name','vendor_name','comments','native_key','locator','amount'])
    assert all(set(r)=={'record_ref','concept_id','provenance_ref'} for r in out['record_refs'])
    d['unexpected']=canary;seal(d);failure(lambda: run(d))
    assert canary not in caplog.text


def test_p1a_09_fresh_authority_source_and_snapshot_fences():
    d=data();calls=[]
    def revoke(*_):
        calls.append(1)
        return auth() if len(calls)==1 else None
    failure(lambda: run(d,resolver=revoke),status=403)
    calls=[]
    def source_revoke(*_):
        calls.append(1)
        return deepcopy(d['sources']['finance']) if len(calls)==1 else None
    failure(lambda: run(d,access=source_revoke),status=404)
    owned=deepcopy(d['sources']['finance'])
    for field in ['snapshot_id','snapshot_sha256','schema_version','identity_version']:
        bad=data();bad['sources']['finance'][field]='0'*64 if field=='snapshot_sha256' else 'changed'
        bad['integrity_sha256']=fingerprint({k:v for k,v in bad.items() if k!='integrity_sha256'})
        failure(lambda: run(bad,access=lambda *_: deepcopy(owned)),status=409)
    for field in ['mapping_sha256','architecture_sha256','integrity_sha256']:
        bad=data();bad[field]='0'*64
        if field!='integrity_sha256':seal(bad)
        failure(lambda: run(bad),status=409)
    bad=data();bad['records'][0]['payload']={'changed':'data'}
    bad['integrity_sha256']=fingerprint({k:v for k,v in bad.items() if k!='integrity_sha256'})
    failure(lambda: run(bad),status=409)


def test_p1a_10_bounds_cycles_duplicate_descriptors_and_determinism(monkeypatch):
    d=data();expected=run(d)
    assert run(d)==expected
    # The two directions of cycle/stage membership form a visited-set cycle.
    assert len({r['record_ref'] for r in expected['record_refs']})==len(expected['record_refs'])
    root_only=run(d,request(d,max_depth=0,max_records=1))
    assert len(root_only['record_refs'])==1 and root_only['verified_edges']==[] and root_only['structural_edges']==[]
    for overrides in [{'max_depth':3},{'max_depth':True},{'max_records':True},{'max_records':26},{'max_records':1}]:
        failure(lambda: run(d,request(d,**overrides)),'DATA_QUERY_LIMIT')
    bad=data();bad['records'][0]['payload']={'large':'x'*(256*1024)};seal(bad)
    failure(lambda: run(bad),'DATA_QUERY_LIMIT')
    bad=data();bad['records']*=6;seal(bad);failure(lambda: run(bad),'DATA_QUERY_LIMIT')
    bad=data();bad['relationships']*=6;seal(bad);failure(lambda: run(bad),'DATA_QUERY_LIMIT')
    bad=data();bad['records'].append(deepcopy(bad['records'][0]));seal(bad)
    failure(lambda: run(bad),'REFERENCE_IDENTITY_DUPLICATE')
    bad=data();bad['relationships'][0]['REL_id']='REL0060';seal(bad)
    failure(lambda: run(bad))
    bad=data();bad['records'][0]['concept_id']='PurchaseRequest'
    bad['integrity_sha256']=fingerprint({k:v for k,v in bad.items() if k!='integrity_sha256'})
    failure(lambda: run(bad,request(d)))
    bad=data();bad['relationships'].append(deepcopy(bad['relationships'][0]));seal(bad)
    failure(lambda: run(bad),'REFERENCE_DESCRIPTOR_DUPLICATE')
    bad=data();conflict=deepcopy(bad['relationships'][0]);conflict['target']=None
    bad['relationships'].append(conflict);seal(bad)
    failure(lambda: run(bad),'REFERENCE_DESCRIPTOR_CONFLICT')
    bad=data();duplicate=deepcopy(bad['records'][2]);duplicate['native_key']={'type':'integer','value':'99'}
    bad['records'].append(duplicate);seal(bad)
    failure(lambda: run(bad),'REFERENCE_IDENTITY_DUPLICATE')
    monkeypatch.setattr(model,'MAX_OUTPUT_BYTES',10)
    failure(lambda: run(d),'DATA_QUERY_LIMIT')


def test_p1a_11_existing_strict_joins_remain_strict():
    assert join_rows([{'fk':1}],[{'pk':1}],[('fk','pk')])[0]==[{'fk':1,'pk':1}]
    for left,right in [([{'fk':1}],[{'pk':1},{'pk':1}]),([{'fk':1}],[{'pk':None}]),
                       ([{'fk':None}],[{'pk':1}]),([{'fk':2}],[{'pk':1}]),([{'fk':'1'}],[{'pk':1}])]:
        with pytest.raises(ApiFailure) as caught:join_rows(left,right,[('fk','pk')])
        assert caught.value.code=='DATA_QUERY_JOIN_INVALID'
    d=data();d['relationships'][0]['target']=None;seal(d)
    assert any(i['code']=='absent' for i in run(d)['reference_issues'])


def test_p1a_12_import_and_execution_unwired_without_mutation(monkeypatch):
    d=data();before=deepcopy(d);user=auth();before_user=deepcopy(user)
    original_files=['workflow_api/client_isolation.py','workflow_api/data_sources.py','workflow_api/data_query_engine.py',
                    'workflow_api/main.py','workflow_api/live_providers.py','shared/contracts/auth-permissions-v1.json']
    hashes={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in original_files}
    def denied(*_args,**_kwargs):raise AssertionError('unexpected direct helper file I/O')
    with monkeypatch.context() as patch:
        patch.setattr('builtins.open',denied)
        importlib.reload(model)
        out=run(d,user=user)
    assert d==before and user==before_user and out['origin']=='synthetic_fixture'
    assert hashes=={p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in original_files}
    script='''import sys
def deny(event,args):
    if event in {'sqlite3.connect','socket.connect','subprocess.Popen','os.system'}:
        raise AssertionError('unexpected import I/O')
    if event=='open' and (isinstance(args[1],str) and any(c in args[1] for c in 'wax+') or isinstance(args[2],int) and args[2]&0x243):
        raise AssertionError('unexpected import write')
sys.addaudithook(deny)
import workflow_api.procurement_reference_preview
print('COLD_IMPORT_NO_IO')
'''
    env={k:v for k,v in os.environ.items() if not k.startswith(('BUILDER_','OPENAI_','GOOGLE_','GMAIL_','SMTP_','SLACK_'))}
    env['PYTHONDONTWRITEBYTECODE']='1'
    proc=subprocess.run([sys.executable,'-B','-c',script],cwd=ROOT,env=env,capture_output=True,text=True,timeout=30)
    assert proc.returncode==0,proc.stderr
    assert proc.stdout.strip()=='COLD_IMPORT_NO_IO'
    for path in ['workflow_api/main.py','workflow_api/live_providers.py','workflow_api/worker_control.py']:
        assert 'procurement_reference_preview' not in (ROOT/path).read_text()
