"""Explicit offline full BSON validation; no registration, restore or raw persistence.

Archive framing and BSON decoding reuse existing project dependencies. Production
matching uses existing Procurement occurrence projections and source-local keys.
The independent projector/matcher is injected by the synthetic/operator harness.
"""
from collections import Counter,defaultdict
from copy import deepcopy
from datetime import datetime
import gc,hashlib,importlib.util,json,math,os,struct,sys,tarfile,time,zipfile
from pathlib import Path,PurePosixPath
from bson import BSON,ObjectId,Int64
from scripts import validate_subway_sales_observations as guard
from workflow_api import procurement_domain_projection as domain
from workflow_api import procurement_reference_preview as preview
from workflow_api.data_relationships import fingerprint

VERSION='subway.static-bson-populations.v1'
PART_DOCUMENTS=1024
PART_BYTES=4_194_304
SENSITIVE={'clientsecrets','tokens','apilogs','auditlogs','mails','users','userprofiles','sessions','refreshtokens','passwordresets','otps','logins'}
DOMAIN_MEMBERS={'purchaseorders','purchaserequests','budgetreservations','allocationmovements','grns','approvals','stages'}
STATES=('observed','missing','null','unresolved','error','withheld')
ABSENT=object()

def need(value,code):
    if not value:raise guard.limits.Blocked(code)

def digest(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def native(value):
    if type(value) is int:return b'i'+str(value).encode()
    if type(value) is Int64:return b'l'+str(value).encode()
    if type(value) is str:return b's'+value.encode()
    if type(value) is ObjectId:return b'o'+value.binary
    return None

def private_field(field):
    name=field['field'].lower();role=field.get('role','').lower()
    return any(s in role for s in ('personal','free-text','person name')) or any(s in name for s in ('password','secret','token','email','phone','contact','comment','remark','description','attachment','binary','body','address','creatorname','vendorname','storename','username')) or name in ('name','firstname','lastname','customername')

def profile(scope,index,mapping):
    a=scope['artifacts'][index];generation={8:'finance_v2',9:'historical_central',10:'historical_finance'}[index]
    collections={s['collection'].split('.')[-1]:s for s in a.get('collections',a.get('mapped_collections',[]))}
    fields=defaultdict(dict)
    for f in scope['mapped_field_inventory']:
        if f['source_id'].startswith((generation+'.','nested:'+generation+'.')):fields[f['source_id']][f['field']]=f
    tiers={x['relationship_id']:tier for table,tier in [('Verified reference links','verified_reference'),('Supported derivations','supported_derivation'),('Candidate relationships','candidate'),('Withheld assertions','withheld')] for x in mapping[table]}
    rels=[{**x,'evidence_tier':tiers.get(x['relationship_id'],'unresolved')} for x in scope['relationship_inventory'] if x['source_binding'].startswith((generation+'.','nested:'+generation+'.'))]
    return {'version':VERSION,'artifact_index':index,'generation':generation,'archive_sha256':a['expected_sha256'],'path':a['path'],'collections':collections,'fields':dict(fields),'relationships':rels,'scope_sha256':guard.STATIC_SCOPE_SHA,'mapping_sha256':scope['mapping_sha256']}

def member_policy(name,p):
    path=PurePosixPath(name);need(not path.is_absolute() and '..' not in path.parts and '\\' not in name and '\x00' not in name,'BSON_ARCHIVE_MEMBER_PATH')
    if name.endswith('/') :return None,'structural'
    if not name.endswith('.bson'):return None,'structural' if name.endswith('.metadata.json') else 'unresolved_count_only'
    collection=path.name[:-5]
    expected_parent={'finance_v2':'finance-prod-v2','historical_central':'central','historical_finance':'finance'}[p['generation']]
    if path.parent.name!=expected_parent:return collection,'unresolved_count_only'
    if collection in SENSITIVE or collection.endswith(('logs','sessions','tokens')):return collection,'sensitive_withheld'
    return collection,'business_supported' if collection in p['collections'] else 'unresolved_count_only'

class Index:
    """One private source-native multiset; no raw document/selector persistence."""
    def __init__(self):self.tables={};self.bytes=sys.getsizeof(self.tables);self.signatures={};self.authentication_jobs=[];self.authentication_bytes=0
    def add(self,binding,key):
        if key is None:return
        table=self.tables.setdefault(binding,{})
        before=sys.getsizeof(table);old=table.get(key,0);table[key]=old+1
        self.bytes+=sys.getsizeof(table)-before+(sys.getsizeof(key)+32 if not old else 0)
    def lookup(self,binding,key):return self.tables.get(binding,{}).get(key,0)
    def inventory(self):return self.bytes+self.authentication_bytes+sys.getsizeof(self.tables)+sum(sys.getsizeof(k)+128 for k in self.tables)+sum(sys.getsizeof(v) for v in getattr(self,'oracle_sorted',{}).values()),{'native_keys':sum(len(v) for v in self.tables.values())}
    def multiset(self,retained_bytes=0):
        def ownership():
            size,counts=self.inventory();return size+retained_bytes,counts
        budget=guard.limits.Budget();budget.external=ownership()[0];budget.owned=ownership;cpu=time.process_time()
        try:
            budget.phase('native_index_authentication')
            result={}
            for binding,table in self.tables.items():
                total=0;count=0
                for i,(key,n) in enumerate(table.items()):
                    if i%1024==0:budget.check(2_097_152)
                    total=(total+int.from_bytes(hashlib.sha256(key).digest(),'big')*n)%(1<<256);count+=n
                result[binding]={'occurrences':count,'sum_sha256_mod_2_256':format(total,'064x')}
            entry=budget.summary();self.authentication_jobs.append(entry);self.authentication_bytes+=guard._owned_summary_bytes(entry)
            return result
        except Exception as exc:guard.worksheet_failure_state(budget,exc,cpu);raise
        finally:budget.close()

def top_binding(p,member):return p['generation']+'.'+member

def node_binding(p,node):
    kind=node[0]
    return domain.BINDINGS[kind][0].replace('finance_v2',p['generation'])

def node_key(node):
    key=native(node[1])
    if node[2] is None:return key
    parent=node_key(node[2]);return None if key is None or parent is None else struct.pack('>I',len(parent))+parent+key

def production_domain(p,member,doc,ordinal):
    if p['generation']!='finance_v2' or member not in DOMAIN_MEMBERS:return [],[]
    return domain.project_reference_records(member,doc,ordinal)

def walk(doc):
    def visit(value,path,positions,depth):
        need(depth<=64,'BSON_NESTING_LIMIT')
        yield path,positions,value
        if type(value) is dict:
            for k,v in value.items():yield from visit(v,(path+'.' if path else '')+k,positions,depth+1)
        elif type(value) is list:
            for i,v in enumerate(value):yield from visit(v,path+'[]',positions+(i,),depth+1)
    yield from visit(doc,'',(),0)

def classify(value,field):
    if value is ABSENT:return 'missing',None
    if field and private_field(field) or isinstance(value,(bytes,bytearray)):return 'withheld',None
    if value is None:return 'null',None
    if type(value) is float and not math.isfinite(value):return 'error',None
    if not field:return 'unresolved',None
    if isinstance(value,(dict,list)):return 'observed',None
    # Permitted source attributes are fingerprinted privately, never exported.
    return 'observed',hashlib.sha256(BSON.encode({'v':value})).hexdigest()

def generic_refs(p,member,doc):
    refs=[];binding=top_binding(p,member)
    for rel in p['relationships']:
        if rel['source_binding']!=binding:continue
        if p['generation']=='finance_v2' and member in DOMAIN_MEMBERS and rel['relationship_id'] in domain.DEFINITIONS:continue
        field=rel['source_field'];tier=rel['evidence_tier']
        if any(x in field for x in (' ','(',')',':')):
            refs.append(('mapped',rel['relationship_id'],tier,rel['target_binding'],None,'unsupported',None));continue
        if field.startswith(member+'.'):field=field[len(member)+1:]
        values=[doc]
        for segment in field.replace('[]','.*').split('.'):
            following=[]
            for value in values:
                if segment=='*':
                    if type(value) is list:following.extend(value)
                    else:following.append(ABSENT)
                else:following.append(value.get(segment,ABSENT) if type(value) is dict else ABSENT)
            values=following
        for i,value in enumerate(values):
            state='missing' if value is ABSENT else 'null' if value is None else 'observed'
            refs.append(('mapped',rel['relationship_id'],tier,rel['target_binding'],None if value is ABSENT else value,state,i))
    return refs


def production_document(p,member,doc,ordinal):
    binding=top_binding(p,member);nodes,refs=production_domain(p,member,doc,ordinal)
    identities=[(binding,native(doc.get('_id')))]
    for node in nodes:
        if node[2] is not None:identities.append((node_binding(p,node),node_key(node)))
    fields=Counter();nested=Counter();hashed=hashlib.sha256();seen=set();events=0
    declared=p['fields'].get(binding,{})
    for path,positions,value in walk(doc):
        events+=1
        if not path:continue
        if type(value) in (dict,list):nested['objects' if type(value) is dict else 'arrays']+=1
        if type(value) is dict and path.endswith('[]'):nested['array_object_occurrences']+=1
        owner=binding;leaf=path
        if '.' in path:
            parent,leaf=path.rsplit('.',1)
            owner='nested:'+binding+'.'+parent
        f=p['fields'].get(owner,{}).get(leaf)
        state,token=classify(value,f);key=f['field_id'] if f else 'unmapped'
        fields[(key,state)]+=1;seen.add((owner,leaf))
        hashed.update(json.dumps([path,positions,state,type(value).__name__,token],separators=(',',':')).encode())
    for name,f in declared.items():
        if (binding,name) not in seen:fields[(f['field_id'],'missing')]+=1
    observation_digest=hashlib.sha256()
    for value in sorted(repr(ref) for ref in refs+generic_refs(p,member,doc)):observation_digest.update(value.encode())
    return {'identities':identities,'fields':fields,'nested':nested,'projection_sha256':hashed.hexdigest(),'domain_observations_sha256':observation_digest.hexdigest(),'domain_nodes':len(nodes),'refs':refs+generic_refs(p,member,doc),'events':events,'row_disposition':'error' if any(k[1]=='error' for k in fields) else 'unresolved' if native(doc.get('_id')) is None or not declared else 'represented'}

def production_matches(p,refs,index):
    counts=Counter()
    for ref in refs:
        if ref[0]=='mapped':
            _,rel,tier,binding,key,state,position=ref
            if tier in ('candidate','withheld','unresolved'):result=tier;n=0
            elif state!='observed':result=state;n=0
            elif not binding.startswith(p['generation']+'.') or binding.split('.')[-1] not in p['collections']:result='unresolved_dependency';n=0
            elif binding.split('.')[-1] in SENSITIVE:result='withheld_target';n=0
            else:
                encoded=native(key);n=index.lookup(binding,encoded) if encoded is not None else 0
                result='unsupported' if encoded is None else 'dangling' if not n else 'matched' if n==1 else 'ambiguous'
            counts[(rel,tier,result)]+=1;counts[(rel,tier,'matched_target_occurrences')]+=n
            continue
        rel,subject,target,key,parent,state,position=ref
        tier=domain.DEFINITIONS[rel][3]
        if state!='observed':result=state;n=0
        elif rel in ('REL0157','REL0158','REL0159','REL0160','REL0161','REL0162'):result='matched';n=1
        else:
            encoded=native(key)
            if rel in ('REL0164','REL0165','REL0166'):
                parent_key=native(parent[1]) if parent and parent[0]=='observed' else None
                encoded=None if encoded is None or parent_key is None else struct.pack('>I',len(parent_key))+parent_key+encoded
            target_binding=domain.BINDINGS[target][0]
            n=index.lookup(target_binding,encoded) if encoded is not None else 0
            result='unresolved' if encoded is None else 'dangling' if not n else 'matched' if n==1 else 'ambiguous'
        counts[(rel,tier,result)]+=1;counts[(rel,tier,'matched_target_occurrences')]+=n
    return counts

class Jobs:
    def __init__(self,check,index,controller_bytes=0):self.check=check;self.index=index;self.jobs=[];self.budget=None;self.cpu=time.process_time();self.retained=0;self.controller_bytes=controller_bytes;self.receipt_bytes=0
    def inventory(self):
        size,counts=self.index.inventory();return size+self.retained+self.controller_bytes+self.receipt_bytes,counts
    def begin(self,name):
        self.check();self.budget=guard.limits.Budget();self.budget.external=self.inventory()[0];self.budget.owned=self.inventory;self.budget.phase(name)
    def end(self):
        entry=self.budget.summary();self.jobs.append(entry);self.receipt_bytes+=guard._owned_summary_bytes(entry);self.budget.close();self.budget=None
    def tick(self,reserve=2_097_152):self.check();self.budget.check(reserve)
    def close_failed(self,exc):
        if self.budget:
            guard.worksheet_failure_state(self.budget,exc,self.cpu);self.budget.close();self.budget=None

class Source:
    def __init__(self,path,jobs):self.path=path;self.jobs=jobs
    def __enter__(self):
        self.zip=zipfile.is_zipfile(self.path)
        self.archive=zipfile.ZipFile(self.path) if self.zip else tarfile.open(self.path,mode='r|gz')
        return self
    def __exit__(self,*args):self.archive.close()
    def members(self):
        seen=set()
        for info in self.archive.infolist() if self.zip else self.archive:
            name=info.filename if self.zip else info.name
            need(name not in seen,'BSON_DUPLICATE_ARCHIVE_MEMBER');seen.add(name)
            regular=not info.is_dir() if self.zip else info.isfile()
            if self.zip:need((info.external_attr>>16)&0o170000 not in (0o120000,0o010000,0o020000,0o060000),'BSON_ARCHIVE_SPECIAL_MEMBER')
            need(regular or (info.is_dir() if self.zip else info.isdir()),'BSON_ARCHIVE_SPECIAL_MEMBER')
            yield name,info.file_size if self.zip else info.size,regular,info
    def open(self,info):return self.archive.open(info) if self.zip else self.archive.extractfile(info)

def scan(p,check,index,projector,matcher,*,build_index=False,progress=None,retained_bytes=0,framing_factory=None,controller_bytes=0):
    jobs=Jobs(check,index,controller_bytes);base_retained=retained_bytes+guard._owned_summary_bytes(p);jobs.retained=base_retained;report={'members':[]};parts=[];counts=Counter();source_signatures={};name=None;part=None;cpu=time.process_time();began=time.monotonic()
    def finish():
        nonlocal part
        if part is None:return
        part['raw_sha256']=part.pop('_raw').hexdigest();part['semantic_sha256']=part.pop('_semantic').hexdigest();part['identity_sha256']=part.pop('_identity').hexdigest()
        part['fields']=[{'field_id':k[0],'state':k[1],'occurrences':v} for k,v in sorted(part['fields'].items())]
        part['relationships']=[{'relationship_id':k[0],'evidence_tier':k[1],'state':k[2],'occurrences':v} for k,v in sorted(part['relationships'].items())]
        part['nested']=dict(part['nested']);part['record_dispositions']=dict(part['record_dispositions']);parts.append(part);jobs.end()
        jobs.begin('summary_accounting')
        if progress:progress(name,part)
        part=None;jobs.retained=base_retained+guard._owned_summary_bytes(report)+guard._owned_summary_bytes(parts)
    try:
        jobs.begin('archive_initialization')
        with Source(Path(p['path']),jobs) as source:
            for name,size,regular,info in source.members():
                jobs.tick();member,policy=member_policy(name,p);hashed=hashlib.sha256();seen=expanded=0
                if not regular:
                    report['members'].append({'member':name,'bytes':size,'policy':policy,'records':0,'sha256':None});continue
                with source.open(info) as original_stream:
                    stream=framing_factory(original_stream) if member is not None and framing_factory else original_stream
                    if member is None:
                        while True:
                            jobs.tick();chunk=stream.read(65536)
                            if not chunk:break
                            hashed.update(chunk);expanded+=len(chunk)
                            if expanded%PART_BYTES<65536:
                                jobs.end();jobs.begin('metadata_continuation')
                    else:
                        while True:
                            jobs.tick();header=stream.read(4)
                            if not header:break
                            need(len(header)==4,'BSON_TRUNCATED_LENGTH');length=struct.unpack('<i',header)[0]
                            need(5<=length<=guard.limits.MAX_DOCUMENT_BYTES,'BSON_DOCUMENT_LIMIT')
                            if part and (part['records']==PART_DOCUMENTS or part['bytes']+length>PART_BYTES):finish()
                            if part is None:
                                if jobs.budget:jobs.end()
                                jobs.begin('bson_partition_'+str(len(parts)))
                                part={'member':name,'collection':member,'policy':policy,'first_ordinal':seen+1,'first_byte_offset':expanded,'records':0,'bytes':0,
                                      'fields':Counter(),'nested':Counter(),'relationships':Counter(),'domain_nodes':0,'record_dispositions':Counter(),'_raw':hashlib.sha256(),'_semantic':hashlib.sha256(),'_identity':hashlib.sha256()}
                            opaque=policy!='business_supported'
                            jobs.tick(2_097_152 if opaque else length*64+1_048_576)
                            pieces=[];remaining=length-4;last=None;hashed.update(header);part['_raw'].update(header)
                            while remaining:
                                jobs.tick(2_097_152 if opaque else length*64+1_048_576)
                                raw=stream.read(min(65536,remaining));need(bool(raw),'BSON_TRUNCATED_DOCUMENT');remaining-=len(raw);last=raw[-1]
                                hashed.update(raw);part['_raw'].update(raw)
                                if not opaque:pieces.append(raw)
                            need(last==0,'BSON_DOCUMENT_TERMINATOR');seen+=1;expanded+=length;part['records']+=1;part['bytes']+=length;part['last_ordinal']=seen;part['last_byte_offset']=expanded
                            physical=[p['archive_sha256'],p['generation'],name,seen,expanded-length]
                            part['_identity'].update(json.dumps(physical,separators=(',',':')).encode())
                            if not opaque:
                                blob=header+b''.join(pieces);del pieces
                                try:doc=BSON(blob).decode()
                                except Exception:raise guard.limits.Blocked('BSON_DECODE_INVALID') from None
                                result=projector(p,member,doc,seen)
                                jobs.tick(length*64+1_048_576)
                                part['record_dispositions'][result['row_disposition']]+=1
                                part['fields'].update(result['fields']);part['nested'].update(result['nested']);part['domain_nodes']+=result['domain_nodes']
                                part['_semantic'].update((result['projection_sha256']+result['domain_observations_sha256']).encode())
                                for binding,key in result['identities']:
                                    if key is None:continue
                                    entry=source_signatures.setdefault(binding,[0,0]);entry[0]+=1;entry[1]=(entry[1]+int.from_bytes(hashlib.sha256(key).digest(),'big'))%(1<<256)
                                    if build_index:index.add(binding,key)
                                if matcher:part['relationships'].update(matcher(p,result['refs'],index))
                                del doc,blob,result
                            if opaque:part['record_dispositions']['sensitive_withheld' if policy=='sensitive_withheld' else 'count_only']+=1
                            counts[policy]+=1
                        finish()
                        if not jobs.budget:jobs.begin('archive_member_boundary')
                need(expanded==size,'BSON_MEMBER_SIZE_MISMATCH')
                if framing_factory and member is not None:need(stream.records==seen and stream.bytes==expanded,'BSON_INDEPENDENT_FRAMING_COUNT')
                if member in p['collections'] and policy in ('business_supported','sensitive_withheld'):
                    need(seen==p['collections'][member]['records'],'BSON_DOCUMENT_COUNT_BASELINE_DISAGREEMENT')
                report['members'].append({'member':name,'collection':member,'bytes':expanded,'records':seen,'policy':policy,'sha256':hashed.hexdigest()})
            jobs.end()
        required=set(p['collections']);actual={x['collection'] for x in report['members'] if x.get('collection')}
        need(required<=actual,'BSON_MAPPED_MEMBER_MISSING')
        report.update(status='complete',partitions=parts,record_dispositions=dict(counts),jobs=jobs.jobs,index_signature=index.multiset(retained_bytes=jobs.inventory()[0]-index.inventory()[0]+guard._owned_summary_bytes(source_signatures)),index_authentication_jobs=deepcopy(index.authentication_jobs),source_identity_signature={k:{'occurrences':v[0],'sum_sha256_mod_2_256':format(v[1],'064x')} for k,v in source_signatures.items()},elapsed_seconds=time.monotonic()-began,cpu_seconds=time.process_time()-cpu)
        return report
    except Exception as exc:
        jobs.close_failed(exc)
        exc.diagnostics={**getattr(exc,'diagnostics',{}),'current_member':name,'current_record_ordinal':locals().get('seen',0)+1,'current_frame_bytes':locals().get('length'),'completed_members':report['members'],'completed_partitions':parts,'completed_jobs':jobs.jobs,
            'elapsed_seconds':time.monotonic()-began,'cpu_seconds':time.process_time()-cpu}
        raise


def authority():
    auth={'subject':{'workspace_id':'client-subway','subject_id':'subway-client'},'scopes':['workspace:read'],'roles':['viewer'],'permissions':['tools.read'],'decision':'allow'}
    def resolve(workspace,owner):return deepcopy(auth) if (workspace,owner)==('client-subway','subway-client') and guard.STATIC_APPROVAL.is_file() else {'decision':'deny'}
    return auth,resolve

def main():
    spec=importlib.util.spec_from_file_location('bson_population_oracle',guard.ROOT/'tests/test_static_bson_populations.py')
    oracle=importlib.util.module_from_spec(spec);spec.loader.exec_module(oracle)
    out=guard.ROOT/'.local/gap-evidence-20261124/subway-full-bson-v1';out.mkdir(exist_ok=False)
    auth,resolve=authority();scope=guard.static_scope(auth,resolve)
    mapping_path=Path(scope['mapping_path']);need(hashlib.sha256(mapping_path.read_bytes()).hexdigest()==scope['mapping_sha256'],'BSON_MAPPING_PIN')
    mapping=json.loads(mapping_path.read_text())
    definitions=domain.definition_records({r['relationship_id']:r for r in mapping['Relationship inventory'] if r['relationship_id'] in domain.DEFINITIONS})
    profiles={i:profile(scope,i,mapping) for i in (8,9,10)}
    definition_support=[]
    for code_index in (11,12):
        support=guard.static_integrity_job(auth,resolve,code_index);artifact=scope['artifacts'][code_index]
        model_budget=guard.limits.Budget();model_budget.phase('static_model_declarations')
        try:
            with zipfile.ZipFile(artifact['path']) as archive:
                declarations=[x for x in mapping['Model provenance'] if x['archive']==Path(artifact['path']).name]
                for model in declarations:
                    guard.static_operator_scope(auth,resolve);model_budget.check(8_388_608)
                    need(archive.getinfo(model['member']).file_size<=1_048_576,'BSON_MODEL_SIZE')
                    need(hashlib.sha256(archive.read(model['member'])).hexdigest()==model['sha256'],'BSON_MODEL_MEMBER_PIN')
            model_measurements=model_budget.summary()
        finally:model_budget.close()
        definition_support.append({'archive_integrity':support,'static_model_declarations_verified':len(declarations),'declaration_job':model_measurements,'code_executed':False})
    # The closed profiles retain only this increment's supported definitions.
    # The complete cross-domain mapping is no longer needed by source jobs.
    del mapping,scope
    current={'path':None}
    def audit(event,args):
        if event in ('socket.connect','socket.connect_ex','sqlite3.connect','subprocess.Popen','os.system'):raise guard.limits.Blocked('BSON_EXTERNAL_IO_DENIED')
        if event=='open' and isinstance(args[0],(str,bytes)):
            name=Path(os.fsdecode(args[0])).resolve()
            if name.suffix.lower() in ('.zip','.gz','.bson','.xlsx') and name!=current['path']:raise guard.limits.Blocked('BSON_OTHER_SOURCE_DENIED')
    sys.addaudithook(audit)
    baseline=json.loads(Path('/tmp/bson-full-before.json').read_text())
    summary={'version':VERSION,'worksheet_coverage_preserved':True,'worksheet_populations':15,'worksheet_rows':2144015,'stages':[],
             'definition_support':definition_support,'existing_definition_sidecar_revision':definitions['revision'],'full_static_ontology_acceptance':False,'business_decisions_unresolved':22,'historical_procurement_acceptance':'RECEIPT-BOUND COMPOSED ACCEPTANCE — NOT MONOLITHIC ACCEPTANCE',
             'historical_matches_preserved':73728,'historical_stage_disagreements_preserved':27,'automatic_retries':0}
    def save(path,value):
        with path.open('x') as f:f.write(json.dumps(value,indent=2,sort_keys=True)+'\n')
    for index in (8,9,10):
        p=profiles[index];stage=out/str(index);stage.mkdir();current['path']=Path(p['path']).resolve();before=current['path'].stat();began=time.monotonic();cpu=time.process_time()
        report={'status':'incomplete','profile':p,'acceptance_claim':False,'attempts':1,'source_values_persisted':False,'external_model_calls':0}
        print(json.dumps({'event':'archive_started','artifact_index':index}),flush=True)
        pins={n:hashlib.sha256((guard.ROOT/n).read_bytes()).hexdigest() for n in ('scripts/validate_subway_bson_populations.py','tests/test_static_bson_populations.py','workflow_api/procurement_domain_projection.py')};report['implementation_sha256']=pins
        report['relationship_definitions']=[{**r,'instance_policy':'existing Procurement projector' if r['relationship_id'] in domain.DEFINITIONS and p['generation']=='finance_v2' else 'source-local typed selector; tier preserved' if not r['source_binding'].startswith('nested:') else 'unresolved nested definition; no invented projection'} for r in p['relationships']]
        def check():
            guard.static_operator_scope(auth,resolve);now=current['path'].stat()
            need((now.st_ino,now.st_size,now.st_mtime_ns,now.st_ctime_ns)==(before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns),'BSON_SOURCE_CHANGED')
        def controller_bytes(extra=None):
            return guard._owned_summary_bytes([profiles,definitions,baseline,summary,report,extra])+1_048_576
        try:
            report['integrity']=guard.static_integrity_job(auth,resolve,index);idx=Index();last=[time.monotonic()]
            def progress(name,part):
                if time.monotonic()-last[0]>20:
                    print(json.dumps({'event':'bounded_partition_completed','artifact_index':index,'member':name,'last_ordinal':part['last_ordinal']}),flush=True);last[0]=time.monotonic()
            a=scan(p,check,idx,production_document,None,build_index=True,progress=progress,controller_bytes=controller_bytes())
            need(a['source_identity_signature']==idx.multiset(retained_bytes=controller_bytes(a)),'BSON_PRODUCTION_INDEX_DISAGREEMENT')
            save(stage/'PRODUCTION-COVERAGE.json',a);report['production_summary']={k:v for k,v in a.items() if k!='partitions'}
            expected_parts=a['partitions'];expected_members=a['members'];del a;gc.collect()
            b=scan(p,check,idx,oracle.document,oracle.matches,progress=progress,framing_factory=oracle.FramingStream,retained_bytes=guard._owned_summary_bytes(expected_parts)+guard._owned_summary_bytes(expected_members),controller_bytes=controller_bytes())
            need(b['members']==expected_members,'BSON_MEMBER_ORACLE_DISAGREEMENT')
            need(b['source_identity_signature']==idx.multiset(retained_bytes=controller_bytes(b)),'BSON_INDEPENDENT_NATIVE_INDEX_DISAGREEMENT')
            need(len(expected_parts)==len(b['partitions']),'BSON_PARTITION_ORACLE_DISAGREEMENT')
            for left,right in zip(expected_parts,b['partitions']):
                need({k:v for k,v in left.items() if k!='relationships'}=={k:v for k,v in right.items() if k!='relationships'},'BSON_PROJECTION_ORACLE_DISAGREEMENT')
            save(stage/'INDEPENDENT-COVERAGE.json',b);report['independent_summary']={k:v for k,v in b.items() if k!='partitions'}
            truth=b['partitions'];del b,expected_parts;gc.collect();position=[0]
            def acceptance(name,part):
                expected=truth[position[0]];need(part==expected,'BSON_RELATIONSHIP_ORACLE_DISAGREEMENT')
                save(stage/f'PARTITION-{position[0]:06d}.json',{'status':'independently_accepted','partition':part,'archive_sha256':p['archive_sha256'],'generation':p['generation']})
                position[0]+=1;progress(name,part)
            c=scan(p,check,idx,production_document,production_matches,progress=acceptance,retained_bytes=guard._owned_summary_bytes(truth)+guard._owned_summary_bytes(expected_members),controller_bytes=controller_bytes())
            need(c['members']==expected_members and position[0]==len(truth),'BSON_FULL_POPULATION_RECONCILIATION')
            report['coverage']=c;del idx,truth;gc.collect();check();guard.static_scope(auth,resolve)
            need(all(hashlib.sha256((guard.ROOT/n).read_bytes()).hexdigest()==h for n,h in pins.items()),'BSON_IMPLEMENTATION_CHANGED')
            report.update(status='COMPLETE_ARCHIVE_POPULATION_INDEPENDENTLY_VERIFIED',acceptance_claim=True)
        except Exception as exc:
            report.update(code=getattr(exc,'code','BSON_SCHEMA_OR_ORACLE_FAILED'),diagnostics=getattr(exc,'diagnostics',{}))
        report.update(elapsed_seconds=time.monotonic()-began,cpu_seconds=time.process_time()-cpu)
        save(stage/'VALIDATION-REPORT.json',report)
        summary['stages'].append({'artifact_index':index,'status':report['status'],'code':report.get('code'),'report_sha256':hashlib.sha256((stage/'VALIDATION-REPORT.json').read_bytes()).hexdigest()})
        save(stage/'CUMULATIVE-COVERAGE-MANIFEST.json',summary)
        print(json.dumps({'event':'archive_sealed',**summary['stages'][-1]}),flush=True)
        if not report['acceptance_claim']:break
    summary['status']='ALL_THREE_BSON_ARCHIVES_VERIFIED' if len(summary['stages'])==3 and all(x['status']=='COMPLETE_ARCHIVE_POPULATION_INDEPENDENTLY_VERIFIED' for x in summary['stages']) else 'INCOMPLETE_STOPPED_AT_FIRST_FAILURE'
    protected={n:hashlib.sha256((guard.ROOT/n).read_bytes()).hexdigest()==h for n,h in baseline.items() if '/gap-evidence-' in n}
    summary['preservation']={'receipts':protected,'all_preserved':all(protected.values())};save(out/'CUMULATIVE-COVERAGE-MANIFEST.json',summary)
    return 0 if summary['status']=='ALL_THREE_BSON_ARCHIVES_VERIFIED' else 1

if __name__=='__main__':raise SystemExit(main())
