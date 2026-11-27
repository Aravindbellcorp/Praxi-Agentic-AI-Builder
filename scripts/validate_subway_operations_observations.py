"""Bounded Operations preflight/acceptance; private source values never enter receipts."""
from copy import deepcopy
from datetime import date,timedelta
import hashlib
import json
from pathlib import Path
import re
import time
import zipfile
from lxml import etree
from scripts import validate_subway_sales_observations as shared
from workflow_api import operations_observation_projection as p

ROOT=shared.ROOT
EVIDENCE=shared.EVIDENCE
REPORT=ROOT/'.local/gap-evidence-20261124/subway-operations-observation-v1/VALIDATION-REPORT.json'
NS=shared.NS
LIMIT=shared.limits
PRESERVED={shared.ACTUAL_RECEIPT:shared.ACTUAL_RECEIPT_SHA,shared.AOP_REPORT:shared.AOP_RECEIPT_SHA,
 shared.COVERAGE_REPORT:'4352e67dd8863c7343126942105c7c9e9227d5c212335782be07e02cc20e8e22',shared.PRESERVED:shared.PRESERVED_SHA}
FINANCE_RECEIPT=ROOT/'.local/gap-evidence-20261124/subway-finance-observation-v1/VALIDATION-REPORT.json'
PRESERVED[FINANCE_RECEIPT]='da03a3250a415d4ccc45398917cce66c607377c0998dcc49089fd57464d5a6ed'
PINS={shared.WORKBOOK:shared.p.SOURCE_SHA,**{EVIDENCE/cfg['workbook']:cfg['sha256'] for cfg in p.PROFILES.values() if not cfg['workbook']=='sales_master.xlsx'},
 **{k:v for k,v in shared.PINS.items() if k!=shared.WORKBOOK},**PRESERVED}
need=shared.need


def workbook(cfg):return shared.WORKBOOK if cfg['workbook']=='sales_master.xlsx' else EVIDENCE/cfg['workbook']


def callbacks(scenario):
    auth,resolve,_=shared.trusted_callbacks()
    return auth,resolve,lambda *_:deepcopy(p.source(scenario))


def implementation():
    return {name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in (
      'workflow_api/operations_observation_projection.py','scripts/validate_subway_operations_observations.py','tests/test_operations_observation_projection.py')}


def pins(budget):
    for path,expected in PINS.items():
        h=hashlib.sha256()
        with path.open('rb') as stream:
            while block:=stream.read(65536):h.update(block);budget.check(1_048_576)
        need(h.hexdigest()==expected,'OPERATIONS_SOURCE_PIN_MISMATCH')


def state(cell):
    if cell is None:return {'state':'missing','value':None}
    if cell.find(NS+'f') is not None:return {'state':'invalid','value':None}
    raw=cell.findtext(NS+'v');kind=cell.get('t','n')
    if raw is None and (kind=='n' or kind=='inlineStr' and not ''.join(cell.itertext())):return {'state':'null','value':None}
    return {'state':'observed','value':raw} if kind=='n' and raw is not None else {'state':'invalid','value':None}


def read_candidates(path,scenario,budget,pass_name):
    cfg=p.PROFILES[scenario];headers={};rows=[];schema={f:{s:0 for s in ('observed','missing','null','invalid')} for f in cfg['fields']}
    with zipfile.ZipFile(path) as z:
        need(len(z.namelist())==len(set(z.namelist())),'OPERATIONS_DUPLICATE_MEMBER')
        for name in ('xl/workbook.xml','xl/_rels/workbook.xml.rels'):need(z.getinfo(name).file_size<=65536,'OPERATIONS_METADATA_LIMIT')
        book=etree.fromstring(z.read('xl/workbook.xml'));props=book.find(NS+'workbookPr')
        need(props is None or props.get('date1904','0') in ('0','false'),'OPERATIONS_DATE_SYSTEM')
        sheets=[x for x in book.iter(NS+'sheet') if x.get('name')==cfg['worksheet']];need(len(sheets)==1,'OPERATIONS_SHEET_SCHEMA')
        rid=sheets[0].get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
        rels=etree.fromstring(z.read('xl/_rels/workbook.xml.rels'))
        need(any(x.get('Id')==rid and x.get('Target') in (cfg['member'].removeprefix('xl/'),'/'+cfg['member']) for x in rels),'OPERATIONS_SHEET_SCHEMA')
        pool=[]
        if 'xl/sharedStrings.xml' in z.namelist():
            with z.open('xl/sharedStrings.xml') as stream:
                for _,item in etree.iterparse(shared.BoundedStream(stream,budget,pass_name),events=('end',),tag=NS+'si',resolve_entities=False,no_network=True):
                    value=''.join(x.text or '' for x in item.iter(NS+'t'))
                    need(len(value)<=16000 and len(pool)<50000,'OPERATIONS_STRING_BOUND');pool.append(value);item.clear()
                    while item.getprevious() is not None:del item.getparent()[0]
                    budget.check(4_194_304)
        def text(cell):
            need(cell is not None and cell.find(NS+'f') is None,'OPERATIONS_STRING_SCHEMA')
            if cell.get('t')=='inlineStr':
                result=''.join(x.text or '' for x in cell.iter(NS+'t'));need(len(result)<=16000,'OPERATIONS_STRING_BOUND');return result
            need(cell.get('t')=='s','OPERATIONS_STRING_SCHEMA');raw=cell.findtext(NS+'v')
            need(raw is not None and raw.isdigit() and int(raw)<len(pool),'OPERATIONS_STRING_REFERENCE')
            return pool[int(raw)]
        with z.open(cfg['member']) as stream:
            for _,element in etree.iterparse(shared.BoundedStream(stream,budget,pass_name),events=('end',),tag=NS+'row',resolve_entities=False,no_network=True):
                ordinal=int(element.get('r','0'));need(ordinal==len(rows)+2 if headers else ordinal==1,'OPERATIONS_ROW_GAP');cells={}
                for cell in element:
                    address=cell.get('r','');need(re.fullmatch(r'[A-Z]{1,3}'+str(ordinal),address) is not None,'OPERATIONS_CELL_POSITION')
                    col=re.sub('[0-9]','',address);need(col not in cells,'OPERATIONS_DUPLICATE_CELL');cells[col]=cell
                if ordinal==1:
                    for col,cell in cells.items():
                        if cell.get('t') not in ('s','inlineStr'):continue
                        label=text(cell)
                        if label in cfg['fields']:need(label not in headers,'OPERATIONS_DUPLICATE_HEADER');headers[label]=col
                    need(set(headers)==set(cfg['fields']),'OPERATIONS_HEADERS')
                else:
                    row={'excel_row':ordinal}
                    for field,col in headers.items():
                        cell=cells.get(col)
                        if field=='Store Code' or field in p.CLASSIFICATIONS:
                            if cell is None:value={'state':'missing','value':None}
                            elif cell.find(NS+'f') is not None:value={'state':'invalid','value':None}
                            elif cell.get('t') in ('inlineStr','s'):
                                word=text(cell);value={'state':'observed','value':word} if word else {'state':'null','value':None}
                            elif cell.findtext(NS+'v') is None:value={'state':'null','value':None}
                            else:value={'state':'invalid','value':None}
                            need(value['state']!='invalid','OPERATIONS_ATTRIBUTE_SCHEMA')
                            if field=='Store Code':need(value['state']=='observed','OPERATIONS_STORE_SCHEMA')
                            row['store' if field=='Store Code' else field]=value;schema[field][value['state']]+=1
                        elif field=='Month':
                            value=state(cell);raw=value['value']
                            need(value['state']=='observed' and raw.isdigit() and 61<=int(raw)<=100000,'OPERATIONS_MONTH_SCHEMA')
                            month=(date(1899,12,30)+timedelta(days=int(raw))).isoformat();lo,hi=cfg['period_range']
                            need(month.endswith('-01') and lo<=month<=hi,'OPERATIONS_PERIOD_RANGE');row['month']=month;schema[field]['observed']+=1
                        else:
                            value=state(cell);number,quality=p.shared.numeric(value,allow_null=True)
                            if field=='FY' and number is not None and number!=number.to_integral_value():quality='invalid'
                            schema[field][quality]+=1;row['fy' if field=='FY' else field]=value
                    rows.append(row);budget.document(pass_name,0)
                element.clear()
                while element.getprevious() is not None:del element.getparent()[0]
                budget.check(4_194_304)
                if len(rows)==512:break
    need(len(rows)==512,'OPERATIONS_CANDIDATE_COUNT')
    return rows,{'candidate_rows':[2,513],'physical_rows':512,'fields':schema,'periods':sorted({r['month'] for r in rows}),
      'compatible':all(c['invalid']==0 for c in schema.values()),'full_workbook_schema_checked':False,'source_rows':cfg['source_rows']}



def guard():
    import sys
    def audit(event,args):
        if event in ('socket.connect','sqlite3.connect','subprocess.Popen','os.system'):raise LIMIT.Blocked('OPERATIONS_EXTERNAL_IO_DENIED')
        if event=='open':
            name,mode,flags=args
            if isinstance(name,(str,bytes)) and (flags or 0)&(1|2|64|512|1024):need(Path(name).resolve()==REPORT.resolve(),'OPERATIONS_WRITE_DENIED')
    sys.addaudithook(audit)


def preflight():
    need(not REPORT.exists(),'OPERATIONS_PREFLIGHT_RETRY_DENIED');budget=LIMIT.Budget();report={'status':'incomplete','no_retry':True}
    try:
        for scenario in p.PROFILES:
            a,r,o=callbacks(scenario);p.authorize(a,r,o,scenario)
        pins(budget);budget.phase('operations_complete_candidate_preflight');budget.begin_pass('production');schema={}
        for scenario,cfg in p.PROFILES.items():
            rows,findings=read_candidates(workbook(cfg),scenario,budget,'production');schema[scenario]=findings;del rows
        report['privacy_check']=privacy_check();need(report['privacy_check']['status']=='no_persistent_exposure_found_in_checked_artifacts','OPERATIONS_PRIVACY_REVIEW_REQUIRED');report['schema']=schema;need(all(x['compatible'] for x in schema.values()),'OPERATIONS_SCHEMA_INCOMPATIBLE')
        report.update({'status':'operations_preflight_passed','version':p.VERSION,'source_pins':{str(k.relative_to(ROOT)):v for k,v in PINS.items()},'implementation_sha256':implementation()})
    except Exception as exc:
        report['code']=exc.code if hasattr(exc,'code') else 'OPERATIONS_PREFLIGHT_FAILED'
        if isinstance(exc,LIMIT.Blocked):report['diagnostics']=exc.diagnostics
    finally:
        try:report['memory']=budget.summary()
        except LIMIT.Blocked as exc:report.update(status='incomplete',code=exc.code,diagnostics=exc.diagnostics)
        budget.close();REPORT.write_text(json.dumps(report,sort_keys=True,indent=2)+'\n')
    return report


def require_preflight(gate):
    need(gate.get('status')=='operations_preflight_passed' and gate.get('version')==p.VERSION,'OPERATIONS_PREFLIGHT_REQUIRED')
    need(gate.get('source_pins')=={str(k.relative_to(ROOT)):v for k,v in PINS.items()},'OPERATIONS_PREFLIGHT_PINS')
    need(gate.get('implementation_sha256')==implementation(),'OPERATIONS_PREFLIGHT_CODE')
    need(set(gate.get('schema',{}))==set(p.PROFILES),'OPERATIONS_PREFLIGHT_SCOPE')
    for scenario,entry in gate['schema'].items():
        need(entry.get('compatible') is True and entry.get('physical_rows')==512 and entry.get('candidate_rows')==[2,513],'OPERATIONS_PREFLIGHT_SCOPE')
        need(set(entry.get('fields',{}))==set(p.PROFILES[scenario]['fields']),'OPERATIONS_PREFLIGHT_FIELDS')
        for counts in entry['fields'].values():need(set(counts)=={'observed','missing','null','invalid'} and all(type(v) is int and 0<=v<=512 for v in counts.values()) and sum(counts.values())==512 and counts['invalid']==0,'OPERATIONS_PREFLIGHT_COUNTS')
        need(entry['fields']['Month']['observed']==512 and entry['fields']['Store Code']['observed']==512,'OPERATIONS_PREFLIGHT_REQUIRED_DIMENSION')
    need(gate.get('privacy_check',{}).get('status')=='no_persistent_exposure_found_in_checked_artifacts','OPERATIONS_PRIVACY_GATE');mem=gate.get('memory',{});need(mem.get('cap_bytes')==64000000 and 0<mem.get('whole_run_accounted_peak_bytes',0)<=64000000 and 0<mem.get('elapsed_seconds',0)<=45,'OPERATIONS_PREFLIGHT_BOUND')


def validate(oracle_read,oracle_compare):
    budget=LIMIT.Budget();report={'status':'incomplete','no_retry':True};receipt=None;phase='pins';started=time.monotonic();timings={}
    def advance(name):
        nonlocal phase,started
        timings[phase]=round(time.monotonic()-started,6);budget.phase(name);phase=name;started=time.monotonic()
    try:
        need(REPORT.stat().st_size<=256*1024,'OPERATIONS_PREFLIGHT_RECEIPT_BOUND');receipt=REPORT.read_text();gate=json.loads(receipt);require_preflight(gate)
        for scenario in p.PROFILES:
            a,r,o=callbacks(scenario);p.authorize(a,r,o,scenario)
        pins(budget);advance('production_candidates');budget.begin_pass('production');schema={};outputs=[]
        for scenario,cfg in p.PROFILES.items():
            rows,findings=read_candidates(workbook(cfg),scenario,budget,'production');need(findings==gate['schema'][scenario],'OPERATIONS_SCHEMA_CHANGED');schema[scenario]=findings
            for rank,selected in p.select(scenario,rows):
                budget.check(8_388_608);a,r,o=callbacks(scenario);outputs.append(p.preview(a,r,o,scenario,selected,rank))
            del rows,selected
        advance('independent_candidates');budget.begin_pass('oracle');truth=oracle_read(budget);advance('independent_comparison')
        checked=oracle_compare(outputs,truth,schema)
        need(checked['partitions']==len(outputs),'OPERATIONS_COMPARISON_INCOMPLETE')
        need(set(budget.passes)=={'production','oracle'} and all(v['documents']==2048 for v in budget.passes.values()),'OPERATIONS_PASS_COUNT')
        for path,digest in PRESERVED.items():need(hashlib.sha256(path.read_bytes()).hexdigest()==digest,'OPERATIONS_PRIOR_RECEIPT_CHANGED')
        manifests=[]
        for out in outputs:
            manifests.append({'source':out['source'],'partition':out['partition'],'coverage':out['coverage'],
              'observation_states':{s:sum(v['value_state']==s for v in out['observations']) for s in ('observed','missing','null','invalid')},
              'result_states':{v['field']:v['value_state'] for v in out['results']},'private_result_sha256':p.fingerprint(out)})
        report={'status':'bounded_operations_independently_verified','version':p.VERSION,'independent_comparisons':checked,'candidate_schema':schema,
          'validated_partitions':manifests,'source_pins':{str(k.relative_to(ROOT)):v for k,v in PINS.items()},'implementation_sha256':implementation(),
          'source_values_persisted':False,'business_decisions_closed':0,'remaining_business_decisions':22,
          'sales_pl_traffic_equivalence':False,'canonical_store_crosswalk':False,'integration_or_deployment':False,
          'schema_extent':'complete consumed-field checks within rows2–513 for four profiles only',
          'source_behavior':'original classifications preserved; two selected-source-field sums; no derived cohort rules','privacy_check':gate['privacy_check']}
    except Exception as exc:
        report['code']=exc.code if hasattr(exc,'code') else 'OPERATIONS_ORACLE_FAILED'
        if isinstance(exc,LIMIT.Blocked):report['diagnostics']=exc.diagnostics
    finally:
        timings[phase]=round(time.monotonic()-started,6);report['phase_seconds']=timings
        try:report['memory']=budget.summary()
        except LIMIT.Blocked as exc:report.update(status='incomplete',code=exc.code,diagnostics=exc.diagnostics)
        budget.close()
        if receipt is not None:report['preflight_receipt_utf8']=receipt;report['preflight_receipt_sha256']=hashlib.sha256(receipt.encode()).hexdigest()
        REPORT.write_text(json.dumps(report,sort_keys=True,indent=2)+'\n')
    return report


def privacy_check():
    """Focused existing Finance outputs only; exact value comparisons stay in RAM.

    Source profile is known sensitive input and is not itself an output leak.
    No unrelated logs, production directories or outside-workspace tool logs opened.
    """
    profile_path=EVIDENCE/'workbook-profile.json'
    need(profile_path.stat().st_size<=2_097_152,'OPERATIONS_PRIVACY_PROFILE_BOUND')
    profile=json.loads(profile_path.read_text());amounts=set();labels=set()
    def gather(value,key=''):
        if isinstance(value,dict):
            for k,v in value.items():gather(v,k)
        elif isinstance(value,list):
            for v in value:gather(v,key)
        elif value is not None:
            if key in ('numeric_sum','sum','numeric_mean','mean'):amounts.add(str(value))
            if 'label' in key.lower() and type(value) is str:labels.add(value)
    for name in ('actual_master.xlsx','aop_master.xlsx'):gather(profile[name])
    # Label lists were not printed in the original metric-only profile output.
    # Output schema additionally forbids financial value/store label payload keys.
    targets=list(FINANCE_RECEIPT.parent.glob('*'))
    targets += [x for x in EVIDENCE.glob('subway-finance*/*') if x.suffix in ('.log','.jsonl','.txt')]
    targets += [x for x in ROOT.glob('*finance*.log') if x.is_file()]
    checked=[];matched_files=[];schema_files=[];total=0
    for path in sorted(set(targets)):
        if not path.is_file():continue
        need(path.stat().st_size<=262144,'OPERATIONS_PRIVACY_ARTIFACT_BOUND');total+=path.stat().st_size
        need(total<=2_097_152,'OPERATIONS_PRIVACY_TOTAL_BOUND');raw=path.read_text()
        checked.append({'path':str(path.relative_to(ROOT)),'sha256':hashlib.sha256(raw.encode()).hexdigest(),'bytes':len(raw.encode())})
        if any(len(token)>=6 and token in raw for token in amounts|labels):matched_files.append(str(path.relative_to(ROOT)))
        if path.suffix=='.json':
            try:
                obj=json.loads(raw)
                # Definitions may mention Revenue/COGS as metadata; prohibit actual
                # value-bearing store/amount rows, rather than field names alone.
                def payload(v):
                    if isinstance(v,dict):
                        if 'source_store_key' in v or 'numeric_sum' in v or 'raw_sum' in v:return True
                        return any(payload(x) for x in v.values())
                    if isinstance(v,list):return any(payload(x) for x in v)
                    if type(v) is str and v.startswith('{'):
                        try:return payload(json.loads(v))
                        except ValueError:return False
                    return False
                if payload(obj):schema_files.append(str(path.relative_to(ROOT)))
            except ValueError:need(False,'OPERATIONS_PRIVACY_JSON_INVALID')
    need(bool(amounts) and bool(checked),'OPERATIONS_PRIVACY_EVIDENCE_UNAVAILABLE')
    return {'status':'no_persistent_exposure_found_in_checked_artifacts' if not matched_files and not schema_files else 'possible_persistent_exposure_requires_review',
      'checked':checked,'matched_files':matched_files,'payload_schema_files':schema_files,'known_profile_amount_tokens_checked':len(amounts),
      'scope':'Finance increment output directory and specifically named Finance task workspace logs only',
      'preexisting_sensitive_source_profiles_are_not_sanitized_artifacts':True,
      'workspace_task_log_files_found':sum(x['path'].endswith(('.log','.jsonl','.txt')) for x in checked),
      'outside_workspace_tool_or_service_logs_checked':False,
      'limitation':'Original source store labels were not enumerated; output schema checked for label payloads. Absence in external conversation/provider logs is not established.',
      'sensitive_values_printed_or_persisted_by_check':False}
