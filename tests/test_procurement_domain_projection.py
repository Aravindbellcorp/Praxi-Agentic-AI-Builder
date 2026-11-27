"""Isolated metadata projections; actual source test is opt-in and never logs keys."""
from collections import Counter, defaultdict, deque
from copy import deepcopy
import gc
import hashlib
import json
import os
from pathlib import Path
import socket
import sqlite3
import sys
import weakref

import pytest

from scripts import validate_subway_procurement_domain as d
from workflow_api import procurement_domain_projection as model
from workflow_api import procurement_reference_preview as h
from workflow_api.service import ApiFailure

REAL=os.environ.get('SUBWAY_DOMAIN_REAL')=='1'
PREFLIGHT=os.environ.get('SUBWAY_SCHEMA_PREFLIGHT')=='1'


def need(condition,code='DOMAIN_INDEPENDENT_COMPARISON_FAILED'):
    if not condition:raise AssertionError(code)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def deny(*args,**kwargs):raise AssertionError('FORBIDDEN_EXTERNAL_IO')
    monkeypatch.setattr(socket.socket,'connect',deny);monkeypatch.setattr(sqlite3,'connect',deny)
    import psycopg,pymongo
    from workflow_api.storage import WorkflowStore
    monkeypatch.setattr(psycopg,'connect',deny);monkeypatch.setattr(pymongo,'MongoClient',deny)
    monkeypatch.setattr(WorkflowStore,'__init__',deny)
    if not (REAL or PREFLIGHT or REMAINING or COMPLETION):
        original=Path.open
        def safe(path,*args,**kwargs):
            if path.resolve()==d.base.ARCHIVE:raise AssertionError('SYNTHETIC_SOURCE_ACCESS')
            return original(path,*args,**kwargs)
        monkeypatch.setattr(Path,'open',safe)


def fixture():
    return {'purchaseorders':[
      {'_id':101,'purchaseRequestId':1,'items':[{'_id':'l1','prItemId':'prl'}], 'extraCharges':[{'_id':'c1'}]},
      {'_id':102,'purchaseRequestId':1,'items':[{'_id':'l1','prItemId':'prl'}], 'extraCharges':[]}],
      'purchaserequests':[{'_id':1,'purchaseOrderIds':[101,102], 'items':[{'_id':'prl','allocations':[{'allocationId':'allocation'}]}]}],
      'budgetreservations':[{'_id':20,'prId':1}], 'allocationmovements':[{'_id':30,'prId':1}]}


def projected(docs=None):
    docs=docs or fixture();nodes=[];refs=[];members={}
    for member,rows in docs.items():
        for ordinal,row in enumerate(rows,1):
            new,obs=d.project(member,row,ordinal);nodes+=new;refs+=obs
        members[member]={'sha256':hashlib.sha256(member.encode()).hexdigest(),'bytes':1000,'documents':len(rows)}
    return nodes,refs,members


def build(docs=None):
    nodes,refs,members=projected(docs)
    return d.sidecar(nodes,refs,members,d.metadata(),origin='derived_negative_case')


def request(sidecar,rels=None,root=None,depth=2,structural=True):
    source=sidecar['sources']['finance']
    return {'root_record_ref':root or next(h.record_identity(source,r) for r in sidecar['records'] if r['concept_id']=='PurchaseRequest'),
        'selected_REL_ids':rels or ['REL0060','REL0061','REL0070','REL0078','REL0158','REL0159','REL0166'],
        'max_depth':depth,'max_records':25,'include_structural':structural}


def run(sidecar=None,req=None,auth=None,resolver=None,access=None):
    sidecar=sidecar or build();a,r,s=d.base.test_authority(sidecar)
    return model.preview(auth or a,resolver or r,access or s,sidecar,req or request(sidecar))


def failure(call,code):
    try:call()
    except ApiFailure as e:need(e.code==code,'WRONG_SAFE_ERROR')
    else:raise AssertionError('EXPECTED_DENIAL')


def test_versioned_definition_records_and_pinned_metadata():
    result=model.definition_records(d.metadata())
    need(result['version']==model.VERSION and len(result['records'])>=10)
    need('ApprovalCycle' not in {r['id'] for r in result['records']})
    need(result['revision']==model.definition_records(d.metadata())['revision'])


def test_pr_to_many_orders_requests_are_not_cycles():
    result=run();edges=result['verified_edges']
    need(sum(e['REL_id']=='REL0061' for e in edges)==2)
    need(sum(e['REL_id']=='REL0060' for e in edges)==2)
    need(not any(r['concept_id']=='ApprovalCycle' for r in result['record_refs']))
    need(result['origin']=='derived_negative_case' and all(e['assertion_scope']=='test_only' for e in edges))


def test_parent_identity_and_repeated_child_keys_remain_distinct():
    s=build();rows=[r for r in s['records'] if r['concept_id']=='POLine'];source=s['sources']['finance']
    need(rows[0]['native_key']==rows[1]['native_key'] and h.record_identity(source,rows[0])!=h.record_identity(source,rows[1]))
    need(sum(e['REL_id']=='REL0166' for e in run(s)['verified_edges'])==2)


def test_metadata_deny_payload_and_privacy_canaries():
    docs=fixture();docs['purchaseorders'][0].update(creatorName='PRIVATE_CANARY',amount=98765,document={'password':'PRIVATE_CANARY'})
    a=projected(docs);b=projected();need(a==b)
    s=build(docs);output=json.dumps(run(s));need('PRIVATE_CANARY' not in output and '98765' not in output)
    s['records'][0]['payload']={'name':'PRIVATE_CANARY'};model.seal(s)
    failure(lambda:run(s),'REFERENCE_PREVIEW_INVALID')


@pytest.mark.parametrize('workspace,owner',[('client-simpsons','subway-client'),('client-subway','foreign')])
def test_tenant_and_owner_denied(workspace,owner):
    s=build();auth,_,_=d.base.test_authority(s);auth['subject']={'workspace_id':workspace,'subject_id':owner}
    failure(lambda:run(s,auth=auth,resolver=lambda *args:auth),'DATA_SOURCE_NOT_FOUND')


def test_current_authority_revocation_and_foreign_generation():
    s=build();auth,_,access=d.base.test_authority(s);calls=[]
    def resolve(*args):calls.append(1);return auth if len(calls)==1 else None
    failure(lambda:run(s,resolver=resolve,access=access),'OPERATION_NOT_AUTHORIZED')
    s['sources']['finance']['source_instance_id']='historical_finance';model.seal(s)
    failure(lambda:run(s),'DATA_SOURCE_NOT_FOUND')


@pytest.mark.parametrize('state',['missing','null','dangling','unsupported','candidate','withheld'])
def test_unresolved_states_preserved_without_fabrication(state):
    docs=fixture()
    if state=='missing':del docs['budgetreservations'][0]['prId']
    elif state=='null':docs['budgetreservations'][0]['prId']=None
    elif state=='dangling':docs['budgetreservations'][0]['prId']=99
    s=build(docs);r=next(r for r in s['relationships'] if r['REL_id']=='REL0070')
    if state in {'candidate','withheld'}:
        r['instance_evidence_tier']=state
        if state=='withheld':r['target']=None;r['instance_validation_extent']['matched_count']=0
    if state=='unsupported':r['target']=None;r['provenance']['selector_state']=state;r['instance_validation_extent']['matched_count']=0
    model.seal(s)
    root=r['subject_ref'];result=run(s,request(s,root=root,rels=['REL0070']))
    code='absent' if state in {'missing','null'} else state
    need(any(i['code']==code for i in result['reference_issues']))
    need(not result['verified_edges'])
    if state in {'missing','null'}:need(result['reference_issues'][0]['selector_state']==state)


def test_evidence_and_snapshot_tampering_fail_closed():
    s=build();s['relationships'][0]['definition_evidence_tier']='supported_derivation';model.seal(s)
    failure(lambda:run(s),'REFERENCE_EVIDENCE_INVALID')
    s=build();s['sources']['finance']['snapshot_id']='sha256:'+'0'*64;model.seal(s)
    failure(lambda:run(s),'SOURCE_VERSION_STALE')


def test_ambiguous_and_misparented_children():
    docs=fixture();docs['purchaserequests'][0]['items'].append({'_id':'prl','allocations':[]})
    s=build(docs);rel=next(r for r in s['relationships'] if r['REL_id']=='REL0166')
    result=run(s,request(s,root=rel['subject_ref']));need(any(i['code']=='ambiguous' and i['REL_id']=='REL0166' for i in result['reference_issues']))
    docs=fixture();docs['purchaserequests'].append({'_id':2,'purchaseOrderIds':[],'items':[{'_id':'foreign','allocations':[]}]})
    docs['purchaseorders'][0]['items'][0]['prItemId']='foreign'
    s=build(docs);rel=next(r for r in s['relationships'] if r['REL_id']=='REL0166')
    result=run(s,request(s,root=rel['subject_ref']));need(any(i['code']=='dangling' and i['REL_id']=='REL0166' for i in result['reference_issues']))


def test_approval_and_receipt_charge_extensions_synthetic_only():
    nodes,refs,members=projected()
    pr=next(n for n in nodes if n[0]=='PurchaseRequest');po=next(n for n in nodes if n[0]=='PurchaseOrder');charge=next(n for n in nodes if n[0]=='POCharge')
    cycle=('ApprovalCycle',500,None,None,None,1);stage=('ApprovalStage',600,None,None,None,1)
    grn=('GoodsReceipt',700,None,None,None,1);received=('ReceivedCharge','rc',grn,'receivedExtraCharges[]',0,1)
    nodes += [cycle,stage,grn,received]
    refs += [('REL0065',pr,'ApprovalCycle',500,None,'observed',None),('REL0151',pr,'ApprovalCycle',500,None,'observed',0),
      ('REL0069',stage,'ApprovalCycle',500,None,'observed',None),('REL0149',cycle,'ApprovalStage',600,None,'observed',0),
      ('REL0066',grn,'PurchaseOrder',po[1],None,'observed',None),('REL0162',grn,'ReceivedCharge','rc',grn,'observed',0),
      ('REL0165',received,'POCharge',charge[1],po,'observed',None)]
    for m in ['approvals','stages','grns']:members[m]={'sha256':'1'*64,'bytes':100,'documents':1}
    s=d.sidecar(nodes,refs,members,d.metadata(),origin='derived_negative_case')
    root=next(h.record_identity(s['sources']['finance'],r) for r in s['records'] if r['concept_id']=='ReceivedCharge')
    result=run(s,request(s,root=root,rels=['REL0066','REL0162','REL0165','REL0161']))
    need(any(e['REL_id']=='REL0165' for e in result['verified_edges']))
    result=run(s,request(s,rels=['REL0065','REL0151','REL0069','REL0149']))
    need(sum(e['REL_id']=='REL0065' for e in result['verified_edges'])==1)
    need(all(e['assertion_scope']=='test_only' for e in result['verified_edges']))


def test_bounds_determinism_and_strict_join_preservation():
    s=build();a=run(s);shuffled=deepcopy(s);shuffled['records'].reverse();shuffled['relationships'].reverse();model.seal(shuffled)
    need(run(shuffled)==a)
    failure(lambda:run(s,{**request(s),'max_depth':3}),'DATA_QUERY_LIMIT')
    failure(lambda:run(s,{**request(s),'max_records':1}),'DATA_QUERY_LIMIT')
    from workflow_api.data_query_engine import join_rows
    failure(lambda:join_rows([{'fk':1}],[{'pk':2}],[('fk','pk')]),'DATA_QUERY_JOIN_INVALID')


def test_native_type_no_bool_coercion_and_no_lost_occurrences():
    for value in [True,'1']:
        docs=fixture();docs['purchaseorders'][0]['purchaseRequestId']=value
        with pytest.raises(d.base.Blocked,match='DOMAIN_SCHEMA_INCOMPATIBLE'):projected(docs)
    docs=fixture();docs['purchaseorders'][0]['items'].append({'_id':'l1','prItemId':'prl'})
    nodes,refs,_=projected(docs);need(sum(n[0]=='POLine' for n in nodes)==3)
    need(sum(o[0]=='REL0166' for o in refs)==3)


# Independent source projection: deliberately no d.project/targets/choose or helper
# identity/matching functions. Sharing the BSON decoder and pinned metadata is allowed.
def oracle_project(member,doc,ordinal):
    kinds={'purchaseorders':'PurchaseOrder','purchaserequests':'PurchaseRequest','budgetreservations':'BudgetReservation','allocationmovements':'AllocationMovement'}
    def required(row,key,typ):
        need(key in row and type(row[key]) is typ,'ORACLE_SCHEMA_INCOMPATIBLE');return row[key]
    def selector(row,key,typ):
        if key not in row:return 'missing',None
        if row[key] is None:return 'null',None
        return 'observed',required(row,key,typ)
    root=(kinds[member],required(doc,'_id',int),None,None,None,ordinal)
    nodes=[root];obs=[]
    if member=='purchaseorders':
        state,pr=selector(doc,'purchaseRequestId',int);obs.append(('REL0060',root,'PurchaseRequest',pr,None,state,None))
        for index,line in enumerate(required(doc,'items',list)):
            child=('POLine',required(line,'_id',str),root,'items[]',index,ordinal);nodes.append(child)
            obs.append(('REL0157',root,'POLine',child[1],root,'observed',index))
            state2,key=selector(line,'prItemId',str);obs.append(('REL0166',child,'PRLine',key,(state,pr),state2,index))
        for index,line in enumerate(required(doc,'extraCharges',list)):
            child=('POCharge',required(line,'_id',str),root,'extraCharges[]',index,ordinal);nodes.append(child)
            obs.append(('REL0161',root,'POCharge',child[1],root,'observed',index))
    elif member=='purchaserequests':
        for i,key in enumerate(required(doc,'purchaseOrderIds',list)):
            need(type(key) is int,'ORACLE_SCHEMA_INCOMPATIBLE');obs.append(('REL0061',root,'PurchaseOrder',key,None,'observed',i))
        for i,line in enumerate(required(doc,'items',list)):
            child=('PRLine',required(line,'_id',str),root,'items[]',i,ordinal);nodes.append(child)
            obs.append(('REL0158',root,'PRLine',child[1],root,'observed',i))
            for j,row in enumerate(required(line,'allocations',list)):
                allocation=('StoreAllocation',required(row,'allocationId',str),child,'allocations[]',j,ordinal);nodes.append(allocation)
                obs.append(('REL0159',child,'StoreAllocation',allocation[1],child,'observed',j))
    else:
        state,key=selector(doc,'prId',int)
        obs.append(('REL0070' if member=='budgetreservations' else 'REL0078',root,'PurchaseRequest',key,None,state,None))
    return nodes,obs


def oracle_truth(nodes,observations,budget):
    table=defaultdict(list)
    for n in nodes:table[(n[0],type(n[1]),n[1])].append(n)
    counts={r:Counter() for r in d.RELATIONS};hashes={r:hashlib.sha256() for r in d.RELATIONS};raw=[]
    for i,o in enumerate(observations):
        rel,subject,kind,key,parent,state,_=o
        matches=[] if state!='observed' else list(table.get((kind,type(key),key),()))
        if rel=='REL0166':
            roots=table.get(('PurchaseRequest',type(parent[1]),parent[1]),[]) if parent and parent[0]=='observed' else []
            matches=[n for n in matches if n[2]==roots[0]] if len(roots)==1 else []
        elif parent is not None:matches=[n for n in matches if n[2]==parent and (rel not in {'REL0157','REL0158','REL0159','REL0161'} or n[4]==o[6])]
        status=state if state!='observed' else 'matched' if len(matches)==1 else 'dangling' if not matches else 'ambiguous'
        counts[rel][status]+=1;counts[rel]['observations']+=1
        hashes[rel].update(json.dumps([o,sorted(matches,key=repr)],sort_keys=True,separators=(',',':')).encode())
        raw.append((o,matches))
        if i%256==0:budget.check(1_048_576,51)
    return {k:dict(v) for k,v in counts.items()},{k:v.hexdigest() for k,v in hashes.items()},raw


def oracle_selection(nodes,raw,budget):
    def top(n):
        while n[2] is not None:n=n[2]
        return n
    adjacency=defaultdict(set);physical=defaultdict(list);descriptors=defaultdict(list)
    positions={n:i for i,n in enumerate(nodes)}
    for n in nodes:physical[top(n)].append(n)
    for i,(o,targets) in enumerate(raw):
        a=top(o[1]);descriptors[a].append(o)
        for target in targets:
            b=top(target);adjacency[a].add(b);adjacency[b].add(a)
        if i%256==0:budget.check(1_048_576,52)
    seen=set();ranked=[]
    for root in physical:
        if root in seen:continue
        reached={root};queue=[root]
        while queue:
            for neighbor in adjacency[queue.pop()]:
                if neighbor not in reached:reached.add(neighbor);queue.append(neighbor)
        seen|=reached
        size=sum(len(physical[x]) for x in reached)
        if size>25:continue
        component=sorted([n for x in reached for n in physical[x]],key=positions.get)
        counts=Counter(n[0] for n in component)
        if counts['PurchaseRequest']!=1 or counts['PurchaseOrder']<2 or any(not counts[x] for x in ['PRLine','StoreAllocation','BudgetReservation','AllocationMovement']):continue
        # Preserve original observation order, not DFS iteration order.
        selected_set=set(component);refs=[o for o,_ in raw if o[1] in selected_set]
        if len(refs)>50 or any(n[4] is not None and n[4]>=50 for n in component) or any(o[6] is not None and o[6]>=50 for o in refs):continue
        pr=next(n for n in component if n[0]=='PurchaseRequest')
        ranked.append(((len(component),str(pr[1])),component,refs))
    need(bool(ranked),'NO_ORACLE_BOUNDED_COMPONENT');ranked.sort(key=lambda v:v[0])
    return ranked[0][1],ranked[0][2]


def independent_identity(source,node,cache):
    if node in cache:return cache[node]
    member={'PurchaseOrder':'purchaseorders','POLine':'purchaseorders','POCharge':'purchaseorders',
      'PurchaseRequest':'purchaserequests','PRLine':'purchaserequests','StoreAllocation':'purchaserequests',
      'BudgetReservation':'budgetreservations','AllocationMovement':'allocationmovements',
      'GoodsReceipt':'grns','ReceiptLine':'grns','ReceivedCharge':'grns',
      'ApprovalCycle':'approvals','ApprovalStage':'stages'}[node[0]]
    binding='finance_v2.'+member
    if node[0] in {'POLine','PRLine'}:binding='nested:'+binding+'.items[]'
    if node[0]=='ReceiptLine':binding='nested:'+binding+'.receivedItems[]'
    if node[0]=='ReceivedCharge':binding='nested:'+binding+'.receivedExtraCharges[]'
    if node[0]=='POCharge':binding='nested:'+binding+'.extraCharges[]'
    if node[0]=='StoreAllocation':binding='nested:'+binding+'.items[].allocations[]'
    key={'type':'integer' if type(node[1]) is int else 'string','value':str(node[1]) if type(node[1]) is int else node[1]}
    body={'identity_version':'subway.procurement-approval.reference.v1',
        'scope':{k:source[k] for k in ['customer_id','workspace_id','owner_id','source_instance_id','snapshot_id','schema_version','transform_version','identity_version']},
        'binding':binding,'native_key':key,'parent':None if node[2] is None else independent_identity(source,node[2],cache),
        'path':node[3],'index':node[4]}
    cache[node]=hashlib.sha256(json.dumps(body,sort_keys=True,separators=(',',':')).encode()).hexdigest();return cache[node]


def compare(selected,raw,sidecar,budget):
    cache={};source=sidecar['sources']['finance'];ids={n:independent_identity(source,n,cache) for n in selected}
    need(set(ids.values())=={h.record_identity(source,r) for r in sidecar['records']},'IDENTITY_OR_PROVENANCE_LOST')
    relevant=[(o,t) for o,t in raw if o[1] in ids]
    relations=list(d.RELATIONS);groups=[relations[:7],relations[7:]];comparisons=0
    for node,root in ids.items():
        for depth in range(3):
            for structural in (False,True):
                for group in groups:
                    edges=[];issues=set()
                    for o,targets in relevant:
                        rel,subject,_,_,_,state,_=o
                        if rel not in group:continue
                        if state!='observed' or len(targets)!=1:
                            issues.add((ids[subject],rel,'absent' if state!='observed' else 'dangling' if not targets else 'ambiguous'));continue
                        tier='supported_derivation' if rel in {'REL0157','REL0158','REL0159','REL0161'} else 'verified_reference'
                        if structural or tier=='verified_reference':edges.append((rel,ids[subject],ids[targets[0]],tier))
                    reached={root};frontier={root}
                    for _ in range(depth):
                        following={b for _,a,b,_ in edges if a in frontier}|{a for _,a,b,_ in edges if b in frontier}
                        frontier=following-reached;reached|=following
                    req=request(sidecar,group,root,depth,structural)
                    budget.check(8_388_608,53);result=run(sidecar,req)
                    actual={(e['REL_id'],e['subject_ref'],e['object_ref'],e['instance_evidence_tier']) for e in result['verified_edges']+result['structural_edges']}
                    need(actual=={e for e in edges if e[1] in reached and e[2] in reached},'TRAVERSAL_EDGE_MISMATCH')
                    need(len(result['verified_edges'])+len(result['structural_edges'])==sum(e[1] in reached and e[2] in reached for e in edges),'TRAVERSAL_MULTIPLICITY_MISMATCH')
                    need({r['record_ref'] for r in result['record_refs']}==reached,'TRAVERSAL_RECORD_MISMATCH')
                    need({(i['subject_ref'],i['REL_id'],i['code']) for i in result['reference_issues']}=={i for i in issues if i[0] in reached},'TRAVERSAL_ISSUE_MISMATCH')
                    comparisons+=1
    return comparisons


def test_independent_oracle_projection_and_fault_injection():
    nodes,refs,_=projected();budget=d.base.Budget()
    try:
        expected_nodes=[];expected_refs=[]
        for m,rows in fixture().items():
            for ordinal,row in enumerate(rows,1):
                ns,rs=oracle_project(m,row,ordinal);expected_nodes+=ns;expected_refs+=rs
        need(expected_nodes==nodes and expected_refs==refs)
        a,b=d.summarize(nodes,refs,budget);x,y,truth=oracle_truth(expected_nodes,expected_refs,budget)
        need(a==x and b==y)
        for mutation in [refs[:-1],refs+[refs[-1]]]:
            bad,_=d.summarize(nodes,mutation,budget);need(bad!=x,'ORACLE_FAILED_TO_DETECT_FAULT')
        need(compare(nodes,truth,build(),budget)>0)
    finally:budget.close()


def test_complete_component_and_bounds_no_truncation():
    nodes,refs,_=projected();budget=d.base.Budget()
    try:
        selected,obs,_=d.choose(nodes,refs,budget);need(selected==nodes and obs==refs)
        _,_,truth=oracle_truth(nodes,refs,budget);ns,rs=oracle_selection(nodes,truth,budget)
        need(ns==selected and rs==obs)
        docs=fixture();docs['allocationmovements'] += [{'_id':x,'prId':1} for x in range(1000,1030)]
        ns,rs,_=projected(docs)
        with pytest.raises(d.base.Blocked,match='NO_BOUNDED_PR_COMPONENT'):d.choose(ns,rs,budget)
    finally:budget.close()


@pytest.mark.skipif(not REAL,reason='Offline actual-source validation requires SUBWAY_DOMAIN_REAL=1')
def test_actual_finance_v2_domain():
    previous=d.REPORT.read_text();preflight_receipt=json.loads(previous)
    need(preflight_receipt.get('status')=='schema_preflight_passed_pending_validation' and
         'schema_correction_validation_attempt' not in preflight_receipt,'NO_APPROVED_UNUSED_SCHEMA_PREFLIGHT')
    preflight=preflight_receipt['schema_preflight_attempt']
    need(preflight['status']=='passed' and preflight['invalid_field_occurrences']==0 and
         preflight['projector_sha256']==hashlib.sha256((d.ROOT/'workflow_api/procurement_domain_projection.py').read_bytes()).hexdigest(),
         'PROJECTOR_CHANGED_AFTER_SCHEMA_PREFLIGHT')
    d.install_io_guard();budget=d.base.Budget();report={'status':'blocked_not_complete','scope':'four_collection_offline_reference_projection'}
    try:
        # Validate pinned definition metadata before retaining source-wide tuples.
        # Same Budget/tracing lifetime: this avoids overlapping an unrelated full
        # JSON decoder temporary with the source index; nothing is hidden/reset.
        budget.phase('definition_metadata');budget.check(48_000_000,82)
        catalog=d.metadata();definitions=model.definition_records(catalog);del definitions
        budget.check(category=83)
        nodes,observations,members=d.production(budget)
        need(members==preflight['members'],'SOURCE_CHANGED_AFTER_SCHEMA_PREFLIGHT')
        report['members']=members
        budget.phase('population_reference_checks');budget.check(8_388_608,54)
        counts,digests=d.summarize(nodes,observations,budget)
        selected,refs,excluded=d.choose(nodes,observations,budget)
        sidecar=d.sidecar(selected,refs,members,catalog)
        selected_counts=Counter(n[0] for n in selected)
        del nodes,observations,catalog;gc.collect();budget.phase('independent_domain_reread')
        oracle_nodes=[];oracle_observations=[];oracle_members={}
        for member,ordinal,doc,manifest in d.read_documents(budget,'oracle'):
            if doc is None:oracle_members[member]=manifest;continue
            ns,rs=oracle_project(member,doc,ordinal);oracle_nodes.extend(ns);oracle_observations.extend(rs)
            del doc,ns,rs
        need(oracle_members==members,'MEMBER_HASH_DISAGREEMENT')
        budget.phase('independent_domain_reference_checks');budget.check(8_388_608,55)
        expected_counts,expected_digests,raw=oracle_truth(oracle_nodes,oracle_observations,budget)
        need(expected_counts==counts and expected_digests==digests,'POPULATION_REFERENCE_DISAGREEMENT')
        expected_nodes,expected_refs=oracle_selection(oracle_nodes,raw,budget)
        need(expected_nodes==selected and expected_refs==refs,'COMPLETE_COMPONENT_DISAGREEMENT')
        selected_raw=[(o,t) for o,t in raw if o[1] in set(selected)]
        # Physical records/provenance and selectors compared directly, not just totals.
        need(sidecar['snapshot_manifest']['selection_digest']==d.fingerprint({'nodes':expected_nodes,'observations':expected_refs}),'SELECTION_PIN_DISAGREEMENT')
        max_po=max(sum(o[0]=='REL0061' and o[1]==n for o in oracle_observations) for n in oracle_nodes if n[0]=='PurchaseRequest')
        del oracle_nodes,oracle_observations,raw;gc.collect();budget.phase('selected_helper_traversal')
        comparisons=compare(selected,selected_raw,sidecar,budget)
        selected_matched=Counter(o[0] for o,t in selected_raw if len(t)==1)
        selected_issues=Counter('absent' if o[5]!='observed' else 'dangling' if not t else 'ambiguous' for o,t in selected_raw if o[5]!='observed' or len(t)!=1)
        need(max_po>1,'ONE_TO_MANY_NOT_VERIFIED')
        report.update(status='passed_bounded_offline_domain',members=members,archive_sha256=d.base.ARCHIVE_SHA,
            independently_compared_population_counts=counts,reference_truth_sha256=digests,
            max_observed_pr_po_array_occurrences=max_po,selection_digest=sidecar['snapshot_manifest']['selection_digest'],
            selected_concepts=dict(selected_counts),selected_records=len(selected),selected_descriptors=len(refs),
            selected_reference_matches=dict(selected_matched),selected_unresolved=dict(selected_issues),
            traversal_comparisons=comparisons,excluded_components=excluded,
            actual_scope=list(d.RELATIONS),
            synthetic_only_extensions=['REL0065','REL0151','REL0162','REL0165'],
            limitations=['Reference metadata only; no business payload or monetary calculations.',
              'Actual population counts do not imply helper traversal of all source records.',
              'Only one complete bounded PR component traversed; other components remain outside helper acceptance.',
              'Approval/GRN stage and receipt-line actual evidence remains historical P1-B; not re-certified here.',
              'No budget/store/master/accounting links, live integration or production readiness.'])
        report['memory']=budget.summary()
    except d.base.Blocked as e:
        report.update(code=e.code,diagnostics=e.diagnostics)
        raise AssertionError('DOMAIN_VALIDATION_STOPPED') from None
    except Exception:
        report.update(code='DOMAIN_INDEPENDENT_ACCEPTANCE_FAILED')
        raise AssertionError('DOMAIN_INDEPENDENT_ACCEPTANCE_FAILED') from None
    finally:
        if 'memory' not in report:
            report['memory']={'cap_bytes':d.base.MAX_BYTES,'phases':deepcopy(budget.phases),'passes':deepcopy(budget.passes)}
        budget.close()
        receipt={'status':'bounded_domain_validation_passed_pending_final_checks' if report['status']=='passed_bounded_offline_domain' else 'blocked_domain_validation',
            'schema_preflight_receipt_sha256':hashlib.sha256(previous.encode()).hexdigest(),
            'schema_preflight_receipt_utf8':previous,
            'schema_correction_validation_attempt':report}
        d.REPORT.write_text(json.dumps(receipt,indent=2,sort_keys=True)+'\n')


def test_array_occurrence_multiplicity_is_not_deduplicated():
    docs=fixture();docs['purchaserequests'][0]['purchaseOrderIds'].append(101)
    result=run(build(docs));need(sum(e['REL_id']=='REL0061' for e in result['verified_edges'])==3)


def test_synthetic_memory_admission_and_full_size_projection():
    budget=d.base.Budget()
    try:
        nodes=[];refs=[]
        # Same source-scale record/line counts, entirely invented IDs/payloads.
        for i in range(5892):
            doc={'_id':i+10000,'items':[{'_id':'line-'+str(i)+'-'+str(j)} for j in range(4)],'extraCharges':[]}
            ns,rs=d.project('purchaseorders',doc,i+1);nodes.extend(ns);refs.extend(rs)
            if i%128==0:budget.check(1_048_576,62)
        budget.phase('synthetic_reference_checks')
        counts,_=d.summarize(nodes,refs,budget);need(counts['REL0060']['missing']==5892)
        need(budget.summary()['whole_run_accounted_peak_bytes']<64_000_000)
        with pytest.raises(d.base.Blocked,match='OFFLINE_INDEX_LIMIT'):budget.check(64_000_001)
    finally:budget.close()


def test_allocation_uses_documented_allocation_id_not_invented_underscore_id():
    docs=fixture();nodes,_,_=projected(docs)
    allocation=next(n for n in nodes if n[0]=='StoreAllocation')
    need(allocation[1]=='allocation' and allocation[2][0]=='PRLine' and allocation[4]==0)
    docs['purchaserequests'][0]['items'][0]['allocations'][0]={'_id':'invented'}
    with pytest.raises(d.base.Blocked,match='DOMAIN_SCHEMA_INCOMPATIBLE'):projected(docs)


def test_cross_source_reference_denied_and_projection_is_immutable():
    sidecar=build();before=deepcopy(sidecar);run(sidecar);need(sidecar==before)
    rel=next(r for r in sidecar['relationships'] if r['REL_id']=='REL0070')
    rel['target']['source']='foreign';model.seal(sidecar)
    failure(lambda:run(sidecar),'DATA_SOURCE_NOT_FOUND')


def test_unpinned_definitions_and_tampered_provenance_denied():
    metadata=d.metadata();metadata['REL0060']['cardinality']='invented one-to-one'
    failure(lambda:model.definition_records(metadata),'REFERENCE_EVIDENCE_INVALID')
    sidecar=build();sidecar['records'][0]['provenance']['document_ordinal']=99999;model.seal(sidecar)
    failure(lambda:run(sidecar),'REFERENCE_EVIDENCE_INVALID')


def test_v3_concepts_do_not_leak_into_legacy_contract():
    sidecar=build();sidecar['version']=h.SNAPSHOT_VERSION;model.seal(sidecar)
    failure(lambda:h.preview(*d.base.test_authority(sidecar),sidecar,request(sidecar)),'REFERENCE_PREVIEW_INVALID')


def test_reusable_grn_approval_and_charge_projection_without_snapshot():
    grn={'_id':10,'purchaseOrderId':101,'receivedItems':[{'_id':'r','poItemId':'l1'}],
         'receivedExtraCharges':[{'_id':'rc','poExtraChargeId':'c1'}], 'performedByName':'PRIVATE_CANARY'}
    nodes,refs=model.project_reference_records('grns',grn,1)
    need([n[0] for n in nodes]==['GoodsReceipt','ReceiptLine','ReceivedCharge'])
    need({o[0] for o in refs}=={'REL0066','REL0160','REL0164','REL0162','REL0165'})
    need('PRIVATE_CANARY' not in json.dumps([nodes,refs]))
    cycles,forward=model.project_reference_records('approvals',{'_id':50,'stages':[60,61]},1)
    stages,reverse=model.project_reference_records('stages',{'_id':60,'approvalId':50},1)
    need(cycles[0][0]=='ApprovalCycle' and stages[0][0]=='ApprovalStage')
    need(sum(o[0]=='REL0149' for o in forward)==2 and reverse[0][0]=='REL0069')
    _,pr_refs=model.project_reference_records('purchaserequests',fixture()['purchaserequests'][0],1)
    need(any(o[0]=='REL0065' and o[5]=='missing' for o in pr_refs))


def test_reusable_seven_collection_projection_to_same_resolver_synthetic():
    docs=fixture();docs['purchaseorders'][0]['approvalId']=50
    docs['purchaserequests'][0].update(approvalId=50,previousApprovalIds=[])
    docs.update(grns=[{'_id':10,'purchaseOrderId':101,'receivedItems':[{'_id':'r','poItemId':'l1'}],
                      'receivedExtraCharges':[{'_id':'rc','poExtraChargeId':'c1'}]}],
                approvals=[{'_id':50,'stages':[60]}],stages=[{'_id':60,'approvalId':50}])
    nodes=[];refs=[];members={}
    for member,rows in docs.items():
        for ordinal,row in enumerate(rows,1):
            ns,rs=model.project_reference_records(member,row,ordinal);nodes.extend(ns);refs.extend(rs)
        members[member]={'sha256':'1'*64,'bytes':1000,'documents':len(rows)}
    sidecar=d.sidecar(nodes,refs,members,d.metadata(),origin='derived_negative_case')
    root=next(h.record_identity(sidecar['sources']['finance'],r) for r in sidecar['records'] if r['concept_id']=='GoodsReceipt')
    result=run(sidecar,request(sidecar,root=root,rels=['REL0066','REL0160','REL0164','REL0162','REL0165']))
    need({e['REL_id'] for e in result['verified_edges']}=={'REL0066','REL0164','REL0165'})
    need(not result['reference_issues'])


def test_misparented_selector_is_an_issue_not_an_asserted_edge():
    docs=fixture();docs['purchaserequests'].append({'_id':2,'purchaseOrderIds':[],
        'items':[{'_id':'foreign','allocations':[]}]})
    sidecar=build(docs);source=sidecar['sources']['finance']
    foreign=next(r for r in sidecar['records'] if r['concept_id']=='PRLine' and r['native_key']['value']=='foreign')
    rel=next(r for r in sidecar['relationships'] if r['REL_id']=='REL0166')
    rel['target']['native_key']=foreign['native_key'];rel['target']['parent']=foreign['parent']
    rel['instance_validation_extent']['matched_count']=1;model.seal(sidecar)
    result=run(sidecar,request(sidecar,root=rel['subject_ref'],rels=['REL0060','REL0166']))
    need(any(i['code']=='parent_mismatch' for i in result['reference_issues']))
    need(not any(e['REL_id']=='REL0166' for e in result['verified_edges']))


PRE_SCHEMA_RECEIPT_SHA256 = 'aafc07a4b17d88b7292ace5fba7a6292a59874d480d927e9fb2b8e4cca477748'


def test_schema_preflight_exhaustive_synthetic_and_privacy():
    preflight=d.SchemaPreflight()
    for member,rows in fixture().items():
        for ordinal,row in enumerate(rows,1):preflight.append(member,row,ordinal)
    result=preflight.result();need(result['status']=='passed')
    need(result['occurrences']['allocation_occurrences']==1)
    need(result['legacy_allocation_underscore_id_observed']=={'absent':1})
    need(result['fields']['purchaserequests']['items.*.allocations.*.allocationId']['observed']=={'str':1})
    need('allocation' not in json.dumps(result['projector_rejected_documents']))
    docs=fixture();docs['purchaserequests'][0]['items'][0]['allocations'][0]={'allocationId':42,'private':'PRIVATE_CANARY'}
    docs['purchaseorders'][0]['items'][0]['prItemId']=True
    docs['purchaseorders'][1]['extraCharges']=None
    preflight=d.SchemaPreflight()
    for member,rows in docs.items():
        for ordinal,row in enumerate(rows,1):preflight.append(member,row,ordinal)
    result=preflight.result();need(result['status']=='schema_incompatible')
    need(result['invalid_field_occurrences']==3,'PREFLIGHT_STOPPED_AT_FIRST_ERROR')
    need('PRIVATE_CANARY' not in json.dumps(result))


@pytest.mark.parametrize('variant',['null','missing','repeated_same_parent','repeated_other_parent'])
def test_schema_preflight_allocation_occurrence_states(variant):
    docs=fixture();line=docs['purchaserequests'][0]['items'][0]
    if variant=='null':line['allocations'][0]['allocationId']=None
    elif variant=='missing':del line['allocations'][0]['allocationId']
    elif variant=='repeated_same_parent':line['allocations'].append(deepcopy(line['allocations'][0]))
    else:docs['purchaserequests'][0]['items'].append({'_id':'other-line','allocations':[deepcopy(line['allocations'][0])]})
    preflight=d.SchemaPreflight();preflight.append('purchaserequests',docs['purchaserequests'][0],1);result=preflight.result()
    if variant in {'null','missing'}:need(result['status']=='schema_incompatible')
    else:
        need(result['status']=='passed' and result['occurrences']['allocation_occurrences']==2)
        need(result['occurrences']['allocation_repeated_global_key_occurrences']==1)
        need(result['occurrences']['allocation_duplicate_within_physical_line']==int(variant=='repeated_same_parent'))


@pytest.mark.skipif(not PREFLIGHT,reason='One authorized four-member schema preflight requires SUBWAY_SCHEMA_PREFLIGHT=1')
def test_actual_schema_preflight():
    original=d.REPORT.read_text()
    need(hashlib.sha256(original.encode()).hexdigest()==PRE_SCHEMA_RECEIPT_SHA256,'SCHEMA_PREFLIGHT_ALREADY_EXECUTED_OR_PRIOR_RECEIPT_CHANGED')
    d.install_io_guard();budget=d.base.Budget();result={'status':'blocked'}
    try:
        result=d.schema_preflight(budget)
        need(result['status']=='passed','SCHEMA_PREFLIGHT_INCOMPATIBLE_STOP')
    except d.base.Blocked as exc:
        result.update(status='blocked',code=exc.code,diagnostics=exc.diagnostics)
        raise AssertionError('SCHEMA_PREFLIGHT_BLOCKED') from None
    finally:
        if 'memory' not in result:
            result['memory']={'cap_bytes':d.base.MAX_BYTES,'phases':deepcopy(budget.phases),'passes':deepcopy(budget.passes)}
        budget.close()
        receipt={'status':'schema_preflight_passed_pending_validation' if result['status']=='passed' else 'blocked_schema_preflight',
            'previous_domain_failure_sha256':hashlib.sha256(original.encode()).hexdigest(),
            'previous_domain_failure_utf8':original,'schema_preflight_attempt':result}
        d.REPORT.write_text(json.dumps(receipt,indent=2,sort_keys=True)+'\n')


def test_full_size_independent_oracle_memory_without_real_source():
    budget=d.base.Budget();nodes=[];refs=[]
    try:
        budget.phase('synthetic_full_oracle_projection')
        for i in range(5892):
            pr=i%176+1 if i<229 else None
            row={'_id':i+10000,'purchaseRequestId':pr,
                'items':[{'_id':'pol-'+str(i)+'-'+str(j),'prItemId':'prl-'+str(pr)+'-0' if j==0 and pr else None} for j in range(3 if i<232 else 4)],
                'extraCharges':[{'_id':'charge-'+str(i)}] if i<159 else []}
            ns,rs=oracle_project('purchaseorders',row,i+1);nodes.extend(ns);refs.extend(rs)
            if i%128==0:budget.check(1_048_576,80)
        for i in range(219):
            row={'_id':i+1,'purchaseOrderIds':[10000+j for j in range(229) if j%176==i],
                'items':[{'_id':'prl-'+str(i+1)+'-'+str(j),'allocations':[{'allocationId':'allocation-'+str(i)+'-'+str(j)}]} for j in range(5 if i<118 else 4)]}
            ns,rs=oracle_project('purchaserequests',row,i+1);nodes.extend(ns);refs.extend(rs)
        for member,count in [('budgetreservations',245),('allocationmovements',800)]:
            for i in range(count):
                ns,rs=oracle_project(member,{'_id':i+1,'prId':i%219+1},i+1);nodes.extend(ns);refs.extend(rs)
        budget.phase('synthetic_full_oracle_reference_checks');budget.check(8_388_608,81)
        counts,_,truth=oracle_truth(nodes,refs,budget)
        need(counts['REL0166']['observations']==23336)
        need(counts['REL0159']['matched']==994)
        need(budget.summary()['whole_run_accounted_peak_bytes']<=64_000_000)
        # Keep full truth alive at the checkpoint; do not hide oracle allocations.
        need(len(truth)==len(refs))
    finally:budget.close()


def test_pinned_definition_decode_accounted_before_bulk_ownership():
    budget=d.base.Budget()
    try:
        budget.phase('definition_metadata');budget.check(48_000_000,82)
        metadata=d.metadata();records=model.definition_records(metadata)
        need(records['version']==model.VERSION)
        budget.check(category=83)
        need(budget.summary()['whole_run_accounted_peak_bytes']<=64_000_000)
    finally:budget.close()


# Reuse only the accepted test-local raw-row/duplicate-chain indexing mechanics.
# The source oracle never calls production projection, matching, DSU or traversal.
import importlib.util as _import_util
from array import array as _array
from bisect import bisect_right as _bisect_right
_spec=_import_util.spec_from_file_location('_subway_p1b_oracle',d.ROOT/'tests/test_procurement_reference_snapshot.py')
_old_oracle_module=_import_util.module_from_spec(_spec);_spec.loader.exec_module(_old_oracle_module)
REMAINING=os.environ.get('SUBWAY_REMAINING_REAL')=='1'
COMPLETION=os.environ.get('SUBWAY_RECEIPT_COMPLETION')=='1'


class RemainingOracle(_old_oracle_module.Oracle):
    def __init__(self):
        super().__init__();self.rows['purchaserequests']=[]

    def inventory(self):
        size,entries=super().inventory()
        if hasattr(self,'_observed_masks'):
            size+=sys.getsizeof(self._observed_masks)
            entries['independent_observed_mask_entries']=len(self._observed_masks)
        return size,entries

    def graph_start(self,budget):
        budget.check(8_388_608,116)
        n=self._ends[-1]
        self._graph=(_array('i',[-1])*n,_array('i'),_array('i'))
        self._observed_masks=_array('i',[0])*n

    def graph_observation(self,obs,matches,error):
        heads,targets,following=self._graph;a=self.position(obs[1])
        if obs[5]=='observed' and len(matches)==1 and error is None:
            self._observed_masks[a]|=1<<d.REMAINING_RELATIONS.index(obs[0])
        for target in matches:
            b=self.position(target)
            need(len(targets)<2_147_483_645,'ORACLE_INDEX_BOUND')
            j=len(targets);targets.append(b);following.append(heads[a]);heads[a]=j
            j=len(targets);targets.append(a);following.append(heads[b]);heads[b]=j

    def append(self,member,doc,ordinal):
        def val(row,key,typ):
            need(type(row) is dict and key in row and type(row[key]) is typ,'REMAINING_ORACLE_SCHEMA')
            result=row[key]
            if typ is str:need(bool(result) and len(result.encode())<=16000,'REMAINING_ORACLE_NATIVE')
            if typ is int:need(len(str(result))<=160,'REMAINING_ORACLE_NATIVE')
            return result
        def optional(row,key,typ):
            if key not in row:return ('missing',None)
            if row[key] is None:return ('null',None)
            return ('observed',val(row,key,typ))
        key=val(doc,'_id',int)
        if member=='purchaseorders':
            state,selector=optional(doc,'approvalId',int)
            row=(ordinal,key,state,selector,tuple((i,val(x,'_id',str)) for i,x in enumerate(val(doc,'items',list))),
                tuple((i,val(x,'_id',str)) for i,x in enumerate(val(doc,'extraCharges',list))),
                ((None,'missing',None),) if 'previousApprovalIds' not in doc else ((None,'null',None),) if doc['previousApprovalIds'] is None else tuple((i,'observed',v) for i,v in enumerate(val(doc,'previousApprovalIds',list))))
            need(all(state!='observed' or type(v) is int for _,state,v in row[6]),'REMAINING_ORACLE_SCHEMA')
        elif member=='grns':
            state,selector=optional(doc,'purchaseOrderId',int)
            row=(ordinal,key,state,selector,
                tuple((i,val(x,'_id',str),*optional(x,'poItemId',str)) for i,x in enumerate(val(doc,'receivedItems',list))),
                tuple((i,val(x,'_id',str),*optional(x,'poExtraChargeId',str)) for i,x in enumerate(val(doc,'receivedExtraCharges',list))))
        elif member=='approvals':
            arr=val(doc,'stages',list);need(all(type(v) is int for v in arr),'REMAINING_ORACLE_SCHEMA')
            row=(ordinal,key,tuple(enumerate(arr)),*optional(doc,'previousApprovalId',int))
        elif member=='stages':row=(ordinal,key,*optional(doc,'approvalId',int))
        elif member=='purchaserequests':
            if 'previousApprovalIds' not in doc:history=((None,'missing',None),)
            elif doc['previousApprovalIds'] is None:history=((None,'null',None),)
            else:
                arr=val(doc,'previousApprovalIds',list);need(all(type(v) is int for v in arr),'REMAINING_ORACLE_SCHEMA')
                history=tuple((i,'observed',key) for i,key in enumerate(arr))
            row=(ordinal,key,*optional(doc,'approvalId',int),history)
        else:raise AssertionError('REMAINING_ORACLE_SCOPE')
        def owned(v):return sys.getsizeof(v)+(sum(owned(x) for x in v) if type(v) is tuple else 0)
        self.owned_bytes+=owned(row);self.rows[member].append(row)

    def prepare(self,budget):
        total=0;ends=[];self._members=tuple(self.rows)
        for rows in self.rows.values():total+=len(rows);ends.append(total)
        need(total<2_147_483_647,'REMAINING_ORACLE_INDEX_BOUND')
        self._ends=tuple(ends);self._duplicate_next=_array('i',[-1])*total
        self._lookup={m:{} for m in self.rows};self._lookup_head_bytes=0
        offset=0
        for member,rows in self.rows.items():
            for row in rows:
                table=self._lookup[member];previous=table.get(row[1],-1)
                self._duplicate_next[offset]=previous
                self._lookup_head_bytes+=sys.getsizeof(offset)-(sys.getsizeof(previous) if previous>=0 else 0)
                table[row[1]]=offset;offset+=1
        budget.check(1_048_576,101)

    def fact(self,index):
        member,row=self._node(index)
        kind={'purchaseorders':'PurchaseOrder','grns':'GoodsReceipt','approvals':'ApprovalCycle','stages':'ApprovalStage','purchaserequests':'PurchaseRequest'}[member]
        return (kind,row[1],None,None,None,row[0])
    def position(self,fact):
        while fact[2] is not None:fact=fact[2]
        member={'PurchaseOrder':'purchaseorders','GoodsReceipt':'grns','ApprovalCycle':'approvals','ApprovalStage':'stages','PurchaseRequest':'purchaserequests'}[fact[0]]
        k=self._members.index(member);return (0 if k==0 else self._ends[k-1])+fact[5]-1
    def child(self,index,item,charge=False):
        member,row=self._node(index);po=member=='purchaseorders'
        return (('POCharge' if po else 'ReceivedCharge') if charge else ('POLine' if po else 'ReceiptLine'),item[1],self.fact(index),
                ('extraCharges[]' if po else 'receivedExtraCharges[]') if charge else ('items[]' if po else 'receivedItems[]'),item[0],row[0])

    def descriptions(self,positions=None,context=False):
        for index in range(self._ends[-1]) if positions is None else positions:
            member,row=self._node(index);subject=self.fact(index)
            if member in ('purchaseorders','grns','stages','purchaserequests'):
                rel={'purchaseorders':'REL0064','grns':'REL0066','stages':'REL0069','purchaserequests':'REL0065'}[member]
                target_member='purchaseorders' if member=='grns' else 'approvals';target='PurchaseOrder' if member=='grns' else 'ApprovalCycle'
                found=tuple(self.fact(i) for i in self._matches(target_member,row[3])) if row[2]=='observed' else ()
                yield (rel,subject,target,row[3],None,row[2],None),found,None
            if member=='approvals':
                yield ('REL0089',subject,'ApprovalCycle',row[4],None,row[3],None),tuple(self.fact(i) for i in self._matches('approvals',row[4])) if row[3]=='observed' else (),None
                for position,key in row[2]:yield ('REL0149',subject,'ApprovalStage',key,None,'observed',position),tuple(self.fact(i) for i in self._matches('stages',key)),None
            if member=='purchaseorders':
                for position,state,key in row[6]:
                    yield ('REL0152',subject,'ApprovalCycle',key,None,state,position),tuple(self.fact(i) for i in self._matches('approvals',key)) if state=='observed' else (),None
            if member=='purchaserequests':
                for position,state,key in row[4]:
                    yield ('REL0151',subject,'ApprovalCycle',key,None,state,position),tuple(self.fact(i) for i in self._matches('approvals',key)) if state=='observed' else (),None
            if member not in ('purchaseorders','grns'):continue
            for charge,items in ((False,row[4]),(True,row[5])):
                for item in items:
                    child=self.child(index,item,charge)
                    if member=='grns' or context:
                        rel=('REL0161' if member=='purchaseorders' else 'REL0162') if charge else ('REL0157' if member=='purchaseorders' else 'REL0160')
                        yield (rel,subject,child[0],child[1],subject,'observed',item[0]),(child,),None
                    if member=='purchaseorders':continue
                    parents=list(self._matches('purchaseorders',row[3])) if row[2]=='observed' else []
                    matches=[]
                    if item[2]=='observed':
                        for p in parents:
                            _,po=self._node(p)
                            for candidate in po[5 if charge else 4]:
                                if type(candidate[1]) is type(item[3]) and candidate[1]==item[3]:matches.append(self.child(p,candidate,charge))
                    error='ambiguous' if len(parents)>1 else 'unsupported' if row[2]!='observed' and item[2]=='observed' else None
                    yield ('REL0165' if charge else 'REL0164',child,'POCharge' if charge else 'POLine',item[3],(row[2],row[3]),item[2],None),tuple(matches),error

    def physical(self,positions):
        nodes=[]
        for i in sorted(positions):
            member,row=self._node(i);nodes.append(self.fact(i))
            if member in ('purchaseorders','grns'):
                nodes.extend(self.child(i,item) for item in row[4]);nodes.extend(self.child(i,item,True) for item in row[5])
        return nodes

    def summary(self,budget,*,count_only=False):
        need(type(count_only) is bool,'COMPLETION_MODE_INVALID')
        counts={r:Counter() for r in d.REMAINING_RELATIONS};hashes=None if count_only else {r:hashlib.sha256() for r in d.REMAINING_RELATIONS}
        self.graph_start(budget)
        encode=json.JSONEncoder(separators=(',',':')).encode
        for i,(obs,targets,error) in enumerate(self.descriptions()):
            rel=obs[0];status=obs[5] if obs[5]!='observed' else error if error else 'dangling' if not targets else 'matched' if len(targets)==1 else 'ambiguous'
            counts[rel][status]+=1;counts[rel]['observations']+=1
            if not count_only:
                ordered=sorted(targets,key=lambda n:(n[0],n[5],n[3] or '',-1 if n[4] is None else n[4])) if len(targets)>1 else list(targets)
                hashes[rel].update(encode([obs,ordered,error]).encode())
            self.graph_observation(obs,targets,error)
            if i%256==0:budget.check(1_048_576,102)
        return {r:dict(c) for r,c in counts.items()},None if count_only else {r:h.hexdigest() for r,h in hashes.items()}

    def select(self,budget):
        n=self._ends[-1];budget.check(8_388_608,103)
        if getattr(self,'_graph',None) is None:
            self.graph_start(budget)
            for count,(obs,matches,error) in enumerate(self.descriptions()):
                self.graph_observation(obs,matches,error)
                if count%256==0:budget.check(1_048_576,104)
        heads,targets,following=self._graph
        visited=bytearray(n);ranked={name:[] for name in d.REMAINING_GROUPS}
        # Count physical records/descriptors before materializing any component.
        for root in range(n):
            if root%256==0:budget.check(1_048_576,105)
            if visited[root]:continue
            queue=[root];visited[root]=1;component=[];physical=descriptors=observed_mask=0
            while queue:
                i=queue.pop();component.append(i);member,row=self._node(i);observed_mask|=self._observed_masks[i]
                physical+=1+(len(row[4])+len(row[5]) if member in ('purchaseorders','grns') else 0)
                descriptors+=1+len(row[4])+len(row[5])+len(row[6]) if member=='purchaseorders' else 1+2*len(row[4])+2*len(row[5]) if member=='grns' else 1+len(row[2]) if member=='approvals' else 1+len(row[4]) if member=='purchaserequests' else 1
                edge=heads[i]
                while edge>=0:
                    j=targets[edge]
                    if not visited[j]:visited[j]=1;queue.append(j)
                    edge=following[edge]
            if physical>25 or descriptors>50:continue
            kinds=Counter(self._node(i)[0] for i in component)
            observed={rel for j,rel in enumerate(d.REMAINING_RELATIONS) if observed_mask&(1<<j)}
            token=min((self.fact(i)[0],str(self.fact(i)[1])) for i in component)
            for name,required in d.REMAINING_GROUPS.items():
                if required<=observed and (name!='history' or kinds['purchaserequests']==1) and (name!='receipt' or kinds['purchaseorders']==1):
                    ranked[name].append(((physical,descriptors,token),component))
        witnesses={}
        for name,candidates in ranked.items():
            for rank,component in sorted(candidates,key=lambda x:x[0]):
                nodes=self.physical(component);truth=list(self.descriptions(sorted(component),context=True))
                if any(x[4] is not None and x[4]>=50 for x in nodes) or any(o[6] is not None and o[6]>=50 for o,_,_ in truth):continue
                witnesses[name]=(nodes,truth,rank);break
            need(name in witnesses,'NO_COMPLETE_INDEPENDENT_WITNESS')
        self._graph=None;del heads,targets,following,visited
        budget.check(category=106);return witnesses


def remaining_fixture():
    return {'purchaseorders':[{'_id':1,'approvalId':100,'previousApprovalIds':[400],'items':[{'_id':'line'}],'extraCharges':[{'_id':'charge'}]}],
      'grns':[{'_id':2,'purchaseOrderId':1,'receivedItems':[{'_id':'receipt-line','poItemId':'line'}],
               'receivedExtraCharges':[{'_id':'received-charge','poExtraChargeId':'charge'}]}],
      'approvals':[{'_id':100,'stages':[101],'previousApprovalId':400},{'_id':200,'stages':[201],'previousApprovalId':300},{'_id':300,'stages':[301]},{'_id':400,'stages':[401]}],
      'stages':[{'_id':101,'approvalId':100},{'_id':201,'approvalId':200},{'_id':301,'approvalId':300},{'_id':401,'approvalId':400}],
      'purchaserequests':[{'_id':3,'approvalId':200,'previousApprovalIds':[300]}]}


def remaining_inputs(docs,budget):
    c=d.RemainingCompact();oracle=RemainingOracle()
    for kind,(member,rows) in enumerate(docs.items()):
        for ordinal,row in enumerate(rows,1):
            budget.check(c.growth_reserve()+1_048_576,107);c.add(kind,row,ordinal);oracle.append(member,row,ordinal)
    oracle.prepare(budget);return c,oracle


def compare_remaining(sidecar,truth,result,root,rels,depth,structural):
    cache={};source=sidecar['sources']['finance'];nodes=[r for r in sidecar['records']]
    # Physical source facts independently map to the documented identity digest.
    facts={o[1] for o,_,_ in truth}|{n for _,targets,_ in truth for n in targets}
    def add_parent(fact):
        if fact[2] is not None:facts.add(fact[2]);add_parent(fact[2])
    for fact in list(facts):add_parent(fact)
    ids={n:independent_identity(source,n,cache) for n in facts}
    edges=[];issues=set();structural_rels={'REL0157','REL0160','REL0161','REL0162'}
    for obs,matches,error in truth:
        rel,subject,_,_,_,state,_=obs
        reason='absent' if state!='observed' else error or ('dangling' if not matches else 'ambiguous' if len(matches)>1 else None)
        if reason:issues.add((ids[subject],rel,reason));continue
        edges.append((rel,ids[subject],ids[matches[0]],'supported_derivation' if rel in structural_rels else 'verified_reference'))
    arrays={(a,b) for r,a,b,_ in edges if r=='REL0149'};reverse={(b,a) for r,a,b,_ in edges if r=='REL0069'}
    for cycle,stage in arrays^reverse:issues.add((cycle,'REL0149','array_reverse_disagreement'))
    active=[e for e in edges if e[0] in rels and (structural or e[3]=='verified_reference')]
    seen={root};frontier={root}
    for _ in range(depth):
        following={b for _,a,b,_ in active if a in frontier}|{a for _,a,b,_ in active if b in frontier}
        frontier=following-seen;seen|=following
    actual=Counter((e['REL_id'],e['subject_ref'],e['object_ref'],e['instance_evidence_tier']) for e in result['verified_edges']+result['structural_edges'])
    need(actual==Counter(e for e in active if e[1] in seen and e[2] in seen),'REMAINING_EDGE_OR_MULTIPLICITY_MISMATCH')
    need({r['record_ref'] for r in result['record_refs']}==seen,'REMAINING_PHYSICAL_SCOPE_MISMATCH')
    need({(i['subject_ref'],i['REL_id'],i['code']) for i in result['reference_issues']}=={i for i in issues if i[0] in seen and i[1] in rels},'REMAINING_ISSUE_MISMATCH')
    for edge in result['verified_edges']+result['structural_edges']:
        definition=model.DEFINITIONS[edge['REL_id']]
        need(edge['definition_evidence_tier']==definition[3] and edge['definition_evidence_refs']==[definition[4]],'DEFINITION_EVIDENCE_PROMOTED')
        need(edge['assertion_scope']==('selected_snapshot_slice' if sidecar['origin']=='offline_snapshot_slice' else 'test_only'),'INSTANCE_SCOPE_PROMOTED')


def remaining_witness_checks(witnesses,manifests,definitions,budget,synthetic=False):
    covered=set();comparisons=0;reports={}
    approval=['REL0064','REL0065','REL0069','REL0149','REL0151','REL0089','REL0152']
    receipt=['REL0066','REL0160','REL0162','REL0164','REL0165','REL0157','REL0161']
    for name,(nodes,truth,rank) in witnesses.items():
        sidecar=d.remaining_sidecar(nodes,truth,manifests,definitions)
        if synthetic:
            sidecar['origin']='derived_negative_case';manifest=sidecar['snapshot_manifest']
            manifest.update(base_slice_digest=manifest['selection_digest'],mutation_id='remaining_synthetic')
            for rel in sidecar['relationships']:
                rel['instance_validation_basis']='derived_negative_case';rel['assertion_scope']='test_only';rel['instance_validation_extent']['scope']='test_only'
            model.seal(sidecar)
        cache={};source=sidecar['sources']['finance']
        need({independent_identity(source,n,cache) for n in nodes}=={h.record_identity(source,r) for r in sidecar['records']},'REMAINING_IDENTITY_PROVENANCE_MISMATCH')
        root_kinds=['PurchaseRequest','ApprovalCycle'] if name=='history' else ['ApprovalCycle'] if name=='replacement' else ['PurchaseOrder','ApprovalCycle'] if name=='po_history' else ['GoodsReceipt','PurchaseOrder','ApprovalCycle']
        for root_kind in root_kinds:
            fact=next(n for n in nodes if n[0]==root_kind);root=independent_identity(source,fact,cache)
            for rels in [approval,receipt] if name=='receipt' else [approval]:
                for depth in range(3):
                    for structural in (False,True):
                        budget.check(8_388_608,108)
                        result=run(sidecar,request(sidecar,rels,root,depth,structural))
                        compare_remaining(sidecar,truth,result,root,rels,depth,structural);comparisons+=1
                        covered.update(e['REL_id'] for e in result['verified_edges']+result['structural_edges'])
        reports[name]={'records':len(nodes),'descriptors':len(truth),'selection_digest':sidecar['snapshot_manifest']['selection_digest'],
            'matches':dict(Counter(o[0] for o,t,error in truth if o[5]=='observed' and len(t)==1 and not error)),
            'unresolved':dict(Counter(o[5] if o[5]!='observed' else error or ('dangling' if not t else 'ambiguous') for o,t,error in truth if o[5]!='observed' or len(t)!=1 or error))}
    need(set(d.REMAINING_RELATIONS)<=covered,'REMAINING_PATH_NOT_EXERCISED_BY_HELPER')
    return comparisons,reports


def oracle_stage_disagreements(oracle,budget):
    array_only=reverse_only=0
    # Independent raw row membership checks, preserving the two observation channels.
    for i in range(oracle._ends[-1]):
        if i%256==0:budget.check(262144,110)
        member,row=oracle._node(i)
        if member=='approvals':
            for key in set(value for _,value in row[2]):
                candidates=list(oracle._matches('stages',key))
                if len(candidates)!=1:continue
                _,stage=oracle._node(candidates[0])
                parent_indices=list(oracle._matches('approvals',stage[3])) if stage[2]=='observed' else []
                array_only+=int(len(parent_indices)!=1 or parent_indices[0]!=i)
        if member=='stages' and row[2]=='observed':
            candidates=list(oracle._matches('approvals',row[3]))
            if len(candidates)!=1:continue
            _,approval=oracle._node(candidates[0])
            stage_indices=list(oracle._matches('stages',row[1]))
            present=len(stage_indices)==1 and stage_indices[0]==i and row[1] in [value for _,value in approval[2]]
            reverse_only+=int(not present)
    return {'array_only_pairs':array_only,'reverse_only_pairs':reverse_only,'symmetric_difference_pairs':array_only+reverse_only}


def remaining_manifests(docs):
    return {m:{'sha256':hashlib.sha256(m.encode()).hexdigest(),'bytes':1000,'documents':len(rows)} for m,rows in docs.items()}


def test_remaining_independent_populations_witnesses_and_helper():
    budget=d.base.Budget()
    try:
        docs=remaining_fixture();c,oracle=remaining_inputs(docs,budget)
        actual=d.remaining_summary(c.descriptions(),budget);expected=oracle.summary(budget);need(actual==expected,'REMAINING_POPULATION_MISMATCH')
        selected,_=d.remaining_select(c,budget);other=oracle.select(budget);need(selected==other,'REMAINING_MINIMUM_COMPONENT_MISMATCH')
        need(d.remaining_stage_disagreements(c,budget)==oracle_stage_disagreements(oracle,budget))
        budget.owned=None;del c,oracle;gc.collect()
        count,_=remaining_witness_checks(other,remaining_manifests(docs),d.metadata(),budget,synthetic=True)
        need(count==66,'REMAINING_COMPARISON_COUNT')
    finally:budget.close()


@pytest.mark.parametrize('variant',['missing','null','dangling','duplicate_parent','wrong_parent','parallel','reverse_conflict'])
def test_remaining_source_variants_and_multiplicity(variant):
    docs=remaining_fixture()
    if variant=='missing':docs['purchaserequests'][0].pop('approvalId')
    elif variant=='null':docs['purchaserequests'][0]['approvalId']=None
    elif variant=='dangling':docs['grns'][0]['receivedExtraCharges'][0]['poExtraChargeId']='unmatched'
    elif variant=='duplicate_parent':docs['purchaseorders'].append(deepcopy(docs['purchaseorders'][0]))
    elif variant=='wrong_parent':
        docs['purchaseorders'].append({'_id':9,'approvalId':100,'items':[],'extraCharges':[{'_id':'foreign-charge'}]})
        docs['grns'][0]['receivedExtraCharges'][0]['poExtraChargeId']='foreign-charge'
    elif variant=='parallel':docs['approvals'][0]['stages']=[101,101]
    else:docs['stages'].append({'_id':999,'approvalId':100})
    budget=d.base.Budget()
    try:
        c,oracle=remaining_inputs(docs,budget)
        need(d.remaining_summary(c.descriptions(),budget)==oracle.summary(budget),'REMAINING_VARIANT_NOT_PRESERVED')
        need(d.remaining_stage_disagreements(c,budget)==oracle_stage_disagreements(oracle,budget),'HISTORY_CHANNELS_COLLAPSED')
        if variant in ('dangling','wrong_parent'):
            counts,_=d.remaining_summary(c.descriptions(),budget);need(counts['REL0165']['dangling']==1)
        if variant=='duplicate_parent':
            counts,_=d.remaining_summary(c.descriptions(),budget);need(counts['REL0066']['ambiguous']==1)
        if variant=='parallel':
            counts,_=d.remaining_summary(c.descriptions(),budget);need(counts['REL0149']['matched']==5)
        if variant=='reverse_conflict':need(oracle_stage_disagreements(oracle,budget)['reverse_only_pairs']==1)
    finally:budget.close()


def test_remaining_oracle_independence_fault_injection_and_privacy(monkeypatch):
    docs=remaining_fixture();docs['approvals'][0]['document']={'secret':'REMAINING_PRIVATE_CANARY'}
    budget=d.base.Budget()
    try:
        c,oracle=remaining_inputs(docs,budget);truth=oracle.summary(budget)
        def denied(*args,**kwargs):raise AssertionError('ORACLE_REUSED_PRODUCTION')
        with monkeypatch.context() as patch:
            patch.setattr(d.RemainingCompact,'descriptions',denied);patch.setattr(d,'remaining_select',denied);patch.setattr(h,'preview',denied)
            need(oracle.summary(budget)==truth);selected=oracle.select(budget)
        need('REMAINING_PRIVATE_CANARY' not in json.dumps(selected))
        actual=d.remaining_summary((x for j,x in enumerate(c.descriptions()) if j!=0),budget)
        need(actual!=truth,'ORACLE_ACCEPTED_DROPPED_REFERENCE')
        c.cols['s'][0]=c.intern(99999);need(d.remaining_summary(c.descriptions(),budget)!=truth,'ORACLE_ACCEPTED_WRONG_TARGET')
    finally:budget.close()


def test_remaining_bounds_no_component_truncation_and_token_validation():
    docs=remaining_fixture();docs['purchaseorders'][0]['items']=[{'_id':'line-'+str(i)} for i in range(26)]
    budget=d.base.Budget()
    try:
        c,oracle=remaining_inputs(docs,budget)
        with pytest.raises(d.base.Blocked,match='NO_COMPLETE_REMAINING_WITNESS'):d.remaining_select(c,budget)
    finally:budget.close()
    sidecar=build();sidecar['snapshot_manifest']['selection_rule_version']=['arbitrary'];model.seal(sidecar)
    failure(lambda:run(sidecar),'REFERENCE_EVIDENCE_INVALID')


def test_remaining_native_schema_and_private_field_projection():
    docs=remaining_fixture();budget=d.base.Budget()
    try:
        c,oracle=remaining_inputs(docs,budget)
        nodes=oracle.physical(range(oracle._ends[-1]));need(any(n[0]=='ReceivedCharge' and n[1]=='received-charge' and n[2][0]=='GoodsReceipt' for n in nodes))
        c2=d.RemainingCompact();bad=deepcopy(docs['grns'][0]);bad['receivedExtraCharges'][0]['_id']=True
        with pytest.raises(d.base.Blocked,match='SCHEMA_INCOMPATIBLE'):c2.add(1,bad,1)
        need(d.base.MAX_BYTES==64_000_000 and d.base.DEADLINE_SECONDS==45)
    finally:budget.close()


def test_remaining_source_scale_compact_and_oracle_admission():
    budget=d.base.Budget()
    try:
        c=d.RemainingCompact();budget.owned=c.inventory
        # Source-sized counts and line/reference populations, invented values only.
        for kind,member in enumerate(d.REMAINING_MEMBERS):
            count=d.REMAINING_MEMBERS[member][1]
            for ordinal in range(1,count+1):
                if kind==0:doc={'_id':ordinal,'approvalId':ordinal,'items':[{'_id':'l-'+str(ordinal)+'-'+str(j)} for j in range(4)],'extraCharges':[]}
                elif kind==1:doc={'_id':ordinal,'purchaseOrderId':ordinal,'receivedItems':[{'_id':'r-'+str(ordinal),'poItemId':'l-'+str(ordinal)+'-0'}],'receivedExtraCharges':[]}
                elif kind==2:doc={'_id':ordinal,'stages':[ordinal,ordinal+10972] if ordinal<=10891 else [ordinal]}
                elif kind==3:doc={'_id':ordinal,'approvalId':(ordinal-1)%10972+1}
                else:doc={'_id':ordinal,'approvalId':ordinal,'previousApprovalIds':[ordinal+219] if ordinal<=38 else []}
                budget.check(c.growth_reserve()+262144,111);c.add(kind,doc,ordinal)
        budget.check();need(len(c.cols['k'])==42065)
        budget.owned=None;weak=weakref.ref(c);del c;gc.collect();need(weak() is None)
        budget.phase('synthetic_remaining_oracle');oracle=RemainingOracle();budget.owned=oracle.inventory
        for kind,member in enumerate(d.REMAINING_MEMBERS):
            for ordinal in range(1,d.REMAINING_MEMBERS[member][1]+1):
                if kind==0:doc={'_id':ordinal,'approvalId':ordinal,'items':[{'_id':'l-'+str(ordinal)+'-'+str(j)} for j in range(4)],'extraCharges':[]}
                elif kind==1:doc={'_id':ordinal,'purchaseOrderId':ordinal,'receivedItems':[{'_id':'r-'+str(ordinal),'poItemId':'l-'+str(ordinal)+'-0'}],'receivedExtraCharges':[]}
                elif kind==2:doc={'_id':ordinal,'stages':[ordinal]}
                elif kind==3:doc={'_id':ordinal,'approvalId':(ordinal-1)%10972+1}
                else:doc={'_id':ordinal,'approvalId':ordinal,'previousApprovalIds':[]}
                if ordinal%128==0:budget.check(1_048_576,112)
                oracle.append(member,doc,ordinal)
        oracle.prepare(budget);budget.check(8_388_608,113)
        need(budget.summary()['whole_run_accounted_peak_bytes']<=64_000_000)
    finally:budget.close()


def test_remaining_reduced_closure_matches_independent_full_reference_graph():
    for variant in ('ordinary','extra_incoming','ambiguous_parent','history_conflict','reverse_conflict'):
        docs=remaining_fixture()
        if variant=='extra_incoming':docs['grns'].append({'_id':10,'purchaseOrderId':1,'receivedItems':[],'receivedExtraCharges':[]})
        elif variant=='ambiguous_parent':docs['purchaseorders'].append(deepcopy(docs['purchaseorders'][0]))
        elif variant=='history_conflict':docs['purchaserequests'][0]['previousApprovalIds']=[100]
        elif variant=='reverse_conflict':docs['stages'].append({'_id':500,'approvalId':100})
        budget=d.base.Budget()
        try:
            c,oracle=remaining_inputs(docs,budget)
            a=b=None
            try:a,_=d.remaining_select(c,budget)
            except d.base.Blocked:pass
            try:b=oracle.select(budget)
            except AssertionError:pass
            need(a==b,'TOP_LEVEL_REDUCTION_LOST_COMPLETE_REFERENCE_CLOSURE')
        finally:budget.close()


@pytest.mark.skipif(not REMAINING,reason='Remaining actual-source acceptance requires SUBWAY_REMAINING_REAL=1')
def test_actual_remaining_procurement_paths():
    previous=d.REPORT.read_text()
    need(hashlib.sha256(previous.encode()).hexdigest()=='86fc9437905a8f9cc2112140f03526c5a6d443ca9951ce86ec1eca4c21be97e9',
         'PREVIOUS_DOMAIN_RECEIPT_CHANGED_OR_ATTEMPT_ALREADY_USED')
    d.install_io_guard();budget=d.TimedBudget()
    report={'status':'blocked_not_complete','scope':'remaining_supported_procurement_approval_paths','no_retry':True}
    try:
        budget.phase('definition_metadata');budget.check(48_000_000,114)
        definitions=d.metadata();model.definition_records(definitions);budget.check(category=115)
        witnesses,members,counts,digests,excluded,disagreements=d.remaining_production(budget)
        report.update(members=members,production_population_counts=counts,excluded_components=excluded)
        budget.phase('remaining_independent_decode')
        oracle=RemainingOracle();budget.owned=oracle.inventory;oracle_members={}
        for member,ordinal,doc,manifest in d.read_documents(budget,'oracle',remaining=True):
            if doc is None:oracle_members[member]=manifest;continue
            oracle.append(member,doc,ordinal);del doc
        need(oracle_members==members,'REMAINING_SOURCE_PIN_DISAGREEMENT')
        budget.phase('remaining_independent_populations');oracle.prepare(budget)
        independent_counts,independent_digests=oracle.summary(budget)
        need(independent_counts==counts and independent_digests==digests,'REMAINING_POPULATION_OR_MULTIPLICITY_DISAGREEMENT')
        report.update(independently_verified_population_counts=independent_counts,reference_truth_sha256=independent_digests,population_comparison_passed=True)
        need(oracle_stage_disagreements(oracle,budget)==disagreements,'REMAINING_STAGE_CHANNEL_DISAGREEMENT')
        budget.phase('remaining_independent_components');independent=oracle.select(budget)
        need(independent==witnesses,'REMAINING_COMPLETE_MINIMUM_COMPONENT_DISAGREEMENT')
        # Retain only independently compared <=25-record witnesses before helper.
        budget.owned=None;weak=weakref.ref(oracle);del oracle;gc.collect()
        need(weak() is None,'REMAINING_ORACLE_BULK_RETAINED')
        budget.phase('remaining_helper_traversals')
        comparisons,selected=remaining_witness_checks(independent,members,definitions,budget)
        report.update(status='passed_actual_comparisons_pending_final_checks',archive_sha256=d.base.ARCHIVE_SHA,
            independently_verified_population_counts=independent_counts,reference_truth_sha256=independent_digests,
            stage_array_reverse_disagreements=disagreements,selected_witnesses=selected,
            traversal_comparisons=comparisons,production_and_oracle_bulk_released=True,
            actual_relationships=list(d.REMAINING_RELATIONS),context_relationships=list(d.REMAINING_CONTEXT),
            prior_nine_populations_preserved_not_rerun=True,
            independence='Raw typed source projection, duplicate-preserving lookup and full adjacency/DFS; no production matching or traversal decisions. BSON decoder and guarded reader shared.',
            limitations=['Population verification is scoped to five pinned offline members and technical reference fields.',
                'Helper traversal covers bounded complete witnesses, not every source record.',
                'Containment remains supported_derivation; no candidate or withheld relationship promotion.',
                'No confidential business payload, approval bodies, monetary semantics or live builder integration.'])
        report['memory']=budget.summary()
    except BaseException as exc:
        report.update(code=exc.code if isinstance(exc,(d.base.Blocked,ApiFailure)) else 'REMAINING_INDEPENDENT_ACCEPTANCE_FAILED',
            diagnostics=exc.diagnostics if isinstance(exc,d.base.Blocked) else {},acceptance_complete=False)
        raise AssertionError(report['code']) from None
    finally:
        if 'memory' not in report:
            report['memory']={'cap_bytes':d.base.MAX_BYTES,'phases':deepcopy(budget.phases),'passes':deepcopy(budget.passes),'phase_elapsed_seconds':budget.timings()}
        budget.close()
        receipt={'status':'remaining_validation_pending_final_checks' if report['status']=='passed_actual_comparisons_pending_final_checks' else 'remaining_validation_blocked',
            'previous_successful_and_deadline_blocked_receipts_sha256':hashlib.sha256(previous.encode()).hexdigest(),
            'previous_successful_and_deadline_blocked_receipts_utf8':previous,'remaining_validation_attempt':report}
        d.REPORT.write_text(json.dumps(receipt,indent=2,sort_keys=True)+'\n')


def test_performance_legacy_population_digest_and_oracle_reuse(monkeypatch):
    docs=remaining_fixture();docs['approvals'][0]['stages']=[101,101]
    docs['grns'][0]['receivedItems'].append({'_id':'unicode-\u03bb','poItemId':'absent'})
    budget=d.TimedBudget()
    try:
        c,oracle=remaining_inputs(docs,budget)
        legacy={r:hashlib.sha256() for r in d.REMAINING_RELATIONS}
        for obs,targets,error in oracle.descriptions():
            ordered=sorted(targets,key=lambda n:(n[0],n[5],n[3] or '',-1 if n[4] is None else n[4]))
            legacy[obs[0]].update(json.dumps([obs,ordered,error],separators=(',',':')).encode())
        counts,digests=oracle.summary(budget)
        need(digests=={r:h.hexdigest() for r,h in legacy.items()},'LEGACY_TRUTH_DIGEST_CHANGED')
        need(d.remaining_summary(c.descriptions(),budget,compact=c)==(counts,digests),'PRODUCTION_TRUTH_CHANGED')
        original=oracle.descriptions;whole_scans=[]
        def tracked(positions=None,context=False):
            if positions is None:whole_scans.append(1)
            return original(positions,context)
        monkeypatch.setattr(oracle,'descriptions',tracked)
        selected=oracle.select(budget);need(not whole_scans,'ORACLE_REPEATED_WHOLE_MATCHING')
        actual,_=d.remaining_select(c,budget);need(actual==selected,'RANKING_OR_MULTIPLICITY_CHANGED')
    finally:budget.close()


def test_performance_timing_keeps_original_deadline_and_peak():
    budget=d.TimedBudget()
    try:
        deadline=budget.deadline;budget.phase('synthetic_timing_a');before=budget.check()
        budget.phase('synthetic_timing_b');summary=budget.summary()
        need(deadline==budget.deadline and summary['whole_run_accounted_peak_bytes']>=before,'TIMING_HID_ACCOUNTING')
        need(all(t>=0 for t in summary['phase_elapsed_seconds'].values()),'TIMING_INVALID')
        budget.deadline=0
        with pytest.raises(d.base.Blocked,match='OFFLINE_DEADLINE'):budget.check()
    finally:budget.close()


def performance_documents():
    fixture_docs=remaining_fixture()
    for kind,member in enumerate(d.REMAINING_MEMBERS):
        original=fixture_docs[member]
        for ordinal in range(1,d.REMAINING_MEMBERS[member][1]+1):
            if ordinal<=len(original):yield kind,member,ordinal,deepcopy(original[ordinal-1]);continue
            key=1_000_000+ordinal
            if kind==0:doc={'_id':key,'approvalId':key,'items':[{'_id':f'line-{ordinal}-{j}'} for j in range(4)],'extraCharges':[]}
            elif kind==1:doc={'_id':key,'purchaseOrderId':key,'receivedItems':[{'_id':f'receipt-{ordinal}-{j}','poItemId':f'line-{ordinal}-{j}'} for j in range(4 if ordinal<=976 else 3)],'receivedExtraCharges':[]}
            elif kind==2:doc={'_id':key,'stages':[key]+([key+10972] if ordinal<=10864 else [])}
            elif kind==3:doc={'_id':key,'approvalId':1_000_000+(ordinal-1)%10972+1}
            else:doc={'_id':key,'approvalId':key,'previousApprovalIds':[]}
            yield kind,member,ordinal,doc


def test_performance_source_scale_two_phase_reference_work():
    # Invented data only. This measures reference work, not real BSON/ZIP decode;
    # real decoder buffers remain separately admitted by the unchanged reader.
    budget=d.TimedBudget();summary=None
    try:
        budget.phase('synthetic_metadata');definitions=d.metadata()
        budget.phase('synthetic_production_build');c=d.RemainingCompact();budget.owned=c.inventory
        for kind,member,ordinal,doc in performance_documents():
            budget.check(c.growth_reserve()+262144,117);c.add(kind,doc,ordinal);del doc;budget.check(category=118)
        budget.phase('synthetic_production_summary');counts,digests=d.remaining_summary(c.descriptions(),budget,compact=c)
        selected,_=d.remaining_select(c,budget)
        budget.owned=None;del c;gc.collect()
        budget.phase('synthetic_oracle_build');oracle=RemainingOracle();budget.owned=oracle.inventory
        for _,member,ordinal,doc in performance_documents():
            budget.check(262144,119);oracle.append(member,doc,ordinal);del doc;budget.check(category=120)
        oracle.prepare(budget);budget.phase('synthetic_oracle_summary')
        need(oracle.summary(budget)==(counts,digests),'SOURCE_SCALE_POPULATION_DIFFERENCE')
        budget.phase('synthetic_oracle_components');independent=oracle.select(budget)
        need(selected==independent,'SOURCE_SCALE_CLOSURE_OR_RANK_DIFFERENCE')
        budget.owned=None;del oracle;gc.collect();budget.phase('synthetic_helper')
        manifests={m:{'sha256':d.REMAINING_HASHES[m],'bytes':v[0],'documents':v[1]} for m,v in d.REMAINING_MEMBERS.items()}
        comparisons,_=remaining_witness_checks(independent,manifests,definitions,budget,synthetic=True)
        need(comparisons==66,'SOURCE_SCALE_HELPER_COVERAGE')
        summary=budget.summary()
        need(summary['elapsed_seconds']<35,'INSUFFICIENT_SYNTHETIC_RUNTIME_HEADROOM')
    finally:
        if summary is not None:print(json.dumps({'synthetic_performance':summary},sort_keys=True))
        budget.close()


def test_performance_capacity_cache_matches_full_inventory_at_growth_boundaries():
    c=d.RemainingCompact()
    for i in range(400):
        c.add(0,{'_id':i%17,'items':[{'_id':'line-'+str(i)}],
            'extraCharges':[{'_id':'charge-'+str(i)}],'previousApprovalIds':[i]},i+1)
        legacy_size,legacy_counts=d.base.Compact.inventory(c)
        legacy_size+=sum(sys.getsizeof(t)+sum(sys.getsizeof(a) for a in t.values()) for t in (c.charges,c.history))
        legacy_size+=sys.getsizeof(c.matched_masks)
        need(c.inventory()[0]==legacy_size,'CAPACITY_CACHE_HID_OWNED_BYTES')
        reserve=d.base.Compact.growth_reserve(c)+sum(sys.getsizeof(a) for t in (c.charges,c.history) for a in t.values())+65536
        need(c.growth_reserve()==reserve,'CAPACITY_CACHE_CHANGED_GROWTH_RESERVATION')
    c.intern('outside-add-'+'x'*15000)
    need(c.capacity()[0]>0 and c.inventory()[1]['native_values']==len(c.pool),'STANDALONE_INTERN_NOT_ACCOUNTED')


def test_performance_reader_preserves_pre_and_post_projection_memory_checks(monkeypatch):
    import io,struct,zipfile
    from bson import BSON
    docs=remaining_fixture();contents={m:b''.join(BSON.encode(x) for x in rows) for m,rows in docs.items()}
    zipped=io.BytesIO()
    with zipfile.ZipFile(zipped,'w') as archive:
        for m,body in contents.items():archive.writestr('finance-prod-v2/'+m+'.bson',body)
    class Artifact(io.BytesIO):
        def resolve(self):return Path('/invented-performance-archive')
    artifact=Artifact(zipped.getvalue())
    monkeypatch.setattr(d.base,'ARCHIVE',artifact)
    monkeypatch.setattr(d,'REMAINING_MEMBERS',{m:(len(contents[m]),len(rows)) for m,rows in docs.items()})
    monkeypatch.setattr(d,'REMAINING_HASHES',{m:hashlib.sha256(body).hexdigest() for m,body in contents.items()})
    budget=d.TimedBudget();c=d.RemainingCompact();budget.owned=c.inventory
    seen=[];check=budget.check
    def tracked(reserve=0,category=0):
        if category in (40,41):seen.append((category,reserve,len(c.cols['k']),budget.external))
        return check(reserve,category)
    monkeypatch.setattr(budget,'check',tracked)
    try:
        for m,ordinal,doc,manifest in d.read_documents(budget,'production',remaining=True,growth=c.growth_reserve):
            if doc is not None:c.add(tuple(d.REMAINING_MEMBERS).index(m),doc,ordinal);del doc
        need(len(seen)==2*sum(len(rows) for rows in docs.values()),'READER_CHECK_LOST')
        for index in range(0,len(seen),2):
            before,after=seen[index:index+2]
            need(before[0]==40 and before[1]>1_048_576 and after[0]==41 and after[2]==before[2]+1 and after[3]>0,'DECODE_OR_GROWTH_NOT_ADMITTED')
        need(budget.summary()['whole_run_accounted_peak_bytes']<=d.base.MAX_BYTES)
    finally:budget.close()


@pytest.mark.parametrize('variant',['ordinary','missing','null','duplicate','wrong_parent','history'])
def test_completion_count_only_full_equivalence(variant):
    docs=remaining_fixture()
    if variant=='missing':docs['purchaserequests'][0].pop('approvalId')
    elif variant=='null':docs['grns'][0]['receivedItems'][0]['poItemId']=None
    elif variant=='duplicate':docs['purchaseorders'].append(deepcopy(docs['purchaseorders'][0]))
    elif variant=='wrong_parent':docs['grns'][0]['receivedExtraCharges'][0]['poExtraChargeId']='foreign'
    elif variant=='history':docs['approvals'][0]['previousApprovalId']=99999
    budget=d.TimedBudget()
    try:
        c,oracle=remaining_inputs(docs,budget)
        full,truth=d.remaining_summary(c.descriptions(),budget,compact=c)
        counts,none=d.remaining_summary(c.descriptions(),budget,compact=c,count_only=True)
        expected,digests=oracle.summary(budget);independent,omitted=oracle.summary(budget,count_only=True)
        need(full==counts==expected==independent and truth==digests and none is None and omitted is None,'COMPLETION_CHANGED_POPULATIONS')
        left=right=None
        try:left,_=d.remaining_select(c,budget)
        except d.base.Blocked:pass
        try:right=oracle.select(budget)
        except AssertionError:pass
        need(left==right,'COMPLETION_CHANGED_RANKING')
        dropped,_=d.remaining_summary((x for i,x in enumerate(c.descriptions()) if i!=0),budget,count_only=True)
        need(dropped!=counts,'COMPLETION_ACCEPTED_DROPPED_REFERENCE')
    finally:budget.close()


@pytest.mark.parametrize('variant',['valid','stale','digests','source','code','semantic','version','limits'])
def test_completion_receipt_and_binding_negatives(monkeypatch,variant):
    previous=historical_population_receipt();budget=d.TimedBudget()
    try:
        if variant=='stale':previous+=' '
        elif variant in ('digests','source'):
            changed=json.loads(previous)
            if variant=='digests':changed['remaining_validation_attempt']['reference_truth_sha256']['REL0064']='0'*64
            else:changed['remaining_validation_attempt']['members']['grns']['documents']+=1
            previous=json.dumps(changed);monkeypatch.setattr(d,'POPULATION_RECEIPT_SHA256',hashlib.sha256(previous.encode()).hexdigest())
        elif variant=='code':monkeypatch.setattr(d,'COMPLETION_FILE_PINS',{**d.COMPLETION_FILE_PINS,'workflow_api/procurement_domain_projection.py':'0'*64})
        elif variant=='semantic':monkeypatch.setattr(d,'COMPLETION_ORACLE_AST_PINS',{**d.COMPLETION_ORACLE_AST_PINS,'RemainingOracle.select':'0'*64})
        elif variant=='version':monkeypatch.setattr(d.domain,'VERSION','incompatible')
        elif variant=='limits':monkeypatch.setattr(d.base,'DEADLINE_SECONDS',46)
        if variant=='valid':
            result=d.completion_binding(previous,budget);need(set(result['historical_truth_digests'])==set(d.REMAINING_RELATIONS),'COMPLETION_BINDING_INCOMPLETE')
        else:
            with pytest.raises(d.base.Blocked):d.completion_binding(previous,budget)
    finally:budget.close()


def test_completion_ranking_and_traversal_faults():
    budget=d.TimedBudget()
    try:
        docs=remaining_fixture();c,oracle=remaining_inputs(docs,budget)
        counts,_=d.remaining_summary(c.descriptions(),budget,compact=c,count_only=True)
        expected,_=oracle.summary(budget,count_only=True);need(counts==expected)
        production,_=d.remaining_select(c,budget);independent=oracle.select(budget)
        need(production==independent)
        bad=deepcopy(production);nodes,truth,rank=bad['history'];bad['history']=(nodes,truth,(rank[0]+1,*rank[1:]))
        need(bad!=independent,'COMPLETION_ACCEPTED_CHANGED_RANK')
        budget.owned=None;del c,oracle;gc.collect()
        comparisons,_=remaining_witness_checks(independent,remaining_manifests(docs),d.metadata(),budget,synthetic=True)
        need(comparisons==66)
    finally:budget.close()


@pytest.mark.skipif(not COMPLETION,reason='One receipt-bound source attempt requires SUBWAY_RECEIPT_COMPLETION=1')
def test_actual_receipt_bound_completion():
    previous=d.REPORT.read_text();d.install_io_guard();budget=d.TimedBudget()
    report={'status':'incomplete','policy_version':d.COMPLETION_POLICY_VERSION,'monolithic_acceptance':False,'no_retry':True}
    try:
        binding=d.completion_binding(previous,budget);report['evidence_binding']=binding
        budget.phase('definition_metadata');budget.check(48_000_000,132)
        definitions=d.metadata();model.definition_records(definitions)
        witnesses,members,counts,omitted,excluded,disagreements=d.remaining_production(budget,count_only=True)
        need(omitted is None and members==binding['members'] and counts==binding['historical_counts'],'COMPLETION_PRODUCTION_EVIDENCE_DISAGREEMENT')
        report.update(members=members,production_counts=counts,excluded_components=excluded)
        budget.phase('completion_independent_decode');oracle=RemainingOracle();budget.owned=oracle.inventory;oracle_members={}
        for member,ordinal,doc,manifest in d.read_documents(budget,'oracle',remaining=True):
            if doc is None:oracle_members[member]=manifest;continue
            oracle.append(member,doc,ordinal);del doc
        need(oracle_members==members,'COMPLETION_ORACLE_SOURCE_DISAGREEMENT')
        budget.phase('completion_independent_counts');oracle.prepare(budget)
        independent_counts,omitted=oracle.summary(budget,count_only=True)
        need(omitted is None and independent_counts==counts==binding['historical_counts'],'COMPLETION_COUNT_DISAGREEMENT')
        report['independent_counts']=independent_counts
        budget.phase('completion_stage_reconciliation')
        stage=oracle_stage_disagreements(oracle,budget);need(stage==disagreements,'COMPLETION_STAGE_DISAGREEMENT')
        report['stage_disagreements']=stage
        budget.phase('completion_independent_components');independent=oracle.select(budget)
        need(independent==witnesses and set(independent)==set(d.REMAINING_GROUPS),'COMPLETION_WITNESS_RANK_DISAGREEMENT')
        # Native ranking tie-breakers compared in RAM; output only bound digests.
        ranks={name:{'records':rank[0],'descriptors':rank[1],
            'complete_rank_sha256':d.fingerprint({'archive':d.base.ARCHIVE_SHA,'rank':rank})} for name,(_,_,rank) in independent.items()}
        budget.owned=None;weak=weakref.ref(oracle);del oracle;gc.collect();need(weak() is None,'COMPLETION_ORACLE_BULK_RETAINED')
        budget.phase('completion_helper_traversals')
        comparisons,selected=remaining_witness_checks(independent,members,definitions,budget)
        need(comparisons==66,'COMPLETION_TRAVERSALS_INCOMPLETE')
        report.update(status='all_composed_source_gates_passed_pending_final_checks',independent_witness_rankings=ranks,
            selected_witnesses=selected,actual_traversal_comparisons=comparisons,all_66_comparisons_passed=True,
            outcome_label=d.COMPOSED_LABEL,historical_truth_digests_regenerated=False,bulk_phase_ownership_verified=True)
        report['memory']=budget.summary()
        need(set(budget.passes)=={'production','oracle'} and all(v['documents']==42065 and v['expanded_bytes']==60677340 for v in budget.passes.values()),'COMPLETION_PASS_COVERAGE')
    except BaseException as exc:
        report.update(status='incomplete',code=exc.code if isinstance(exc,(d.base.Blocked,ApiFailure)) else 'COMPLETION_INDEPENDENT_ACCEPTANCE_FAILED',
            diagnostics=exc.diagnostics if isinstance(exc,d.base.Blocked) else {},acceptance_complete=False)
        raise AssertionError(report['code']) from None
    finally:
        if 'memory' not in report:report['memory']={'cap_bytes':d.base.MAX_BYTES,'phases':deepcopy(budget.phases),'passes':deepcopy(budget.passes),'phase_elapsed_seconds':budget.timings()}
        budget.close()
        receipt={'status':'composed_completion_pending_final_checks' if report['status']=='all_composed_source_gates_passed_pending_final_checks' else 'composed_completion_incomplete',
            'previous_receipts_sha256':hashlib.sha256(previous.encode()).hexdigest(),'previous_receipts_utf8':previous,
            'receipt_bound_completion_attempt':report,'monolithic_acceptance':False}
        d.REPORT.write_text(json.dumps(receipt,indent=2,sort_keys=True)+'\n')


def test_completion_source_scale_two_phase():
    # Invented data only. This measures reference work, not real BSON/ZIP decode;
    # real decoder buffers remain separately admitted by the unchanged reader.
    budget=d.TimedBudget();summary=None
    try:
        d.completion_binding(historical_population_receipt(),budget)
        budget.phase('synthetic_metadata');definitions=d.metadata()
        budget.phase('synthetic_production_build');c=d.RemainingCompact();budget.owned=c.inventory
        for kind,member,ordinal,doc in performance_documents():
            budget.check(c.growth_reserve()+262144,117);c.add(kind,doc,ordinal);del doc;budget.check(category=118)
        budget.phase('synthetic_production_summary');counts,digests=d.remaining_summary(c.descriptions(),budget,compact=c,count_only=True)
        selected,_=d.remaining_select(c,budget)
        budget.owned=None;del c;gc.collect()
        budget.phase('synthetic_oracle_build');oracle=RemainingOracle();budget.owned=oracle.inventory
        for _,member,ordinal,doc in performance_documents():
            budget.check(262144,119);oracle.append(member,doc,ordinal);del doc;budget.check(category=120)
        oracle.prepare(budget);budget.phase('synthetic_oracle_summary')
        need(oracle.summary(budget,count_only=True)==(counts,digests),'SOURCE_SCALE_POPULATION_DIFFERENCE')
        budget.phase('synthetic_oracle_components');independent=oracle.select(budget)
        need(selected==independent,'SOURCE_SCALE_CLOSURE_OR_RANK_DIFFERENCE')
        budget.owned=None;del oracle;gc.collect();budget.phase('synthetic_helper')
        manifests={m:{'sha256':d.REMAINING_HASHES[m],'bytes':v[0],'documents':v[1]} for m,v in d.REMAINING_MEMBERS.items()}
        comparisons,_=remaining_witness_checks(independent,manifests,definitions,budget,synthetic=True)
        need(comparisons==66,'SOURCE_SCALE_HELPER_COVERAGE')
        summary=budget.summary()
        need(summary['elapsed_seconds']<35,'INSUFFICIENT_SYNTHETIC_RUNTIME_HEADROOM')
    finally:
        if summary is not None:print(json.dumps({'synthetic_performance':summary},sort_keys=True))
        budget.close()



def historical_population_receipt():
    """Synthetic replay reads pinned history, never resets the real one-shot gate."""
    text=d.REPORT.read_text()
    while hashlib.sha256(text.encode()).hexdigest()!=d.POPULATION_RECEIPT_SHA256:
        wrapper=json.loads(text);older=wrapper.get('previous_receipts_utf8')
        need(type(older) is str and hashlib.sha256(older.encode()).hexdigest()==wrapper.get('previous_receipts_sha256'),'SYNTHETIC_RECEIPT_CHAIN_INVALID')
        text=older
    return text


def test_completion_synthetic_history_remains_reproducible():
    text=historical_population_receipt()
    need(hashlib.sha256(text.encode()).hexdigest()==d.POPULATION_RECEIPT_SHA256,'HISTORICAL_POPULATION_RECEIPT_LOST')
