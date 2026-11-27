"""Independent BSON source projection, framing observer and safe synthetic gates."""
from collections import Counter
from bisect import bisect_left
from datetime import datetime
from pathlib import Path
import hashlib,io,json,math,struct,tarfile,zipfile
from bson import BSON,ObjectId,Int64
import pytest
from scripts import validate_subway_bson_populations as d

class FramingStream:
    """Independent incremental BSON framing counter; never deserializes a body."""
    def __init__(self,stream):self.stream=stream;self.prefix=bytearray();self.remaining=0;self.records=0;self.bytes=0
    def read(self,size):
        raw=self.stream.read(size);self.bytes+=len(raw);cursor=0
        if not raw:
            assert not self.prefix and self.remaining==0,'ORACLE_BSON_EOF'
            return raw
        while cursor<len(raw):
            if not self.remaining:
                take=min(4-len(self.prefix),len(raw)-cursor);self.prefix.extend(raw[cursor:cursor+take]);cursor+=take
                if len(self.prefix)<4:continue
                length=int.from_bytes(self.prefix,'little',signed=True);assert 5<=length<=16*1024*1024,'ORACLE_BSON_LENGTH'
                self.remaining=length-4;self.prefix.clear()
            take=min(self.remaining,len(raw)-cursor);cursor+=take;self.remaining-=take
            if not self.remaining:
                assert raw[cursor-1]==0,'ORACLE_BSON_TERMINATOR';self.records+=1
        return raw

def native(value):
    if isinstance(value,bool):return None
    if type(value)==int:return ('i'+str(value)).encode('utf8')
    if type(value)==Int64:return ('l'+str(value)).encode('utf8')
    if type(value)==str:return ('s'+value).encode('utf8')
    if type(value)==ObjectId:return bytes([111])+bytes.fromhex(str(value))
    return None

TARGETS={'REL0060':'PurchaseRequest','REL0061':'PurchaseOrder','REL0064':'ApprovalCycle','REL0065':'ApprovalCycle','REL0070':'PurchaseRequest','REL0078':'PurchaseRequest','REL0066':'PurchaseOrder','REL0069':'ApprovalCycle','REL0089':'ApprovalCycle','REL0149':'ApprovalStage','REL0151':'ApprovalCycle','REL0152':'ApprovalCycle','REL0157':'POLine','REL0158':'PRLine','REL0159':'StoreAllocation','REL0160':'ReceiptLine','REL0161':'POCharge','REL0162':'ReceivedCharge','REL0164':'POLine','REL0165':'POCharge','REL0166':'PRLine'}
KINDS={'purchaseorders':'PurchaseOrder','purchaserequests':'PurchaseRequest','budgetreservations':'BudgetReservation','allocationmovements':'AllocationMovement','grns':'GoodsReceipt','approvals':'ApprovalCycle','stages':'ApprovalStage'}
BINDINGS={'PurchaseOrder':'finance_v2.purchaseorders','PurchaseRequest':'finance_v2.purchaserequests','BudgetReservation':'finance_v2.budgetreservations','AllocationMovement':'finance_v2.allocationmovements','GoodsReceipt':'finance_v2.grns','ApprovalCycle':'finance_v2.approvals','ApprovalStage':'finance_v2.stages','POLine':'nested:finance_v2.purchaseorders.items[]','PRLine':'nested:finance_v2.purchaserequests.items[]','StoreAllocation':'nested:finance_v2.purchaserequests.items[].allocations[]','ReceiptLine':'nested:finance_v2.grns.receivedItems[]','POCharge':'nested:finance_v2.purchaseorders.extraCharges[]','ReceivedCharge':'nested:finance_v2.grns.receivedExtraCharges[]'}

def project(p,member,doc,ordinal):
    if p['generation']!='finance_v2' or member not in KINDS:return [],[]
    def required(row,key,typ):
        assert key in row and type(row[key])==typ,'ORACLE_DOMAIN_SCHEMA'
        if typ==str:assert row[key] and len(row[key].encode())<=16000
        return row[key]
    def optional(row,key,typ):return ('missing',None) if key not in row else ('null',None) if row[key] is None else ('observed',required(row,key,typ))
    top=(KINDS[member],required(doc,'_id',int),None,None,None,ordinal);nodes=[top];refs=[]
    def emit(rel,who,pair,parent=None,pos=None):refs.append((rel,who,TARGETS[rel],pair[1],parent,pair[0],pos))
    def child(row,kind,parent,path,pos,rel):
        n=(kind,required(row,'allocationId' if kind=='StoreAllocation' else '_id',str),parent,path,pos,ordinal);nodes.append(n);emit(rel,parent,('observed',n[1]),parent,pos);return n
    if member in ('purchaseorders','purchaserequests'):
        for_history='REL0152' if member=='purchaseorders' else 'REL0151'
        history=optional(doc,'previousApprovalIds',list)
        if history[0]!='observed':emit(for_history,top,history)
        else:
            for i,k in enumerate(history[1]):assert type(k)==int;emit(for_history,top,('observed',k),pos=i)
        emit('REL0064' if member=='purchaseorders' else 'REL0065',top,optional(doc,'approvalId',int))
        if member=='purchaseorders':
            parent=optional(doc,'purchaseRequestId',int);emit('REL0060',top,parent)
            for i,row in enumerate(required(doc,'items',list)):
                n=child(row,'POLine',top,'items[]',i,'REL0157');emit('REL0166',n,optional(row,'prItemId',str),parent,i)
            for i,row in enumerate(required(doc,'extraCharges',list)):child(row,'POCharge',top,'extraCharges[]',i,'REL0161')
        else:
            for i,key in enumerate(required(doc,'purchaseOrderIds',list)):assert type(key)==int;emit('REL0061',top,('observed',key),pos=i)
            for i,row in enumerate(required(doc,'items',list)):
                n=child(row,'PRLine',top,'items[]',i,'REL0158')
                for j,item in enumerate(required(row,'allocations',list)):child(item,'StoreAllocation',n,'allocations[]',j,'REL0159')
    elif member=='grns':
        parent=optional(doc,'purchaseOrderId',int);emit('REL0066',top,parent)
        for field,kind,rel,key,link in [('receivedItems','ReceiptLine','REL0160','poItemId','REL0164'),('receivedExtraCharges','ReceivedCharge','REL0162','poExtraChargeId','REL0165')]:
            for i,row in enumerate(required(doc,field,list)):
                n=child(row,kind,top,field+'[]',i,rel);emit(link,n,optional(row,key,str),parent,i)
    elif member=='approvals':
        emit('REL0089',top,optional(doc,'previousApprovalId',int))
        for i,key in enumerate(required(doc,'stages',list)):assert type(key)==int;emit('REL0149',top,('observed',key),pos=i)
    else:emit({'stages':'REL0069','budgetreservations':'REL0070','allocationmovements':'REL0078'}[member],top,optional(doc,'approvalId' if member=='stages' else 'prId',int))
    return nodes,refs

def node_key(node):
    own=native(node[1])
    if node[2] is None:return own
    parent=node_key(node[2]);return len(parent).to_bytes(4,'big')+parent+own

def generic(p,member,doc):
    rows=[]
    for r in p['relationships']:
        if r['source_binding']!=p['generation']+'.'+member:continue
        if p['generation']=='finance_v2' and member in KINDS and r['relationship_id'] in TARGETS:continue
        path=r['source_field'];tier=r['evidence_tier']
        if any(c in path for c in (' ','(',')',':')):rows.append(('mapped',r['relationship_id'],tier,r['target_binding'],None,'unsupported',None));continue
        if path.startswith(member+'.'):path=path.split('.',1)[1]
        absent=object();values=[doc]
        for word in path.replace('[]','.*').split('.'):
            pending=[]
            for value in values:
                if word=='*':pending.extend(value if isinstance(value,list) else [absent])
                elif isinstance(value,dict):pending.append(value[word] if word in value else absent)
                else:pending.append(absent)
            values=pending
        for i,v in enumerate(values):rows.append(('mapped',r['relationship_id'],tier,r['target_binding'],None if v is absent else v,'missing' if v is absent else 'null' if v is None else 'observed',i))
    return rows

def document(p,member,doc,ordinal):
    binding=p['generation']+'.'+member;nodes,refs=project(p,member,doc,ordinal);refs+=generic(p,member,doc)
    ids=[(binding,native(doc.get('_id')))]+[(BINDINGS[n[0]],node_key(n)) for n in nodes if n[2] is not None]
    stack=[('',(),doc,0)];fields=Counter();nested=Counter();seen=set();h=hashlib.sha256();events=0
    while stack:
        path,positions,value,depth=stack.pop();assert depth<=64;events+=1
        if isinstance(value,dict):stack.extend(((path+'.' if path else '')+k,positions,v,depth+1) for k,v in reversed(list(value.items())))
        elif isinstance(value,list):stack.extend((path+'[]',positions+(i,),v,depth+1) for i,v in reversed(list(enumerate(value))))
        if not path:continue
        if type(value) in (dict,list):nested['objects' if type(value)==dict else 'arrays']+=1
        if type(value)==dict and path.endswith('[]'):nested['array_object_occurrences']+=1
        owner,leaf=binding,path
        if '.' in path:parent,leaf=path.rsplit('.',1);owner='nested:'+binding+'.'+parent
        f=p['fields'].get(owner,{}).get(leaf);role='' if f is None else f.get('role','').lower();name='' if f is None else f['field'].lower()
        sensitive=any(w in role for w in ['personal','free-text','person name']) or any(w in name for w in ['password','secret','token','email','phone','contact','comment','remark','description','attachment','binary','body','address','creatorname','vendorname','storename','username']) or name in ['name','firstname','lastname','customername']
        token=None
        if sensitive or isinstance(value,(bytes,bytearray)):state='withheld'
        elif value is None:state='null'
        elif type(value)==float and not math.isfinite(value):state='error'
        elif f is None:state='unresolved'
        else:
            state='observed'
            if not isinstance(value,(dict,list)):token=hashlib.sha256(BSON.encode(dict(v=value))).hexdigest()
        fields[(f['field_id'] if f else 'unmapped',state)]+=1;seen.add((owner,leaf));h.update(json.dumps([path,positions,state,type(value).__name__,token],separators=(',',':')).encode())
    declared=p['fields'].get(binding,{})
    for name,f in declared.items():
        if (binding,name) not in seen:fields[(f['field_id'],'missing')]+=1
    rh=hashlib.sha256()
    for value in sorted(repr(ref) for ref in refs):rh.update(value.encode())
    return {'identities':ids,'fields':fields,'nested':nested,'projection_sha256':h.hexdigest(),'domain_observations_sha256':rh.hexdigest(),'domain_nodes':len(nodes),'refs':refs,'events':events,'row_disposition':'error' if any(k[1]=='error' for k in fields) else 'unresolved' if native(doc.get('_id')) is None or not declared else 'represented'}

def matches(p,refs,index):
    # Expected truth uses separately projected selectors and sorted native keys,
    # never production matches. The source index is authenticated independently
    # against the complete oracle's native-key multiset commitment before acceptance.
    counts=Counter()
    def lookup(binding,key):
        cache=getattr(index,'oracle_sorted',None)
        if cache is None:cache={};index.oracle_sorted=cache
        if binding not in cache:cache[binding]=sorted(index.tables.get(binding,{}))
        keys=cache[binding];pos=bisect_left(keys,key)
        return 0 if pos==len(keys) or keys[pos]!=key else index.tables[binding][keys[pos]]
    for ref in refs:
        if ref[0]=='mapped':
            _,rel,tier,binding,key,state,pos=ref
            if tier in ('candidate','withheld','unresolved'):result=tier;n=0
            elif state!='observed':result=state;n=0
            elif not binding.startswith(p['generation']+'.') or binding.split('.')[-1] not in p['collections']:result='unresolved_dependency';n=0
            elif binding.split('.')[-1] in {'clientsecrets','tokens','apilogs','auditlogs','mails','users','userprofiles','sessions','refreshtokens','passwordresets','otps','logins'}:result='withheld_target';n=0
            else:
                encoded=native(key);n=lookup(binding,encoded) if encoded is not None else 0
                result='unsupported' if encoded is None else 'dangling' if n==0 else 'matched' if n==1 else 'ambiguous'
        else:
            rel,who,target,key,parent,state,pos=ref;tier='supported_derivation' if rel in ['REL0157','REL0158','REL0159','REL0160','REL0161','REL0162'] else 'verified_reference'
            if state!='observed':result=state;n=0
            elif rel in ['REL0157','REL0158','REL0159','REL0160','REL0161','REL0162']:result='matched';n=1
            else:
                encoded=native(key)
                if rel in ['REL0164','REL0165','REL0166']:
                    parent_key=native(parent[1]) if parent and parent[0]=='observed' else None
                    encoded=None if parent_key is None or encoded is None else len(parent_key).to_bytes(4,'big')+parent_key+encoded
                n=lookup(BINDINGS[target],encoded) if encoded is not None else 0
                result='unresolved' if encoded is None else 'dangling' if n==0 else 'matched' if n==1 else 'ambiguous'
        counts[(rel,tier,result)]+=1;counts[(rel,tier,'matched_target_occurrences')]+=n
    return counts


def fixture_profile(path,rows=3):
    fields={'_id':{'field':'_id','field_id':'ID','role':'Record identity'},'amount':{'field':'amount','field_id':'AMOUNT','role':'Numeric source observation'},'email':{'field':'email','field_id':'PRIVATE','role':'Potential personal/free-text data'}}
    return {'path':str(path),'generation':'finance_v2','archive_sha256':'a'*64,'collections':{'items':{'records':rows}},'fields':{'finance_v2.items':fields},'relationships':[]}

def make_archive(path,docs,extra=None,tar=False):
    payload=b''.join(BSON.encode(x) for x in docs);members={'finance-prod-v2/items.bson':payload,**(extra or {})}
    if tar:
        with tarfile.open(path,'w:gz') as z:
            for name,data in members.items():m=tarfile.TarInfo(name);m.size=len(data);z.addfile(m,io.BytesIO(data))
    else:
        with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED) as z:
            for name,data in members.items():z.writestr(name,data)
    return members

@pytest.mark.parametrize('tar',[False,True])
def test_complete_population_partitions_independent_privacy(tmp_path,tar):
    path=tmp_path/'test.bin';docs=[{'_id':1,'amount':i,'email':'PRIVATE_CANARY','items':[{'unknown':i},None]} for i in range(1025)]
    make_archive(path,docs,tar=tar);p=fixture_profile(path,1025);idx=d.Index()
    a=d.scan(p,lambda:None,idx,d.production_document,None,build_index=True)
    b=d.scan(p,lambda:None,idx,document,matches,framing_factory=FramingStream)
    assert [x['records'] for x in a['partitions']]==[1024,1]
    assert a['partitions']==b['partitions'] and a['members']==b['members']
    assert a['source_identity_signature']==b['source_identity_signature']==idx.multiset()
    assert idx.lookup('finance_v2.items',b'i1')==1025
    assert 'PRIVATE_CANARY' not in json.dumps(a)
    assert all(x['elapsed_seconds']<45 and x['whole_run_accounted_peak_bytes']<64000000 for x in a['jobs']+b['jobs'])

@pytest.mark.parametrize('raw',[b'\x01\x00\x00\x00\x00',b'\x06\x00\x00',b'\x06\x00\x00\x00\x00',b'\x05\x00\x00\x00X'])
def test_framing_independent_invalid(raw):
    s=FramingStream(io.BytesIO(raw))
    with pytest.raises(AssertionError):
        while s.read(2):pass

@pytest.mark.parametrize('bad',['../a.bson','/x.bson','x\\z.bson'])
def test_member_path_denied(bad):
    with pytest.raises(d.guard.limits.Blocked):d.member_policy(bad,fixture_profile(Path('x')))


def test_sensitive_payload_never_decoded(tmp_path,monkeypatch):
    path=tmp_path/'x.bin';make_archive(path,[],{'finance-prod-v2/tokens.bson':struct.pack('<i',5)+b'\0'})
    p=fixture_profile(path,0)
    def denied(*args):raise AssertionError('SECRET_DESERIALIZATION')
    monkeypatch.setattr(d,'BSON',denied)
    result=d.scan(p,lambda:None,d.Index(),denied,None)
    assert result['record_dispositions']=={'sensitive_withheld':1}
    assert result['members'][-1]['records']==1


def test_unknown_member_is_explicit_count_only(tmp_path):
    path=tmp_path/'x.bin';make_archive(path,[],{'finance-prod-v2/unmapped.bson':BSON.encode({'body':'PRIVATE_CANARY'})})
    x=d.scan(fixture_profile(path,0),lambda:None,d.Index(),d.production_document,None)
    assert x['record_dispositions']=={'unresolved_count_only':1} and 'PRIVATE_CANARY' not in json.dumps(x)


def test_historical_namespaces_not_combined():
    p=fixture_profile(Path('x'));p['generation']='historical_central'
    assert d.member_policy('finance/items.bson',p)[1]=='unresolved_count_only'
    idx=d.Index();idx.add('finance_v2.items',b'i1');assert idx.lookup('historical_central.items',b'i1')==0


def domain_fixture():
    return {'purchaseorders':[{'_id':101,'purchaseRequestId':1,'items':[{'_id':'same','prItemId':'prl'}],'extraCharges':[{'_id':'charge'}]},
                              {'_id':102,'purchaseRequestId':1,'items':[{'_id':'same','prItemId':'prl'}],'extraCharges':[]}],
        'purchaserequests':[{'_id':1,'purchaseOrderIds':[101,102],'items':[{'_id':'prl','allocations':[{'allocationId':'allocation'}]}]}],
        'budgetreservations':[{'_id':20,'prId':1}], 'allocationmovements':[{'_id':30,'prId':1}],
        'grns':[{'_id':50,'purchaseOrderId':101,'receivedItems':[{'_id':'receipt','poItemId':'same'}],'receivedExtraCharges':[{'_id':'fee','poExtraChargeId':'charge'}]}],
        'approvals':[{'_id':60,'stages':[70,71]}],'stages':[{'_id':70,'approvalId':60},{'_id':71,'approvalId':60}]}

@pytest.mark.parametrize('fault',[None,'null','missing','dangling','duplicate','stage_disagreement'])
def test_existing_domain_full_independent_provenance(tmp_path,fault):
    docs=domain_fixture()
    if fault=='null':docs['purchaseorders'][0]['purchaseRequestId']=None
    if fault=='missing':del docs['purchaseorders'][0]['purchaseRequestId']
    if fault=='dangling':docs['purchaseorders'][0]['purchaseRequestId']=999
    if fault=='duplicate':docs['purchaserequests'].append(docs['purchaserequests'][0])
    if fault=='stage_disagreement':docs['approvals'][0]['stages']=[70]
    path=tmp_path/'graph.bin'
    with zipfile.ZipFile(path,'w') as z:
        for member,rows in docs.items():z.writestr('finance-prod-v2/'+member+'.bson',b''.join(BSON.encode(row) for row in rows))
    p=fixture_profile(path);p['collections']={m:{'records':len(rows)} for m,rows in docs.items()};p['fields']={}
    idx=d.Index();a=d.scan(p,lambda:None,idx,d.production_document,None,build_index=True)
    b=d.scan(p,lambda:None,idx,document,matches,framing_factory=FramingStream)
    c=d.scan(p,lambda:None,idx,d.production_document,d.production_matches)
    assert c['partitions']==b['partitions'] and a['source_identity_signature']==b['source_identity_signature']==idx.multiset()
    assert sum(x['domain_nodes'] for x in c['partitions'])>=15
    if fault=='duplicate':assert any(x['state']=='ambiguous' for part in c['partitions'] for x in part['relationships'])
    if fault=='stage_disagreement':
        counted=Counter()
        for part in c['partitions']:
            for rel in part['relationships']:
                if rel['state']=='matched':counted[rel['relationship_id']]+=rel['occurrences']
        assert counted['REL0069']==2 and counted['REL0149']==1 # Never fabricate inverse stage assertions.

@pytest.mark.parametrize('fault',['count','revocation','deadline','memory','oversized','truncated'])
def test_guarded_failures_preserve_diagnostics(tmp_path,monkeypatch,fault):
    path=tmp_path/'fault.bin';make_archive(path,[{'_id':1,'amount':3}]);p=fixture_profile(path,1)
    if fault=='count':p['collections']['items']['records']=2
    if fault=='truncated':
        with zipfile.ZipFile(path,'w') as z:z.writestr('finance-prod-v2/items.bson',b'\x10\x00\x00\x00\x00')
    if fault=='oversized':
        with zipfile.ZipFile(path,'w') as z:z.writestr('finance-prod-v2/items.bson',BSON.encode({'_id':1,'attachment':b'x'*1_000_000}))
    def check():
        if fault=='revocation':raise d.guard.limits.Blocked('STATIC_OPERATOR_OWNER_DENIED')
    if fault in ('deadline','memory'):
        base=d.guard.limits.Budget
        class Bound(base):
            def phase(self,name):
                if name.startswith('bson_partition'):
                    if fault=='deadline':self.deadline=0
                    else:self.external=64_000_000
                return super().phase(name)
        monkeypatch.setattr(d.guard.limits,'Budget',Bound)
    with pytest.raises(d.guard.limits.Blocked) as failure:d.scan(p,check,d.Index(),d.production_document,None)
    assert failure.value.code and 'PRIVATE_CANARY' not in json.dumps(failure.value.diagnostics)
    if fault!='revocation':assert 'failed_job' in failure.value.diagnostics


def test_candidate_relationship_never_promoted(tmp_path):
    path=tmp_path/'candidate.bin';make_archive(path,[{'_id':1,'target':1}]);p=fixture_profile(path,1)
    p['relationships']=[{'source_binding':'finance_v2.items','relationship_id':'REL_TEST','evidence_tier':'candidate','source_field':'target','target_binding':'finance_v2.items'}]
    idx=d.Index();d.scan(p,lambda:None,idx,d.production_document,None,build_index=True)
    a=d.scan(p,lambda:None,idx,d.production_document,d.production_matches);b=d.scan(p,lambda:None,idx,document,matches,framing_factory=FramingStream)
    assert a['partitions']==b['partitions']
    assert any(x['state']=='candidate' for x in a['partitions'][0]['relationships'])

@pytest.mark.parametrize('owner,workspace',[('foreign','client-subway'),('subway-client','client-simpsons')])
def test_current_tenant_scope_denied(owner,workspace):
    auth,resolve=d.authority();auth['subject']={'workspace_id':workspace,'subject_id':owner}
    with pytest.raises(Exception):d.guard.static_operator_scope(auth,lambda *_:auth)


def test_revoked_approval_denied(tmp_path,monkeypatch):
    auth,resolve=d.authority();monkeypatch.setattr(d.guard,'STATIC_APPROVAL',tmp_path/'missing-approval')
    with pytest.raises(d.guard.limits.Blocked):d.guard.static_operator_scope(auth,lambda *_:auth)


def test_source_pin_gate_rejects_changed_archive(tmp_path,monkeypatch):
    # Existing gate, fixture-only scope; no original approval/annex mutation.
    path=tmp_path/'artifact.bin';path.write_bytes(b'changed')
    p={'path':str(path),'expected_sha256':'0'*64,'bytes_metadata_only':7,'kind':'offline BSON archive'}
    monkeypatch.setattr(d.guard,'ROOT',tmp_path);monkeypatch.setattr(d.guard,'static_scope',lambda *_:{'artifacts':[p]})
    monkeypatch.setattr(d.guard,'static_operator_scope',lambda *_:None)
    with pytest.raises(d.guard.limits.Blocked) as failure:d.guard.static_integrity_job({},lambda *_:None,0)
    assert failure.value.code=='STATIC_SOURCE_PIN_MISMATCH'


def test_duplicate_archive_member_rejected(tmp_path):
    path=tmp_path/'duplicate.bin';raw=BSON.encode({'_id':1})
    with zipfile.ZipFile(path,'w') as z:
        z.writestr('finance-prod-v2/items.bson',raw);z.writestr('finance-prod-v2/items.bson',raw)
    with pytest.raises(d.guard.limits.Blocked) as failure:d.scan(fixture_profile(path,1),lambda:None,d.Index(),d.production_document,None)
    assert failure.value.code=='BSON_DUPLICATE_ARCHIVE_MEMBER'


def test_source_scale_synthetic_bson_resource_gate(tmp_path):
    path=tmp_path/'scale.bin';count=10000;make_archive(path,[{'_id':i,'amount':i,'items':[{'local':i}]} for i in range(count)])
    p=fixture_profile(path,count);idx=d.Index();a=d.scan(p,lambda:None,idx,d.production_document,None,build_index=True)
    b=d.scan(p,lambda:None,idx,document,matches,framing_factory=FramingStream)
    assert len(a['partitions'])==10 and a['partitions']==b['partitions']
    assert all(j['elapsed_seconds']<45 and j['whole_run_accounted_peak_bytes']<64000000 for j in a['jobs']+b['jobs'])


def test_native_identity_type_and_generation_preserved():
    assert native(Int64(1))==d.native(Int64(1)) and native(Int64(1))!=native(1)
    assert native(True) is None and d.native(True) is None
    assert native('1')!=native(1)


@pytest.mark.parametrize('controller,retained,receipts',[(64_000_000,0,0),(0,64_000_000,0),(32_000_000,32_000_000,0),(31_000_000,31_000_000,2_000_000)])
def test_all_preexisting_ownership_is_admitted_together(controller,retained,receipts):
    import tracemalloc
    jobs=d.Jobs(lambda:None,d.Index(),controller);jobs.retained=retained;jobs.receipt_bytes=receipts
    try:
        with pytest.raises(d.guard.limits.Blocked) as failure:jobs.begin('before_any_source_open')
        assert failure.value.code=='OFFLINE_INDEX_LIMIT'
    finally:
        if jobs.budget:jobs.budget.close()
    assert not tracemalloc.is_tracing()


def test_authentication_admits_retained_controller_and_cleans_failed_budget():
    import tracemalloc
    with pytest.raises(d.guard.limits.Blocked) as failure:d.Index().multiset(retained_bytes=64_000_000)
    assert failure.value.code=='OFFLINE_INDEX_LIMIT' and not tracemalloc.is_tracing()


def test_controller_reservation_preserves_complete_projection_equivalence(tmp_path):
    path=tmp_path/'owned.bin';make_archive(path,[{'_id':i,'amount':i} for i in range(1025)])
    p=fixture_profile(path,1025);idx=d.Index()
    a=d.scan(p,lambda:None,idx,d.production_document,None,build_index=True,controller_bytes=5_000_000)
    b=d.scan(p,lambda:None,idx,document,None,framing_factory=FramingStream,controller_bytes=5_000_000)
    assert a['partitions']==b['partitions'] and sum(x['records'] for x in b['partitions'])==1025
    assert all(j['whole_run_accounted_peak_bytes']>=5_000_000 for j in a['jobs']+b['jobs'])
