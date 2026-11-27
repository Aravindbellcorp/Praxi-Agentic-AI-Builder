"""Unwired offline technical projection; only the test orchestrator may execute.

Never serialize source nodes/selectors. All exported receipts contain counts/hash
pins only. Raw BSON documents exist transiently, with pre-admitted decode buffers.
"""
from collections import Counter, defaultdict
from array import array
import weakref
import gc
import ast
import hashlib
import json
from pathlib import Path
import struct
import sys
import time
import zipfile

from bson import BSON
from scripts import validate_subway_reference_snapshot as base
from workflow_api import procurement_domain_projection as domain
from workflow_api import procurement_reference_preview as helper
from workflow_api.data_relationships import fingerprint

ROOT=base.ROOT
REPORT=ROOT/'.local/gap-evidence-20261123/subway-procurement-domain-v1/VALIDATION-REPORT.json'
# The archive pin authenticates each member. New member hashes are independently
# recomputed on both passes; no prior per-member hash is falsely claimed.
MEMBERS={'purchaseorders':(14888692,5892), 'purchaserequests':(958964,219),
         'budgetreservations':(43730,245), 'allocationmovements':(391041,800)}
RELATIONS=('REL0060','REL0061','REL0070','REL0078','REL0157','REL0158','REL0159','REL0161','REL0166')


def typed(value):
    return base.typed(value)


def project(member,doc,ordinal):
    try:
        nodes,observations=domain.project_reference_records(member,doc,ordinal)
        # Explicit four-collection validation scope: excluded target populations
        # are not fabricated as dangling. The reusable projector retains them.
        return nodes,[o for o in observations if o[0] in RELATIONS]
    except helper.ApiFailure as exc:base.stop(exc.code)


def read_documents(budget,pass_name,remaining=False,growth=None):
    """Shared decoder/IO boundary only; the test oracle projects independently."""
    if type(remaining) is not bool:base.stop('SOURCE_SCOPE_INVALID')
    members=REMAINING_MEMBERS if remaining else MEMBERS
    budget.begin_pass(pass_name)
    with zipfile.ZipFile(base.ARCHIVE) as archive:
        if len(archive.namelist())!=len(set(archive.namelist())):base.stop('DUPLICATE_ARCHIVE_MEMBER')
        for member,(size,count) in members.items():
            info=archive.getinfo('finance-prod-v2/'+member+'.bson')
            if info.file_size!=size:base.stop('DOMAIN_MEMBER_SIZE')
            hashed=hashlib.sha256();seen=expanded=0
            with archive.open(info) as stream:
                while header:=stream.read(4):
                    if len(header)!=4:base.stop('INVALID_BSON')
                    length=struct.unpack('<i',header)[0]
                    if not 5<=length<=base.MAX_DOCUMENT_BYTES:base.stop('OFFLINE_DOCUMENT_LIMIT')
                    budget.document(pass_name,length)
                    budget.check(length*64+1_048_576+(growth() if growth else 262144),40)
                    budget.external=4*length+65536
                    raw=header+stream.read(length-4)
                    if len(raw)!=length:base.stop('INVALID_BSON')
                    hashed.update(raw);seen+=1;expanded+=length
                    doc=BSON(raw).decode()
                    yield member,seen,doc,None
                    del doc,raw;budget.check(category=41);budget.external=0
            if expanded!=size or seen!=count:base.stop('DOMAIN_MEMBER_COUNT')
            expected_hash=REMAINING_HASHES[member] if remaining else base.MEMBERS[member][1] if member in base.MEMBERS else None
            if expected_hash and hashed.hexdigest()!=expected_hash:base.stop('DOMAIN_MEMBER_PIN')
            yield member,seen,None,{'sha256':hashed.hexdigest(),'bytes':expanded,'documents':seen}


def archive_pin(budget):
    budget.phase('archive_pin')
    h=hashlib.sha256()
    with base.ARCHIVE.open('rb') as stream:
        while chunk:=stream.read(1024*1024):h.update(chunk);budget.check(2_097_152,42)
    del chunk
    if h.hexdigest()!=base.ARCHIVE_SHA:base.stop('ARCHIVE_PIN_CHANGED')


def production(budget):
    archive_pin(budget);budget.phase('domain_projection')
    nodes=[];observations=[];manifests={}
    for member,ordinal,doc,manifest in read_documents(budget,'production'):
        if doc is None:manifests[member]=manifest;continue
        new,refs=project(member,doc,ordinal);nodes.extend(new);observations.extend(refs)
        del new,refs,doc
        if ordinal%128==0:budget.check(1_048_576,43)
    budget.check();return nodes,observations,manifests


def lookup(nodes):
    index=defaultdict(list)
    for node in nodes:
        index[(node[0],type(node[1]),node[1])].append(node)
    return index


def targets(observation,index):
    rel,subject,kind,key,parent,state,_=observation
    if state!='observed':return []
    found=index.get((kind,type(key),key),())
    if rel in {'REL0164','REL0165','REL0166'} and parent is not None and len(parent)==2:
        # Missing/ambiguous parent stays explicit; never search collection-wide.
        if parent is None or parent[0]!='observed':return []
        parents=index.get((domain.BINDINGS[kind][1],type(parent[1]),parent[1]),())
        if len(parents)!=1:return []
        return [n for n in found if n[2]==parents[0]]
    if parent is not None:return [n for n in found if n[2]==parent and (rel not in model_containment() or n[4]==observation[6])]
    return list(found)


def summarize(nodes,observations,budget):
    budget.check(8_388_608,60)
    index=lookup(nodes);counts={r:Counter() for r in RELATIONS};hashes={r:hashlib.sha256() for r in RELATIONS}
    for i,obs in enumerate(observations):
        rel,subject,kind,key,parent,state,position=obs;matches=targets(obs,index)
        status=state if state!='observed' else 'matched' if len(matches)==1 else 'dangling' if not matches else 'ambiguous'
        counts[rel][status]+=1;counts[rel]['observations']+=1
        # Hash opaque reference truth only. This is not a raw source artifact.
        hashes[rel].update(json.dumps([obs,sorted(matches,key=repr)],sort_keys=True,separators=(',',':')).encode())
        if i%256==0:budget.check(1_048_576,44)
    return {r:dict(c) for r,c in counts.items()},{r:h.hexdigest() for r,h in hashes.items()}


def choose(nodes,observations,budget):
    """Complete top-level connected component including all incoming references.

    Union all possible duplicate matches, then include every physical child. No
    inconvenient record/selector is filtered from a selected component.
    """
    budget.check(8_388_608,61)
    index=lookup(nodes);tops=[n for n in nodes if n[2] is None];parents={n:n for n in tops}
    def top(n):
        while n[2] is not None:n=n[2]
        return n
    def find(n):
        while parents[n]!=n:parents[n]=parents[parents[n]];n=parents[n]
        return n
    for i,obs in enumerate(observations):
        for target in targets(obs,index):
            a,b=find(top(obs[1])),find(top(target));parents[a]=b
        if i%256==0:budget.check(1_048_576,45)
    # Candidate summaries first; bounded materialization only for eligible roots.
    stats=defaultdict(Counter)
    for n in nodes:stats[find(top(n))][n[0]]+=1
    candidates=[];excluded=Counter()
    for root,counts in stats.items():
        if sum(counts.values())>25:excluded['record_bound']+=1;continue
        if counts['PurchaseRequest']!=1 or counts['PurchaseOrder']<2 or not all(counts[x] for x in ['PRLine','StoreAllocation','BudgetReservation','AllocationMovement']):
            excluded['shape']+=1;continue
        pr_key=next(n[1] for n in tops if find(n)==root and n[0]=='PurchaseRequest')
        candidates.append((sum(counts.values()),str(pr_key),root))
    for _,_,root in sorted(candidates,key=lambda x:x[:2]):
        selected=[n for n in nodes if find(top(n))==root]
        selected_set=set(selected);refs=[o for o in observations if o[1] in selected_set]
        if len(refs)>50 or any(n[4] is not None and n[4]>=50 for n in selected) or any(o[6] is not None and o[6]>=50 for o in refs):
            excluded['descriptor_or_occurrence_bound']+=1;continue
        budget.check(4_194_304,46)
        return selected,refs,dict(excluded)
    base.stop('NO_BOUNDED_PR_COMPONENT')


def metadata():
    path=ROOT/'.local/gap-evidence-20261123/consolidated-business-mapping-v1/consolidated-mapping.json'
    raw=path.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=helper.MAPPING_SHA256:base.stop('MAPPING_PIN_CHANGED')
    rows={r['relationship_id']:r for r in json.loads(raw)['Relationship inventory'] if r['relationship_id'] in domain.DEFINITIONS}
    if set(rows)!=set(domain.DEFINITIONS) or any(fingerprint(rows[k])!=domain.DEFINITION_HASHES[k] for k in rows):base.stop('DOMAIN_DEFINITION_PIN')
    return rows


def model_containment():
    return domain.CONTAINMENT | {'REL0157','REL0160'}


def sidecar(nodes,observations,manifests,definitions,origin='offline_snapshot_slice'):
    if len(nodes)>25 or len(observations)>50:base.stop('DOMAIN_SLICE_LIMIT')
    selection=fingerprint({'nodes':nodes,'observations':observations})
    source={'customer_id':'subway','workspace_id':'client-subway','owner_id':'subway-client',
        'connection_id':'offline-finance-v2-artifact','source_instance_id':'finance_v2',
        'snapshot_id':'sha256:'+base.ARCHIVE_SHA,'schema_version':'technical-domain-v1',
        'transform_version':'finance_v2_domain_v1','identity_version':'typed-parent-v1',
        'snapshot_sha256':base.ARCHIVE_SHA,'projection_sha256':'0'*64}
    records=[];ids={}
    for node in nodes:
        kind,key,parent,path,position,ordinal=node;member=domain.MEMBER_OF[kind]
        if parent is not None and parent not in ids:base.stop('DOMAIN_PARENT_ORDER')
        record={'source':'finance','concept_id':kind,'native_key':typed(key),'parent':ids.get(parent),
            'path':path,'index':position,'provenance':{'artifact_sha256':base.ARCHIVE_SHA,
                'member':member,'member_sha256':manifests[member]['sha256'],'document_ordinal':ordinal}}
        ids[node]=helper.record_identity(source,record);records.append(record)
    index=lookup(nodes);relations=[]
    for obs in observations:
        rel,subject,kind,key,parent,state,position=obs
        if state!='observed':target=None
        else:
            if rel in {'REL0164','REL0165','REL0166'} and parent is not None and len(parent)==2:
                matches=index.get((domain.BINDINGS[kind][1],type(parent[1]),parent[1]),()) if parent[0]=='observed' else ()
                if len(matches)!=1:base.stop('DOMAIN_PARENT_SCOPE_UNSUPPORTED')
                parent=matches[0]
            target={'source':'finance','concept_id':kind,'native_key':typed(key),'parent':ids.get(parent)}
            if rel in model_containment():target['occurrence_index']=position
        tier=domain.DEFINITIONS[rel][3]
        relations.append({'REL_id':rel,'subject_ref':ids[subject],'target':target,
            'definition_evidence_tier':tier,'definition_validation_extent':definitions[rel],
            'instance_evidence_tier':tier,'definition_evidence_refs':[domain.DEFINITIONS[rel][4]],
            'instance_validation_basis':'offline_snapshot_reference_check' if origin=='offline_snapshot_slice' else 'derived_negative_case',
            'assertion_scope':'selected_snapshot_slice' if origin=='offline_snapshot_slice' else 'test_only',
            'instance_validation_extent':{'archive_sha256':base.ARCHIVE_SHA,'selection_digest':selection,
                'scope':'selected_snapshot_slice' if origin=='offline_snapshot_slice' else 'test_only','matched_count':len(targets(obs,index))},
            'provenance':{**records[nodes.index(subject)]['provenance'],'selector_path':domain.PATHS[rel],
                'occurrence_index':position,'selector_state':state}})
    manifest={'archive_sha256':base.ARCHIVE_SHA,'members':manifests,
        **dict(domain.MANIFEST_VERSIONS),'selection_digest':selection,
        'relation_counts':{r:sum(o[0]==r for o in observations) for r in domain.DEFINITIONS}}
    if origin=='derived_negative_case':manifest.update(base_slice_digest=selection,mutation_id='synthetic_domain_case')
    result={'version':domain.VERSION,'origin':origin,'mapping_sha256':helper.MAPPING_SHA256,
        'architecture_sha256':helper.ARCHITECTURE_SHA256,'sources':{'finance':source},'records':records,
        'relationships':relations,'snapshot_manifest':manifest}
    domain.seal(result)
    if helper._json_size(result)>helper.MAX_INPUT_BYTES:base.stop('DOMAIN_SLICE_BYTE_LIMIT')
    return result


def install_io_guard():
    def audit(event,args):
        if event in {'sqlite3.connect','socket.connect','socket.bind','subprocess.Popen','os.system'}:base.stop('FORBIDDEN_IO')
        if event=='open':
            mode,flags=args[1],args[2]
            writing=isinstance(mode,str) and any(c in mode for c in 'wax+') or isinstance(flags,int) and flags&0x643
            if writing and (not isinstance(args[0],(str,bytes)) or Path(args[0]).resolve()!=REPORT):base.stop('FORBIDDEN_WRITE')
    sys.addaudithook(audit)


if __name__=='__main__':
    print('{"status":"blocked","code":"USE_APPROVED_ACCEPTANCE_ORCHESTRATOR"}')
    raise SystemExit(1)


# Closed technical schema: field paths are code-owned, never source text. '*' is
# an array occurrence, preserving original parent and index in the decoder input.
SCHEMA = {
 'purchaseorders': (
  ('_id',int,False),('approvalId',int,True),('purchaseRequestId',int,True),
  ('items',list,False),('items.*',dict,False),('items.*._id',str,False),('items.*.prItemId',str,True),
  ('extraCharges',list,False),('extraCharges.*',dict,False),('extraCharges.*._id',str,False)),
 'purchaserequests': (
  ('_id',int,False),('approvalId',int,True),('previousApprovalIds',list,True),('previousApprovalIds.*',int,False),
  ('purchaseOrderIds',list,False),('purchaseOrderIds.*',int,False),
  ('items',list,False),('items.*',dict,False),('items.*._id',str,False),
  ('items.*.allocations',list,False),('items.*.allocations.*',dict,False),
  ('items.*.allocations.*.allocationId',str,False)),
 'budgetreservations': (('_id',int,False),('prId',int,True)),
 'allocationmovements': (('_id',int,False),('prId',int,True)),
}
_ABSENT=object()


def _schema_values(document,path):
    values=[document]
    for part in path.split('.'):
        following=[]
        for value in values:
            if part=='*':
                if type(value) is list:following.extend(value)
            elif type(value) is dict:following.append(value.get(part,_ABSENT))
        values=following
    return values


def _type_code(value):
    if value is _ABSENT:return 'absent'
    if value is None:return 'null'
    return {int:'int',str:'str',bool:'bool',dict:'dict',list:'list',float:'float',bytes:'bytes'}.get(type(value),'unsupported_type')


class SchemaPreflight:
    """Streaming aggregate schema evidence; private key sets are never exported."""
    def __init__(self):
        self.fields={m:{p:{'expected_type':t.__name__,'optional':optional,'observed':Counter(),
            'invalid':0,'max_array_length':0} for p,t,optional in specs} for m,specs in SCHEMA.items()}
        self.top_keys={m:set() for m in SCHEMA}
        self.allocation_keys=set()
        self.occurrences=Counter();self.projector_rejections=Counter()
        self.legacy_allocation_id=Counter()

    def append(self,member,doc,ordinal):
        for path,typ,optional in SCHEMA[member]:
            observation=self.fields[member][path]
            for value in _schema_values(doc,path):
                observation['observed'][_type_code(value)]+=1
                if value is _ABSENT or value is None:
                    observation['invalid']+=int(not optional);continue
                if type(value) is not typ:observation['invalid']+=1;continue
                if typ is list:observation['max_array_length']=max(observation['max_array_length'],len(value))
                if typ in (int,str):
                    try:helper._native(typed(value))
                    except (helper.ApiFailure,base.Blocked):observation['invalid']+=1
        # Count, never deduplicate physical occurrences. Sets are diagnostic only.
        key=doc.get('_id',_ABSENT)
        if type(key) is int:
            self.occurrences[member+'_duplicate_top_keys']+=int(key in self.top_keys[member])
            self.top_keys[member].add(key)
        for field in ('items','extraCharges') if member=='purchaseorders' else ('items',) if member=='purchaserequests' else ():
            arr=doc.get(field)
            if type(arr) is not list:continue
            seen=set()
            for row in arr:
                if type(row) is not dict:continue
                key=row.get('_id')
                if type(key) is str:
                    self.occurrences[member+'.'+field+'_duplicate_local_keys']+=int(key in seen);seen.add(key)
                if member!='purchaserequests':continue
                allocations=row.get('allocations')
                if type(allocations) is not list:continue
                local=set()
                for index,allocation in enumerate(allocations):
                    self.occurrences['allocation_occurrences']+=1
                    self.occurrences['allocation_original_index_ge_50']+=int(index>=50)
                    if type(allocation) is not dict:continue
                    self.legacy_allocation_id[_type_code(allocation.get('_id',_ABSENT))]+=1
                    key=allocation.get('allocationId')
                    if type(key) is not str:continue
                    self.occurrences['allocation_duplicate_within_physical_line']+=int(key in local)
                    self.occurrences['allocation_repeated_global_key_occurrences']+=int(key in self.allocation_keys)
                    local.add(key);self.allocation_keys.add(key)
        try:project(member,doc,ordinal)
        except (base.Blocked,helper.ApiFailure) as exc:self.projector_rejections[exc.code]+=1

    def result(self):
        fields={m:{path:{**values,'observed':dict(values['observed'])} for path,values in rows.items()} for m,rows in self.fields.items()}
        invalid=sum(v['invalid'] for fields in self.fields.values() for v in fields.values())
        return {'status':'passed' if invalid==0 and not self.projector_rejections else 'schema_incompatible',
            'fields':fields,'invalid_field_occurrences':invalid,'projector_rejected_documents':dict(self.projector_rejections),
            'occurrences':dict(self.occurrences),'allocation_distinct_global_native_keys':len(self.allocation_keys),
            'legacy_allocation_underscore_id_observed':dict(self.legacy_allocation_id),
            'allocation_identity_rule':'actual allocationId native type/value + full PR/line parent + allocations[] original index',
            'diagnostic_policy':'Code-owned field paths, type/state/counts only; no source values or row locators'}


def schema_preflight(budget):
    archive_pin(budget);budget.phase('schema_preflight')
    preflight=SchemaPreflight();manifests={}
    for member,ordinal,doc,manifest in read_documents(budget,'production'):
        if doc is None:manifests[member]=manifest;continue
        budget.check(1_048_576,70);preflight.append(member,doc,ordinal);del doc
    result=preflight.result();result['members']=manifests
    result['archive_sha256']=base.ARCHIVE_SHA
    result['projector_sha256']=hashlib.sha256((ROOT/'workflow_api/procurement_domain_projection.py').read_bytes()).hexdigest()
    result['memory']=budget.summary()
    return result


REMAINING_MEMBERS={**{m:(base.MEMBERS[m][0],n) for m,n in
    [('purchaseorders',5892),('grns',3119),('approvals',10972),('stages',21863)]},'purchaserequests':(958964,219)}
REMAINING_HASHES={**{m:v[1] for m,v in base.MEMBERS.items()},
    'purchaserequests':'1066fb4ef67bb8c4ec4d272716f6d78ba3052bc03055b24a350cbeda75bc8442'}
REMAINING_RELATIONS=('REL0064','REL0065','REL0066','REL0069','REL0149','REL0151','REL0160','REL0162','REL0164','REL0165','REL0089','REL0152')
REMAINING_CONTEXT=('REL0157','REL0161')
REMAINING_KINDS=('PurchaseOrder','GoodsReceipt','ApprovalCycle','ApprovalStage','PurchaseRequest')
REMAINING_GROUPS={'history':frozenset({'REL0065','REL0151','REL0069','REL0149'}),
 'replacement':frozenset({'REL0089','REL0069','REL0149'}),
 'po_history':frozenset({'REL0152','REL0064','REL0069','REL0149'}),
 'receipt':frozenset({'REL0064','REL0066','REL0069','REL0149','REL0160','REL0162','REL0164','REL0165'})}


class TimedBudget(base.Budget):
    """Same admission/accounting; timings never restart tracing or deadline."""
    def __init__(self):
        self.elapsed_by_phase={};self.phase_started=time.monotonic()
        super().__init__()
    def phase(self,name):
        now=time.monotonic()
        if hasattr(self,'name'):
            self.elapsed_by_phase[self.name]=self.elapsed_by_phase.get(self.name,0)+now-self.phase_started
        self.phase_started=now
        super().phase(name)
    def timings(self):
        result=dict(self.elapsed_by_phase)
        result[self.name]=result.get(self.name,0)+time.monotonic()-self.phase_started
        return {k:round(v,6) for k,v in result.items()}
    def summary(self):
        result=super().summary();result['phase_elapsed_seconds']=self.timings();return result


class RemainingCompact(base.Compact):
    """Extend the accepted packed index; no second reference resolver or row graph."""
    def __init__(self):
        super().__init__()
        self.cols.update(c=array('i'),d=array('i'),e=array('i'),f=array('i'),g=array('i'))
        self.charges={k:array('i') for k in ('p','v','s','i')}
        self.history={k:array('i') for k in ('p','v','i')}
        self.starts={};self.totals=Counter();self.matched_masks=None

    def capacity(self):
        # CPython container capacities change only when these owned containers
        # grow. Reuse exact getsizeof capacities between growths, never estimates.
        # Every successful add changes top-record length; standalone intern
        # changes pool length. No other supported operation grows these columns.
        stamp=(len(self.cols['k']),len(self.pool))
        if getattr(self,'_capacity_stamp',None)!=stamp:
            tables=(self.cols,self.children,self.forward,self.charges,self.history)
            arrays=sum(sys.getsizeof(a) for table in tables for a in table.values())
            hashed=sys.getsizeof(self.pool_ids)+sys.getsizeof(self.heads)
            self._capacity_owned=arrays+sum(sys.getsizeof(t) for t in tables)+sys.getsizeof(self.pool)+hashed
            self._capacity_growth=arrays+hashed+131072
            self._capacity_stamp=stamp
        return self._capacity_owned,self._capacity_growth

    def inventory(self):
        size,_=self.capacity()
        size+=self.key_bytes+self.head_key_bytes+sys.getsizeof(self.matched_masks)
        return size,{'top_records':len(self.cols['k']),'child_occurrences':len(self.children['p']),
            'stage_reference_occurrences':len(self.forward['p']),'native_values':len(self.pool),
            'lookup_heads':len(self.heads),'charge_occurrences':len(self.charges['p']),
            'history_selectors':len(self.history['p'])}

    def growth_reserve(self):
        return self.capacity()[1]

    def optional(self,doc,key,typ):
        if key not in doc:return -1
        if doc[key] is None:return -2
        if type(doc[key]) is not typ:base.stop('SCHEMA_INCOMPATIBLE')
        return self.intern(doc[key])

    def field(self,doc,key,typ):
        if type(doc) is not dict or key not in doc or type(doc[key]) is not typ:base.stop('SCHEMA_INCOMPATIBLE')
        return doc[key]

    def append_top(self,kind,key,ordinal,selector,start,count):
        i=len(self.cols['k']);head=(kind,key);previous=self.heads.get(head,-1)
        if i>=2_147_483_647 or ordinal>=2_147_483_647:base.stop('INTERNAL_INDEX_OVERFLOW')
        if previous<0:self.head_key_bytes+=sys.getsizeof(head)+sys.getsizeof(i)
        self.heads[head]=i
        c=self.cols
        c['k'].append(kind);c['v'].append(key);c['o'].append(ordinal);c['s'].append(selector)
        c['a'].append(start);c['b'].append(count);c['n'].append(previous)

    def add(self,kind,doc,ordinal):
        # Same typed columns as base.Compact; avoid per-document closures, zip
        # tuples and repeated staging lists in the source-sized projection loop.
        cols=self.cols;i=len(cols['k']);self.starts.setdefault(kind,i)
        key=self.intern(self.field(doc,'_id',int))
        if kind not in range(5):base.stop('SOURCE_SCOPE_INVALID')
        selector=self.intern(self.field(doc,'approvalId',int)) if kind==3 else self.optional(doc,'purchaseOrderId' if kind==1 else 'approvalId',int) if kind!=2 else -1
        children=self.children;forward=self.forward
        start=len(forward['p']) if kind==2 else len(self.history['p']) if kind==4 else len(children['p'])
        if kind in (0,1):
            rows=self.field(doc,'items' if kind==0 else 'receivedItems',list)
            for index,row in enumerate(rows):
                native=self.intern(self.field(row,'_id',str))
                selected=self.optional(row,'poItemId',str) if kind==1 else -1
                children['p'].append(i);children['v'].append(native);children['s'].append(selected);children['i'].append(index)
            count=len(rows)
        elif kind==2:
            rows=self.field(doc,'stages',list)
            for index,value in enumerate(rows):
                if type(value) is not int:base.stop('SCHEMA_INCOMPATIBLE')
                forward['p'].append(i);forward['v'].append(self.intern(value));forward['i'].append(index)
            count=len(rows)
        elif kind==4:
            self.add_history(i,doc);count=len(self.history['p'])-start
        else:count=0
        self.append_top(kind,key,ordinal,selector,start,count)
        charge_start=len(self.charges['p'])
        if kind in (0,1):
            rows=self.field(doc,'extraCharges' if kind==0 else 'receivedExtraCharges',list)
            for index,row in enumerate(rows):
                native=self.intern(self.field(row,'_id',str));selected=self.optional(row,'poExtraChargeId',str) if kind==1 else -1
                self.charges['p'].append(i);self.charges['v'].append(native);self.charges['s'].append(selected);self.charges['i'].append(index)
        cols['c'].append(charge_start);cols['d'].append(len(self.charges['p'])-charge_start)
        cols['g'].append(self.optional(doc,'previousApprovalId',int) if kind==2 else -1)
        history_start=len(self.history['p'])
        if kind==0:self.add_history(i,doc)
        cols['e'].append(history_start);cols['f'].append(len(self.history['p'])-history_start)
        self.totals[REMAINING_KINDS[kind]]+=1

    def add_history(self,parent,doc):
        history=self.history
        if 'previousApprovalIds' not in doc or doc['previousApprovalIds'] is None:
            history['p'].append(parent);history['v'].append(-1 if 'previousApprovalIds' not in doc else -2);history['i'].append(-1)
        else:
            for index,value in enumerate(self.field(doc,'previousApprovalIds',list)):
                if type(value) is not int:base.stop('SCHEMA_INCOMPATIBLE')
                history['p'].append(parent);history['v'].append(self.intern(value));history['i'].append(index)

    def key(self,value):return None if value<0 else self.pool[value][1]
    def state(self,value):return 'missing' if value==-1 else 'null' if value==-2 else 'observed'
    def top_fact(self,i):return (REMAINING_KINDS[self.cols['k'][i]],self.key(self.cols['v'][i]),None,None,None,self.cols['o'][i])
    def child_fact(self,j,charge=False):
        table=self.charges if charge else self.children;p=table['p'][j];kind=self.cols['k'][p]
        concept=('POCharge' if kind==0 else 'ReceivedCharge') if charge else ('POLine' if kind==0 else 'ReceiptLine')
        path=('extraCharges[]' if kind==0 else 'receivedExtraCharges[]') if charge else ('items[]' if kind==0 else 'receivedItems[]')
        return (concept,self.key(table['v'][j]),self.top_fact(p),path,table['i'][j],self.cols['o'][p])
    def position(self,fact):
        while fact[2] is not None:fact=fact[2]
        return self.starts[REMAINING_KINDS.index(fact[0])]+fact[5]-1

    def descriptions(self,positions=None,context=False):
        for i in range(len(self.cols['k'])) if positions is None else positions:
            kind=self.cols['k'][i];subject=self.top_fact(i);selector=self.cols['s'][i]
            if kind in (0,1,3,4):
                rel={0:'REL0064',1:'REL0066',3:'REL0069',4:'REL0065'}[kind];target_kind=0 if kind==1 else 2
                yield (rel,subject,REMAINING_KINDS[target_kind],self.key(selector),None,self.state(selector),None),tuple(self.top_fact(j) for j in self.matches(target_kind,selector)),None
            if kind==2:
                previous=self.cols['g'][i]
                yield ('REL0089',subject,'ApprovalCycle',self.key(previous),None,self.state(previous),None),tuple(self.top_fact(t) for t in self.matches(2,previous)),None
                for j in range(self.cols['a'][i],self.cols['a'][i]+self.cols['b'][i]):
                    key=self.forward['v'][j]
                    yield ('REL0149',subject,'ApprovalStage',self.key(key),None,'observed',self.forward['i'][j]),tuple(self.top_fact(t) for t in self.matches(3,key)),None
            if kind==0:
                for j in range(self.cols['e'][i],self.cols['e'][i]+self.cols['f'][i]):
                    key=self.history['v'][j];index=self.history['i'][j]
                    yield ('REL0152',subject,'ApprovalCycle',self.key(key),None,self.state(key),None if index<0 else index),tuple(self.top_fact(t) for t in self.matches(2,key)),None
            if kind==4:
                for j in range(self.cols['a'][i],self.cols['a'][i]+self.cols['b'][i]):
                    key=self.history['v'][j];index=self.history['i'][j]
                    yield ('REL0151',subject,'ApprovalCycle',self.key(key),None,self.state(key),None if index<0 else index),tuple(self.top_fact(t) for t in self.matches(2,key)),None
            if kind not in (0,1):continue
            for charge,table,start,count in ((False,self.children,self.cols['a'][i],self.cols['b'][i]),(True,self.charges,self.cols['c'][i],self.cols['d'][i])):
                for j in range(start,start+count):
                    child=self.child_fact(j,charge)
                    if kind==1 or context:
                        rel=('REL0161' if kind==0 else 'REL0162') if charge else ('REL0157' if kind==0 else 'REL0160')
                        yield (rel,subject,child[0],child[1],subject,'observed',child[4]),(child,),None
                    if kind!=1:continue
                    parents=list(self.matches(0,selector));key=table['s'][j];matches=[]
                    for p in parents:
                        first=self.cols['c' if charge else 'a'][p];length=self.cols['d' if charge else 'b'][p]
                        for t in range(first,first+length):
                            if key>=0 and table['v'][t]==key:matches.append(self.child_fact(t,charge))
                    error='ambiguous' if len(parents)>1 else 'unsupported' if selector<0 and key>=0 else None
                    rel='REL0165' if charge else 'REL0164';target='POCharge' if charge else 'POLine'
                    yield (rel,child,target,self.key(key),(self.state(selector),self.key(selector)),self.state(key),None),tuple(matches),error

    def physical(self,positions):
        result=[]
        for i in sorted(positions):
            result.append(self.top_fact(i))
            if self.cols['k'][i] not in (0,1):continue
            result.extend(self.child_fact(j) for j in range(self.cols['a'][i],self.cols['a'][i]+self.cols['b'][i]))
            result.extend(self.child_fact(j,True) for j in range(self.cols['c'][i],self.cols['c'][i]+self.cols['d'][i]))
        return result


def remaining_status(obs,matches,parent_error):
    return obs[5] if obs[5]!='observed' else parent_error or ('matched' if len(matches)==1 else 'dangling' if not matches else 'ambiguous')


def remaining_summary(descriptions,budget,compact=None,*,count_only=False):
    if type(count_only) is not bool:base.stop('COMPLETION_MODE_INVALID')
    counts={r:Counter() for r in REMAINING_RELATIONS};digests=None if count_only else {r:hashlib.sha256() for r in REMAINING_RELATIONS}
    if compact is not None:compact.matched_masks=array('i',[0])*len(compact.cols['k'])
    encode=json.JSONEncoder(separators=(',',':')).encode
    for i,(obs,matches,error) in enumerate(descriptions):
        rel=obs[0];state=remaining_status(obs,matches,error);counts[rel][state]+=1;counts[rel]['observations']+=1
        if compact is not None and state=='matched':compact.matched_masks[compact.position(obs[1])]|=1<<REMAINING_RELATIONS.index(rel)
        # Match order is physical occurrence order, independent of lookup insertion.
        if not count_only:
            ordered=sorted(matches,key=lambda n:(n[0],n[5],n[3] or '',-1 if n[4] is None else n[4])) if len(matches)>1 else list(matches)
            digests[rel].update(encode([obs,ordered,error]).encode())
        if i%256==0:budget.check(1_048_576,91)
    return {r:dict(c) for r,c in counts.items()},None if count_only else {r:h.hexdigest() for r,h in digests.items()}


def remaining_select(c,budget):
    """Top-level duplicate-preserving DSU, packed counts and minimum witnesses."""
    budget.phase('remaining_components');budget.check(c.growth_reserve()+4_194_304,92)
    n=len(c.cols['k']);parent=array('i',range(n));heads=array('i',[-1])*n;following=array('i',[-1])*n
    sizes=array('i',[0])*n;descriptors=array('i',[0])*n;masks=array('i',[0])*n
    def find(i):
        while parent[i]!=i:parent[i]=parent[parent[i]];i=parent[i]
        return i
    # Reuse P1-B's proved top-level closure reduction. A receipt child can only
    # target a child of a PO reached by that receipt's own REL0066. Containment
    # cannot connect another top-level component; ambiguous parents are ALL unioned.
    budget.phase('remaining_components_union')
    for i,kind in enumerate(c.cols['k']):
        if kind==2:choices=[(2,c.cols['g'][i])]+[(3,c.forward['v'][j]) for j in range(c.cols['a'][i],c.cols['a'][i]+c.cols['b'][i])]
        elif kind==4:choices=[(2,c.cols['s'][i])]+[(2,c.history['v'][j]) for j in range(c.cols['a'][i],c.cols['a'][i]+c.cols['b'][i])]
        elif kind==0:choices=[(2,c.cols['s'][i])]+[(2,c.history['v'][j]) for j in range(c.cols['e'][i],c.cols['e'][i]+c.cols['f'][i])]
        else:choices=((0 if kind==1 else 2,c.cols['s'][i]),)
        for target_kind,key in choices:
            for target in c.matches(target_kind,key):parent[find(target)]=find(i)
        if i%256==0:budget.check(1_048_576,93)
    budget.phase('remaining_components_statistics')
    for i,kind in enumerate(c.cols['k']):
        root=find(i);parent[i]=root;following[i]=heads[root];heads[root]=i
        b=c.cols['b'][i];d=c.cols['d'][i]
        sizes[root]+=1+(b+d if kind in (0,1) else 0)
        descriptors[root]+=(1+b+d+c.cols['f'][i] if kind==0 else 1+2*b+2*d if kind==1 else 1+b if kind==2 else 1 if kind==3 else 1+b)
    if c.matched_masks is None:
        c.matched_masks=array('i',[0])*n
        for count,(obs,matches,error) in enumerate(c.descriptions()):
            if remaining_status(obs,matches,error)=='matched':c.matched_masks[c.position(obs[1])]|=1<<REMAINING_RELATIONS.index(obs[0])
            if count%256==0:budget.check(1_048_576,94)
    for i,mask in enumerate(c.matched_masks):masks[find(i)]|=mask
    budget.phase('remaining_components_ranking')
    required_masks={name:sum(1<<REMAINING_RELATIONS.index(r) for r in rels) for name,rels in REMAINING_GROUPS.items()}
    rankings={name:[] for name in REMAINING_GROUPS};excluded=Counter()
    for root in range(n):
        if heads[root]<0:continue
        if sizes[root]>25 or descriptors[root]>50:excluded['component_bound']+=1;continue
        eligible=[name for name,mask in required_masks.items() if masks[root]&mask==mask]
        if not eligible:continue
        positions=[];i=heads[root]
        while i>=0:positions.append(i);i=following[i]
        types=Counter(c.cols['k'][i] for i in positions)
        token=min((REMAINING_KINDS[c.cols['k'][i]],str(c.key(c.cols['v'][i]))) for i in positions)
        for name in eligible:
            if name=='history' and types[4]!=1 or name=='receipt' and types[0]!=1:continue
            rankings[name].append(((sizes[root],descriptors[root],token),positions))
    budget.phase('remaining_components_materialize')
    witnesses={}
    for name,candidates in rankings.items():
        for rank,positions in sorted(candidates,key=lambda x:x[0]):
            nodes=c.physical(positions);truth=list(c.descriptions(sorted(positions),context=True));obs=[o for o,_,_ in truth]
            if any(v[4] is not None and v[4]>=50 for v in nodes) or any(o[6] is not None and o[6]>=50 for o in obs):
                excluded['occurrence_bound']+=1;continue
            witnesses[name]=(nodes,truth,rank);break
        if name not in witnesses:base.stop('NO_COMPLETE_REMAINING_WITNESS')
    budget.check(category=95);return witnesses,dict(excluded)


def remaining_production(budget,*,count_only=False):
    archive_pin(budget);budget.phase('remaining_compact_decode')
    c=RemainingCompact();budget.owned=c.inventory;manifests={}
    for member,ordinal,doc,manifest in read_documents(budget,'production',remaining=True,growth=c.growth_reserve):
        if doc is None:manifests[member]=manifest;continue
        c.add(tuple(REMAINING_MEMBERS).index(member),doc,ordinal);del doc
        # Reader already admits decode + worst-case index growth before yield,
        # then checks the traced peak/external buffer immediately after projection.
        # No intervening allocation or source read precedes that post-check.
    budget.phase('remaining_population_checks')
    counts,digests=remaining_summary(c.descriptions(),budget,compact=c,count_only=count_only)
    disagreement=remaining_stage_disagreements(c,budget)
    witnesses,excluded=remaining_select(c,budget)
    budget.owned=None;weak=weakref.ref(c);del c;gc.collect()
    if weak() is not None:base.stop('PHASE_OWNERSHIP_FAILED')
    return witnesses,manifests,counts,digests,excluded,disagreement


def remaining_sidecar(nodes,truth,manifests,definitions):
    result=sidecar(nodes,[o for o,_,_ in truth],manifests,definitions)
    result['snapshot_manifest']['selection_rule_version']='complete_remaining_paths_v1'
    domain.seal(result)
    return result


def remaining_stage_disagreements(c,budget):
    array_only=reverse_only=0
    for i,kind in enumerate(c.cols['k']):
        if i%256==0:budget.check(262144,109)
        if kind==2:
            seen=set()
            for j in range(c.cols['a'][i],c.cols['a'][i]+c.cols['b'][i]):
                value=c.forward['v'][j]
                if value in seen:continue
                seen.add(value);stages=list(c.matches(3,value))
                if len(stages)!=1:continue
                parents=list(c.matches(2,c.cols['s'][stages[0]]))
                array_only+=int(parents!=[i])
        elif kind==3:
            parents=list(c.matches(2,c.cols['s'][i]))
            if len(parents)!=1:continue
            p=parents[0];unique_stage=list(c.matches(3,c.cols['v'][i]))
            member=unique_stage==[i] and any(c.forward['v'][j]==c.cols['v'][i] for j in range(c.cols['a'][p],c.cols['a'][p]+c.cols['b'][p]))
            reverse_only+=int(not member)
    return {'array_only_pairs':array_only,'reverse_only_pairs':reverse_only,'symmetric_difference_pairs':array_only+reverse_only}


POPULATION_RECEIPT_SHA256 = '63e318d05a3ecb52d70c85b25d5aa76e739df0c121ce5e179a91ed25952fe7ec'
HISTORICAL_TRUTH_DIGESTS = {'REL0064': 'c2b6f9bd33eb9e0a4350f060c8171c1c025c4d0db3625b9895d3aa09d8f7dc16', 'REL0065': '553e9824e4e841e6fa4815695505b7b03c16bff6f65b563022250ceeed8ffe83', 'REL0066': '5378479bda7ff20942ecd50faca8723f28e51889eecdc1711bdfd1567eef8ef3', 'REL0069': '7ff9b0573fa211c619ab51d30d8953c30096ff9b88f1684fe7f742f30dca52a8', 'REL0089': 'af182c7aa6b7bc26a7fdbf02aca9a9c6aee69a3fdac28477d57bc0e9a72ef27c', 'REL0149': '6756141d53021c9a6a6f20b9832c5bdb3bf931af7528b807818930331bed0f4a', 'REL0151': 'a17afe6997c3cd0f032fab616a4d1de297e17bf5d71e4c8f9e6960c53b37bf63', 'REL0152': '96a01eedbcbde26fec5e4a542eb351923c4269c0307efec3f300bd8ac4bd7319', 'REL0160': 'd7963169570f9e5150586b310346aa48b7bb62597ee34966cc546a8fc80b78e2', 'REL0162': 'aac7d9b3f7efc316ed1c993c55bf8745df6bcc0a3fe5694b1e7afb8f493808e0', 'REL0164': '1f2181741fadcd6a8c4102dec43669640159bb349fa44f1eedeccf548feabc0b', 'REL0165': '98fae677c29e91b7e5f854bef6c597ff352f2065bdf8b261f2554e0371b65191'}
COMPLETION_FILE_PINS = {'scripts/validate_subway_reference_snapshot.py': 'd873e5b56fee87ac054546a81ec15881187694ced0be0806d5a44785e3c9071b', 'shared/contracts/agent-contract-v1.json': '326025617101b220bf2284d3da1e4624ef0a26a8c560092a2a67fb381d66990e', 'shared/contracts/api-payloads-v1.json': '1ebb42774cbe1c3ce8f33f82c4ea4dfff0b30edbe401ebb66407b8cff8c67adf', 'shared/contracts/auth-permissions-v1.json': 'ada78ddfdc819989189ba59f475f4e928a928ba2847779fea0cc43b2f59fba58', 'shared/contracts/branching-approvals-v1.json': 'dde40d6b2abfee9538e697238dada2b773c5e76b5fe1afa32e51f49f918e9031', 'shared/contracts/business-case-driver-v1.json': '96c64e9c2d2588595870f765b687d84cb697e3168328e1bd6342d8a458da3db7', 'shared/contracts/business-case-reassessment-v1.json': '3842b0e9b0411e1cda34f5a1f107ca4b25c32fd105f95b43b87725879dcb61e3', 'shared/contracts/business-case-v1.json': 'ab976c445e369b3a641c3fa22ea5c1ad351afd02795e0ee528fa443d71875e6d', 'shared/contracts/business-lifecycle-report-v1.json': '2669c60d2e6b652dd57affa443a7e5ac62d83127b826ff332150449f62c2e1fd', 'shared/contracts/business-lifecycle-v1.json': '6bef29593dbd5bfcdd38bb8f18422e67be6495de5c48a45e57f5e6e97d355d7a', 'shared/contracts/client-knowledge-package-v1.json': 'df193e6cd5d8a67b209ed9135cf8d441e3cb188c826063f8c62b776592b643d5', 'shared/contracts/data-sources/business-planning-v1.schema.json': '397030c2124bb1e8c243d71696dc240009072ca964557b857c3358b8db9ee4d0', 'shared/contracts/data-sources/business-source-record-request-v1.schema.json': 'bc9a2e100c351dec7094ce751d87705dbe2aa0aae8cfd609c8e00e6ffdf6dc1b', 'shared/contracts/data-sources/cloud-metadata-v1.schema.json': '3841423718754ee5e725c65296966692e0a3667b75ed91b5edcf9e7b7615b1f1', 'shared/contracts/data-sources/database-workflow-v1.schema.json': '80aeb2147396e12467014fa8dca5b4b7d8a605bcf77cb824d05f7ea763351d08', 'shared/contracts/data-sources/kg-records-v1.schema.json': '5706e03e787c6f27c0d2c9052427a06bc6489ed90d0608ee43d274b2238e075c', 'shared/contracts/data-sources/knowledge-retrieval-v1.schema.json': '362ce98f8ab902724392efcb3f07dcc07f336aac65dfe490d387fd370ebc49c3', 'shared/contracts/data-sources/knowledge-retrieval-v2.schema.json': 'c318c34aa557a628e3a00a45fe401f17df771e2af780cc7ea5b4fe385d8fa854', 'shared/contracts/data-sources/ontology-v1.schema.json': '4b125dc074fe5b777cb872fdee84c36d2c68dd33bb3ca51ec9ae9c31ee431c45', 'shared/contracts/data-sources/operations-v1.schema.json': '86f8723ef87cd90df9f5e0c1ef6614d6f841769acd8534ccecc31a22881d1923', 'shared/contracts/data-sources/queries-v1.schema.json': '84f7b2858f8162bf96596f8f6ef0d5f30b6e60a5f93c21d9e4aa78ecdb1efd69', 'shared/contracts/data-sources/query-jobs-v1.schema.json': 'f49bdf89ed194f88d247ac1362ec8d437eeaf24ac4e909729707a263fd416f0d', 'shared/contracts/data-sources/query-plan-v1.schema.json': '85c813c84f6f6cabc441c38abfa1f6434058ce90555ec3d81054cfdf49eab0c0', 'shared/contracts/data-sources/refresh-v1.schema.json': '21971e279293ff57b1381384ae86f317a8127789e0c016a215d892d7daac810b', 'shared/contracts/data-sources/relationships-v1.schema.json': '2e469fba800d149a98fb55ede06fc362ac81d0b23827011c59a1e386002bfa22', 'shared/contracts/data-sources/relationships-v2.schema.json': 'f4bee569fd909ccd51e1a3bb7a479dfdc5ebf1f4b9a2d2aced9fdc1b60ab5d84', 'shared/contracts/data-sources/semantic-kg-v1.schema.json': '26a2cd7522b3db118ff06fba1904959210cdf79aef3e51f6aa9eecae7e07af74', 'shared/contracts/durable-automation-v1.json': '90e0e9f81a5f3adb9f68ebf57063bcda55e7e6937bda9ea89c740bf6696cc081', 'shared/contracts/dynamic-delegation-v1.json': 'dbf8d8a719737778deffc52e4e4bf751b2c5b3f1385b6147869661cd3abf6405', 'shared/contracts/error-format-v1.json': '44b729b13f5b14622bfa386a4e75870d5a5578dbcb0a6f8c13117cd164c79c33', 'shared/contracts/evaluator-decision-v1.json': '719ee60bd32e10e268a5f95af24150bd5e57916648a9cd5036ad0fe8ba787039', 'shared/contracts/examples/agents/incomplete-agent.json': '7e1be75803581a98a23b27b2064c6e1402bc50fcceae7d6cc077011bc1f6d3c6', 'shared/contracts/examples/agents/overprivileged-agent.json': 'da4b3d8a00cd4df958cd99b75b097c48c865e070cd256825de1ec4f56208c87d', 'shared/contracts/examples/agents/secret-bearing-agent.json': '3f29201211cb0935d0ab95eba88a1685c2f30b20b0b9f3627e19aca8d28f3adb', 'shared/contracts/examples/agents/valid-classifier.json': '74737e8f3ffec2ab01edbde5eeaaa3d80f3a135796be9d0c3888c575ce157a56', 'shared/contracts/examples/api-control-fixtures.json': 'b619c6317534481f73b57dee7442542bb8389e073bc9c7e0fe119a4d67365c18', 'shared/contracts/examples/business-lifecycle-v1.json': 'f0fac5f024d3159b2f41dde012d7b2a9159cacb18d43b61ae2fe673cff247aef', 'shared/contracts/examples/durable-automation-v1.json': '6692dbe3d4729a0a9e99dc11720f38ed511469cfa272c7d3f6b0307910114c4f', 'shared/contracts/examples/evaluator-decision-v1.json': '93d1ab783b69f001cc593b2ed1a182ed17cfa7b5300651617a6ab52894b45508', 'shared/contracts/examples/orchestration-plan-v1.json': '44a2562aeab047209829739c076af2097ef06978966eb93c70be44da4b30838e', 'shared/contracts/examples/orchestration-plan-v2.json': 'a27fd52466a56b93d309a3ab84a791367effa46da79d1232e2be9e940fd300f3', 'shared/contracts/examples/tools/authorization-fixtures.json': '885478115de9a54f88ab58e6407b3f99f7f64042bcce017dd5ee6e6c8fd55589', 'shared/contracts/examples/tools/brevo-send-email.json': '5e3bf27f2297e5ed392b08ed71cacf55a0d853d1b1fdbbc476ed5ec32ef17d78', 'shared/contracts/examples/tools/generic-rest.json': '39773baa73d26ac24533014267f7f6507c64fc2773e09d17f525ee1c7f09cd3d', 'shared/contracts/examples/tools/github-rest.json': '6d11b4fabbd3d81231b52b815d6fa23cc79078d6c21d6a7c19101fb1898fdd7c', 'shared/contracts/examples/tools/google-calendar-list.json': 'dfecda1517272dc28670fbe126ab89cf29f5fa7478404d14f93ac4dfd0bb60f6', 'shared/contracts/examples/tools/google-docs-read.json': '9913a78fa1aac50f681885f5e45446afca821417c76019eacec3f0ad8eba2d00', 'shared/contracts/examples/tools/google-drive-list.json': '84a4e40ba576b6ac95fbd7c802e404e979ad54affe7cb55b33a08dd71c08507d', 'shared/contracts/examples/tools/google-sheets-read.json': '39bf26620f6f5f8d89dce746892b5940c2ea7ac1bf4ae836d08fc124ef455eb1', 'shared/contracts/examples/tools/google-sheets-update-row.json': '833f0c6d8e06c6c23a8a84e20cc154abc061d0ce4b645b114585deff73288ed8', 'shared/contracts/examples/tools/google-sheets-upsert-record.json': '5708dd436bd19ad49940a2fa29a936473aa969dcca6cdf9bd64d815685dee12a', 'shared/contracts/examples/tools/incomplete-tool.json': 'ec479ef9d0d2291ada5a72c149d2d8ca0b82090e6e31597b70a861e1994de901', 'shared/contracts/examples/tools/open-library.json': 'e0ad04cd773e56cfceaa907bc9caed3b858eadf7b4d049c46bc95556bd9f2f95', 'shared/contracts/examples/tools/open-meteo.json': 'f4f9becbbd5fd2f976598f150981bcba5e0f286987cabb411b965ddef4e0bd06', 'shared/contracts/examples/tools/slack-send-notification.json': '3063f8fc04d81f5cf2ea7db870a1479d2223d4ced649e785d6afbd9db2c8ddfb', 'shared/contracts/examples/tools/smtp-send-email.json': '258f08c8cff291cc500c35ecfcf8d570307fd46a92c1a4d1990796e1e4f33e77', 'shared/contracts/examples/tools/webhook-send.json': 'a89c70371154dc7afa87c8e6d91bb7d3bdcb6631b585b89a80f5c2abdea3dfb3', 'shared/contracts/examples/workflows/employee-onboarding.json': 'fe9eefda705a6575f07429e505c29d8a963af63a4964b1d2a3e74943b2a96887', 'shared/contracts/examples/workflows/invoice-review.json': '722a36075751c7fb29eb9ca6c30ded022025226ac740eef46a3ff6cd0dd93951', 'shared/contracts/examples/workflows/support-triage.json': 'af9c71d3ad36c1dc44b8426792ed084219307abd26bde953f820b002faaf34c9', 'shared/contracts/integrations/google-connections-v1.schema.json': 'fa0a7084bb0516a70d78df5e911b633ad15bd100dfbce8a3d893dc757ce5cacb', 'shared/contracts/integrations/google-workflow-binding-v1.schema.json': '7b3609b8a4d9ff9ab663368442ed8c2fc6cf0f286e99dd4edba5a94315b273b8', 'shared/contracts/investigation-assessment-v1.json': '1b02b9331fef47bc0fb0784ecef7acf5eb5bce8d414fb1199ce2c59459d4c3a7', 'shared/contracts/lifecycle-feedback-v1.json': '1445ca51b6e3ca22ea66a80611b88a603d3363b6e36b2be15cd176719f23648e', 'shared/contracts/orchestration-plan-v1.json': '92e6b43a6b1688b0b97c7d473bc91308ea00873a037fc7f6a36d713d2035b76a', 'shared/contracts/orchestration-plan-v2.json': '3c3ff28fc71cb22598315206d578c7b4e8fd7cf2b42bca734ffe30645243f737', 'shared/contracts/run-status-versioning-v1.json': '4c1bd1fd3888a8935e229e758c5c852000eac5a0e43a5837495fa8a063872d12', 'shared/contracts/tool-contract-v1.json': '727dbb6d5908424b84ff3bcf842241315677d7194ad868861087544ede1b1350', 'shared/contracts/workflow-operations-v2.json': '0795365e42e7dfd2d6e6e88732eaba93f2012847f096b440db78eaa235857238', 'shared/contracts/workflow-schema-v1.json': '3d0eb3eaeb398edfbba3175b22dcdf786374ce2559fdf1a26d0590df3e9098da', 'tests/fixtures/procurement-reference-preview-v1.json': 'b19dfb5d413c92c74afb3e8c5c51057a227b981b90b77de1f96eb954043fd223', 'workflow_api/data_relationships.py': 'f1b627650ea478a50e10d774fe78f98d73f48c4eaed5ce9acf7abb52ec6af011', 'workflow_api/ontology_model.py': '40cdaf0725c9ea17c6321da67ff725357da1e7b5495c5546310ad68afa5a2d8c', 'workflow_api/procurement_domain_projection.py': '697ae07c7ad5e8c6dc35dad270d30945fa7f82360b46503d1997dc787a7d8511', 'workflow_api/procurement_reference_preview.py': 'd061bf2c212de9028e744c3f0eaba69d8a8d0897483dac9f2ab8ad99701860cd', 'tests/test_procurement_reference_snapshot.py': '5c2fc39e0a912b969aedabbed308ee135f890172118411419c0c2d02f0f5af40', '.local/gap-evidence-20261123/subway-ontology-architecture-v1/ontology-architecture.json': 'e99551bbf593ab2a75259f6a595ae346a74c8b01e3bd63b21e7d8479bb8ce128'}
COMPLETION_DRIVER_AST_PINS = {'RemainingCompact': '3471f2e8e37842a2092fbdadd7e1816fc9fbd65b634495b0d0f67ce8777b3868', 'archive_pin': 'b9287cb822441e4fcbf1c8a5e4536735727ec28bbda3c3cc86185685a03166df', 'lookup': '608c785eb39ffccea0ff40300ee20a1dbd0d8c43362ed7605fe90ef17470861d', 'metadata': '1cfe95bf81602b94c454f110fe37a5aeef6adc84ea5ed00f8cf30cb1a608d1f5', 'read_documents': '9a1cbab1039e43b24aaa412e22da8f6883539b1cfcda4292602b079a79c1fc24', 'remaining_select': 'b17baed06d1b13ae701ea49ed63312e598b1052c3d84d25e507757300fff79d6', 'remaining_stage_disagreements': '0b31f1ec31f9a15522ab4ebb3503ac911b48a8055b2f4daaf904e1793ee1bd94', 'remaining_status': 'e8e8733c7399d25a9ca55f32fcf66da8305ab6180466f75ae2505def790eb6aa', 'sidecar': '8e99751a30b87d44b23a2edd4b6ead7805ed6e514468d34b5391f7299befeeaf', 'targets': 'd98bf7fe6fec158d8a8c283716baefd39f84b39b2e0146690ea429b589a372c9', 'typed': 'c93390da8e61f4e080394837dcf79d8c0063643409533b35f7b70e7f9d922c24'}
COMPLETION_ORACLE_AST_PINS = {'RemainingOracle.append': '5754de6c6de36a04283ebaceaf61e2f7f7015bb55504a6c56493c46ae6a71115', 'RemainingOracle.child': '05f9732663473fb2630b8acbffc4f5711c6487c6a5b0c5f13db0f2cc2c71cf60', 'RemainingOracle.descriptions': '49fc226c7edd695eb0aee5bc10dbe9d6ad5e58ace1b7c7a871518c472cce231c', 'RemainingOracle.fact': '148e07c77fca14deed550e46c8fd02a98b1c2283db2d63a34b79b1972793416c', 'RemainingOracle.graph_observation': '27db9567c26a078ddbc62573dc7fbffee3b1b3f378382661dfa03b85e4c7c1d5', 'RemainingOracle.graph_start': 'df0fabf7958bdb717d6d46d07dbf181812e18e8e1de2b4a50142030b461bf164', 'RemainingOracle.inventory': '8c01e4b918c1e2095af79bc21d0bf87b6db6e98178b006f4b7f4558056c6c9c0', 'RemainingOracle.physical': '185f9cc7abacee657a4b7392ac8dfd82f34295c70d145a8c89ff24d2614a7dda', 'RemainingOracle.position': 'ec4e959f94a928c45fd4a7306f1e7d5296a754027777f10089a8445788cf5cb6', 'RemainingOracle.prepare': '3e7135be76c80dddc01b7938764d4557f9f2686f4a28dbeee339456750b10cf4', 'RemainingOracle.select': '1b6d89605e9ad9fe642f434e7635e4849dfadb3832c5364a8db6e0bc81fbd3cb', 'compare_remaining': '69a96b2d72f21bbb357148939b4fb856f18e71e7d194c6f11afac76db36e6c06', 'independent_identity': '09dfadd90a4696f2fea2ed3f67c9832512c420066e4b66b13de786237958b2c4', 'oracle_stage_disagreements': 'a55f276967ed0e48e23e3ba2a0b9ac91e67f2d8ab69e924cf7507f0485870c62', 'request': 'af932fd7aec3f25c618b4c0598010110f301e14683ea53d1b19c8da42ef01cdf', 'run': 'a10b8cb632da128a49d666ee91b5ee6fb3fa51dcfd18e16f652945bb4570a100', 'remaining_witness_checks': 'fbbdd5938fb85609a0e741f2cef8bb32ee53ac9bae6c14c7ee3cdfb2203d1da0'}
COMPLETION_POLICY_VERSION = 'receipt_bound_completion_v1'
COMPOSED_LABEL = 'RECEIPT-BOUND COMPOSED ACCEPTANCE — NOT MONOLITHIC ACCEPTANCE'


def semantic_pins(path,names):
    tree=ast.parse(path.read_text());result={}
    for node in tree.body:
        if isinstance(node,(ast.ClassDef,ast.FunctionDef)):
            if node.name in names:result[node.name]=hashlib.sha256(ast.dump(node,include_attributes=False).encode()).hexdigest()
            if isinstance(node,ast.ClassDef):
                for child in node.body:
                    name=node.name+'.'+getattr(child,'name','')
                    if name in names:result[name]=hashlib.sha256(ast.dump(child,include_attributes=False).encode()).hexdigest()
    return result


def completion_binding(previous,budget):
    """Verify immutable prior evidence before any source read or composition."""
    budget.phase('completion_evidence_binding');budget.check(8_388_608,130)
    if type(previous) is not str or hashlib.sha256(previous.encode()).hexdigest()!=POPULATION_RECEIPT_SHA256:
        base.stop('COMPLETION_RECEIPT_STALE')
    record=json.loads(previous);actual=record['remaining_validation_attempt']
    if not actual.get('population_comparison_passed') or actual.get('reference_truth_sha256')!=HISTORICAL_TRUTH_DIGESTS:
        base.stop('COMPLETION_DIGEST_BINDING')
    expected_members={m:{'sha256':REMAINING_HASHES[m],'bytes':v[0],'documents':v[1]} for m,v in REMAINING_MEMBERS.items()}
    if actual.get('members')!=expected_members or set(actual.get('independently_verified_population_counts',{}))!=set(REMAINING_RELATIONS):
        base.stop('COMPLETION_SOURCE_BINDING')
    if actual['independently_verified_population_counts']!=actual.get('production_population_counts'):
        base.stop('COMPLETION_COUNT_BINDING')
    for path,pin in COMPLETION_FILE_PINS.items():
        if hashlib.sha256((ROOT/path).read_bytes()).hexdigest()!=pin:base.stop('COMPLETION_CODE_CONTRACT_BINDING')
    if semantic_pins(ROOT/'scripts/validate_subway_procurement_domain.py',COMPLETION_DRIVER_AST_PINS)!=COMPLETION_DRIVER_AST_PINS:
        base.stop('COMPLETION_MATCHING_BINDING')
    if semantic_pins(ROOT/'tests/test_procurement_domain_projection.py',COMPLETION_ORACLE_AST_PINS)!=COMPLETION_ORACLE_AST_PINS:
        base.stop('COMPLETION_ORACLE_BINDING')
    versions={'policy':COMPLETION_POLICY_VERSION,'catalog':domain.VERSION,'reference':helper.VERSION,
        'snapshot_reference':helper.SNAPSHOT_VERSION,'identity':'typed-parent-v1',
        'schema':'technical-domain-v1','transform':'finance_v2_domain_v1',
        'manifest':dict(domain.MANIFEST_VERSIONS),'selection':'complete_remaining_paths_v1',
        'mapping_sha256':helper.MAPPING_SHA256,'architecture_sha256':helper.ARCHITECTURE_SHA256}
    if versions!=COMPLETION_EXPECTED_VERSIONS:base.stop('COMPLETION_VERSION_BINDING')
    if fingerprint({'relations':REMAINING_RELATIONS,'context':REMAINING_CONTEXT,'kinds':REMAINING_KINDS,'groups':{k:sorted(v) for k,v in REMAINING_GROUPS.items()}})!=COMPLETION_SCOPE_SHA256:base.stop('COMPLETION_SCOPE_BINDING')
    if base.ARCHIVE_SHA!='a19fb9122f535047d2ac9b37e184297293d5ab0486c427e37620bcb19c6b38e6' or base.MAX_BYTES!=64_000_000 or base.DEADLINE_SECONDS!=45 or base.MAX_DOCUMENTS!=50000:
        base.stop('COMPLETION_VERSION_LIMIT_BINDING')
    # Historical inner receipts are also recoverable byte-for-byte, not reissued.
    previous_inner=record['previous_successful_and_deadline_blocked_receipts_utf8']
    if hashlib.sha256(previous_inner.encode()).hexdigest()!=record['previous_successful_and_deadline_blocked_receipts_sha256']:
        base.stop('COMPLETION_HISTORY_BINDING')
    budget.check(category=131)
    return {'policy_version':COMPLETION_POLICY_VERSION,'population_receipt_sha256':POPULATION_RECEIPT_SHA256,
        'historical_truth_digests':dict(HISTORICAL_TRUTH_DIGESTS),'historical_counts':actual['independently_verified_population_counts'],
        'members':expected_members,'versions':versions,'implementation_contract_pins_sha256':fingerprint(COMPLETION_FILE_PINS),
        'driver_semantics_sha256':fingerprint(COMPLETION_DRIVER_AST_PINS),'oracle_semantics_sha256':fingerprint(COMPLETION_ORACLE_AST_PINS)}

COMPLETION_EXPECTED_VERSIONS = {'policy': 'receipt_bound_completion_v1', 'catalog': 'subway.procurement-approval.reference.v3', 'reference': 'subway.procurement-approval.reference.v1', 'snapshot_reference': 'subway.procurement-approval.reference.v2', 'identity': 'typed-parent-v1', 'schema': 'technical-domain-v1', 'transform': 'finance_v2_domain_v1', 'manifest': {'selection_rule_version': 'complete_local_pr_v1', 'extractor_version': 'finance_v2_domain_v1', 'oracle_version': 'independent_domain_v1'}, 'selection': 'complete_remaining_paths_v1', 'mapping_sha256': 'df730690d46a86f63e7a121d42506791d835b710b458bec4956aa5f7ae131a2f', 'architecture_sha256': 'e99551bbf593ab2a75259f6a595ae346a74c8b01e3bd63b21e7d8479bb8ce128'}
COMPLETION_SCOPE_SHA256 = '41ed3883cef05f27d53bffdfd339c147d26eaaa08cae0800abd80d431e01f8eb'
COMPLETION_FILE_PINS['.local/gap-evidence-20261123/consolidated-business-mapping-v1/consolidated-mapping.json'] = 'df730690d46a86f63e7a121d42506791d835b710b458bec4956aa5f7ae131a2f'
