"""P1-B synthetic gates and one explicitly enabled real two-pass acceptance.

All assertions use safe messages: pytest never renders raw source tuples on failure.
The test-only oracle independently projects/joins source rows and never calls the
production compact selector, matcher, identity codec or traversal for expectations.
"""
from collections import Counter, defaultdict, deque
from array import array
from bisect import bisect_right
from copy import deepcopy
import gc
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import sqlite3
import struct
import sys
import time
import weakref
import zipfile

from bson import BSON
import pytest

from scripts import validate_subway_reference_snapshot as d
from workflow_api.service import ApiFailure

REAL = os.environ.get('P1B_REAL_SNAPSHOT') == '1'
SPEC = {
 'REL0064':('PurchaseOrder','ApprovalCycle','has_approval_cycle','verified_reference','E821bc963387d'),
 'REL0066':('GoodsReceipt','PurchaseOrder','receives_against','verified_reference','E6b848c7aa414'),
 'REL0069':('ApprovalStage','ApprovalCycle','belongs_to_cycle','verified_reference','Ef9d83a46940f'),
 'REL0149':('ApprovalCycle','ApprovalStage','references','verified_reference','Ee8e315a8f6a7'),
 'REL0157':('PurchaseOrder','POLine','contains_occurrence','supported_derivation','E2e1946d8a3c1'),
 'REL0160':('GoodsReceipt','ReceiptLine','contains_occurrence','supported_derivation','Ebdf562fb3602'),
 'REL0164':('ReceiptLine','POLine','references_parent_scoped_occurrence','verified_reference','E3cadddc20e83')}
MEMBER_KIND={'purchaseorders':'PurchaseOrder','grns':'GoodsReceipt','approvals':'ApprovalCycle','stages':'ApprovalStage'}


def need(condition, code='INDEPENDENT_COMPARISON_FAILED'):
    if not condition: raise AssertionError(code)


def digest(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def native(value):
    if type(value) is int:return {'type':'integer','value':str(value)}
    if type(value) is str:return {'type':'string','value':value}
    raise AssertionError('ORACLE_UNSUPPORTED_IDENTITY')


def identity(source,record):
    # Independent implementation of the documented stable typed identity codec.
    bindings={'PurchaseOrder':'finance_v2.purchaseorders','GoodsReceipt':'finance_v2.grns',
      'ApprovalCycle':'finance_v2.approvals','ApprovalStage':'finance_v2.stages',
      'POLine':'nested:finance_v2.purchaseorders.items[]','ReceiptLine':'nested:finance_v2.grns.receivedItems[]'}
    return digest({'identity_version':'subway.procurement-approval.reference.v1',
      'scope':{k:source[k] for k in ('customer_id','workspace_id','owner_id','source_instance_id','snapshot_id',
        'schema_version','transform_version','identity_version')},'binding':bindings[record['concept_id']],
      'native_key':record['native_key'],'parent':record['parent'],'path':record['path'],'index':record['index']})


def metadata():
    raw=(d.ROOT/'tests/fixtures/procurement-reference-preview-v1.json').read_bytes()
    need(hashlib.sha256(raw).hexdigest()=='b19dfb5d413c92c74afb3e8c5c51057a227b981b90b77de1f96eb954043fd223','ORACLE_DEFINITION_PIN')
    return {r['REL_id']:r['definition_validation_extent'] for r in json.loads(raw)['relationships']}


class Oracle:
    """One independently projected row graph; no production index is retained."""
    def __init__(self):
        self.rows={m:[] for m in MEMBER_KIND}
        self.owned_bytes=0

    def inventory(self):
        size=self.owned_bytes+sum(sys.getsizeof(x) for x in self.rows.values())
        entries={'oracle_documents':sum(len(x) for x in self.rows.values())}
        if hasattr(self,'_lookup'):
            # Native keys already belong to raw rows. Count table capacity and
            # each separately allocated head integer, never subtract instrumentation.
            size+=sys.getsizeof(self._lookup)+sum(sys.getsizeof(x) for x in self._lookup.values())
            size+=self._lookup_head_bytes
            size+=sys.getsizeof(self._duplicate_next)+sys.getsizeof(self._ends)
            entries['lookup_heads']=sum(len(x) for x in self._lookup.values())
            entries['duplicate_chain_entries']=len(self._duplicate_next)
        if hasattr(self,'_last_graph_entries'):entries['directed_adjacency_entries_built']=self._last_graph_entries
        if getattr(self,'_graph',None) is not None:
            size+=sum(sys.getsizeof(x) for x in self._graph)
            entries['directed_adjacency_entries']=len(self._graph[1])
        return size,entries

    def _node(self,index):
        member_index=bisect_right(self._ends,index)
        member=self._members[member_index]
        start=0 if member_index==0 else self._ends[member_index-1]
        return member,self.rows[member][index-start]

    def _matches(self,member,key):
        # Top-level IDs/selectors were independently validated as exact int.
        # Never admit bool/numeric-string equivalence through Python dict lookup.
        if type(key) is not int:return
        index=self._lookup[member].get(key,-1)
        while index>=0:
            yield index
            index=self._duplicate_next[index]

    def append(self,member,doc,ordinal):
        # Independent whitelist and type checks; no production projector used.
        def val(mapping,key,typ):
            if key not in mapping or type(mapping[key]) is not typ:raise AssertionError('ORACLE_SCHEMA_INCOMPATIBLE')
            return mapping[key]
        key=val(doc,'_id',int)
        if member=='purchaseorders':
            state='missing' if 'approvalId' not in doc else 'null' if doc['approvalId'] is None else 'observed'
            approval=val(doc,'approvalId',int) if state=='observed' else None
            row=(ordinal,key,state,approval,tuple((i,val(x,'_id',str)) for i,x in enumerate(val(doc,'items',list))))
        elif member=='grns':
            row=(ordinal,key,val(doc,'purchaseOrderId',int),tuple((i,val(x,'_id',str),val(x,'poItemId',str)) for i,x in enumerate(val(doc,'receivedItems',list))))
        elif member=='approvals':
            arr=val(doc,'stages',list)
            if any(type(x) is not int for x in arr):raise AssertionError('ORACLE_SCHEMA_INCOMPATIBLE')
            row=(ordinal,key,tuple(enumerate(arr)))
        else:row=(ordinal,key,val(doc,'approvalId',int))
        # Conservative per-row count; repeated immutable references may overcount.
        def size(value):
            return sys.getsizeof(value)+(sum(size(x) for x in value) if isinstance(value,tuple) else 0)
        self.owned_bytes+=size(row);self.rows[member].append(row)

    def read(self,budget):
        budget.phase('independent_oracle_decode');budget.begin_pass('oracle');budget.owned=self.inventory
        actual={}
        with zipfile.ZipFile(d.ARCHIVE) as z:
            need(len(z.namelist())==len(set(z.namelist())),'ORACLE_DUPLICATE_MEMBER')
            for member,(expected_size,expected_hash) in d.MEMBERS.items():
                hashed=hashlib.sha256();size=count=0
                with z.open('finance-prod-v2/'+member+'.bson') as stream:
                    while header:=stream.read(4):
                        need(len(header)==4,'ORACLE_BSON_INVALID');length=struct.unpack('<i',header)[0]
                        need(5<=length<=d.MAX_DOCUMENT_BYTES,'ORACLE_DOCUMENT_LIMIT')
                        budget.document('oracle',length);budget.check(length*64+1_048_576+sys.getsizeof(self.rows[member]),20)
                        budget.external=4*length+65_536
                        raw=header+stream.read(length-4);need(len(raw)==length,'ORACLE_BSON_INVALID')
                        hashed.update(raw);size+=length;count+=1
                        doc=BSON(raw).decode();self.append(member,doc,count)
                        budget.check(category=21);del raw,doc;budget.external=0
                need(size==expected_size and hashed.hexdigest()==expected_hash,'ORACLE_MEMBER_PIN')
                actual[member]={'sha256':hashed.hexdigest(),'bytes':size,'documents':count}
        return actual

    def candidates(self,budget):
        """Independent raw tuple lookup + packed adjacency/DFS, not union-find.

        Rows remain authoritative oracle input. Positions index those rows rather
        than rebuilding (member,row) tuples for every source record. Member-local
        maps and duplicate chains preserve every possible target, including duplicates.
        """
        budget.phase('independent_oracle_components');budget.check(16_777_216,22)
        self._members=tuple(self.rows)
        total=0;ends=[]
        for member in self._members:
            total+=len(self.rows[member]);ends.append(total)
        self._ends=tuple(ends)
        need(array('i').itemsize==4 and total<2_147_483_647,'ORACLE_POSITION_UNSUPPORTED')
        self._duplicate_next=array('i',[-1])*total
        self._lookup={member:{} for member in self._members}
        self._lookup_head_bytes=0
        index=0
        for member,rows in self.rows.items():
            table=self._lookup[member]
            for row in rows:
                previous=table.get(row[1],-1)
                self._duplicate_next[index]=previous
                self._lookup_head_bytes+=sys.getsizeof(index)-(sys.getsizeof(previous) if previous>=0 else 0)
                table[row[1]]=index;index+=1
        heads=array('i',[-1])*total;targets_column=array('i');next_column=array('i')
        self._graph=(heads,targets_column,next_column)
        for i in range(total):
            if i%256==0:budget.check(1_048_576,23)
            member,row=self._node(i)
            if member=='purchaseorders':targets=[('approvals',row[3])] if row[2]=='observed' else []
            elif member=='grns':targets=[('purchaseorders',row[2])]
            elif member=='stages':targets=[('approvals',row[2])]
            else:targets=[('stages',x) for _,x in row[2]]
            for m,key in targets:
                for target in self._matches(m,key):
                    need(len(targets_column)<2_147_483_645,'ORACLE_POSITION_UNSUPPORTED')
                    # Preserve parallel source observations; do not deduplicate edges.
                    edge=len(targets_column);targets_column.append(target);next_column.append(heads[i]);heads[i]=edge
                    edge=len(targets_column);targets_column.append(i);next_column.append(heads[target]);heads[target]=edge
        seen=bytearray(total);rankings=[];excluded=Counter()
        for i in range(total):
            if i%256==0:budget.check(1_048_576,26)
            if seen[i]:continue
            pending=[i];component=[];seen[i]=1
            while pending:
                item=pending.pop();component.append(item);edge=heads[item]
                while edge>=0:
                    child=targets_column[edge]
                    if not seen[child]:seen[child]=1;pending.append(child)
                    edge=next_column[edge]
            types=Counter(self._node(j)[0] for j in component)
            physical=len(component);descriptors=0
            for j in component:
                m,row=self._node(j)
                if m=='purchaseorders':physical+=len(row[4]);descriptors+=1+len(row[4])
                elif m=='grns':physical+=len(row[3]);descriptors+=1+2*len(row[3])
                elif m=='approvals':descriptors+=len(row[2])
                else:descriptors+=1
            if physical>25 or descriptors>50:excluded['component_bound']+=1;continue
            if types['purchaseorders']!=1 or set(types)!=set(MEMBER_KIND):excluded['component_shape']+=1;continue
            rows=[self._node(j) for j in component]
            desc=self.describe(rows)
            if set(r for r,_,matches,_,_,_ in desc[1] if matches)!=set(SPEC):excluded['predicate_coverage']+=1;continue
            po=next(row[1] for m,row in rows if m=='purchaseorders')
            rankings.append(((physical,descriptors,('integer',str(po))),rows))
        budget.check(4_194_304,24)
        rankings.sort(key=lambda x:x[0])
        # Full graph is no longer needed: selected raw descriptors still use the
        # independent lookup over raw rows. Do not retain traversal buffers through
        # envelope comparison or helper calls, and never restart/clear tracing.
        self._last_graph_entries=len(targets_column)
        self._graph=None
        del heads,targets_column,next_column,seen
        budget.check(category=27)
        return rankings,excluded

    def describe(self,selected):
        """Raw physical tuples and original selectors/match sets from source rows."""
        records=[];top={};children=defaultdict(list)
        for member,row in sorted(selected,key=lambda x:(list(MEMBER_KIND).index(x[0]),x[1][0])):
            token=(member,row[0],None);top[(member,row[0])]=token
            records.append((token,MEMBER_KIND[member],row[1],None,None))
            for index,local,*_ in row[4] if member=='purchaseorders' else row[3] if member=='grns' else []:
                child=(member,row[0],index);children[token].append((child,local))
                records.append((child,'POLine' if member=='purchaseorders' else 'ReceiptLine',local,token,index))
        def top_matches(member,key):
            if hasattr(self,'_lookup'):
                return [(member,self._node(i)[1][0],None) for i in self._matches(member,key)]
            return [(member,row[0],None) for row in self.rows[member] if type(row[1]) is type(key) and row[1]==key]
        relations=[]
        def link(rel,subject,key,kind,parent=None,state='observed',index=None):
            if state!='observed':targets=[]
            elif parent is None:targets=top_matches({'PurchaseOrder':'purchaseorders','ApprovalCycle':'approvals','ApprovalStage':'stages'}[kind],key)
            else:targets=[token for token,value in children[parent] if type(value) is type(key) and value==key]
            relations.append((rel,subject,tuple(targets),state,index,(kind,key,parent)))
        for member,row in selected:
            token=top[(member,row[0])]
            if member=='purchaseorders':
                link('REL0064',token,row[3],'ApprovalCycle',state=row[2])
                for index,key in row[4]:link('REL0157',token,key,'POLine',token,index=index)
            elif member=='grns':
                link('REL0066',token,row[2],'PurchaseOrder')
                parents=top_matches('purchaseorders',row[2])
                need(len(parents)==1,'ORACLE_PARENT_UNSUPPORTED')
                for index,key,poitem in row[3]:
                    link('REL0160',token,key,'ReceiptLine',token,index=index)
                    link('REL0164',(member,row[0],index),poitem,'POLine',parents[0])
            elif member=='approvals':
                for index,key in row[2]:link('REL0149',token,key,'ApprovalStage',index=index)
            else:link('REL0069',token,row[2],'ApprovalCycle')
        return records,relations


def expected_sidecar(oracle,selected,manifests):
    """Independent envelope construction for byte eligibility and raw comparison."""
    raw_records,raw_relations=oracle.describe(selected)
    source={'customer_id':'subway','workspace_id':'client-subway','owner_id':'subway-client',
      'connection_id':'offline-finance-v2-artifact','source_instance_id':'finance_v2','snapshot_id':'sha256:'+d.ARCHIVE_SHA,
      'schema_version':'technical-whitelist-v1','transform_version':'finance_v2_projection_v1',
      'identity_version':'typed-parent-v1','snapshot_sha256':d.ARCHIVE_SHA,'projection_sha256':'0'*64}
    member_of={'PurchaseOrder':'purchaseorders','POLine':'purchaseorders','GoodsReceipt':'grns','ReceiptLine':'grns',
      'ApprovalCycle':'approvals','ApprovalStage':'stages'}
    records=[];refs={};nodepos={t:i for i,(t,*_) in enumerate(raw_records)}
    nodes=[]
    for token,kind,key,parent,index in raw_records:
        member=member_of[kind]
        record={'source':'finance','concept_id':kind,'native_key':native(key),'parent':refs.get(parent),
          'path':'items[]' if kind=='POLine' else 'receivedItems[]' if kind=='ReceiptLine' else None,
          'index':index,'provenance':{'artifact_sha256':d.ARCHIVE_SHA,'member':member,
            'member_sha256':manifests[member]['sha256'],'document_ordinal':token[1]}}
        records.append(record);refs[token]=identity(source,record)
        nodes.append((kind,key,nodepos.get(parent),index,token[1]))
    pending=[]
    for rel,subject,targets,state,index,(kind,key,parent) in raw_relations:
        target=nodepos[targets[0]] if rel in {'REL0157','REL0160'} and len(targets)==1 else None if state!='observed' else (kind,key,nodepos.get(parent))
        pending.append((rel,nodepos[subject],target,state,index))
    selection=digest({'nodes':nodes,'selectors':sorted(pending,key=digest)})
    manifest={'archive_sha256':d.ARCHIVE_SHA,'members':manifests,'selection_rule_version':'minimal_complete_po_v1',
      'selection_digest':selection,'extractor_version':'finance_v2_projection_v1','oracle_version':'independent_reference_v1',
      'relation_counts':{r:sum(x[0]==r for x in raw_relations) for r in SPEC}}
    meta=metadata();relations=[]
    paths={'REL0064':'approvalId','REL0066':'purchaseOrderId','REL0069':'approvalId','REL0149':'stages[]',
      'REL0157':'items[]','REL0160':'receivedItems[]','REL0164':'poItemId'}
    for rel,subject,targets,state,index,(kind,key,parent) in raw_relations:
        provenance=records[nodepos[subject]]['provenance']
        relations.append({'REL_id':rel,'subject_ref':refs[subject],
          'target':None if state!='observed' else {'source':'finance','concept_id':kind,'native_key':native(key),'parent':refs.get(parent)},
          'definition_evidence_tier':SPEC[rel][3],'definition_validation_extent':meta[rel],
          'instance_evidence_tier':SPEC[rel][3],'definition_evidence_refs':[SPEC[rel][4]],
          'instance_validation_basis':'offline_snapshot_reference_check','assertion_scope':'selected_snapshot_slice',
          'instance_validation_extent':{'archive_sha256':d.ARCHIVE_SHA,'selection_digest':selection,
             'scope':'selected_snapshot_slice','matched_count':len(targets)},
          'provenance':{**provenance,'selector_path':paths[rel],'occurrence_index':index,'selector_state':state}})
    out={'version':'subway.procurement-approval.reference.v2','origin':'offline_snapshot_slice',
      'mapping_sha256':'df730690d46a86f63e7a121d42506791d835b710b458bec4956aa5f7ae131a2f',
      'architecture_sha256':'e99551bbf593ab2a75259f6a595ae346a74c8b01e3bd63b21e7d8479bb8ce128',
      'sources':{'finance':source},'records':records,'relationships':relations,'snapshot_manifest':manifest}
    source['projection_sha256']=digest({k:sorted(out[k],key=digest) for k in ('records','relationships')})
    out['integrity_sha256']=digest(out)
    return out,(raw_records,raw_relations,refs)


def canonical(sidecar):
    return {**{k:v for k,v in sidecar.items() if k not in {'integrity_sha256','records','relationships'}},
      **{k:sorted(sidecar[k],key=digest) for k in ('records','relationships')}}


def compare_traversal(sidecar,oracle_data,result,root,depth,structural=True):
    records,relations,refs=oracle_data
    edges=[];issues=set()
    for rel,subject,targets,state,_,_ in relations:
        reason='absent' if state!='observed' else 'dangling' if not targets else 'ambiguous' if len(targets)>1 else None
        if reason:issues.add((refs[subject],rel,reason))
        else:edges.append((rel,refs[subject],refs[targets[0]]))
    arrays={(a,b) for r,a,b in edges if r=='REL0149'};reverse={(b,a) for r,a,b in edges if r=='REL0069'}
    for cycle,stage in arrays^reverse:issues.add((cycle,'REL0149','array_reverse_disagreement'))
    active=[e for e in edges if structural or SPEC[e[0]][3]!='supported_derivation']
    visited={root};frontier={root}
    for _ in range(depth):
        nxt={b for _,a,b in active if a in frontier}|{a for _,a,b in active if b in frontier}
        frontier=nxt-visited;visited|=frontier
    expected={(r,a,b) for r,a,b in active if a in visited and b in visited}
    actual={(e['REL_id'],e['subject_ref'],e['object_ref']) for e in result['verified_edges']+result['structural_edges']}
    need(actual==expected,'ORACLE_EDGE_SET')
    need({r['record_ref'] for r in result['record_refs']}==visited,'ORACLE_VISITED_SET')
    need({(i['subject_ref'],i['REL_id'],i['code']) for i in result['reference_issues']}=={i for i in issues if i[0] in visited},'ORACLE_ISSUE_SET')
    for e in result['verified_edges']+result['structural_edges']:
        need(e['predicate']==SPEC[e['REL_id']][2] and e['definition_evidence_tier']==SPEC[e['REL_id']][3] and e['definition_evidence_refs']==[SPEC[e['REL_id']][4]],'ORACLE_EVIDENCE')


def manifests_for(docs):
    return {m:{'sha256':hashlib.sha256(b''.join(BSON.encode(x) for x in docs[m])).hexdigest(),
      'bytes':sum(len(BSON.encode(x)) for x in docs[m]),'documents':len(docs[m])} for m in MEMBER_KIND}


def fixtures():
    return {'purchaseorders':[{'_id':1,'approvalId':3,'items':[{'_id':'local-a'}]},
      {'_id':10,'approvalId':30,'items':[{'_id':'local-a'},{'_id':'local-b'}]}],
      'grns':[{'_id':2,'purchaseOrderId':1,'receivedItems':[{'_id':'received-a','poItemId':'local-a'}]},
      {'_id':20,'purchaseOrderId':10,'receivedItems':[{'_id':'received-b','poItemId':'local-a'}]}],
      'approvals':[{'_id':3,'stages':[4]},{'_id':30,'stages':[40]}],
      'stages':[{'_id':4,'approvalId':3},{'_id':40,'approvalId':30}]}


def compact_for(docs,budget):
    c=d.Compact();budget.owned=c.inventory
    for kind,m in enumerate(MEMBER_KIND):
        for ordinal,doc in enumerate(docs[m],1):
            budget.check(c.growth_reserve()+1_048_576)
            c.add(kind,doc,ordinal)
    return c


def synthetic(docs=None):
    docs=docs or fixtures();budget=d.Budget()
    try:
        c=compact_for(docs,budget);weak=weakref.ref(c)
        sidecar,selection=d.select(c,manifests_for(docs),budget)
        del c;gc.collect();need(weak() is None,'SYNTHETIC_OWNERSHIP')
        return sidecar,selection
    finally:budget.close()


def derived(sidecar,mutation='synthetic'):
    sidecar=deepcopy(sidecar);sidecar['origin']='derived_negative_case'
    manifest=sidecar['snapshot_manifest'];manifest['base_slice_digest']=manifest['selection_digest'];manifest['mutation_id']=mutation
    for rel in sidecar['relationships']:
        rel['instance_validation_basis']='derived_negative_case';rel['assertion_scope']='test_only'
        rel['instance_validation_extent']['scope']='test_only'
    return reseal(sidecar)


def reseal(sidecar):
    manifest=sidecar['snapshot_manifest']
    manifest['relation_counts']={r:sum(x['REL_id']==r for x in sidecar['relationships']) for r in SPEC}
    for rel in sidecar['relationships']:
        target=rel['target']
        rel['instance_validation_extent']['matched_count']=0 if target is None else sum(
          r['source']==target['source'] and r['concept_id']==target['concept_id'] and r['native_key']==target['native_key'] and (target['parent'] is None or r['parent']==target['parent']) for r in sidecar['records'])
    return d.seal(sidecar)


def run(sidecar,req=None,auth=None,resolve=None,access=None):
    a,r,s=d.test_authority(sidecar)
    return d.helper.preview(auth if auth is not None else a,resolve if resolve is not None else r,
      access if access is not None else s,sidecar,req or d.request(sidecar))


def rejected(call,code=None,status=None):
    try:call()
    except (d.Blocked,ApiFailure) as exc:
        need(code is None or (exc.code if hasattr(exc,'code') else str(exc))==code,'SAFE_CODE_MISMATCH')
        need(status is None or getattr(exc,'status',None)==status,'SAFE_STATUS_MISMATCH')
        return
    raise AssertionError('EXPECTED_REJECTION')


@pytest.fixture(autouse=True)
def forbid_external(monkeypatch,request):
    def deny(*a,**kw):raise AssertionError('FORBIDDEN_EXTERNAL_IO')
    monkeypatch.setattr(sqlite3,'connect',deny);monkeypatch.setattr(socket.socket,'connect',deny)
    import psycopg,pymongo
    from workflow_api.storage import WorkflowStore
    monkeypatch.setattr(psycopg,'connect',deny);monkeypatch.setattr(pymongo,'MongoClient',deny);monkeypatch.setattr(WorkflowStore,'__init__',deny)
    if request.node.name!='test_real_snapshot_validation':
        opened=Path.open
        def safe(path,*args,**kwargs):
            if path.resolve()==d.ARCHIVE.resolve():raise AssertionError('SYNTHETIC_OPENED_REAL_ARCHIVE')
            return opened(path,*args,**kwargs)
        monkeypatch.setattr(Path,'open',safe)


def test_b01_admission_privacy_and_schema():
    docs=fixtures();docs['approvals'][0]['document']={'private':'PRIVATE_PAYLOAD_CANARY'}
    sidecar,_=synthetic(docs);out=run(derived(sidecar))
    need('PRIVATE_PAYLOAD_CANARY' not in json.dumps(out),'PRIVATE_OUTPUT')
    budget=d.Budget()
    try:
        c=d.Compact();rejected(lambda:c.add(0,{'_id':True,'items':[]},1),'SCHEMA_INCOMPATIBLE')
        rejected(lambda:c.add(1,{'_id':1,'purchaseOrderId':1,'receivedItems':[{'_id':1,'poItemId':'x'}]},1),'SCHEMA_INCOMPATIBLE')
        rejected(lambda:c.intern(True),'IDENTITY_UNSUPPORTED')
    finally:budget.close()


def test_b02_component_minimum_and_complete_closure():
    docs=fixtures();sidecar,selected=synthetic(docs)
    oracle=Oracle()
    for m,rows in docs.items():
        for ordinal,row in enumerate(rows,1):oracle.append(m,row,ordinal)
    budget=d.Budget()
    try:
        ranked,_=oracle.candidates(budget);need(bool(ranked),'NO_ORACLE_CANDIDATE')
        expected,_=expected_sidecar(oracle,ranked[0][1],manifests_for(docs))
        need(canonical(sidecar)==canonical(expected),'INDEPENDENT_MINIMUM')
        need(selected['selected_records']==6 and selected['selected_descriptors']==7,'SMALLEST_COMPONENT')
    finally:budget.close()


def test_b03_lossless_identity_and_parent_roundtrip():
    sidecar,_=synthetic();s=sidecar['sources']['finance']
    for record in sidecar['records']:need(identity(s,record)==d.helper.record_identity(s,record),'CODEC_ROUNDTRIP')
    record=sidecar['records'][0];baseline=identity(s,record)
    for key in ('snapshot_id','source_instance_id','owner_id','schema_version','transform_version'):
        need(identity({**s,key:s[key]+'x'},record)!=baseline,'IDENTITY_COLLISION')
    need(identity(s,{**record,'native_key':{'type':'string','value':record['native_key']['value']}})!=baseline,'TYPE_COLLISION')


def test_b04_po_cycle_exact_match_and_extent():
    sidecar,_=synthetic();out=run(derived(sidecar));edges=[e for e in out['verified_edges'] if e['REL_id']=='REL0064']
    need(len(edges)==1,'PO_CYCLE_COUNT');need(all(r['instance_validation_extent']['matched_count']==1 for r in sidecar['relationships']),'MATCH_MULTIPLICITY')


def test_b05_receipt_po_and_foreign_scope():
    sidecar,_=synthetic();bad=derived(sidecar)
    next(r for r in bad['relationships'] if r['REL_id']=='REL0066')['target']['source']='foreign'
    reseal(bad);rejected(lambda:run(bad),status=404)


def test_b06_occurrences_and_graph_reduction_with_ambiguous_parent():
    docs=fixtures();docs['purchaseorders'].append(deepcopy(docs['purchaseorders'][0]))
    sidecar,_=synthetic(docs)
    # Both same-ID PO physical occurrences are unioned; select the other complete PO.
    need(next(r['native_key']['value'] for r in sidecar['records'] if r['concept_id']=='PurchaseOrder')=='10','AMBIGUOUS_COMPONENT_WAS_SHRUNK')
    docs=fixtures();docs['grns'].append({'_id':200,'purchaseOrderId':1,'receivedItems':[]})
    sidecar,_=synthetic(docs);need(sum(r['concept_id']=='GoodsReceipt' for r in sidecar['records'])==2,'INCOMING_REFERENCE_DROPPED')


def test_b07_parent_scoped_same_local_key_and_wrong_parent():
    sidecar,_=synthetic();bad=derived(sidecar)
    relation=next(r for r in bad['relationships'] if r['REL_id']=='REL0164')
    relation['target']['parent']='0'*64;reseal(bad)
    need(any(x['code']=='dangling' for x in run(bad)['reference_issues']),'WRONG_PARENT_RESOLVED')


def test_b08_array_reverse_directions_and_duplicate_stop():
    docs=fixtures();docs['approvals'][0]['stages']=[]
    sidecar,_=synthetic(docs)
    # Predicate coverage still required; the other complete component is selected.
    need(next(r['native_key']['value'] for r in sidecar['records'] if r['concept_id']=='PurchaseOrder')=='10','PREDICATE_COVERAGE_LOST')
    sidecar,_=synthetic();bad=derived(sidecar)
    bad['relationships']=[r for r in bad['relationships'] if r['REL_id']!='REL0149'];reseal(bad)
    need(any(x['code']=='array_reverse_disagreement' for x in run(bad)['reference_issues']),'STAGE_UNION')
    bad=derived(sidecar);bad['relationships'].append(deepcopy(bad['relationships'][0]));reseal(bad)
    rejected(lambda:run(bad),'REFERENCE_DESCRIPTOR_DUPLICATE')


def test_b09_independent_traversal_determinism_and_fault_injection():
    docs=fixtures();sidecar,_=synthetic(docs);oracle=Oracle()
    for m,rows in docs.items():
        for n,row in enumerate(rows,1):oracle.append(m,row,n)
    budget=d.Budget()
    try:
        rankings,_=oracle.candidates(budget);expected,raw=expected_sidecar(oracle,rankings[0][1],manifests_for(docs))
    finally:budget.close()
    for record in expected['records']:
        root=identity(expected['sources']['finance'],record)
        for depth in range(3):
            req=d.request(sidecar,root,depth);out=run(sidecar,req)
            compare_traversal(sidecar,raw,out,root,depth)
    original=run(sidecar);bad=deepcopy(original);bad['verified_edges'].pop()
    try:compare_traversal(sidecar,raw,bad,d.request(sidecar)['root_record_ref'],2)
    except AssertionError:pass
    else:raise AssertionError('ORACLE_ACCEPTED_CORRUPTION')
    shuffled=deepcopy(sidecar);shuffled['records'].reverse();shuffled['relationships'].reverse();d.seal(shuffled)
    need(run(shuffled)==original,'NONDETERMINISTIC_OUTPUT')


def test_b10_missing_null_dangling_distinct():
    sidecar,_=synthetic()
    for state in ('missing','null','observed'):
        bad=derived(sidecar,state);rel=next(r for r in bad['relationships'] if r['REL_id']=='REL0064')
        if state=='observed':rel['target']['native_key']['value']='999999'
        else:rel['target']=None
        rel['provenance']['selector_state']=state;reseal(bad)
        need(any(x['code']==('dangling' if state=='observed' else 'absent') for x in run(bad)['reference_issues']),'REFERENCE_STATE_LOST')


def test_b11_ambiguity_and_duplicate_physical_position():
    sidecar,_=synthetic();bad=derived(sidecar)
    line=next(r for r in bad['records'] if r['concept_id']=='POLine');extra=deepcopy(line);extra['index']=1;bad['records'].append(extra)
    reseal(bad);need(any(i['code']=='ambiguous' for i in run(bad)['reference_issues']),'AMBIGUITY_PICKED_FIRST')
    extra['index']=line['index'];reseal(bad);rejected(lambda:run(bad),'REFERENCE_IDENTITY_DUPLICATE')


def test_b12_current_authority_ownership_and_snapshot():
    sidecar=derived(synthetic()[0]);auth,resolve,access=d.test_authority(sidecar)
    rejected(lambda:d.helper.preview(auth,None,access,sidecar,d.request(sidecar)),status=403)
    rejected(lambda:run(sidecar,access=lambda *_:True),status=404)
    calls=[]
    def revoked(*_):calls.append(1);return auth if len(calls)==1 else None
    rejected(lambda:run(sidecar,resolve=revoked),status=403)
    foreign=deepcopy(auth);foreign['subject']={'workspace_id':'client-simpsons','subject_id':'simpsons-client'}
    rejected(lambda:run(sidecar,auth=foreign,resolve=lambda *_:foreign),status=404)
    source=deepcopy(sidecar['sources']['finance']);source['snapshot_id']='other'
    rejected(lambda:run(sidecar,access=lambda *_:source),status=409)


def test_b13_evidence_modes_and_no_promotion():
    sidecar,_=synthetic()
    for tier in ('candidate','withheld'):
        bad=derived(sidecar,tier);rel=next(r for r in bad['relationships'] if r['REL_id']=='REL0064');rel['instance_evidence_tier']=tier
        if tier=='withheld':rel['target']=None
        reseal(bad);need(any(i['code']==tier for i in run(bad)['reference_issues']),'EVIDENCE_PROMOTED')
    bad=derived(sidecar);bad['relationships'][0]['assertion_scope']='selected_snapshot_slice';d.seal(bad)
    rejected(lambda:run(bad),'REFERENCE_EVIDENCE_INVALID')
    bad=derived(sidecar);next(r for r in bad['relationships'] if r['REL_id']=='REL0157')['instance_evidence_tier']='verified_reference';d.seal(bad)
    rejected(lambda:run(bad),'REFERENCE_EVIDENCE_INVALID')


def test_b14_accounting_growth_limits_deadline_and_private_canary(monkeypatch):
    budget=d.Budget()
    try:
        budget.phase('synthetic_growth');before=budget.check();need(before<d.MAX_BYTES,'BASELINE_OVER_CAP')
        rejected(lambda:budget.check(d.MAX_BYTES,99),'OFFLINE_INDEX_LIMIT')
        budget.deadline=time.monotonic()-1;rejected(lambda:budget.check(),'OFFLINE_DEADLINE')
    finally:budget.close()
    sidecar,_=synthetic();bad=derived(sidecar);bad['records'][0]['payload']={'private':'PRIVATE_CANARY'};d.seal(bad)
    rejected(lambda:run(bad))
    for key,value in [('max_records',1),('max_depth',3)]:
        req=d.request(sidecar);req[key]=value;rejected(lambda:run(sidecar,req),'DATA_QUERY_LIMIT')
    budget=d.Budget()
    try:
        c=d.Compact();c.intern('x'*16000);budget.owned=c.inventory;budget.check(c.growth_reserve())
        rejected(lambda:c.intern('x'*16001),'IDENTITY_UNSUPPORTED')
        budget.begin_pass('production');rejected(lambda:budget.begin_pass('production'),'EXTRA_SCAN_DENIED')
        budget.passes['production']['documents']=d.MAX_DOCUMENTS;rejected(lambda:budget.document('production',1),'OFFLINE_INPUT_LIMIT')
    finally:budget.close()


def test_b15_phase_ownership_no_external_io_and_strict_joins():
    docs=fixtures();budget=d.Budget()
    try:
        c=compact_for(docs,budget);weak=weakref.ref(c);sidecar,_=d.select(c,manifests_for(docs),budget)
        del c;gc.collect();need(weak() is None,'BULK_INDEX_RETAINED')
        budget.phase('helper');budget.check(8_388_608);run(derived(sidecar));budget.check()
        need(budget.summary()['whole_run_accounted_peak_bytes']<=d.MAX_BYTES,'PEAK_NOT_ENFORCED')
    finally:budget.close()
    from workflow_api.data_query_engine import join_rows
    rejected(lambda:join_rows([{'fk':1}],[{'pk':2}],[('fk','pk')]),'DATA_QUERY_JOIN_INVALID')


def test_b16_pins_original_receipt_and_helper_preserved():
    need(d.ARCHIVE_SHA=='a19fb9122f535047d2ac9b37e184297293d5ab0486c427e37620bcb19c6b38e6','ARCHIVE_PIN_CHANGED')
    need(set(d.MEMBERS)==set(MEMBER_KIND),'SOURCE_SCOPE_CHANGED')
    # Historical byte pin remains in the immutable P1-B receipt. This newly
    # authorized catalog extension must preserve legacy versions and limits.
    need(d.helper.VERSION=='subway.procurement-approval.reference.v1' and
         d.helper.SNAPSHOT_VERSION=='subway.procurement-approval.reference.v2' and
         len(d.helper._DEFINITIONS)==7 and d.helper.MAX_INPUT_BYTES==256*1024,'LEGACY_HELPER_BOUNDARY_CHANGED')
    need(d.MAX_BYTES==64_000_000 and d.DEADLINE_SECONDS==45 and d.MAX_DOCUMENTS==50_000,'CAP_CHANGED')


@pytest.mark.skipif(not REAL,reason='Real snapshot acceptance requires explicit P1B_REAL_SNAPSHOT=1; no source evidence in synthetic-only run')
def test_real_snapshot_validation():
    # This test is the sole revised real attempt. Never run as part of synthetic gate.
    d.install_io_guard();budget=d.Budget();revised={'status':'blocked_not_complete'}
    original=(d.ROOT/'.local/gap-evidence-20261123/subway-p1b-validation-v1/VALIDATION-REPORT.json').read_text()
    need(hashlib.sha256(original.encode()).hexdigest()=='29621977ad2918b143f3541630547e7905709b736b5598580d9d00ab16c34016','PREVIOUS_TWO_RECEIPTS_CHANGED')
    try:
        sidecar,result,report=d.validate(budget)
        oracle=Oracle();weak=weakref.ref(oracle);manifests=oracle.read(budget)
        need(manifests==report['members'],'ORACLE_MANIFEST_DISAGREEMENT')
        ranked,excluded=oracle.candidates(budget);need(bool(ranked),'NO_ORACLE_CANDIDATE')
        expected=raw=None
        for _,rows in ranked:
            candidate,data=expected_sidecar(oracle,rows,manifests)
            if len(json.dumps(candidate,ensure_ascii=True).encode())<=256*1024:expected,raw=candidate,data;break
        need(expected is not None,'NO_ORACLE_BOUNDED_COMPONENT')
        need(canonical(expected)==canonical(sidecar),'ORACLE_COMPONENT_OR_MULTIPLICITY_DISAGREEMENT')
        independently_verified=dict(Counter(rel for rel,_,targets,_,_,_ in raw[1] if len(targets)==1))
        raw_issues=dict(Counter('absent' if state!='observed' else 'dangling' if not targets else 'ambiguous' for _,_,targets,state,_,_ in raw[1] if state!='observed' or len(targets)!=1))
        # Only the <=25-record independent truth is retained past this boundary.
        budget.owned=None;del oracle,ranked,rows;gc.collect();need(weak() is None,'ORACLE_BULK_RETAINED')
        budget.phase('independent_comparison')
        for record in expected['records']:
            root=identity(expected['sources']['finance'],record)
            for depth in range(3):
                for structural in (False,True):
                    budget.check(8_388_608,25)
                    out=run(sidecar,d.request(sidecar,root,depth,structural))
                    compare_traversal(sidecar,raw,out,root,depth,structural)
        revised={**report,'status':'real_reference_comparison_passed_pending_final_preservation',
          'archive_sha256':d.ARCHIVE_SHA,'independently_verified_relationship_counts':independently_verified,
          'independent_unresolved_counts':raw_issues,'independent_oracle':'passed; matching and traversal independent; BSON decoder shared',
          'oracle_bulk_released':True,'derived_cases_are_source_evidence':False,
          'acceptance':{f'B{i:02}':'synthetic gate passed; applicable actual assertions passed' for i in range(1,17)}}
    except BaseException as exc:
        revised={'status':'blocked_not_complete','code':exc.code if isinstance(exc,(d.Blocked,ApiFailure)) else 'INDEPENDENT_ACCEPTANCE_FAILED',
          'diagnostics':exc.diagnostics if isinstance(exc,d.Blocked) else {},'actual_relationships_independently_verified':0,
          'no_retry':True,'no_acceptance_complete_claim':True}
        raise AssertionError(revised['code']) from None
    finally:
        try:revised['memory']=budget.summary()
        except d.Blocked:
            revised['memory']={'cap_bytes':d.MAX_BYTES,'phases':deepcopy(budget.phases),'passes':deepcopy(budget.passes)}
        budget.close()
        report_out={'previous_two_blocked_attempts_sha256':hashlib.sha256(original.encode()).hexdigest(),
          'previous_two_blocked_attempts_utf8':original,'oracle_memory_correction_attempt':revised}
        d.REPORT.write_text(json.dumps(report_out,indent=2,sort_keys=True)+'\n')


def test_memory_01_exact_accounting_boundary(monkeypatch):
    budget=d.Budget()
    try:
        with monkeypatch.context() as patch:
            patch.setattr(d.tracemalloc,'get_traced_memory',lambda:(0,0))
            patch.setattr(d.tracemalloc,'get_tracemalloc_memory',lambda:0)
            need(budget.check(d.MAX_BYTES-1_048_576)==d.MAX_BYTES,'EXACT_BOUNDARY_REJECTED')
            try:budget.check(d.MAX_BYTES-1_048_576+1,77)
            except d.Blocked as exc:
                need(exc.code=='OFFLINE_INDEX_LIMIT' and exc.diagnostics['accounted_bytes']==64_000_001 and exc.diagnostics['category']==77,'EXACT_SAFE_DIAGNOSTIC')
            else:raise AssertionError('ONE_BYTE_OVER_ACCEPTED')
    finally:budget.close()


def test_memory_02_interning_duplicate_chains_and_no_native_coercion():
    budget=d.Budget()
    try:
        c=d.Compact();budget.owned=c.inventory
        c.add(0,{'_id':1,'items':[{'_id':'same'},{'_id':'same'}]},1)
        c.add(0,{'_id':1,'items':[]},2)
        need(len(list(c.matches(0,c.intern(1))))==2,'DUPLICATE_OVERWRITE')
        need(c.intern(1)!=c.intern('1'),'NATIVE_COERCION')
        need(len(c.children['p'])==2 and list(c.children['i'])==[0,1],'OCCURRENCE_COLLAPSED')
        need(c.inventory()[1]['native_values']==3,'KEY_POOL_DUPLICATED')
        budget.check(c.growth_reserve())
    finally:budget.close()


def test_memory_03_phase_reset_does_not_hide_live_alias():
    budget=d.Budget()
    try:
        c=compact_for(fixtures(),budget);alias=c;ref=weakref.ref(c)
        budget.phase('alias_retained');del c;gc.collect()
        need(ref() is not None and budget.check()>0,'LIVE_ALIAS_HIDDEN')
        budget.owned=None;del alias;gc.collect();need(ref() is None,'ALIAS_NOT_RELEASED')
        budget.phase('alias_released');need(budget.global_traced_peak>0,'GLOBAL_PEAK_RESET')
    finally:budget.close()


def test_memory_04_streaming_decoder_buffers_and_pins(monkeypatch):
    docs=fixtures();docs['approvals'][0]['document']={'private':'PRIVATE_DECODER_CANARY'*1000}
    contents={m:b''.join(BSON.encode(row) for row in rows) for m,rows in docs.items()}
    zipped=io.BytesIO()
    with zipfile.ZipFile(zipped,'w') as z:
        for m,raw in contents.items():z.writestr('finance-prod-v2/'+m+'.bson',raw)
    class MemoryArtifact(io.BytesIO):
        def open(self,*args):return io.BytesIO(self.getvalue())
        def resolve(self):return Path('/synthetic-in-memory-archive')
    artifact=MemoryArtifact(zipped.getvalue())
    with monkeypatch.context() as patch:
        patch.setattr(d,'ARCHIVE',artifact)
        patch.setattr(d,'ARCHIVE_SHA',hashlib.sha256(artifact.getvalue()).hexdigest())
        patch.setattr(d,'MEMBERS',{m:(len(raw),hashlib.sha256(raw).hexdigest()) for m,raw in contents.items()})
        budget=d.Budget()
        try:
            c,manifests=d.scan(budget);need(len(c.cols['k'])==8,'DOCUMENT_SKIPPED')
            summary=budget.summary();need(summary['phases']['compact_decode']['reservation_peak_bytes']>len(contents['approvals']),'DECODE_NOT_RESERVED')
            need('PRIVATE_DECODER_CANARY' not in json.dumps(summary),'PRIVATE_ACCOUNTING_OUTPUT')
            need(all(value!='PRIVATE_DECODER_CANARY' for _,value in c.pool),'PAYLOAD_IN_POOL')
        finally:budget.close()
        patch.setattr(d,'ARCHIVE_SHA','0'*64)
        budget=d.Budget()
        try:rejected(lambda:d.scan(budget),'ARCHIVE_PIN_MISMATCH')
        finally:budget.close()


def test_memory_05_oversized_components_and_full_graph_equivalence():
    docs=fixtures()
    docs['purchaseorders'][0]['items']=[{'_id':'line-'+str(i)} for i in range(26)]
    sidecar,report=synthetic(docs)
    need(report['excluded_components'].get('component_bound',0)>=1,'OVERSIZED_COMPONENT_NOT_DISCLOSED')
    need(next(r['native_key']['value'] for r in sidecar['records'] if r['concept_id']=='PurchaseOrder')=='10','TRUNCATED_COMPONENT_SELECTED')
    docs=fixtures();docs['stages'].append({'_id':400,'approvalId':3})
    sidecar,_=synthetic(docs)
    need(any(i['code']=='array_reverse_disagreement' for i in run(derived(sidecar))['reference_issues']),'INCOMING_STAGE_DROPPED')


def test_memory_06_oracle_rejects_dropped_child_and_issue():
    docs=fixtures();oracle=Oracle()
    for member,rows in docs.items():
        for ordinal,row in enumerate(rows,1):oracle.append(member,row,ordinal)
    budget=d.Budget()
    try:
        ranked,_=oracle.candidates(budget);expected,truth=expected_sidecar(oracle,ranked[0][1],manifests_for(docs))
    finally:budget.close()
    out=run(expected);root=d.request(expected)['root_record_ref']
    bad=deepcopy(out);bad['record_refs'].pop()
    try:compare_traversal(expected,truth,bad,root,2)
    except AssertionError:pass
    else:raise AssertionError('ORACLE_IGNORED_DROPPED_CHILD')
    # Independent truth with a source selector that has no target must expose issue.
    records,rels,refs=truth;changed=[]
    for rel,subject,targets,state,index,selector in rels:
        changed.append((rel,subject,(),state,index,selector) if rel=='REL0064' else (rel,subject,targets,state,index,selector))
    try:compare_traversal(expected,(records,changed,refs),out,root,2)
    except AssertionError:pass
    else:raise AssertionError('ORACLE_IGNORED_UNRESOLVED_ISSUE')


def test_memory_07_reduction_equivalence_under_conflicts():
    for variant in ('missing','null','dangling','duplicate_parent','reverse_conflict','array_conflict'):
        docs=fixtures()
        if variant=='missing':docs['purchaseorders'][0].pop('approvalId')
        elif variant=='null':docs['purchaseorders'][0]['approvalId']=None
        elif variant=='dangling':docs['grns'][0]['purchaseOrderId']=999
        elif variant=='duplicate_parent':docs['purchaseorders'].append(deepcopy(docs['purchaseorders'][0]))
        elif variant=='reverse_conflict':docs['stages'][0]['approvalId']=30
        else:docs['approvals'][0]['stages']=[40]
        oracle=Oracle()
        for m,rows in docs.items():
            for n,row in enumerate(rows,1):oracle.append(m,row,n)
        budget=d.Budget()
        try:
            c=compact_for(docs,budget);eligible,_,_,_=d.components(c,budget)
            actual=[rank[:3] for rank in eligible]
            budget.owned=None;del c;gc.collect()
            ranked,_=oracle.candidates(budget)
            need(actual==[rank for rank,_ in ranked],'REDUCED_CLOSURE_DIFFERS_FROM_FULL_ORACLE')
        finally:budget.close()


def test_memory_08_internal_position_overflow_without_allocation():
    class ImpossiblePool(list):
        def __len__(self):return 2_147_483_647
    c=d.Compact();c.pool=ImpossiblePool()
    rejected(lambda:c.intern('new-key'),'INTERNAL_INDEX_OVERFLOW')


@pytest.mark.parametrize('variant',['duplicate_member','malformed_bson','document_limit'])
def test_memory_09_archive_admission_negatives(monkeypatch,variant):
    docs=fixtures();contents={m:b''.join(BSON.encode(row) for row in rows) for m,rows in docs.items()}
    if variant=='malformed_bson':contents['purchaseorders']=struct.pack('<i',8)
    if variant=='document_limit':contents['purchaseorders']=struct.pack('<i',d.MAX_DOCUMENT_BYTES+1)
    zipped=io.BytesIO()
    with zipfile.ZipFile(zipped,'w') as z:
        for member,raw in contents.items():z.writestr('finance-prod-v2/'+member+'.bson',raw)
        if variant=='duplicate_member':
            import warnings
            with warnings.catch_warnings():
                warnings.simplefilter('ignore',UserWarning)
                z.writestr('finance-prod-v2/stages.bson',contents['stages'])
    class Artifact(io.BytesIO):
        def open(self,*args):return io.BytesIO(self.getvalue())
        def resolve(self):return Path('/synthetic-in-memory-negative')
    artifact=Artifact(zipped.getvalue())
    with monkeypatch.context() as patch:
        patch.setattr(d,'ARCHIVE',artifact);patch.setattr(d,'ARCHIVE_SHA',hashlib.sha256(artifact.getvalue()).hexdigest())
        patch.setattr(d,'MEMBERS',{m:(len(raw),hashlib.sha256(raw).hexdigest()) for m,raw in contents.items()})
        budget=d.Budget()
        try:rejected(lambda:d.scan(budget),{'duplicate_member':'ARCHIVE_DUPLICATE_MEMBER','malformed_bson':'BSON_INVALID','document_limit':'BSON_DOCUMENT_LIMIT'}[variant])
        finally:budget.close()


def _plain_synthetic_rankings(oracle):
    """Small tuple/list graph only for representation equivalence; never source read."""
    nodes=[(member,row) for member,rows in oracle.rows.items() for row in rows]
    graph=[[] for _ in nodes]
    for i,(member,row) in enumerate(nodes):
        choices=([('approvals',row[3])] if row[2]=='observed' else []) if member=='purchaseorders' else [('purchaseorders',row[2])] if member=='grns' else [('approvals',row[2])] if member=='stages' else [('stages',key) for _,key in row[2]]
        for m,key in choices:
            for j,(other,target) in enumerate(nodes):
                if other==m and type(target[1]) is type(key) and target[1]==key:graph[i].append(j);graph[j].append(i)
    visited=set();ranks=[];entries=sum(len(x) for x in graph)
    for i in range(len(nodes)):
        if i in visited:continue
        stack=[i];component=[];visited.add(i)
        while stack:
            j=stack.pop();component.append(nodes[j])
            for target in graph[j]:
                if target not in visited:visited.add(target);stack.append(target)
        types=Counter(m for m,_ in component);physical=len(component);descriptors=0
        for member,row in component:
            if member=='purchaseorders':physical+=len(row[4]);descriptors+=1+len(row[4])
            elif member=='grns':physical+=len(row[3]);descriptors+=1+2*len(row[3])
            elif member=='approvals':descriptors+=len(row[2])
            else:descriptors+=1
        if physical>25 or descriptors>50 or types['purchaseorders']!=1 or set(types)!=set(MEMBER_KIND):continue
        # This projection/matcher did not change in the memory correction.
        if {rel for rel,_,matches,_,_,_ in oracle.describe(component)[1] if matches}!=set(SPEC):continue
        ranks.append((physical,descriptors,('integer',str(next(row[1] for member,row in component if member=='purchaseorders')))))
    return sorted(ranks),entries


@pytest.mark.parametrize('variant',['ordinary','duplicate_parent','parallel_stage','dangling','reverse_conflict'])
def test_oracle_correction_01_plain_graph_equivalence(variant):
    docs=fixtures()
    if variant=='duplicate_parent':docs['purchaseorders'].append(deepcopy(docs['purchaseorders'][0]))
    elif variant=='parallel_stage':docs['approvals'][0]['stages']=[4,4]
    elif variant=='dangling':docs['purchaseorders'][0]['approvalId']=999
    elif variant=='reverse_conflict':docs['stages'][0]['approvalId']=30
    oracle=Oracle()
    for member,rows in docs.items():
        for ordinal,row in enumerate(rows,1):oracle.append(member,row,ordinal)
    plain,entries=_plain_synthetic_rankings(oracle)
    budget=d.Budget()
    try:
        budget.owned=oracle.inventory;ranked,_=oracle.candidates(budget)
        need([rank for rank,_ in ranked]==plain,'ORACLE_MEMORY_REDUCTION_CHANGED_SELECTION')
        need(oracle._last_graph_entries==entries,'PARALLEL_OR_AMBIGUOUS_EDGE_LOST')
        need(oracle._graph is None and not hasattr(oracle,'_nodes'),'REDUNDANT_ORACLE_GRAPH_RETAINED')
        measured=sum(sys.getsizeof(i) for table in oracle._lookup.values() for i in table.values())
        need(measured==oracle._lookup_head_bytes,'OWNED_HEAD_ACCOUNTING_INCORRECT')
    finally:budget.close()


def test_oracle_correction_02_independence_and_lifetime(monkeypatch):
    docs=fixtures();oracle=Oracle()
    for member,rows in docs.items():
        for ordinal,row in enumerate(rows,1):oracle.append(member,row,ordinal)
    def denied(*args,**kw):raise AssertionError('ORACLE_REUSED_PRODUCTION_DECISION')
    with monkeypatch.context() as patch:
        patch.setattr(d,'components',denied);patch.setattr(d,'build_slice',denied)
        patch.setattr(d.helper,'record_identity',denied);patch.setattr(d.helper,'preview',denied)
        budget=d.Budget()
        try:
            budget.owned=oracle.inventory;ranked,_=oracle.candidates(budget)
            expected,data=expected_sidecar(oracle,ranked[0][1],manifests_for(docs))
            weak=weakref.ref(oracle);budget.owned=None;del oracle,ranked;gc.collect()
            need(weak() is None,'ORACLE_RAW_ROWS_RETAINED')
            need(len(expected['records'])==6 and len(data[1])==7,'ORACLE_COVERAGE_REDUCED')
        finally:budget.close()


def test_oracle_correction_03_accounting_and_driver_byte_identical():
    need(hashlib.sha256((d.ROOT/'scripts/validate_subway_reference_snapshot.py').read_bytes()).hexdigest()=='d873e5b56fee87ac054546a81ec15881187694ced0be0806d5a44785e3c9071b','PRODUCTION_OR_ACCOUNTING_CHANGED')
