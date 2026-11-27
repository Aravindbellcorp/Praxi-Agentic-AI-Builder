"""Bounded P&L preflight/acceptance; private source values never enter receipts."""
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
from workflow_api import finance_observation_projection as p

ROOT=shared.ROOT
EVIDENCE=shared.EVIDENCE
REPORT=ROOT/'.local/gap-evidence-20261124/subway-finance-observation-v1/VALIDATION-REPORT.json'
NS=shared.NS
LIMIT=shared.limits
PRESERVED={shared.ACTUAL_RECEIPT:shared.ACTUAL_RECEIPT_SHA,shared.AOP_REPORT:shared.AOP_RECEIPT_SHA,
 shared.COVERAGE_REPORT:'4352e67dd8863c7343126942105c7c9e9227d5c212335782be07e02cc20e8e22',shared.PRESERVED:shared.PRESERVED_SHA}
PINS={**{EVIDENCE/cfg['workbook']:cfg['sha256'] for cfg in p.PROFILES.values()},
 **{k:v for k,v in shared.PINS.items() if k!=shared.WORKBOOK},**PRESERVED}
need=shared.need


def callbacks(scenario):
    auth,resolve,_=shared.trusted_callbacks()
    return auth,resolve,lambda *_:deepcopy(p.source(scenario))


def implementation():
    return {name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in (
      'workflow_api/finance_observation_projection.py','scripts/validate_subway_finance_observations.py','tests/test_finance_observation_projection.py')}


def pins(budget):
    for path,expected in PINS.items():
        h=hashlib.sha256()
        with path.open('rb') as stream:
            while block:=stream.read(65536):h.update(block);budget.check(1_048_576)
        need(h.hexdigest()==expected,'FINANCE_SOURCE_PIN_MISMATCH')


def state(cell):
    if cell is None:return {'state':'missing','value':None}
    if cell.find(NS+'f') is not None:return {'state':'invalid','value':None}
    raw=cell.findtext(NS+'v');kind=cell.get('t','n')
    if raw is None and (kind=='n' or kind=='inlineStr' and not ''.join(cell.itertext())):return {'state':'null','value':None}
    return {'state':'observed','value':raw} if kind=='n' and raw is not None else {'state':'invalid','value':None}


def read_candidates(path,scenario,budget,pass_name):
    cfg=p.PROFILES[scenario];headers={};rows=[];schema={f:{s:0 for s in ('observed','missing','null','invalid')} for f in cfg['fields']}
    with zipfile.ZipFile(path) as z:
        need(len(z.namelist())==len(set(z.namelist())),'FINANCE_DUPLICATE_MEMBER')
        for name in ('xl/workbook.xml','xl/_rels/workbook.xml.rels'):need(z.getinfo(name).file_size<=65536,'FINANCE_METADATA_LIMIT')
        book=etree.fromstring(z.read('xl/workbook.xml'));props=book.find(NS+'workbookPr')
        need(props is None or props.get('date1904','0') in ('0','false'),'FINANCE_DATE_SYSTEM')
        sheets=[x for x in book.iter(NS+'sheet') if x.get('name')=='Sheet1'];need(len(sheets)==1,'FINANCE_SHEET_SCHEMA')
        rid=sheets[0].get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
        rels=etree.fromstring(z.read('xl/_rels/workbook.xml.rels'))
        need(any(x.get('Id')==rid and x.get('Target') in ('worksheets/sheet1.xml','/xl/worksheets/sheet1.xml') for x in rels),'FINANCE_SHEET_SCHEMA')
        pool=[]
        with z.open('xl/sharedStrings.xml') as stream:
            for _,item in etree.iterparse(shared.BoundedStream(stream,budget,pass_name),events=('end',),tag=NS+'si',resolve_entities=False,no_network=True):
                text=''.join(x.text or '' for x in item.iter(NS+'t'))
                need(len(text)<=16000 and len(pool)<50000,'FINANCE_STRING_BOUND');pool.append(text);item.clear()
                while item.getprevious() is not None:del item.getparent()[0]
                budget.check(4_194_304)
        def text(cell):
            need(cell is not None and cell.find(NS+'f') is None,'FINANCE_STRING_SCHEMA')
            if cell.get('t')=='inlineStr':return ''.join(x.text or '' for x in cell.iter(NS+'t'))
            need(cell.get('t')=='s','FINANCE_STRING_SCHEMA');raw=cell.findtext(NS+'v')
            need(raw is not None and raw.isdigit() and int(raw)<len(pool),'FINANCE_STRING_REFERENCE')
            return pool[int(raw)]
        with z.open('xl/worksheets/sheet1.xml') as stream:
            for _,element in etree.iterparse(shared.BoundedStream(stream,budget,pass_name),events=('end',),tag=NS+'row',resolve_entities=False,no_network=True):
                ordinal=int(element.get('r','0'));need(ordinal==len(rows)+2 if headers else ordinal==1,'FINANCE_ROW_GAP');cells={}
                for cell in element:
                    address=cell.get('r','');need(re.fullmatch(r'[A-Z]{1,3}'+str(ordinal),address) is not None,'FINANCE_CELL_POSITION')
                    col=re.sub('[0-9]','',address);need(col not in cells,'FINANCE_DUPLICATE_CELL');cells[col]=cell
                if ordinal==1:
                    for col,cell in cells.items():
                        if cell.get('t') not in ('s','inlineStr'):continue
                        label=text(cell)
                        if label in cfg['fields']:need(label not in headers,'FINANCE_DUPLICATE_HEADER');headers[label]=col
                    need(set(headers)==set(cfg['fields']),'FINANCE_HEADERS')
                else:
                    row={'excel_row':ordinal}
                    for field,col in headers.items():
                        cell=cells.get(col)
                        if field=='Store Code':
                            value=text(cell);need(bool(value) and len(value)<=16000,'FINANCE_STORE_SCHEMA');row['store']=value;schema[field]['observed']+=1
                        elif field=='Month':
                            value=state(cell);raw=value['value']
                            need(value['state']=='observed' and raw.isdigit() and 61<=int(raw)<=100000,'FINANCE_MONTH_SCHEMA')
                            month=(date(1899,12,30)+timedelta(days=int(raw))).isoformat();lo,hi=cfg['period_range']
                            need(month.endswith('-01') and lo<=month<=hi,'FINANCE_PERIOD_RANGE');row['month']=month;schema[field]['observed']+=1
                        else:
                            value=state(cell);number,quality=p.sales.numeric(value,allow_null=True)
                            if field=='FY' and number is not None and number!=number.to_integral_value():quality='invalid'
                            schema[field][quality]+=1;row['fy' if field=='FY' else field]=value
                    rows.append(row);budget.document(pass_name,0)
                element.clear()
                while element.getprevious() is not None:del element.getparent()[0]
                budget.check(4_194_304)
                if len(rows)==512:break
    need(len(rows)==512,'FINANCE_CANDIDATE_COUNT')
    return rows,{'candidate_rows':[2,513],'physical_rows':512,'fields':schema,'periods':sorted({r['month'] for r in rows}),
      'compatible':all(c['invalid']==0 for c in schema.values()),'full_workbook_schema_checked':False,'source_rows':cfg['source_rows']}


def select(rows):
    buckets={}
    for row in rows:
        key=(row['month'],p.fingerprint(row['fy']));bucket=buckets.setdefault(key,[])
        if len(bucket)<12:bucket.append(row)
    return [buckets[key] for key in sorted(buckets)]


def guard():
    import sys
    def audit(event,args):
        if event in ('socket.connect','sqlite3.connect','subprocess.Popen','os.system'):raise LIMIT.Blocked('FINANCE_EXTERNAL_IO_DENIED')
        if event=='open':
            name,mode,flags=args
            if isinstance(name,(str,bytes)) and (flags or 0)&(1|2|64|512|1024):need(Path(name).resolve()==REPORT.resolve(),'FINANCE_WRITE_DENIED')
    sys.addaudithook(audit)


def preflight():
    need(not REPORT.exists(),'FINANCE_PREFLIGHT_RETRY_DENIED');budget=LIMIT.Budget();report={'status':'incomplete','no_retry':True}
    try:
        for scenario in p.PROFILES:
            a,r,o=callbacks(scenario);p.authorize(a,r,o,scenario)
        pins(budget);budget.phase('finance_complete_candidate_preflight');budget.begin_pass('production');schema={}
        for scenario,cfg in p.PROFILES.items():
            rows,findings=read_candidates(EVIDENCE/cfg['workbook'],scenario,budget,'production');schema[scenario]=findings;del rows
        report['schema']=schema;need(all(x['compatible'] for x in schema.values()),'FINANCE_SCHEMA_INCOMPATIBLE')
        report.update({'status':'finance_preflight_passed','version':p.VERSION,'source_pins':{str(k.relative_to(ROOT)):v for k,v in PINS.items()},'implementation_sha256':implementation()})
    except Exception as exc:
        report['code']=exc.code if hasattr(exc,'code') else 'FINANCE_PREFLIGHT_FAILED'
        if isinstance(exc,LIMIT.Blocked):report['diagnostics']=exc.diagnostics
    finally:
        try:report['memory']=budget.summary()
        except LIMIT.Blocked as exc:report.update(status='incomplete',code=exc.code,diagnostics=exc.diagnostics)
        budget.close();REPORT.write_text(json.dumps(report,sort_keys=True,indent=2)+'\n')
    return report


def require_preflight(gate):
    need(gate.get('status')=='finance_preflight_passed' and gate.get('version')==p.VERSION,'FINANCE_PREFLIGHT_REQUIRED')
    need(gate.get('source_pins')=={str(k.relative_to(ROOT)):v for k,v in PINS.items()},'FINANCE_PREFLIGHT_PINS')
    need(gate.get('implementation_sha256')==implementation(),'FINANCE_PREFLIGHT_CODE')
    need(set(gate.get('schema',{}))==set(p.PROFILES),'FINANCE_PREFLIGHT_SCOPE')
    for scenario,entry in gate['schema'].items():
        need(entry.get('compatible') is True and entry.get('physical_rows')==512 and entry.get('candidate_rows')==[2,513],'FINANCE_PREFLIGHT_SCOPE')
        need(set(entry.get('fields',{}))==set(p.PROFILES[scenario]['fields']),'FINANCE_PREFLIGHT_FIELDS')
        for counts in entry['fields'].values():need(set(counts)=={'observed','missing','null','invalid'} and all(type(v) is int and 0<=v<=512 for v in counts.values()) and sum(counts.values())==512 and counts['invalid']==0,'FINANCE_PREFLIGHT_COUNTS')
        need(entry['fields']['Month']['observed']==512 and entry['fields']['Store Code']['observed']==512,'FINANCE_PREFLIGHT_REQUIRED_DIMENSION')
    mem=gate.get('memory',{});need(mem.get('cap_bytes')==64000000 and 0<mem.get('whole_run_accounted_peak_bytes',0)<=64000000 and 0<mem.get('elapsed_seconds',0)<=45,'FINANCE_PREFLIGHT_BOUND')


def validate(oracle_read,oracle_compare):
    budget=LIMIT.Budget();report={'status':'incomplete','no_retry':True};receipt=None;phase='pins';started=time.monotonic();timings={}
    def advance(name):
        nonlocal phase,started
        timings[phase]=round(time.monotonic()-started,6);budget.phase(name);phase=name;started=time.monotonic()
    try:
        need(REPORT.stat().st_size<=256*1024,'FINANCE_PREFLIGHT_RECEIPT_BOUND');receipt=REPORT.read_text();gate=json.loads(receipt);require_preflight(gate)
        for scenario in p.PROFILES:
            a,r,o=callbacks(scenario);p.authorize(a,r,o,scenario)
        pins(budget);advance('production_candidates');budget.begin_pass('production');schema={};outputs=[]
        for scenario,cfg in p.PROFILES.items():
            rows,findings=read_candidates(EVIDENCE/cfg['workbook'],scenario,budget,'production');need(findings==gate['schema'][scenario],'FINANCE_SCHEMA_CHANGED');schema[scenario]=findings
            for selected in select(rows):
                budget.check(8_388_608);a,r,o=callbacks(scenario);outputs.append(p.preview(a,r,o,scenario,selected))
            del rows,selected
        advance('independent_candidates');budget.begin_pass('oracle');truth=oracle_read(budget);advance('independent_comparison')
        checked=oracle_compare(outputs,truth,schema)
        need(checked['partitions']==len(outputs),'FINANCE_COMPARISON_INCOMPLETE')
        need(set(budget.passes)=={'production','oracle'} and all(v['documents']==1024 for v in budget.passes.values()),'FINANCE_PASS_COUNT')
        for path,digest in PRESERVED.items():need(hashlib.sha256(path.read_bytes()).hexdigest()==digest,'FINANCE_PRIOR_RECEIPT_CHANGED')
        manifests=[]
        for out in outputs:
            manifests.append({'source':out['source'],'partition':out['partition'],'coverage':out['coverage'],
              'observation_states':{s:sum(v['value_state']==s for v in out['observations']) for s in ('observed','missing','null','invalid')},
              'result_states':{v['metric']:v['value_state'] for v in out['results']},'private_result_sha256':p.fingerprint(out)})
        report={'status':'bounded_finance_independently_verified','version':p.VERSION,'independent_comparisons':checked,'candidate_schema':schema,
          'validated_partitions':manifests,'source_pins':{str(k.relative_to(ROOT)):v for k,v in PINS.items()},'implementation_sha256':implementation(),
          'finance_formula_definitions':p.FORMULAS,'base_rule':p.BASE_RULE,'source_values_persisted':False,'business_decisions_closed':0,'remaining_business_decisions':22,
          'sales_traffic_equivalence':False,'old_new_finance_join':False,'integration_or_deployment':False,
          'schema_extent':'complete ten-field checks within rows2–513 only; full-workbook schema excluded',
          'source_behavior':'raw sums -> configured signed base (-sum COGS) -> Finance-specific intermediate ratios; no final policy/sign/margin transformations',
          'source_defects_retained':'source zero guards / helper exception-to-zero documented; adapter states explicit, no silent zero/error masking'}
    except Exception as exc:
        report['code']=exc.code if hasattr(exc,'code') else 'FINANCE_ORACLE_FAILED'
        if isinstance(exc,LIMIT.Blocked):report['diagnostics']=exc.diagnostics
    finally:
        timings[phase]=round(time.monotonic()-started,6);report['phase_seconds']=timings
        try:report['memory']=budget.summary()
        except LIMIT.Blocked as exc:report.update(status='incomplete',code=exc.code,diagnostics=exc.diagnostics)
        budget.close()
        if receipt is not None:report['preflight_receipt_utf8']=receipt;report['preflight_receipt_sha256']=hashlib.sha256(receipt.encode()).hexdigest()
        REPORT.write_text(json.dumps(report,sort_keys=True,indent=2)+'\n')
    return report
