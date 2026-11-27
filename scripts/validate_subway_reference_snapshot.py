"""Unwired P1-B offline validator: compact ownership, private values, bounded phases."""
from array import array
from collections import Counter
from copy import deepcopy
import gc
import hashlib
import json
from pathlib import Path
import resource
import struct
import sys
import time
import tracemalloc
import weakref
import zipfile

from bson import BSON

from workflow_api import procurement_reference_preview as helper
from workflow_api.data_relationships import fingerprint
from workflow_api.service import ApiFailure
ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / '.local/gap-evidence-20261123/finance-prod-v2.zip'
REPORT = ROOT / '.local/gap-evidence-20261123/subway-p1b-validation-v1/VALIDATION-REPORT.json'
ARCHIVE_SHA = 'a19fb9122f535047d2ac9b37e184297293d5ab0486c427e37620bcb19c6b38e6'
MEMBERS = {
    'purchaseorders': (14888692, 'cb3843594270f3ac69f95c8ea27cbd01b52f8ed93abe14542b183e77b58456f1'),
    'grns': (4149710, '8e335480af3a1c32387a659982c1031717c5c2390e9addc2272316fe1a592724'),
    'approvals': (32769510, '824c9cf791fddd5f7740b36509fc824466ae265bca3a434f35f9b19a0d92a9bb'),
    'stages': (7910464, 'ee6b737e3a02eccf9f3d8dbb68caf133bd0a48d171b8b8ba9ed990d2d1aa8da4'),
}
MAX_BYTES = 64_000_000
MAX_DOCUMENTS = 50_000
MAX_DOCUMENT_BYTES = 16 * 1024 * 1024
DEADLINE_SECONDS = 45
KINDS = ('PurchaseOrder', 'GoodsReceipt', 'ApprovalCycle', 'ApprovalStage', 'POLine', 'ReceiptLine')
RELATIONS = ('REL0064', 'REL0066', 'REL0069', 'REL0149', 'REL0157', 'REL0160', 'REL0164')


class Blocked(Exception):
    """Constant codes and numeric diagnostics only; never retain source objects."""
    def __init__(self, code, diagnostics=None):
        super().__init__(code)
        self.code = code
        self.diagnostics = diagnostics or {}


def stop(code):
    raise Blocked(code)


class Budget:
    """One deadline/tracing lifetime; phase peak resets never clear live traces.

    Accounted bytes include actual tracing overhead and a 1 MiB scratch floor.
    Growth/decode reservations are conservative admission upper envelopes, not RSS.
    CPython/PyMongo default decoding allocates Python values through traced APIs;
    four encoded-buffer lengths plus 64 KiB additionally reserve native work.
    The 64x encoded-size decode envelope also admits dictionaries/strings/lists.
    Unsupported interpreters/custom codecs are not admitted by this driver.
    """
    def __init__(self):
        if sys.implementation.name != 'cpython' or tracemalloc.is_tracing():
            stop('ACCOUNTING_UNCERTAIN')
        self.deadline = time.monotonic() + DEADLINE_SECONDS
        self.started = time.monotonic()
        self.phases = {}
        self.passes = {}
        self.name = 'initialization'
        self.owned = self.entry_counts = None
        self.external = 0
        self.global_traced_peak = 0
        self.closed = False
        tracemalloc.start(1)
        self.phase(self.name)

    def phase(self, name):
        if self.phases:
            self.check()
        self.name = name
        self.phases.setdefault(name, {'traced_peak_bytes': 0, 'tracing_overhead_peak_bytes': 0,
            'owned_peak_bytes': 0, 'reservation_peak_bytes': 0, 'accounted_peak_bytes': 0,
            'rss_high_water_bytes': 0, 'entries': {}})
        # Only reset the phase watermark. All allocations remain traced and the
        # monotonic whole-run peak is retained in global_traced_peak.
        tracemalloc.reset_peak()
        self.check()

    def check(self, reserve=0, category=0):
        if self.closed:
            stop('ACCOUNTING_UNCERTAIN')
        current, peak = tracemalloc.get_traced_memory()
        overhead = tracemalloc.get_tracemalloc_memory()
        owned, counts = self.owned() if self.owned else (0, {})
        scratch = 1_048_576
        accounted = max(current + reserve, peak + self.external, owned + reserve) + overhead + scratch
        self.global_traced_peak = max(self.global_traced_peak, peak)
        p = self.phases[self.name]
        for key, value in [('traced_peak_bytes', peak), ('tracing_overhead_peak_bytes', overhead),
                           ('owned_peak_bytes', owned), ('reservation_peak_bytes', reserve),
                           ('accounted_peak_bytes', accounted)]:
            p[key] = max(p[key], value)
        p['entries'] = counts
        p['rss_high_water_bytes'] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024
        if accounted > MAX_BYTES or time.monotonic() > self.deadline:
            code = 'OFFLINE_INDEX_LIMIT' if accounted > MAX_BYTES else 'OFFLINE_DEADLINE'
            raise Blocked(code, {'phase': self.name, 'category': category,
                'accounted_bytes': accounted, 'cap_bytes': MAX_BYTES, 'traced_peak_bytes': peak,
                'tracing_overhead_bytes': overhead, 'owned_bytes': owned, 'reservation_bytes': reserve,
                'elapsed_milliseconds': int((time.monotonic() - self.started) * 1000)})
        return accounted

    def begin_pass(self, name):
        if name in self.passes or name not in {'production', 'oracle'}:
            stop('EXTRA_SCAN_DENIED')
        self.passes[name] = {'documents': 0, 'expanded_bytes': 0}

    def document(self, name, size):
        values = self.passes[name]
        values['documents'] += 1; values['expanded_bytes'] += size
        if values['documents'] > MAX_DOCUMENTS or values['expanded_bytes'] > MAX_BYTES:
            stop('OFFLINE_INPUT_LIMIT')

    def summary(self):
        self.check()
        return {'cap_bytes': MAX_BYTES, 'phases': deepcopy(self.phases), 'passes': deepcopy(self.passes),
                'cumulative_expanded_bytes': sum(x['expanded_bytes'] for x in self.passes.values()),
                'whole_run_traced_peak_bytes': self.global_traced_peak,
                'whole_run_accounted_peak_bytes': max(p['accounted_peak_bytes'] for p in self.phases.values()),
                'elapsed_seconds': round(time.monotonic() - self.started, 3),
                'scope': 'incremental validation allocations plus conservative reservations; not process RSS'}

    def close(self):
        if not self.closed:
            tracemalloc.stop(); self.closed = True


class Compact:
    """One lossless key pool, packed occurrences and duplicate-preserving heads."""
    def __init__(self):
        self.pool, self.pool_ids, self.heads = [], {}, {}
        self.key_bytes = self.head_key_bytes = 0
        # k=kind, v=native pool ID, o=original doc ordinal, s=scalar state/key,
        # a/b=child/ref range, n=next duplicate physical top-level occurrence.
        # Construct explicitly: single-character names, no schema-driven fields.
        self.cols = {k: array('i') for k in ('k','v','o','s','a','b','n')}
        self.children = {k: array('i') for k in ('p','v','s','i')}
        self.forward = {k: array('i') for k in ('p','v','i')}
        if array('i').itemsize != 4:
            stop('ACCOUNTING_UNCERTAIN')

    def inventory(self):
        tables = (self.cols, self.children, self.forward)
        size = sum(sys.getsizeof(a) for t in tables for a in t.values())
        size += sum(sys.getsizeof(t) for t in tables)
        size += sys.getsizeof(self.pool) + sys.getsizeof(self.pool_ids) + sys.getsizeof(self.heads)
        size += self.key_bytes + self.head_key_bytes
        return size, {'top_records': len(self.cols['k']), 'child_occurrences': len(self.children['p']),
                      'stage_reference_occurrences': len(self.forward['p']), 'native_values': len(self.pool),
                      'lookup_heads': len(self.heads)}

    def growth_reserve(self):
        # Admit replacement hash tables and array reallocations before mutation.
        return sys.getsizeof(self.pool_ids) + sys.getsizeof(self.heads) + sum(
            sys.getsizeof(a) for t in (self.cols,self.children,self.forward) for a in t.values()) + 65_536

    def intern(self, value):
        if type(value) not in (int, str) or type(value) is str and (not value or len(value.encode()) > 16000) or type(value) is int and len(str(value)) > 160:
            stop('IDENTITY_UNSUPPORTED')
        key = (type(value), value)
        found = self.pool_ids.get(key)
        if found is not None:
            return found
        i = len(self.pool)
        if i >= 2_147_483_647:
            stop('INTERNAL_INDEX_OVERFLOW')
        self.pool.append(key); self.pool_ids[key] = i
        self.key_bytes += sys.getsizeof(key) + sys.getsizeof(value) + sys.getsizeof(i)
        return i

    def matches(self, kind, value_id):
        if value_id < 0:
            return
        i = self.heads.get((kind, value_id), -1)
        while i >= 0:
            yield i
            i = self.cols['n'][i]

    def add(self, kind, doc, ordinal):
        def field(name, typ):
            value = doc.get(name)
            if type(value) is not typ:
                stop('SCHEMA_INCOMPATIBLE')
            return value
        key = self.intern(field('_id', int)); i = len(self.cols['k'])
        if i >= 2_147_483_647 or ordinal >= 2_147_483_647:
            stop('INTERNAL_INDEX_OVERFLOW')
        value = -1
        if kind == 0:
            if 'approvalId' not in doc: value = -1
            elif doc['approvalId'] is None: value = -2
            elif type(doc['approvalId']) is int: value = self.intern(doc['approvalId'])
            else: stop('SCHEMA_INCOMPATIBLE')
        elif kind in (1,3):
            value = self.intern(field('purchaseOrderId' if kind == 1 else 'approvalId', int))
        start = len(self.forward['p']) if kind == 2 else len(self.children['p'])
        items = field('items' if kind == 0 else 'receivedItems' if kind == 1 else 'stages', list) if kind != 3 else []
        if len(items) >= 2_147_483_647:
            stop('INTERNAL_INDEX_OVERFLOW')
        for index, child in enumerate(items):
            if kind == 2:
                if type(child) is not int: stop('SCHEMA_INCOMPATIBLE')
                for col, val in zip(('p','v','i'), (i,self.intern(child),index)):
                    self.forward[col].append(val)
            else:
                if type(child) is not dict or type(child.get('_id')) is not str or kind == 1 and type(child.get('poItemId')) is not str:
                    stop('SCHEMA_INCOMPATIBLE')
                for col, val in zip(('p','v','s','i'), (i,self.intern(child['_id']), self.intern(child['poItemId']) if kind == 1 else -1,index)):
                    self.children[col].append(val)
        head_key = (kind,key); previous = self.heads.get(head_key,-1)
        if previous == -1: self.head_key_bytes += sys.getsizeof(head_key) + sys.getsizeof(i)
        self.heads[head_key] = i
        for col, val in zip(('k','v','o','s','a','b','n'), (kind,key,ordinal,value,start,len(items),previous)):
            self.cols[col].append(val)


def scan(budget):
    """Exactly one pinned production pass; full decoded payload lives one iteration."""
    budget.phase('archive_pin')
    digest = hashlib.sha256()
    with ARCHIVE.open('rb') as stream:
        while True:
            budget.check(2_097_152,1)
            chunk = stream.read(1_048_576)
            if not chunk: break
            digest.update(chunk)
        del chunk
    if digest.hexdigest() != ARCHIVE_SHA: stop('ARCHIVE_PIN_MISMATCH')
    budget.phase('compact_decode'); budget.begin_pass('production')
    compact = Compact(); budget.owned = compact.inventory
    manifests = {}
    with zipfile.ZipFile(ARCHIVE) as archive:
        names = archive.namelist()
        if len(set(names)) != len(names): stop('ARCHIVE_DUPLICATE_MEMBER')
        for kind, (member, (expected_size,expected_hash)) in enumerate(MEMBERS.items()):
            name = 'finance-prod-v2/' + member + '.bson'
            if names.count(name) != 1 or archive.getinfo(name).file_size != expected_size:
                stop('MEMBER_PIN_MISMATCH')
            digest = hashlib.sha256(); total = ordinal = 0
            with archive.open(name) as stream:
                while header := stream.read(4):
                    if len(header) != 4: stop('BSON_INVALID')
                    size = struct.unpack('<i',header)[0]
                    if not 5 <= size <= MAX_DOCUMENT_BYTES: stop('BSON_DOCUMENT_LIMIT')
                    budget.document('production',size)
                    reserve = size * 64 + 1_048_576 + compact.growth_reserve()
                    budget.check(reserve,2)
                    budget.external = size * 4 + 65_536
                    raw = header + stream.read(size-4)
                    if len(raw) != size: stop('BSON_INVALID')
                    digest.update(raw); total += size; ordinal += 1
                    try: doc = BSON(raw).decode()
                    except Exception: stop('BSON_INVALID')
                    compact.add(kind,doc,ordinal)
                    budget.check(compact.growth_reserve(),3)
                    del doc,raw
                    budget.external = 0
            if total != expected_size or digest.hexdigest() != expected_hash: stop('MEMBER_PIN_MISMATCH')
            manifests[member] = {'sha256':digest.hexdigest(),'bytes':total,'documents':ordinal}
    budget.check()
    return compact,manifests


def components(c, budget):
    budget.phase('component_selection')
    n = len(c.cols['k']); budget.check(128*n + c.growth_reserve(),4)
    parent=array('i',range(n)); rank=bytearray(n)
    heads=array('i',[-1])*n; next_member=array('i',[-1])*n
    sizes=array('i',[0])*n; descriptors=array('i',[0])*n
    counts=[array('i',[0])*n for _ in range(6)]
    masks=bytearray(n)
    def inventory():
        b,entries=c.inventory()
        return b+sum(sys.getsizeof(x) for x in (parent,rank,heads,next_member,sizes,descriptors,masks,*counts)),entries
    budget.owned=inventory
    def find(i):
        while parent[i]!=i:
            parent[i]=parent[parent[i]];i=parent[i]
        return i
    def union(a,b):
        a,b=find(a),find(b)
        if a==b:return
        if rank[a]<rank[b]:a,b=b,a
        parent[b]=a
        if rank[a]==rank[b]:rank[a]+=1
    for i,k in enumerate(c.cols['k']):
        if i%256==0:budget.check(category=5)
        if k==2:
            for j in range(c.cols['a'][i],c.cols['a'][i]+c.cols['b'][i]):
                for target in c.matches(3,c.forward['v'][j]):union(i,target)
        else:
            for target in c.matches(0 if k==1 else 2,c.cols['s'][i]):union(i,target)
    for i,k in enumerate(c.cols['k']):
        root=find(i);next_member[i]=heads[root];heads[root]=i
        child=c.cols['b'][i] if k in (0,1) else 0
        sizes[root]+=1+child;counts[k][root]+=1
        if k in (0,1): counts[4+k][root]+=child
        descriptors[root]+= (1+child if k==0 else 1+2*child if k==1 else c.cols['b'][i] if k==2 else 1)
        if k in (0,1) and child:masks[root]|=1<<(4+k)
        if k==2:
            if any(next(c.matches(3,c.forward['v'][j]),None) is not None for j in range(c.cols['a'][i],c.cols['a'][i]+c.cols['b'][i])):masks[root]|=8
        elif next(c.matches(0 if k==1 else 2,c.cols['s'][i]),None) is not None:
            masks[root]|=1<<({0:0,1:1,3:2}[k])
    excluded=Counter();eligible=[]
    for root in range(n):
        if heads[root]<0:continue
        if sizes[root]>25 or descriptors[root]>50:excluded['component_bound']+=1;continue
        if counts[0][root]!=1 or any(x[root]==0 for x in counts):excluded['component_shape']+=1;continue
        members=[];i=heads[root]
        while i>=0:members.append(i);i=next_member[i]
        po=next(i for i in members if c.cols['k'][i]==0)
        for i in members:
            if c.cols['k'][i]!=1:continue
            ps=list(c.matches(0,c.cols['s'][i]))
            if len(ps)!=1:continue
            keys={c.children['v'][j] for j in range(c.cols['a'][ps[0]],c.cols['a'][ps[0]]+c.cols['b'][ps[0]])}
            if any(c.children['s'][j] in keys for j in range(c.cols['a'][i],c.cols['a'][i]+c.cols['b'][i])):masks[root]|=64
        if masks[root]!=127:excluded['predicate_coverage']+=1;continue
        key=c.pool[c.cols['v'][po]][1]
        eligible.append((sizes[root],descriptors[root],('integer',str(key)),root))
    budget.check(c.growth_reserve(),6)
    # Only small ranking summaries retained; member lists are built one at a time.
    eligible.sort()
    return eligible,excluded,heads,next_member


def build_slice(c, members, manifests, metadata):
    """Materialize <=25 physical occurrences, never a second source-wide graph."""
    nodes=[];lookup={};pending=[]
    # Local nodes retain raw native values privately, scoped by physical parent.
    for i in sorted(members,key=lambda x:(c.cols['k'][x],c.cols['o'][x])):
        k=c.cols['k'][i];nid=len(nodes);lookup[i]=nid
        nodes.append((KINDS[k],c.pool[c.cols['v'][i]][1],None,None,c.cols['o'][i]))
        if k in (0,1):
            for j in range(c.cols['a'][i],c.cols['a'][i]+c.cols['b'][i]):
                local=len(nodes);nodes.append((KINDS[4+k],c.pool[c.children['v'][j]][1],nid,c.children['i'][j],c.cols['o'][i]))
                pending.append(('REL0157' if k==0 else 'REL0160',nid,local,'observed',c.children['i'][j]))
    for i in members:
        k=c.cols['k'][i];nid=lookup[i];s=c.cols['s'][i]
        if k in (0,1,3):
            pending.append(({0:'REL0064',1:'REL0066',3:'REL0069'}[k],nid,
                None if s<0 else (KINDS[0 if k==1 else 2],c.pool[s][1],None),
                'missing' if s==-1 else 'null' if s==-2 else 'observed',None))
        elif k==2:
            for j in range(c.cols['a'][i],c.cols['a'][i]+c.cols['b'][i]):
                pending.append(('REL0149',nid,('ApprovalStage',c.pool[c.forward['v'][j]][1],None),'observed',c.forward['i'][j]))
        if k==1:
            parents=list(c.matches(0,s))
            if len(parents)!=1:stop('PARENT_SCOPE_UNSUPPORTED')
            for local,node in enumerate(nodes):
                if node[0]=='ReceiptLine' and node[2]==nid:
                    original=c.cols['a'][i]+node[3]
                    pending.append(('REL0164',local,('POLine',c.pool[c.children['s'][original]][1],lookup[parents[0]]),'observed',None))
    selection=fingerprint({'nodes':nodes,'selectors':sorted(pending,key=fingerprint)})
    manifest={'archive_sha256':ARCHIVE_SHA,'members':manifests,'selection_rule_version':'minimal_complete_po_v1',
        'selection_digest':selection,'extractor_version':'finance_v2_projection_v1','oracle_version':'independent_reference_v1',
        'relation_counts':{r:sum(x[0]==r for x in pending) for r in RELATIONS}}
    source={'customer_id':'subway','workspace_id':'client-subway','owner_id':'subway-client',
        'connection_id':'offline-finance-v2-artifact','source_instance_id':'finance_v2',
        'snapshot_id':'sha256:'+ARCHIVE_SHA,'schema_version':'technical-whitelist-v1',
        'transform_version':'finance_v2_projection_v1','identity_version':'typed-parent-v1',
        'snapshot_sha256':ARCHIVE_SHA,'projection_sha256':'0'*64}
    member_of={'PurchaseOrder':'purchaseorders','POLine':'purchaseorders','GoodsReceipt':'grns',
        'ReceiptLine':'grns','ApprovalCycle':'approvals','ApprovalStage':'stages'}
    records=[];ids={}
    for i,(kind,key,parent,index,ordinal) in enumerate(nodes):
        member=member_of[kind]
        record={'source':'finance','concept_id':kind,'native_key':typed(key),'parent':ids.get(parent),
            'path':helper._BINDINGS[kind][2],'index':index,'provenance':{'artifact_sha256':ARCHIVE_SHA,
                'member':member,'member_sha256':manifests[member]['sha256'],'document_ordinal':ordinal}}
        ids[i]=helper.record_identity(source,record);records.append(record)
    relationships=[]
    paths={'REL0064':'approvalId','REL0066':'purchaseOrderId','REL0069':'approvalId','REL0149':'stages[]',
           'REL0157':'items[]','REL0160':'receivedItems[]','REL0164':'poItemId'}
    for rel,subject,target,state,index in pending:
        if type(target) is int:
            kind,key,parent,_,_=nodes[target];selector={'source':'finance','concept_id':kind,'native_key':typed(key),'parent':ids.get(parent)}
        elif target is None:selector=None
        else:
            kind,key,parent=target;selector={'source':'finance','concept_id':kind,'native_key':typed(key),'parent':ids.get(parent)}
        matches=[] if selector is None else [r for r in records if r['concept_id']==selector['concept_id'] and r['native_key']==selector['native_key'] and (selector['parent'] is None or r['parent']==selector['parent'])]
        tier=helper._DEFINITIONS[rel][3]
        relationships.append({'REL_id':rel,'subject_ref':ids[subject],'target':selector,'definition_evidence_tier':tier,
            'definition_validation_extent':metadata[rel],'instance_evidence_tier':tier,
            'definition_evidence_refs':[helper._DEFINITIONS[rel][4]],'instance_validation_basis':'offline_snapshot_reference_check',
            'assertion_scope':'selected_snapshot_slice','instance_validation_extent':{'archive_sha256':ARCHIVE_SHA,
                'selection_digest':selection,'scope':'selected_snapshot_slice','matched_count':len(matches)},
            'provenance':{**records[subject]['provenance'],'selector_path':paths[rel],'occurrence_index':index,'selector_state':state}})
    sidecar={'version':helper.SNAPSHOT_VERSION,'origin':'offline_snapshot_slice','mapping_sha256':helper.MAPPING_SHA256,
        'architecture_sha256':helper.ARCHITECTURE_SHA256,'sources':{'finance':source},'records':records,
        'relationships':relationships,'snapshot_manifest':manifest}
    seal(sidecar)
    return sidecar


def select(c,manifests,budget):
    eligible,excluded,heads,next_member=components(c,budget)
    metadata=definitions()
    for _,_,_,root in eligible:
        budget.check(4_194_304,7)
        members=[];i=heads[root]
        while i>=0:members.append(i);i=next_member[i]
        sidecar=build_slice(c,members,manifests,metadata)
        if helper._json_size(sidecar)>helper.MAX_INPUT_BYTES:
            excluded['sidecar_byte_bound']+=1;continue
        result={'eligible_components':len(eligible),'excluded_components':dict(excluded),
            'selected_records':len(sidecar['records']),'selected_descriptors':len(sidecar['relationships'])}
        budget.owned=None  # Caller must now release c before a phase transition.
        return sidecar,result
    stop('NO_BOUNDED_CLOSURE')
def typed(value):
    if type(value) is int:
        return {'type': 'integer', 'value': str(value)}
    if type(value) is str and value:
        return {'type': 'string', 'value': value}
    stop('IDENTITY_UNSUPPORTED')


def definitions():
    path = ROOT / 'tests/fixtures/procurement-reference-preview-v1.json'
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != 'b19dfb5d413c92c74afb3e8c5c51057a227b981b90b77de1f96eb954043fd223':
        stop('DEFINITION_PIN_MISMATCH')
    result = {r['REL_id']: r['definition_validation_extent'] for r in json.loads(raw)['relationships']}
    if set(result) != set(RELATIONS) or any(fingerprint(result[k]) != helper._DEFINITION_HASHES[k] for k in result):
        stop('DEFINITION_PIN_MISMATCH')
    return result


def seal(sidecar):
    """Canonical private content seal; this is NOT the raw archive hash."""
    source = sidecar['sources']['finance']
    source['projection_sha256'] = fingerprint({k: sorted(sidecar[k], key=fingerprint) for k in ('records', 'relationships')})
    sidecar['integrity_sha256'] = fingerprint({k: v for k, v in sidecar.items() if k != 'integrity_sha256'})
    return sidecar


def test_authority(sidecar):
    """Synthetic trusted callbacks only: no per-person IAM or live ownership claim."""
    auth = {'subject': {'workspace_id': 'client-subway', 'subject_id': 'subway-client'},
            'roles': ['viewer'], 'permissions': ['tools.read'], 'scopes': ['workspace:read'], 'decision': 'allow'}
    owned = deepcopy(sidecar['sources']['finance'])
    def resolve(workspace, subject):
        return deepcopy(auth) if (workspace, subject) == ('client-subway', 'subway-client') else None
    def access(current, connection):
        return deepcopy(owned) if current == auth and connection == owned['connection_id'] else None
    return auth, resolve, access


def request(sidecar, root=None, depth=2, structural=True):
    source = sidecar['sources']['finance']
    root = root or next(helper.record_identity(source, r) for r in sidecar['records'] if r['concept_id'] == 'PurchaseOrder')
    return {'root_record_ref': root, 'selected_REL_ids': sorted(RELATIONS), 'include_structural': structural,
            'max_depth': depth, 'max_records': 25}




def validate(budget):
    c,manifests=scan(budget)
    weak=weakref.ref(c)
    sidecar,selection=select(c,manifests,budget)
    del c;gc.collect()
    if weak() is not None:stop('PHASE_OWNERSHIP_FAILED')
    budget.phase('helper')
    budget.check(8_388_608,8)
    auth,resolve,access=test_authority(sidecar)
    result=helper.preview(auth,resolve,access,sidecar,request(sidecar))
    budget.check()
    return sidecar,result,{'members':manifests,'selection':selection,'bulk_index_released':True,
        'actual_helper_edges':dict(Counter(e['REL_id'] for e in result['verified_edges']+result['structural_edges'])),
        'actual_helper_issues':dict(Counter(i['code'] for i in result['reference_issues']))}


def install_io_guard():
    def audit(event,args):
        if event in {'sqlite3.connect','socket.connect','socket.bind','subprocess.Popen','os.system'}:stop('FORBIDDEN_IO')
        if event=='open':
            mode,flags=args[1],args[2]
            writing=isinstance(mode,str) and any(c in mode for c in 'wax+') or isinstance(flags,int) and flags&0x643
            if writing and (not isinstance(args[0],(str,bytes)) or Path(args[0]).resolve()!=REPORT):stop('FORBIDDEN_WRITE')
    sys.addaudithook(audit)


def main():
    # Acceptance orchestration (and the sole oracle) belongs in the approved test
    # module. A direct CLI cannot accidentally start a second unverified source run.
    print(json.dumps({'status':'blocked','code':'USE_APPROVED_ACCEPTANCE_ORCHESTRATOR'}))
    return 1


if __name__=='__main__':raise SystemExit(main())
