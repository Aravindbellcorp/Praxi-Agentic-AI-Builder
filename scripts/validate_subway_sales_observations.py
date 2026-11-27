"""One guarded, private Sales Actual prefix comparison; never persist source values."""
from copy import deepcopy
from datetime import date, timedelta
from decimal import Decimal, localcontext
import hashlib
import json
from pathlib import Path
import re
import time
import zipfile
from lxml import etree
from scripts import validate_subway_reference_snapshot as limits
from workflow_api import sales_observation_projection as p

ROOT=Path(__file__).resolve().parents[1]
EVIDENCE=ROOT/'.local/gap-evidence-20261123'
WORKBOOK=ROOT/'sales_master.xlsx'
REPORT=EVIDENCE/'subway-sales-observation-v1/VALIDATION-REPORT.json'
PRESERVED=EVIDENCE/'subway-procurement-domain-v1/VALIDATION-REPORT.json'
PRESERVED_SHA='95ba6640fe1ec8b607bbed2cab13ceb07580835f6a6578ef5f22f14acd4643cc'
PINS={WORKBOOK:p.SOURCE_SHA,
 EVIDENCE/'consolidated-business-mapping-v1/consolidated-mapping.json':p.MAPPING_SHA,
 EVIDENCE/'subway-ontology-architecture-v1/ontology-architecture.json':'e99551bbf593ab2a75259f6a595ae346a74c8b01e3bd63b21e7d8479bb8ce128',
 EVIDENCE/'pl.py':'bf3b7f41d356de2948d05fe368c3b4463c38a56e9bd83ec9442cbe7cae6b4d16',PRESERVED:PRESERVED_SHA}
NS='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
SHEET='xl/worksheets/sheet1.xml'
AOP_REPORT=EVIDENCE/'subway-sales-aop-v1/VALIDATION-REPORT.json'
COVERAGE_REPORT=EVIDENCE/'subway-sales-coverage-v1/VALIDATION-REPORT.json'
AOP_RECEIPT_SHA='fcd2c61d96948fa02f06ca898812d05ae06dad39a48bbc749b0f7287ec0dd06c'
ACTUAL_RECEIPT=REPORT
ACTUAL_RECEIPT_SHA='3944f6ede70eba41c4ccbdad87c7e7d3961a365a5c50321622a1a04b5b1179be'


def need(ok,code):
    if not ok:raise limits.Blocked(code)


def trusted_callbacks(scenario=p.SCENARIO):
    # Local acceptance test doubles, not deployed ownership or per-person IAM.
    auth={'subject':{'workspace_id':'client-subway','subject_id':'subway-client'},'roles':['viewer'],
          'permissions':['tools.read'],'scopes':['workspace:read'],'decision':'allow'}
    return auth,lambda *args:deepcopy(auth),lambda *_:deepcopy(p.profile(scenario)['source'])


def verify_pins(budget,scenario=p.SCENARIO):
    pins={**PINS,**({ACTUAL_RECEIPT:ACTUAL_RECEIPT_SHA} if scenario=='SALES_AOP' else {})}
    for path,expected in pins.items():
        h=hashlib.sha256()
        with path.open('rb') as stream:
            while chunk:=stream.read(65536):h.update(chunk);budget.check(1_048_576)
        need(h.hexdigest()==expected,'SALES_SOURCE_PIN_MISMATCH')
    del chunk


class BoundedStream:
    def __init__(self,stream,budget,pass_name,limit=2_097_152):self.stream=stream;self.budget=budget;self.name=pass_name;self.total=0;self.limit=limit
    def read(self,size=-1):
        need(0<=size<=65536,'SALES_XML_READ_UNBOUNDED')
        self.budget.check(4_194_304)
        value=self.stream.read(size);self.total+=len(value)
        need(self.total<=self.limit,'SALES_PREFIX_LIMIT')
        self.budget.passes[self.name]['expanded_bytes']+=len(value)
        need(self.budget.passes[self.name]['expanded_bytes']<=limits.MAX_BYTES,'SALES_PASS_INPUT_LIMIT')
        return value


def read_prefix(budget,scenario=p.SCENARIO,*,preflight=False,coverage=False):
    """Production lxml parser, exact numeric lexemes; only seven fields survive."""
    config=p.profile(scenario);sheet='xl/worksheets/sheet2.xml' if config['worksheet']=='UEM' else 'xl/worksheets/sheet3.xml' if scenario=='SALES_AOP' else SHEET
    need(not preflight or scenario=='SALES_AOP','SALES_PREFLIGHT_SCOPE')
    if not coverage:budget.begin_pass('production')
    rows=[];headers={};seen=0;periods=set()
    diagnostics={field:{state:0 for state in ('observed','missing','null','invalid')} for field in config['fields']}
    with zipfile.ZipFile(WORKBOOK) as z:
        need(len(z.namelist())==len(set(z.namelist())),'SALES_DUPLICATE_MEMBER')
        for member in ('xl/workbook.xml','xl/_rels/workbook.xml.rels'):
            need(z.getinfo(member).file_size<=65536,'SALES_METADATA_LIMIT')
        book=etree.fromstring(z.read('xl/workbook.xml'));rels=etree.fromstring(z.read('xl/_rels/workbook.xml.rels'))
        props=book.find(NS+'workbookPr')
        need(props is None or props.get('date1904','0') in ('0','false'),'SALES_DATE_SYSTEM_UNSUPPORTED')
        sheets=[s for s in book.iter(NS+'sheet') if s.get('name')==config['worksheet']]
        need(len(sheets)==1,'SALES_SHEET_INCOMPATIBLE')
        rid=sheets[0].get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
        need(any(x.get('Id')==rid and x.get('Target')=='/'+sheet for x in rels),'SALES_SHEET_INCOMPATIBLE')
        with z.open(sheet) as stream:
            for _,row in etree.iterparse(BoundedStream(stream,budget,'production',limits.MAX_BYTES if preflight else 2_097_152),events=('end',),tag=NS+'row',resolve_entities=False,no_network=True):
                number=int(row.get('r','0'));need(number==seen+2 if headers else number==1,'SALES_ROW_GAP')
                cells={}
                for cell in row:
                    address=cell.get('r','');need(re.fullmatch(r'[A-Z]{1,3}'+str(number),address) is not None,'SALES_CELL_POSITION')
                    column=re.sub('[0-9]','',address)
                    need(column not in cells,'SALES_DUPLICATE_CELL');cells[column]=cell
                if number==1:
                    for column,cell in cells.items():
                        text=''.join(cell.itertext()) if cell.get('t')=='inlineStr' else None
                        if text in config['fields']:
                            need(text not in headers,'SALES_DUPLICATE_HEADER');headers[text]=column
                    need(set(headers)==set(config['fields']),'SALES_HEADER_INCOMPATIBLE')
                else:
                    projected={'excel_row':number}
                    for field,column in headers.items():
                        cell=cells.get(column);raw=None if cell is None else cell.findtext(NS+'v')
                        state='missing' if cell is None or raw is None and cell.get('t','n')=='n' and cell.find(NS+'f') is None else 'observed' if cell.get('t','n')=='n' and cell.find(NS+'f') is None else 'invalid'
                        if (scenario=='SALES_AOP' or coverage) and cell is not None and raw is None and cell.get('t','n')=='n' and cell.find(NS+'f') is None:state='null'
                        if coverage and cell is not None and cell.get('t')=='inlineStr' and cell.find(NS+'f') is None and not ''.join(cell.itertext()):state='null'
                        if field=='Month' and config['worksheet']=='UEM':
                            need(state in ('missing','null'),'SALES_UEM_PERIOD_SCHEMA')
                            projected['month']=None;projected['month_state']=state;diagnostics[field][state]+=1
                        elif field=='Month':
                            need(state=='observed' and raw is not None and re.fullmatch(r'\d+',raw) is not None,'SALES_PERIOD_SCHEMA')
                            serial=int(raw);need(61<=serial<=100000,'SALES_PERIOD_SCHEMA')
                            month=(date(1899,12,30)+timedelta(days=serial)).isoformat()
                            need(month.endswith('-01'),'SALES_PERIOD_SCHEMA')
                            if scenario=='SALES_AOP':need('2025-04-01'<=month<='2026-03-01','SALES_AOP_PERIOD_COVERAGE')
                            if coverage and scenario==p.SCENARIO:need('2023-04-01'<=month<='2026-01-01','SALES_ACTUAL_PERIOD_COVERAGE')
                            projected['month']=month;periods.add(month);diagnostics[field]['observed']+=1
                        else:
                            projected[field]={'state':state,'value':raw if state=='observed' else None}
                            _,quality=p.numeric(projected[field],allow_null=scenario=='SALES_AOP' or coverage);diagnostics[field][quality]+=1
                    seen+=1
                    if not preflight:rows.append(projected)
                    budget.passes['production']['documents']+=1
                    need(budget.passes['production']['documents']<=limits.MAX_DOCUMENTS,'SALES_ROW_LIMIT')
                    need(seen<=config['expected_rows'],'SALES_ROW_LIMIT')
                    del projected
                row.clear()
                while row.getprevious() is not None:del row.getparent()[0]
                budget.check(4_194_304)
                if coverage and len(rows)==(494 if config['worksheet']=='UEM' else 512):break
                if not coverage and not preflight and len(rows)==p.ROW_COUNT:break
    if coverage:
        need(len(rows)==(494 if config['worksheet']=='UEM' else 512),'SALES_COVERAGE_CANDIDATE_GAP')
        return {'rows':rows,'schema':{'physical_rows':len(rows),'row_range':[2,495 if config['worksheet']=='UEM' else 513],
         'fields':diagnostics,'periods':sorted(periods),'full_source_scanned':False,'source_expected_rows':config['expected_rows']}}
    if preflight:
        need(seen==config['expected_rows'],'SALES_PREFLIGHT_ROW_COUNT')
        return {'compatible':all(v['invalid']==0 for v in diagnostics.values()),'physical_rows':seen,'fields':diagnostics,'periods':sorted(periods),
          'worksheet':'AOP','scenario_id':'SALES_AOP','scenario_kind':'plan','scenario_authority':'pinned worksheet/mapping; no row scenario inference',
          'identity':'workbook_sha256 + worksheet + original Excel_row','date_system':'1900','source_values_retained':False,
          'business_key_duplicates':'not inspected or deduplicated; consolidated evidence: 732 normalized / 660 full-label extras'}
    need(len(rows)==p.ROW_COUNT,'SALES_ROW_GAP')
    return rows


def install_guard(scenario=p.SCENARIO,*,coverage=False):
    report_path=COVERAGE_REPORT if coverage else AOP_REPORT if scenario=='SALES_AOP' else REPORT
    import sys
    def audit(event,args):
        if event in {'socket.connect','sqlite3.connect','subprocess.Popen','os.system'}:raise limits.Blocked('SALES_EXTERNAL_IO_DENIED')
        if event=='open':
            path,mode,flags=args
            if isinstance(path,(str,bytes)) and (flags or 0)&(1|2|64|512|1024):
                need(Path(path).resolve()==report_path.resolve(),'SALES_WRITE_DENIED')
    sys.addaudithook(audit)


def validate(oracle_read,oracle_compare,*,scenario=p.SCENARIO):
    """Oracle functions live only in the approved test module."""
    config=p.profile(scenario);report_path=AOP_REPORT if scenario=='SALES_AOP' else REPORT
    preflight_receipt=None
    budget=limits.Budget();timings={};started=time.monotonic();phase='pins';report={'status':'incomplete'}
    def advance(name):
        nonlocal phase,started
        timings[phase]=round(time.monotonic()-started,6);budget.phase(name);phase=name;started=time.monotonic()
    try:
        if scenario=='SALES_AOP':
            need(report_path.stat().st_size<=256*1024,'SALES_PREFLIGHT_RECEIPT_LIMIT')
            preflight_receipt=report_path.read_text();require_preflight(json.loads(preflight_receipt))
        auth,resolve,owned=trusted_callbacks(scenario);p.authorize(auth,resolve,owned,scenario)
        verify_pins(budget,scenario);advance('production_prefix')
        rows=read_prefix(budget,scenario);advance('private_projection')
        budget.check(8_388_608);result=p.preview(auth,resolve,owned,rows,deepcopy(p.FORMULAS),scenario=scenario)
        del rows;advance('independent_prefix')
        truth=oracle_read(WORKBOOK,budget,scenario=scenario);advance('independent_comparison')
        comparisons=oracle_compare(result,truth,scenario=scenario)
        need(comparisons=={'observations':72,'ratios':3,'identities':12,'periods':12},'SALES_COMPARISON_INCOMPLETE')
        p.authorize(auth,resolve,owned,scenario)
        need(hashlib.sha256(PRESERVED.read_bytes()).hexdigest()==PRESERVED_SHA,'PROCUREMENT_RECEIPT_CHANGED')
        need(set(budget.passes)=={'production','oracle'} and all(v['documents']==12 for v in budget.passes.values()),'SALES_PASS_COUNT')
        report={'status':'bounded_offline_slice_verified','production_integration':False,
          'source_pins':{str(k.relative_to(ROOT)):v for k,v in {**PINS,**({ACTUAL_RECEIPT:ACTUAL_RECEIPT_SHA} if scenario=='SALES_AOP' else {})}.items()},'version':config['version'],
          'comparisons':comparisons,'coverage':result['coverage'],'formula_lineage':deepcopy(p.FORMULAS),
          'value_states':{state:sum(o['value']['value_state']==state for o in result['observations']) for state in (('observed','missing','null','invalid') if scenario=='SALES_AOP' else ('observed','missing','invalid'))},
          'ratio_states':{r['metric']:r['value_state'] for r in result['results']},
          'private_result_sha256':p.fingerprint(result),'source_values_persisted':False,
          'procurement_acceptance':'RECEIPT-BOUND COMPOSED ACCEPTANCE — NOT MONOLITHIC ACCEPTANCE',
          'business_decisions_closed':0,'remaining_business_decisions':22,
          'implementation_sha256':implementation_pins(),
          'oracle':'independent stdlib XML projection, typed rational raw values and ratios; ZIP decode shared; no production parser or query evaluator',
          'oracle_precision_policy':'exact Fraction raw values; ratio relative/absolute tolerance 1e-36 for existing Decimal38 evaluator',
          'accounting_reservation':'4 MiB XML/parser envelope with 2 MiB per-prefix input ceiling; metadata members <=64 KiB; helper admission 8 MiB; original tracing and scratch overhead included'}
    except Exception as exc:
        report={'status':'incomplete','code':exc.code if hasattr(exc,'code') else 'SALES_VALIDATION_FAILED','no_retry':True}
        if isinstance(exc,limits.Blocked):report['diagnostics']=exc.diagnostics
    finally:
        timings[phase]=round(time.monotonic()-started,6);report['phase_seconds']=timings
        try:report['memory']=budget.summary()
        except limits.Blocked as exc:report['status']='incomplete';report['code']=exc.code;report['diagnostics']=exc.diagnostics
        budget.close()
        if preflight_receipt is not None:
            report['preflight_receipt_utf8']=preflight_receipt;report['preflight_receipt_sha256']=hashlib.sha256(preflight_receipt.encode()).hexdigest()
        report_path.write_text(json.dumps(report,sort_keys=True,indent=2)+'\n')
    return report



def implementation_pins():
    return {name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in (
      'workflow_api/sales_observation_projection.py','scripts/validate_subway_sales_observations.py','tests/test_sales_observation_projection.py')}


def preflight_aop():
    """One complete schema scan, independently bounded before prefix acceptance."""
    need(not AOP_REPORT.exists(),'SALES_PREFLIGHT_RETRY_DENIED')
    budget=limits.Budget();report={'status':'incomplete','no_retry':True}
    try:
        auth,resolve,owned=trusted_callbacks('SALES_AOP');p.authorize(auth,resolve,owned,'SALES_AOP')
        verify_pins(budget,'SALES_AOP');budget.phase('aop_schema_preflight')
        findings=read_prefix(budget,'SALES_AOP',preflight=True)
        report['schema']=findings
        need(findings['compatible'],'SALES_AOP_SCHEMA_INCOMPATIBLE')
        p.authorize(auth,resolve,owned,'SALES_AOP')
        report.update({'status':'aop_schema_preflight_passed','version':p.AOP_VERSION,
          'source_pins':{str(k.relative_to(ROOT)):v for k,v in {**PINS,ACTUAL_RECEIPT:ACTUAL_RECEIPT_SHA}.items()},
          'implementation_sha256':implementation_pins()})
    except Exception as exc:
        report['code']=exc.code if hasattr(exc,'code') else 'SALES_PREFLIGHT_FAILED'
        if isinstance(exc,limits.Blocked):report['diagnostics']=exc.diagnostics
    finally:
        try:report['memory']=budget.summary()
        except limits.Blocked as exc:report['status']='incomplete';report['code']=exc.code;report['diagnostics']=exc.diagnostics
        budget.close();AOP_REPORT.write_text(json.dumps(report,sort_keys=True,indent=2)+'\n')
    return report



def require_preflight(gate):
    need(gate.get('status')=='aop_schema_preflight_passed' and gate.get('version')==p.AOP_VERSION,'SALES_PREFLIGHT_REQUIRED')
    need(gate.get('source_pins')=={str(k.relative_to(ROOT)):v for k,v in {**PINS,ACTUAL_RECEIPT:ACTUAL_RECEIPT_SHA}.items()},'SALES_PREFLIGHT_SOURCE_CHANGED')
    need(gate.get('implementation_sha256')==implementation_pins(),'SALES_PREFLIGHT_CODE_CHANGED')
    schema=gate.get('schema',{});memory=gate.get('memory',{})
    need(schema.get('compatible') is True and schema.get('physical_rows')==17082 and schema.get('worksheet')=='AOP'
         and schema.get('scenario_id')=='SALES_AOP' and schema.get('scenario_kind')=='plan' and schema.get('date_system')=='1900','SALES_PREFLIGHT_SCHEMA_CHANGED')
    fields=schema.get('fields',{})
    need(set(fields)==set(p.AOP_FIELDS),'SALES_PREFLIGHT_FIELDS_CHANGED')
    for counts in fields.values():
        need(set(counts)=={'observed','missing','null','invalid'} and all(type(x) is int and x>=0 for x in counts.values())
             and sum(counts.values())==17082 and counts['invalid']==0,'SALES_PREFLIGHT_COUNTS_CHANGED')
    need(fields['Month']['observed']==17082,'SALES_PREFLIGHT_PERIOD_CHANGED')
    need(schema.get('periods')==[f'2025-{m:02}-01' for m in range(4,13)]+[f'2026-{m:02}-01' for m in range(1,4)],'SALES_PREFLIGHT_PERIOD_CHANGED')
    need(memory.get('cap_bytes')==64_000_000 and 0<memory.get('whole_run_accounted_peak_bytes',0)<=64_000_000
         and 0<memory.get('elapsed_seconds',0)<=45,'SALES_PREFLIGHT_BOUND_CHANGED')



def select_coverage(candidates):
    """Deterministic technical partitions; no clean-value or business-key filters."""
    result=[]
    for worksheet,scenario in (('Actual','SALES_ACTUAL'),('AOP','SALES_AOP')):
        buckets={}
        for row in candidates[worksheet]['rows']:
            bucket=buckets.setdefault(row['month'],[])
            if len(bucket)<p.ROW_COUNT:bucket.append(row)
        for month in sorted(buckets):result.append((scenario,buckets[month]))
    for scenario,start in (('SALES_UEM_BEFORE_SUBTOTAL',2),('SALES_UEM_AFTER_SUBTOTAL',464)):
        selected=[row for row in candidates['UEM']['rows'] if start<=row['excel_row']<start+24]
        need(len(selected)==24,'SALES_UEM_PARTITION_GAP')
        result.extend((scenario,selected[i:i+12]) for i in (0,12))
    return result


OBSERVED_BEHAVIOR_LEDGER=[
 {'mapping_ref':'Q_TRAFFIC','behavior':'Sales and P&L Traffic definitions disagree; no substitution','action':'preserved; no P&L implementation'},
 {'mapping_ref':'Q_AMEX','behavior':'without-Amex source labels do not establish the claimed exclusion','action':'preserved; no cohort filter execution/correction'},
 {'mapping_ref':'SALES_SHARE_UNITS','behavior':'stored Delivery share fractions differ in scale from source calculation percentage points','action':'preserved; no share calculation in this increment'},
 {'mapping_ref':'pl:F1475/pl:F1493/pl:F1511','behavior':'source zero guards return zero','action':'lineage retained; explicit zero_denominator remains the established adapter behavior'}]


def validate_coverage(oracle_read,oracle_compare):
    """One receipt with independently reproduced partition selection and source truth."""
    need(not COVERAGE_REPORT.exists(),'SALES_COVERAGE_RETRY_DENIED')
    budget=limits.Budget();report={'status':'incomplete','no_retry':True};timings={};phase='pins';began=time.monotonic()
    def advance(name):
        nonlocal phase,began
        timings[phase]=round(time.monotonic()-began,6);budget.phase(name);phase=name;began=time.monotonic()
    try:
        for scenario in ('SALES_ACTUAL','SALES_AOP','SALES_UEM_BEFORE_SUBTOTAL','SALES_UEM_AFTER_SUBTOTAL'):
            auth,resolve,owned=trusted_callbacks(scenario);p.authorize(auth,resolve,owned,scenario)
        verify_pins(budget,'SALES_AOP')
        need(hashlib.sha256(AOP_REPORT.read_bytes()).hexdigest()==AOP_RECEIPT_SHA,'SALES_AOP_RECEIPT_CHANGED')
        workbook_stat=WORKBOOK.stat();advance('production_candidates');budget.begin_pass('production')
        candidates={sheet:read_prefix(budget,scenario,coverage=True) for sheet,scenario in (
          ('Actual','SALES_ACTUAL'),('AOP','SALES_AOP'),('UEM','SALES_UEM_BEFORE_SUBTOTAL'))}
        schema={sheet:data['schema'] for sheet,data in candidates.items()}
        selected=select_coverage(candidates);advance('private_partitions');outputs=[]
        for scenario,rows in selected:
            budget.check(8_388_608);auth,resolve,owned=trusted_callbacks(scenario)
            manifest=p.partition_manifest(scenario,rows)
            outputs.append(p.preview(auth,resolve,owned,rows,{} if scenario.startswith('SALES_UEM_') else deepcopy(p.FORMULAS),scenario=scenario,partition=manifest))
        del candidates,selected,rows
        import gc
        gc.collect();advance('independent_candidates');budget.begin_pass('oracle')
        truth=oracle_read(WORKBOOK,budget);advance('independent_comparison')
        independent=oracle_compare(outputs,truth,schema)
        need(independent['partitions']==len(outputs),'SALES_COVERAGE_INCOMPLETE')
        after=WORKBOOK.stat()
        need((workbook_stat.st_ino,workbook_stat.st_size,workbook_stat.st_mtime_ns)==(after.st_ino,after.st_size,after.st_mtime_ns),'SALES_SOURCE_CHANGED')
        need(set(budget.passes)=={'production','oracle'} and all(v['documents']==1518 for v in budget.passes.values()),'SALES_COVERAGE_PASS_COUNT')
        for scenario in ('SALES_ACTUAL','SALES_AOP','SALES_UEM_BEFORE_SUBTOTAL','SALES_UEM_AFTER_SUBTOTAL'):
            auth,resolve,owned=trusted_callbacks(scenario);p.authorize(auth,resolve,owned,scenario)
        for receipt,digest in ((ACTUAL_RECEIPT,ACTUAL_RECEIPT_SHA),(AOP_REPORT,AOP_RECEIPT_SHA),(PRESERVED,PRESERVED_SHA)):
            need(hashlib.sha256(receipt.read_bytes()).hexdigest()==digest,'SALES_PREVIOUS_RECEIPT_CHANGED')
        manifests=[]
        for out in outputs:
            manifests.append({'partition':out['coverage']['partition'],'source':out['source'],'coverage':out['coverage'],
             'independently_checked_observations':len(out['observations']),'independently_checked_results':len(out['results']),
             'value_states':{state:sum(o['value']['value_state']==state for o in out['observations']) for state in ('observed','missing','null','invalid')},
             'metric_states':{r['metric']:r['value_state'] for r in out['results']},
             'metric_definition_ids':{r['metric']:r['definition_ref']['formula_id'] for r in out['results']},
             'private_result_sha256':p.fingerprint(out)})
        report={'status':'bounded_sales_coverage_independently_verified','version':p.COVERAGE_VERSION,
          'source_pins':{str(k.relative_to(ROOT)):v for k,v in {**PINS,ACTUAL_RECEIPT:ACTUAL_RECEIPT_SHA,AOP_REPORT:AOP_RECEIPT_SHA}.items()},
          'implementation_sha256':implementation_pins(),'independent_comparisons':independent,
          'candidate_schema_coverage':schema,'validated_partitions':manifests,'source_values_persisted':False,
          'mapped_reporting_definitions':p.REPORTING_FORMULAS,'observed_behavior_ledger':OBSERVED_BEHAVIOR_LEDGER,
          'observed_behavior_ledger_mapping_sha256':p.MAPPING_SHA,'remaining_business_decisions':22,'business_decisions_closed':0,
          'production_integration':False,'selection':'first12_per_observed_month_within_rows2_513; separate UEM rows2_25/464_487',
          'structural_rows461_463':'schema checked only; never facts; no benchmark aggregates',
          'limits':{'deadline_seconds':45,'accounted_bytes':64_000_000,'page_rows':12,'page_bytes':256*1024,'member_prefix_bytes':2_097_152},
          'scope':'candidate windows only, not complete source/month/store populations; repeated business keys unresolved; no Actual/AOP or P&L comparison',
          'oracle':'stdlib XML/Fraction; independent source parsing/selection/identity/populations/values/metrics; ZIP decode and frozen source configuration shared'}
    except Exception as exc:
        report['code']=exc.code if hasattr(exc,'code') else 'SALES_COVERAGE_COMPARISON_FAILED'
        if isinstance(exc,limits.Blocked):report['diagnostics']=exc.diagnostics
    finally:
        timings[phase]=round(time.monotonic()-began,6);report['phase_seconds']=timings
        try:report['memory']=budget.summary()
        except limits.Blocked as exc:report['status']='incomplete';report['code']=exc.code;report['diagnostics']=exc.diagnostics
        budget.close();COVERAGE_REPORT.write_text(json.dumps(report,sort_keys=True,indent=2)+'\n')
    return report


# Full-static administrative preflight. This is deliberately not a package grant:
# querying business values still requires the existing Registry/runtime path.
STATIC_SCOPE = ROOT/'openspec/changes/subway-full-static-ontology/STATIC-ARTIFACT-SCOPE.json'
STATIC_SCOPE_SHA = '65395f39ac382caa1b46170934b9fe1401d2870c977d78f2a4ed614f7e13d6ed'
STATIC_APPROVAL = Path('/home/raf/.codex/attachments/f34e3c45-aca6-4d54-afdd-f85b760a44e8/Pasted text.txt')
STATIC_APPROVAL_SHA = '3efe1300916dbbf11f0504796cb6ab72d6e697d705217c4d833579ed082c42fd'
STATIC_PREFLIGHT_VERSION = 'subway.full-static.integrity.v1'


def static_operator_scope(auth, resolve_current):
    """Exact local operator approval; never a DataSources or runtime grant.

    The resolver is supplied by the trusted operator harness, never by a request
    payload. Re-read approval at each bounded continuation to observe revocation.
    No source payload or source-derived value is included in authorization state.
    """
    current = p.authority._authority(auth, resolve_current)
    need(current['subject'] == {'workspace_id':'client-subway', 'subject_id':'subway-client'},
         'STATIC_OPERATOR_OWNER_DENIED')
    need(STATIC_APPROVAL.is_file() and not STATIC_APPROVAL.is_symlink(), 'STATIC_APPROVAL_UNAVAILABLE')
    need(STATIC_APPROVAL.stat().st_size <= 32768, 'STATIC_APPROVAL_SIZE')
    need(hashlib.sha256(STATIC_APPROVAL.read_bytes()).hexdigest() == STATIC_APPROVAL_SHA,
         'STATIC_APPROVAL_STALE')
    return current


def static_scope(auth, resolve_current):
    static_operator_scope(auth, resolve_current)
    need(not STATIC_SCOPE.is_symlink() and STATIC_SCOPE.stat().st_size <= 2_097_152,
         'STATIC_SCOPE_SIZE')
    raw = STATIC_SCOPE.read_bytes()
    need(hashlib.sha256(raw).hexdigest() == STATIC_SCOPE_SHA, 'STATIC_SCOPE_STALE')
    scope = json.loads(raw)
    need(len(scope['artifacts']) == 28 and
         len({a['path'] for a in scope['artifacts']}) == 28, 'STATIC_SCOPE_INCOMPLETE')
    return scope


def static_integrity_job(auth, resolve_current, artifact_index):
    """One complete pinned artifact, two bounded independent digest passes.

    Pass two uses readinto and a separately allocated buffer, not the production
    digest or its bytes as expected evidence. No archive member is decoded here.
    All records remain pending semantic disposition until later complete passes.
    """
    budget = limits.Budget()
    cpu_start = time.process_time()
    try:
        scope = static_scope(auth, resolve_current)
        need(type(artifact_index) is int and 0 <= artifact_index < 28, 'STATIC_ARTIFACT_UNSUPPORTED')
        artifact = scope['artifacts'][artifact_index]
        path = Path(artifact['path'])
        need(path.is_absolute() and path.is_relative_to(ROOT) and not path.is_symlink(), 'STATIC_PATH_DENIED')
        need(path.resolve() == path, 'STATIC_PATH_DENIED')
        need(path.is_file(), 'STATIC_ARTIFACT_MISSING')
        before = path.stat()
        stamp = lambda s: (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
        need(before.st_size == artifact['bytes_metadata_only'], 'STATIC_SOURCE_SIZE_MISMATCH')
        digests = []; counts = []; phases = {}
        for phase in ('production_integrity', 'independent_integrity'):
            static_operator_scope(auth, resolve_current)
            budget.phase(phase); began = time.monotonic(); digest = hashlib.sha256(); total = 0
            with path.open('rb', buffering=0) as stream:
                import os
                need(stamp(os.fstat(stream.fileno())) == stamp(before), 'STATIC_SOURCE_CHANGED')
                if phase == 'production_integrity':
                    while True:
                        static_operator_scope(auth, resolve_current); budget.check(2_097_152)
                        chunk = stream.read(1_048_576)
                        if not chunk: break
                        digest.update(chunk); total += len(chunk)
                    del chunk
                else:
                    buffer = bytearray(1_048_576)
                    while True:
                        static_operator_scope(auth, resolve_current); budget.check(2_097_152)
                        size = stream.readinto(buffer)
                        if not size: break
                        digest.update(memoryview(buffer)[:size]); total += size
                    del buffer
                need(stamp(os.fstat(stream.fileno())) == stamp(before), 'STATIC_SOURCE_CHANGED')
            digests.append(digest.hexdigest()); counts.append(total)
            phases[phase] = round(time.monotonic()-began, 6)
            need(total == before.st_size, 'STATIC_INCOMPLETE_ARTIFACT')
            need(digests[-1] == artifact['expected_sha256'], 'STATIC_SOURCE_PIN_MISMATCH')
        static_scope(auth, resolve_current)
        need(stamp(path.stat()) == stamp(before), 'STATIC_SOURCE_CHANGED')
        need(digests[0] == digests[1], 'STATIC_INDEPENDENT_DIGEST_DISAGREEMENT')
        memory = budget.summary()
        return {'version': STATIC_PREFLIGHT_VERSION, 'artifact_index': artifact_index,
                'path': str(path.relative_to(ROOT)), 'kind':artifact['kind'],
                'expected_sha256':artifact['expected_sha256'], 'actual_sha256':digests[0],
                'independent_sha256':digests[1], 'bytes_per_pass':counts,
                'status':'integrity_verified_population_pending', 'business_values_retained':False,
                'phase_seconds':phases, 'cpu_seconds':round(time.process_time()-cpu_start,6),
                'memory':memory}
    except Exception as exc:
        # Preserve bounded diagnostics on failure; never attach source values.
        try:
            memory = budget.summary()
        except limits.Blocked:
            memory = {'elapsed_seconds':round(time.monotonic()-budget.started,6),
                      'phases':deepcopy(budget.phases)}
        if hasattr(exc, 'diagnostics'):
            exc.diagnostics = {**exc.diagnostics, 'memory':memory,
                               'cpu_seconds':round(time.process_time()-cpu_start,6)}
        raise
    finally:
        budget.close()


def static_sales_schema_job(auth, resolve_current, worksheet, independent_scan, integrity_receipt):
    """Complete consumed-field preflight; no values, labels or sums retained.

    One whole worksheet per job, with independent XML reader supplied by the
    acceptance tests. Does not invoke or widen a legacy preview population.
    """
    budget=limits.Budget(); cpu_start=time.process_time()
    try:
        scope=static_scope(auth,resolve_current); artifact=scope['artifacts'][5]
        need(artifact['path']==str(WORKBOOK) and artifact['expected_sha256']==p.SOURCE_SHA,'STATIC_SALES_SCOPE')
        need(integrity_receipt['status']=='integrity_verified_population_pending' and
             integrity_receipt['actual_sha256']==integrity_receipt['independent_sha256']==p.SOURCE_SHA and
             integrity_receipt['artifact_index']==5,'STATIC_INTEGRITY_REQUIRED')
        sheets={s['worksheet']:s for s in artifact['worksheets']}
        need(worksheet in sheets,'STATIC_WORKSHEET_DENIED')
        config=sheets[worksheet]; path=Path(artifact['path']);before=path.stat()
        stamp=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
        need(before.st_size==artifact['bytes_metadata_only'],'STATIC_SOURCE_CHANGED')
        expected_fields={'Month',*p.MEASURES}
        expected_member={'Actual':'xl/worksheets/sheet1.xml','UEM':'xl/worksheets/sheet2.xml','AOP':'xl/worksheets/sheet3.xml'}[worksheet]
        def continuation():
            static_operator_scope(auth,resolve_current);budget.check(8_388_608)
            need(stamp(path.stat())==stamp(before),'STATIC_SOURCE_CHANGED')
        budget.phase('production_schema');began=time.monotonic()
        counts={f:{k:0 for k in ('observed','missing','null','formula','error','unsupported')} for f in expected_fields}
        headers={};physical=0;structural=0;cell_count=0;digest=hashlib.sha256();last=0
        with zipfile.ZipFile(path) as archive:
            names=archive.namelist();need(len(names)==len(set(names)),'STATIC_DUPLICATE_MEMBER')
            for name in ('xl/workbook.xml','xl/_rels/workbook.xml.rels'):
                need(archive.getinfo(name).file_size<=65536,'STATIC_METADATA_SIZE')
            book=etree.fromstring(archive.read('xl/workbook.xml'));rels=etree.fromstring(archive.read('xl/_rels/workbook.xml.rels'))
            selected=[s for s in book.iter(NS+'sheet') if s.get('name')==worksheet]
            need(len(selected)==1,'STATIC_WORKSHEET_IDENTITY')
            rid=selected[0].get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
            need(any(r.get('Id')==rid and r.get('Target')=='/'+expected_member for r in rels),'STATIC_WORKSHEET_IDENTITY')
            props=book.find(NS+'workbookPr')
            need(props is None or props.get('date1904','0') in ('0','false'),'STATIC_DATE_SYSTEM')
            class Reader:
                def read(self,size):
                    need(0<=size<=65536,'STATIC_XML_READ_BOUND');continuation()
                    return stream.read(size)
            with archive.open(expected_member) as stream:
                for _,row in etree.iterparse(Reader(),events=('end',),tag=NS+'row',resolve_entities=False,no_network=True):
                    ordinal=int(row.get('r','0'));need(ordinal==last+1,'STATIC_ROW_GAP');last=ordinal
                    cells={}
                    for cell in row:
                        address=cell.get('r','');need(re.fullmatch(r'[A-Z]{1,3}'+str(ordinal),address) is not None,'STATIC_CELL_POSITION')
                        column=re.sub('[0-9]','',address);need(column not in cells,'STATIC_DUPLICATE_CELL');cells[column]=cell
                    cell_count+=len(cells)
                    if ordinal==1:
                        for column,cell in cells.items():
                            text=''.join(cell.itertext()) if cell.get('t')=='inlineStr' else None
                            if text in expected_fields:
                                need(text not in headers,'STATIC_DUPLICATE_HEADER');headers[text]=column
                        need(set(headers)==expected_fields,'STATIC_CONSUMED_HEADER_INCOMPATIBLE')
                    else:
                        physical+=1
                        is_structural=worksheet=='UEM' and 461<=ordinal<=463
                        if is_structural:structural+=1
                        else:
                            for field,column in sorted(headers.items()):
                                cell=cells.get(column);raw=None if cell is None else cell.findtext(NS+'v')
                                if cell is None:state='missing'
                                elif cell.find(NS+'f') is not None:state='formula'
                                elif cell.get('t')=='e':state='error'
                                elif cell.get('t','n')=='n':state='null' if raw is None else 'observed' if re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?',raw) else 'unsupported'
                                elif cell.get('t')=='inlineStr' and not ''.join(cell.itertext()):state='null'
                                else:state='unsupported'
                                counts[field][state]+=1
                                # Private lexical evidence is hashed then discarded, never serialized.
                                token=[ordinal,field,state,raw if state=='observed' else None]
                                digest.update(json.dumps(token,separators=(',',':')).encode());digest.update(b'\n')
                    row.clear()
                    while row.getprevious() is not None:del row.getparent()[0]
                    budget.check(8_388_608)
        production={'physical_data_rows':physical,'header_rows':1,'structural_rows':structural,'cell_count':cell_count,
                    'consumed_fields':counts,'private_consumed_digest_sha256':digest.hexdigest(),'last_excel_row':last}
        need(physical==config['rows'],'STATIC_POPULATION_COUNT_MISMATCH')
        production_seconds=round(time.monotonic()-began,6)
        budget.phase('independent_schema');began=time.monotonic()
        oracle=independent_scan(path,expected_member,worksheet,continuation)
        need(production==oracle,'STATIC_SCHEMA_ORACLE_DISAGREEMENT')
        independent_seconds=round(time.monotonic()-began,6)
        continuation();static_scope(auth,resolve_current)
        compatible=all(not counts[f][state] for f in counts for state in ('formula','error','unsupported'))
        need(compatible,'STATIC_CONSUMED_SCHEMA_INCOMPATIBLE')
        return {'version':'subway.full-static.sales-schema.v1','worksheet':worksheet,
                'snapshot_sha256':p.SOURCE_SHA,'status':'complete_consumed_schema_verified_observations_pending',
                'independent_comparison':'exact','coverage':production,'business_values_retained':False,
                'phase_seconds':{'production_schema':production_seconds,'independent_schema':independent_seconds},
                'cpu_seconds':round(time.process_time()-cpu_start,6),'memory':budget.summary()}
    except Exception as exc:
        if hasattr(exc,'diagnostics'):
            exc.diagnostics={**exc.diagnostics,'elapsed_seconds':round(time.monotonic()-budget.started,6),
                             'memory_phases':deepcopy(budget.phases)}
            if 'production' in locals():exc.diagnostics['schema_counts']=production
        raise
    finally:budget.close()


WORKSHEET_VERSION='subway.static-worksheet.streaming.v2'
WORKSHEET_PARTITION_ROWS=1024
WORKSHEET_FIELDS=('Month',*p.MEASURES)
WORKSHEET_STATES=('observed','missing','null','formula','error','unsupported')
_NUMBER=re.compile(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?\Z')


def worksheet_job_boundary(budget,name):
    """New authorized job, same live tracemalloc lifetime and parser allocations.

    No tracing stop/start or hidden parser state between partitions. The completed
    job must pass before resetting its deadline. Live allocations remain traced.
    """
    prior=budget.summary()
    budget.started=time.monotonic();budget.deadline=budget.started+45
    budget.phases={};budget.phase(name)
    return prior


def worksheet_cell(cell,strings):
    if cell is None:return ('missing',None,None,None)
    kind=cell.get('t','n');raw=cell.findtext(NS+'v');formula=cell.findtext(NS+'f')
    inline=''.join(cell.itertext()) if kind=='inlineStr' else None
    if kind=='s':
        need(raw is not None and raw.isdigit() and int(raw)<len(strings),'STATIC_SHARED_STRING_INDEX')
        inline=strings[int(raw)]
    if formula is not None:return ('formula',raw,formula,inline)
    if kind=='e':return ('error',raw,None,None)
    if kind in ('inlineStr','s'):return ('null' if inline=='' else 'unsupported',None,None,inline)
    if kind!='n':return ('unsupported',raw,None,None)
    if raw is None:return ('null',None,None,None)
    return ('observed' if len(raw)<=160 and _NUMBER.fullmatch(raw) else 'unsupported',raw,None,None)


def worksheet_stream_pass(path,worksheet,expected_rows,check_authority,*,partition_rows=WORKSHEET_PARTITION_ROWS,profile=None):
    """One continuous production pass. Only bounded private partition summaries survive.

    XML prefetch is charged to the job performing the read, even when it contains
    bytes for a subsequent partition. Every physical row is decoded once; no seek,
    restart, decompression replay or retained raw-row projection is used.
    """
    import struct
    budget=limits.Budget();cpu=time.process_time();parts=[];jobs=[];timings={}
    def timed(name,start):timings[name]=timings.get(name,0)+time.perf_counter()-start
    try:
        need(type(partition_rows) is int and 1<=partition_rows<=1024,'STATIC_PARTITION_BOUND')
        check_authority();budget.phase('workbook_initialization');start=time.perf_counter()
        with zipfile.ZipFile(path) as archive:
            names=archive.namelist();need(len(names)==len(set(names)),'STATIC_DUPLICATE_MEMBER')
            for name in ('xl/workbook.xml','xl/_rels/workbook.xml.rels'):
                need(archive.getinfo(name).file_size<=65536,'STATIC_METADATA_SIZE')
            book=etree.fromstring(archive.read('xl/workbook.xml'));rels=etree.fromstring(archive.read('xl/_rels/workbook.xml.rels'))
            found=[x for x in book.iter(NS+'sheet') if x.get('name')==worksheet];need(len(found)==1,'STATIC_WORKSHEET_IDENTITY')
            props=book.find(NS+'workbookPr');need(props is None or props.get('date1904','0') in ('0','false'),'STATIC_DATE_SYSTEM')
            rid=found[0].get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
            targets=[x.get('Target') for x in rels if x.get('Id')==rid];need(len(targets)==1,'STATIC_WORKSHEET_IDENTITY')
            member=targets[0].lstrip('/')
            if not member.startswith('xl/'):member='xl/'+member
            need(member.startswith('xl/worksheets/') and '..' not in member.split('/'),'STATIC_WORKSHEET_IDENTITY')
            timed('workbook_initialization',start);start=time.perf_counter();strings=[];sshash=None
            if 'xl/sharedStrings.xml' in names:
                need(archive.getinfo('xl/sharedStrings.xml').file_size<=2_097_152,'STATIC_SHARED_STRING_BOUND')
                raw=archive.read('xl/sharedStrings.xml');sshash=hashlib.sha256(raw).hexdigest()
                table=etree.fromstring(raw,parser=etree.XMLParser(resolve_entities=False,no_network=True))
                strings=[''.join(x.itertext()) for x in table if x.tag==NS+'si'];del raw,table
            timed('shared_string_initialization',start)
            check_authority();budget.check(8_388_608)
            jobs.append(worksheet_job_boundary(budget,'production_partition_0'))
            xmlhash=hashlib.sha256();expanded=0;reads=0
            class Reader:
                tail=b''
                def read(self,size):
                    nonlocal expanded,reads
                    need(0<=size<=65536,'STATIC_XML_READ_BOUND');check_authority();budget.check(8_388_608)
                    start=time.perf_counter();raw=stream.read(size);timed('zip_decompression_read',start)
                    need(b'<!DOCTYPE' not in self.tail+raw,'STATIC_XML_DTD_DENIED');self.tail=(self.tail+raw)[-32:]
                    start=time.perf_counter();xmlhash.update(raw);timed('raw_xml_hashing',start)
                    expanded+=len(raw);reads+=1;return raw
            headers={};last=0;cell_count=0;partition=None;decode_started=time.perf_counter()
            def fresh(first):
                if profile is not None:return profile_partition(profile,first)
                return {'first_excel_row':first,'last_excel_row':first-1,'rows':0,'cell_count':0,
                        'states':{f:dict.fromkeys(WORKSHEET_STATES,0) for f in WORKSHEET_FIELDS},
                        'dispositions':dict.fromkeys(('represented','derived','unresolved','structural','error','withheld'),0),
                        'sums':{f:Decimal(0) for f in ('Store Days','Traffic','Revenue')},
                        'eligible':dict.fromkeys(('Store Days','Traffic','Revenue'),0),'periods':{},
                        '_digest':hashlib.sha256(),'_identity':hashlib.sha256()}
            def finish(part):
                if profile is not None:
                    parts.append(profile_finish(profile,part));return
                part['consumed_sha256']=part.pop('_digest').hexdigest();part['row_identity_sha256']=part.pop('_identity').hexdigest()
                part['sums']={k:format(v,'f') for k,v in part['sums'].items()}
                part['population_sha256']=p.fingerprint({'snapshot':p.SOURCE_SHA,'worksheet':worksheet,'first':part['first_excel_row'],'last':part['last_excel_row']})
                parts.append(part)
            with archive.open(member) as stream:
                for _,row in etree.iterparse(Reader(),events=('end',),tag=NS+'row',resolve_entities=False,no_network=True):
                    start=time.perf_counter();ordinal=int(row.get('r','0'));need(ordinal==last+1,'STATIC_ROW_GAP');last=ordinal
                    cells={}
                    for cell in row:
                        address=cell.get('r','');column=address.rstrip('0123456789')
                        need(column and column.isascii() and column.isalpha() and column.isupper() and len(column)<=3 and address[len(column):]==str(ordinal),'STATIC_CELL_POSITION')
                        need(column not in cells,'STATIC_DUPLICATE_CELL');cells[column]=cell
                    cell_count+=len(cells);timed('row_identity_and_decoding',start)
                    if profile is not None:
                        if ordinal==1:headers=profile_headers(profile,cells,strings)
                        else:
                            if partition is not None and partition['group']!=profile_group(profile,ordinal)[0]:
                                finish(partition);partition=None;check_authority()
                                jobs.append(worksheet_job_boundary(budget,'production_partition_'+str(len(parts))))
                            if partition is None:partition=fresh(ordinal)
                            start=time.perf_counter();profile_row(profile,partition,cells,headers,strings,ordinal)
                            timed('profile_validation_and_hashing',start)
                    else:
                        if ordinal==1:
                            for col,cell in cells.items():
                                info=worksheet_cell(cell,strings);label=info[3]
                                if label in WORKSHEET_FIELDS:need(label not in headers,'STATIC_DUPLICATE_HEADER');headers[label]=col
                            need(set(headers)==set(WORKSHEET_FIELDS),'STATIC_CONSUMED_HEADER_INCOMPATIBLE')
                        else:
                            if partition is None:partition=fresh(ordinal)
                            start=time.perf_counter();values=[worksheet_cell(cells.get(headers[f]),strings) for f in WORKSHEET_FIELDS]
                            partition['rows']+=1;partition['last_excel_row']=ordinal;partition['cell_count']+=len(cells)
                            for field,value in zip(WORKSHEET_FIELDS,values):partition['states'][field][value[0]]+=1
                            period=None;month=values[0]
                            if month[0]=='observed':
                                need(month[1].isdigit(),'STATIC_PERIOD_INCOMPATIBLE');serial=int(month[1]);need(61<=serial<=100000,'STATIC_PERIOD_INCOMPATIBLE')
                                period=(date(1899,12,30)+timedelta(days=serial)).isoformat()
                                need(period.endswith('-01') and '2023-04-01'<=period<='2026-01-01','STATIC_PERIOD_INCOMPATIBLE')
                                partition['periods'][period]=partition['periods'].get(period,0)+1
                            numeric={}
                            for field,value in zip(WORKSHEET_FIELDS[1:],values[1:]):
                                state=value[0];number=None
                                if state=='observed':
                                    number,quality=p.numeric({'state':'observed','value':value[1]},allow_null=True)
                                    if quality!='observed':partition['states'][field]['observed']-=1;partition['states'][field]['unsupported']+=1;state='unsupported'
                                numeric[field]=(number,state)
                            status='error' if any(v[0] in ('error','unsupported') and v[3] is None for v in values) or any(v[1]=='unsupported' for v in numeric.values()) else 'withheld' if any(v[0]=='formula' for v in values) else 'structural' if not cells else 'unresolved' if period is None or any(v[1]!='observed' for v in numeric.values()) else 'represented'
                            partition['dispositions'][status]+=1
                            for field in partition['sums']:
                                number,state=numeric[field]
                                if period is not None and state=='observed':
                                    with localcontext() as ctx:ctx.prec=38;partition['sums'][field]+=number
                                    partition['eligible'][field]+=1
                            timed('schema_numeric_period_calculations',start);start=time.perf_counter()
                            partition['_digest'].update(json.dumps([ordinal,values],separators=(',',':')).encode());partition['_digest'].update(b'\n')
                            partition['_identity'].update(struct.pack('>I',ordinal));timed('consumed_value_hashing',start)
                    row.clear()
                    while row.getprevious() is not None:del row.getparent()[0]
                    if partition is not None and partition['rows']==partition_rows:
                        finish(partition);partition=None;check_authority()
                        jobs.append(worksheet_job_boundary(budget,'production_partition_'+str(len(parts))))
            if partition is not None:finish(partition)
            timings['worksheet_traversal_total']=time.perf_counter()-decode_started
            need(last==expected_rows+1 and sum(x['rows'] for x in parts)==expected_rows,'STATIC_POPULATION_COUNT_MISMATCH')
            check_authority();jobs.append(budget.summary())
            # No private sums enter a receipt. Caller compares and strips them.
            return {'partitions':parts,'xml_sha256':xmlhash.hexdigest(),'shared_strings_sha256':sshash,
                    'expanded_bytes':expanded,'read_calls':reads,'header_rows':1,'cell_count':cell_count,
                    'physical_data_rows':last-1,'last_excel_row':last,'member':member,'jobs':jobs,
                    'timing_seconds':{k:round(v,6) for k,v in timings.items()},'cpu_seconds':round(time.process_time()-cpu,6),
                    'xml_revisits':0,'version':WORKSHEET_VERSION if profile is None else PROFILE_VERSION,
                    'profile_revision':None if profile is None else profile['revision']}
    except Exception as exc:
        if hasattr(exc,'diagnostics'):exc.diagnostics.update({'cpu_seconds':round(time.process_time()-cpu,6),'timing_seconds':timings,'completed_partitions':len(parts)})
        worksheet_failure_state(budget,exc,cpu)
        raise
    finally:budget.close()


def reconcile_worksheet_passes(production,oracle):
    """Compare independent raw populations and query-engine results, then sanitize."""
    from fractions import Fraction
    budget=limits.Budget()
    try:
        budget.phase('independent_reconciliation')
        for key in ('xml_sha256','shared_strings_sha256','expanded_bytes','header_rows','cell_count','physical_data_rows','last_excel_row','member','xml_revisits'):
            need(production[key]==oracle[key],'STATIC_WORKSHEET_ORACLE_DISAGREEMENT')
        need(len(production['partitions'])==len(oracle['partitions']),'STATIC_PARTITION_COUNT')
        manifest=[];expected=2;dispositions=dict.fromkeys(('represented','derived','unresolved','structural','error','withheld'),0)
        totals={field:Decimal(0) for field in ('Revenue','Traffic','Store Days')};truth={f:Fraction(0) for f in totals};eligible=dict.fromkeys(totals,0)
        states={f:dict.fromkeys(WORKSHEET_STATES,0) for f in WORKSHEET_FIELDS};periods={};metric_checks=0
        def calculations(sums,expected_sums,populations,row_count):
            nonlocal metric_checks
            result={}
            for metric,expr,required in [('Store Days','days',('Store Days',)),('Traffic','traffic',('Traffic',)),('Revenue','revenue',('Revenue',)),
                ('ADS','revenue / days',('Revenue','Store Days')),('ADT','traffic / days',('Traffic','Store Days')),('APC','(revenue / days) / (traffic / days)',('Revenue','Traffic','Store Days'))]:
                if any(populations[f]!=row_count for f in required):state='withheld';actual=None;independent=None
                elif metric in ('ADS','ADT','APC') and (not sums['Store Days'] or metric=='APC' and not sums['Traffic']):state='zero_denominator';actual=None;independent=None
                else:
                    values={'days':sums['Store Days'],'traffic':sums['Traffic'],'revenue':sums['Revenue']}
                    node,_=p.expression(expr,set(values));actual=p.calculate(node,values);state='calculated'
                    independent=expected_sums[metric] if metric in expected_sums else expected_sums['Revenue']/expected_sums['Store Days'] if metric=='ADS' else expected_sums['Traffic']/expected_sums['Store Days'] if metric=='ADT' else (expected_sums['Revenue']/expected_sums['Store Days'])/(expected_sums['Traffic']/expected_sums['Store Days'])
                    need(abs(Fraction(actual)-independent)<=max(Fraction(1),abs(independent))*Fraction(1,10**36),'STATIC_CALCULATION_ORACLE_DISAGREEMENT')
                metric_checks+=1
                result[metric]={'state':state,'value_sha256':p.fingerprint(None if actual is None else format(actual,'f')),
                                'selected_rows':row_count,'eligible_rows':{f:populations[f] for f in required},
                                'excluded_rows':{f:row_count-populations[f] for f in required},
                                'definition':deepcopy(p.REPORTING_FORMULAS[metric] if metric in p.REPORTING_FORMULAS else p.FORMULAS[metric])}
            return result
        for a,b in zip(production['partitions'],oracle['partitions']):
            budget.check(8_388_608)
            need(a['first_excel_row']==expected and a['last_excel_row']-a['first_excel_row']+1==a['rows'],'STATIC_PARTITION_GAP_OR_OVERLAP')
            for key in ('first_excel_row','last_excel_row','rows','cell_count','states','dispositions','eligible','periods','consumed_sha256','row_identity_sha256'):
                need(a[key]==b[key],'STATIC_PARTITION_ORACLE_DISAGREEMENT')
            expected=a['last_excel_row']+1
            sums={f:Decimal(v) for f,v in a['sums'].items()}
            for f in sums:
                need(Fraction(sums[f])==b['sums'][f],'STATIC_SUM_ORACLE_DISAGREEMENT')
                with localcontext() as ctx:ctx.prec=38;totals[f]+=sums[f]
                truth[f]+=b['sums'][f];eligible[f]+=a['eligible'][f]
            need(sum(a['dispositions'].values())==a['rows'],'STATIC_DISPOSITION_COUNT')
            for state,count in a['dispositions'].items():dispositions[state]+=count
            for field in states:
                need(sum(a['states'][field].values())==a['rows'],'STATIC_FIELD_POPULATION')
                for state,count in a['states'][field].items():states[field][state]+=count
            for period,count in a['periods'].items():periods[period]=periods.get(period,0)+count
            manifest.append({k:deepcopy(v) for k,v in a.items() if k!='sums'})
            manifest[-1]['independent_metrics']=calculations(sums,b['sums'],a['eligible'],a['rows'])
        need(expected==production['last_excel_row']+1,'STATIC_PARTITION_RECONCILIATION')
        for f in totals:need(Fraction(totals[f])==truth[f],'STATIC_SOURCE_SUM_ORACLE_DISAGREEMENT')
        aggregate=calculations(totals,truth,eligible,production['physical_data_rows'])
        return {'partitions':manifest,'processed_data_rows':production['physical_data_rows'],'header_rows':production['header_rows'],
                'dispositions':dispositions,'field_states':states,'periods':periods,'independent_metric_comparisons':metric_checks,
                'source_metrics':aggregate,'source_xml_sha256':production['xml_sha256'],'shared_strings_sha256':production['shared_strings_sha256'],
                'all_physical_cells':production['cell_count'],'observation_slots':production['physical_data_rows']*6,
                'calculation_policy':'existing Decimal38 formulas; incomplete inputs withheld; source guards retained; no canonical KPI acceptance',
                'memory':budget.summary()}
    finally:budget.close()


def sales_actual_worksheet_attempt(auth,resolve_current,independent_pass):
    """One caller-initiated attempt. No retry loop, customer source or deployment."""
    began=time.monotonic();cpu=time.process_time();report={'status':'incomplete','version':WORKSHEET_VERSION,'automatic_retries':0,
        'scope_sha256':STATIC_SCOPE_SHA,'approval_sha256':STATIC_APPROVAL_SHA,'scenario_id':'SALES_ACTUAL',
        'worksheet':'Actual','source_binding':p.BINDING,'snapshot_sha256':p.SOURCE_SHA,
        'business_values_persisted':False,'source_labels_persisted':False,'builder_integration':False,
        'other_worksheets_launched':0,'remaining_business_decisions':22}
    try:
        scope=static_scope(auth,resolve_current);artifact=scope['artifacts'][5]
        need(artifact['path']==str(WORKBOOK) and artifact['expected_sha256']==p.SOURCE_SHA,'STATIC_SALES_SCOPE')
        expected=[x['rows'] for x in artifact['worksheets'] if x['worksheet']=='Actual'];need(len(expected)==1,'STATIC_WORKSHEET_IDENTITY')
        pins={name:hashlib.sha256((Path(__file__).resolve().parents[1]/name).read_bytes()).hexdigest() for name in ('scripts/validate_subway_sales_observations.py','tests/test_sales_observation_projection.py','workflow_api/sales_observation_projection.py')}
        report['implementation_sha256']=pins;report['integrity_job']=static_integrity_job(auth,resolve_current,5)
        before=WORKBOOK.stat();stamp=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
        def check():
            static_operator_scope(auth,resolve_current)
            need(stamp(WORKBOOK.stat())==stamp(before),'STATIC_SOURCE_CHANGED')
        production=worksheet_stream_pass(WORKBOOK,'Actual',expected[0],check)
        report['production']={k:v for k,v in production.items() if k!='partitions'}
        check();oracle=independent_pass(WORKBOOK,'Actual',expected[0],check)
        report['oracle']={k:v for k,v in oracle.items() if k!='partitions'}
        check();report['coverage']=reconcile_worksheet_passes(production,oracle)
        del production,oracle
        static_scope(auth,resolve_current)
        need(all(hashlib.sha256((Path(__file__).resolve().parents[1]/name).read_bytes()).hexdigest()==sha for name,sha in pins.items()),'STATIC_IMPLEMENTATION_CHANGED')
        check();report['status']='SALES_ACTUAL_COMPLETE_WORKSHEET_POPULATION_INDEPENDENTLY_VERIFIED'
        report['scope_limit']='All physical Actual rows; six existing Sales numeric observation slots, full XML integrity and source-specific calculations. Other worksheet columns remain unprojected semantic fields. No customer capability activation.'
    except Exception as exc:
        report['code']=getattr(exc,'code','STATIC_WORKSHEET_PARSE_OR_ORACLE_FAILED')
        report['diagnostics']=getattr(exc,'diagnostics',{})
    finally:
        report['elapsed_seconds']=round(time.monotonic()-began,6);report['cpu_seconds']=round(time.process_time()-cpu,6)
    return report


PROFILE_VERSION='subway.static-worksheet.profiles.v3'
PROFILE_STATES=('observed','missing','null','formula','error','unsupported','withheld','unresolved')
_CLASSIFICATIONS=frozenset(('Status','Type','Cohort','Region','Tier','Circle','City','Format','LFL','Split','Outlier','Pricing Cohort','Tier Modified','Cohort Modified','ADT Bucket','Category','Franchise','Box'))
_OPS_CALCULATIONS={
 'S-Funnel':[('ops:F0248','ratio',['cart_sessions','menu_sessions'],1)],
 'S-KPT':[('ops:F0244','mean',['preptime'],1)],
 'S-Serviceability':[('ops:F0230','ratio',['actual_open_hrs','ideal_open_hrs'],1)],
 'S-MFR':[('ops:F0222','ratio',['mfr_accuracy_orders','orders'],1)],
 'igcc':[('ops:F0477','ratio_sum',['mi_given','pi_given','qi_given','qty_given','wi_given','other_given','orders'],1)],
 'Sheet1':[('ops:F0256','mean',['FOR accuracy (%)'],100),('ops:F0261','ratio',['Rejected orders','Placed Orders'],1),
           ('ops:F0270','mean',['Online %'],100),('ops:F0275','mean',['Average rating'],1),
           ('ops:F0279','mean',['KPT (in minutes)'],1),('ops:F0283','sum',['KPT+10 delayed orders'],1),
           ('ops:F0287','ratio',['Customer refunded complaints','Delivered orders'],1)]}


def worksheet_source_profile(scope,artifact_index,worksheet):
    """Closed annex-based source semantics, not caller-authored access authority."""
    artifact=scope['artifacts'][artifact_index]
    need(artifact['kind']=='workbook','PROFILE_SOURCE_UNSUPPORTED')
    selected=[x for x in artifact['worksheets'] if x['worksheet']==worksheet];need(len(selected)==1,'PROFILE_WORKSHEET_UNSUPPORTED')
    sheet=selected[0];source=sheet['source_id'];fields=[]
    for raw in (x for x in scope['mapped_field_inventory'] if x['source_id']==source):
        f=deepcopy(raw);name=f['field'];role=f['role'].lower();types=f.get('types') or ''
        if any(x in role for x in ('personal','person name','free-text')) or name in ('AM','Area Manager','Customer No','Customer Name'):
            mode='withheld'
        elif 'store' in role and ('identity' in role or 'dimension' in role) or name.lower() in ('id','oid','order_id','restaurant_id'):
            mode='identity'
        elif name in ('Month','Date') or 'calendar' in role or 'period dimension' in role:
            mode='period' if name==('Date' if 'ops_master' in source else 'Month') else 'attribute'
        elif 'financial/sales measure' in role or types in ('"int"','"float"'):
            mode='numeric'
        elif name in _CLASSIFICATIONS:mode='attribute'
        else:mode='unresolved'
        f['projection_mode']=mode;f['column_ordinal']=len(fields)+1;fields.append(f)
    need(len(fields)==sheet['columns'],'PROFILE_FIELD_COUNT_MISMATCH')
    dated=sheet['date_range'] not in (None,'null');period_field='Date' if 'ops_master' in source else 'Month'
    bounds=json.loads(sheet['date_range']) if dated else None
    if bounds:bounds=[x+'-01' if len(x)==7 else x[:10] for x in bounds]
    scenario=sheet['scenario_id'] or 'source_local_operations';blocks=[]
    if worksheet=='UEM' and 'sales_master' in source:
        blocks=[(2,460,'SALES_UEM_BEFORE_SUBTOTAL',False),(461,463,'SALES_UEM_STRUCTURAL',True),(464,1104,'SALES_UEM_AFTER_SUBTOTAL',False)]
    else:blocks=[(2,sheet['rows']+1,scenario,False)]
    formulas=[];inventory={x['formula_id']:x for x in scope['formula_inventory']}
    if 'sales_master' in source and worksheet!='UEM':
        for metric,ref in {**p.REPORTING_FORMULAS,**p.FORMULAS}.items():
            inputs={'Store Days':['Store Days'],'Traffic':['Traffic'],'Revenue':['Revenue'],'ADS':['Revenue','Store Days'],'ADT':['Traffic','Store Days'],'APC':['Revenue','Traffic','Store Days']}[metric]
            formulas.append({'metric':metric,'operation':'sum' if len(inputs)==1 else 'apc' if metric=='APC' else 'ratio','fields':inputs,'scale':1,'policy':'complete_input','definition':deepcopy(ref)})
    elif artifact_index in (0,1,2):
        from workflow_api import finance_observation_projection as finance
        for metric,ref in finance.FORMULAS.items():
            formulas.append({'metric':metric,'operation':'apc' if metric=='APC' else 'ratio','fields':{'ADS':['Revenue','Store Days'],'ADT':['Traffic','Store Days'],'APC':['Revenue','Traffic','Store Days']}[metric],
                             'scale':1,'policy':'complete_input','definition':deepcopy(ref)})
    elif 'ops_master' in source:
        for fid,op,inputs,scale in _OPS_CALCULATIONS.get(worksheet,[]):
            ref=inventory[fid];need(source in ref['bound_sources'],'PROFILE_FORMULA_SOURCE_MISMATCH')
            formulas.append({'metric':fid,'operation':op,'fields':inputs,'scale':scale,'policy':'source_observed_nonmissing_population','definition':deepcopy(ref)})
    numeric=[i for i,f in enumerate(fields) if f['projection_mode']=='numeric']
    need(all(all(any(fields[i]['field']==f for i in numeric) for f in x['fields']) for x in formulas),'PROFILE_FORMULA_FIELD_UNAVAILABLE')
    profile={'version':PROFILE_VERSION,'artifact_index':artifact_index,'path':artifact['path'],'snapshot_sha256':artifact['expected_sha256'],
             'source_id':source,'worksheet':worksheet,'expected_rows':sheet['rows'],'columns':sheet['columns'],
             'scenario_id':scenario,'dated':dated,'period_field':period_field,'period_bounds':bounds,
             'physical_grain':sheet['physical_grain'],'business_grain_policy':'Preserve original source rows and repeated source keys; no deduplication, canonical store merge or KPI equivalence.',
             'monthly':artifact_index in (0,1,2,5),'require_period_for_calculation':dated and artifact_index in (0,1,5),
             'fields':fields,'numeric_indices':numeric,'blocks':blocks,'calculations':formulas,
             'unsupported_formulas':[x['formula_id'] for x in scope['formula_inventory'] if source in x['bound_sources'] and x['formula_id'] not in {f['definition']['formula_id'] for f in formulas}],
             'unresolved_business_decisions':22,'identity_policy':'snapshot + worksheet + original Excel row; source-local claims never canonical stores'}
    if source=='workbook:swiggy_ops_master.xlsx::NPS':
        profile['period_interpretation']={'version':'nps.excel1900.timestamp.v1','source_encoding':'native numeric Excel 1900 serial, including exact fractional day',
            'calendar_projection':'derived calendar-day component; original numeric lexeme and fractional time remain in consumed provenance',
            'timezone':'unspecified in source; no timezone assigned or conversion performed','null_policy':'unresolved; no imputed period',
            'privacy':'only period distribution hashes and counts retained; no source date/timestamp values in receipts'}
    profile['revision']=p.fingerprint(profile)
    return profile


def profile_headers(profile,cells,strings):
    """Verify every original column; only mapped duplicate/blank header aliases."""
    counts={};headers={}
    for f in profile['fields']:
        position=f['column_ordinal'];index=position;col=''
        while index:index,k=divmod(index-1,26);col=chr(65+k)+col
        cell=cells.get(col);info=worksheet_cell(cell,strings);label=info[3]
        if label is None or label=='':
            label='Unnamed: '+str(position-1)
            if f['field'].startswith('Blank') and f['role']=='Unspecified source column':label=f['field']
        count=counts.get(label,0);counts[label]=count+1
        normalized=label if not count else label+'.'+str(count)
        if normalized!=f['field']:
            raise limits.Blocked('PROFILE_HEADER_POSITION_MISMATCH',{'column_ordinal':position,'expected_field_id':f['field_id']})
        headers[f['field']]=col
    need(all(col in set(headers.values()) for col in cells),'PROFILE_UNMAPPED_HEADER_COLUMN')
    return headers


def profile_group(profile,ordinal):
    matches=[(name,structural) for lo,hi,name,structural in profile['blocks'] if lo<=ordinal<=hi]
    need(len(matches)==1,'PROFILE_BLOCK_GAP_OR_OVERLAP');return matches[0]


def profile_partition(profile,first):
    import hashlib
    group,structural=profile_group(profile,first)
    return {'first_excel_row':first,'last_excel_row':first-1,'rows':0,'cell_count':0,'group':group,'structural_group':structural,
            'states':[[0]*len(PROFILE_STATES) for _ in profile['fields']],
            'dispositions':dict.fromkeys(('represented','derived','unresolved','structural','error','withheld'),0),
            'sums':[Decimal(0) for _ in profile['numeric_indices']],'eligible':[0]*len(profile['numeric_indices']),
            '_masks':[hashlib.sha256() for _ in profile['numeric_indices']],
            '_digest':hashlib.sha256(),'_identity':hashlib.sha256(),'periods':{}}


def worksheet_exact_add(left,right):
    """Exact finite Decimal addition, independent of the ambient context.

    Values have already passed existing numeric admission. Alignment plus one
    carry digit bounds the coefficient required to retain both original values;
    this changes arithmetic precision, never source/job/resource limits.
    """
    exponent=min(left.as_tuple().exponent,right.as_tuple().exponent)
    precision=max(left.adjusted(),right.adjusted())-exponent+2
    with localcontext() as context:
        context.prec=max(1,precision)
        return left+right


def nps_calendar_component(info,profile):
    """Source-specific Excel timestamp interpretation, never timestamp replacement."""
    state,raw,_,text=info
    if state=='observed':
        # worksheet_cell already establishes the bounded finite numeric grammar.
        value=Decimal(raw)
        need(len(value.as_tuple().digits)<=30 and abs(value.as_tuple().exponent)<=100,'NPS_TIMESTAMP_NUMERIC_ADMISSION')
        need(value.is_finite() and Decimal(61)<=value<Decimal(100001),'NPS_TIMESTAMP_SERIAL_RANGE')
        day=int(value) # positive serial: explicit calendar component, no time rounding
        period=(date(1899,12,30)+timedelta(days=day)).isoformat()
        need(profile['period_bounds'][0]<=period<=profile['period_bounds'][1],'PROFILE_PERIOD_RANGE')
        return period,'observed','numeric_integral' if value==Decimal(day) else 'numeric_fractional'
    if state=='unsupported':
        if text is not None:
            category='ambiguous' if re.fullmatch(r'\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}',text) else 'unsupported' if re.fullmatch(r'\d{4}-\d{2}-\d{2}(?:[T ].*)?',text) else 'malformed'
            if category=='unsupported':
                try:date.fromisoformat(text[:10])
                except ValueError:category='malformed'
        else:category='unsupported'
        return None,'unresolved',category
    return None,state,state


def profile_row(profile,part,cells,headers,strings,ordinal):
    import struct
    allowed_columns=set(headers.values())
    need(all(c in allowed_columns for c in cells),'PROFILE_UNMAPPED_DATA_COLUMN')
    packed=struct.pack('>I',ordinal);tokens=[];numbers={};period=None
    group,structural=profile_group(profile,ordinal);need(group==part['group'],'PROFILE_MIXED_BLOCK')
    for i,field in enumerate(profile['fields']):
        cell=cells.get(headers[field['field']]);mode=field['projection_mode']
        if mode=='withheld':info=('withheld',None,None,None);state='withheld'
        else:
            info=worksheet_cell(cell,strings);state=info[0]
            if mode=='numeric' and state=='observed':
                number,quality=p.numeric({'state':'observed','value':info[1]},allow_null=True)
                if quality=='observed':numbers[i]=number
                else:state='unsupported'
            elif mode in ('attribute','identity') and state=='unsupported' and info[3] is not None:state='observed'
            elif mode=='unresolved' and state not in ('missing','null','error','formula'):state='unresolved'
            elif mode=='period':
                if not profile['dated']:
                    need(structural or state in ('missing','null'),'PROFILE_UNDATED_PERIOD_PRESENT')
                elif profile['source_id']=='workbook:swiggy_ops_master.xlsx::NPS':
                    period,state,encoding=nps_calendar_component(info,profile)
                    counts=part.setdefault('date_encoding_counts',{})
                    counts[encoding]=counts.get(encoding,0)+1
                elif state=='observed':
                    raw=info[1];need(raw is not None and raw.isdigit(),'PROFILE_PERIOD_SCHEMA')
                    serial=int(raw);need(61<=serial<=100000,'PROFILE_PERIOD_SCHEMA')
                    period=(date(1899,12,30)+timedelta(days=serial)).isoformat()
                    if profile['monthly']:need(period.endswith('-01'),'PROFILE_MONTH_BOUNDARY')
                    lo,hi=profile['period_bounds'];need(lo<=period<=hi,'PROFILE_PERIOD_RANGE')
                elif state=='unsupported':state='unresolved'
        part['states'][i][PROFILE_STATES.index(state)]+=1
        tokens.append((None if cell is None else cell.get('t','n'),state,info))
    if period is not None:part['periods'][period]=part['periods'].get(period,0)+1
    for j,i in enumerate(profile['numeric_indices']):
        if i in numbers and not structural and (period is not None or not profile['require_period_for_calculation']):
            part['sums'][j]=worksheet_exact_add(part['sums'][j],numbers[i])
            part['eligible'][j]+=1;part['_masks'][j].update(packed)
    numeric_states=[tokens[i][1] for i in profile['numeric_indices']]
    state='structural' if structural or not cells else 'error' if any(x in ('error','unsupported') for x in numeric_states) else 'withheld' if 'formula' in numeric_states else 'unresolved' if any(x!='observed' for x in numeric_states) or profile['dated'] and period is None else 'represented'
    part['dispositions'][state]+=1;part['rows']+=1;part['last_excel_row']=ordinal;part['cell_count']+=len(cells)
    part['_digest'].update(json.dumps([ordinal,tokens],separators=(',',':')).encode());part['_digest'].update(b'\n');part['_identity'].update(packed)


def profile_finish(profile,part):
    part['sums']=[format(v,'f') for v in part['sums']]
    part['eligible_sha256']=[v.hexdigest() for v in part.pop('_masks')]
    part['consumed_sha256']=part.pop('_digest').hexdigest();part['row_identity_sha256']=part.pop('_identity').hexdigest()
    part['population_sha256']=p.fingerprint({'snapshot':profile['snapshot_sha256'],'source':profile['source_id'],'group':part['group'],
                                           'first':part['first_excel_row'],'last':part['last_excel_row']})
    return part


def profile_calculations(profile,sums,eligible,rows):
    """Closed arithmetic through the existing query evaluator; never eval code."""
    names={profile['fields'][i]['field']:j for j,i in enumerate(profile['numeric_indices'])};results=[]
    for calc in profile['calculations']:
        values=[sums[names[f]] for f in calc['fields']];counts=[eligible[names[f]] for f in calc['fields']]
        operation=calc['operation'];scale=calc['scale'];value=None
        if calc['policy']=='complete_input' and any(n!=rows for n in counts):state='withheld'
        elif operation in ('ratio','ratio_sum') and not values[-1] or operation=='apc' and (not values[1] or not values[2]) or operation=='mean' and not counts[0]:state='zero_denominator'
        else:
            variables={f'v{i}':v for i,v in enumerate(values)};variables['count']=Decimal(counts[0]);variables['scale']=Decimal(scale)
            expr='v0' if operation=='sum' else 'v0 / count / scale' if operation=='mean' else 'v0 / v1 / scale' if operation=='ratio' else '(v0 / v2) / (v1 / v2)' if operation=='apc' else '('+' + '.join(f'v{i}' for i in range(len(values)-1))+') / v'+str(len(values)-1)
            node,_=p.expression(expr,set(variables));value=p.calculate(node,variables);state='calculated'
        results.append({'metric':calc['metric'],'state':state,'private_value':value,'input_eligible_rows':counts,
                        'input_excluded_rows':[rows-n for n in counts],'definition_ref':calc['definition']['formula_id'],
                        'definition_sha256':calc['definition']['formula_version_sha256']})
    return results


def _owned_summary_bytes(value,seen=None):
    import sys
    from fractions import Fraction
    seen=set() if seen is None else seen
    if id(value) in seen:return 0
    seen.add(id(value));size=sys.getsizeof(value)
    if isinstance(value,dict):return size+sum(_owned_summary_bytes(k,seen)+_owned_summary_bytes(v,seen) for k,v in value.items())
    if isinstance(value,(list,tuple)):return size+sum(_owned_summary_bytes(v,seen) for v in value)
    if isinstance(value,Fraction):return size+_owned_summary_bytes(value.numerator,seen)+_owned_summary_bytes(value.denominator,seen)
    return size


def worksheet_failure_state(budget,exc,cpu_started):
    """Read retained watermarks without rechecking a failed deadline/budget."""
    import tracemalloc
    current,peak=tracemalloc.get_traced_memory()
    overhead=tracemalloc.get_tracemalloc_memory()
    phase=budget.phases[budget.name]
    accounted=max(current+phase['reservation_peak_bytes'],peak+budget.external)+overhead+1_048_576
    phase['traced_peak_bytes']=max(phase['traced_peak_bytes'],peak)
    phase['tracing_overhead_peak_bytes']=max(phase['tracing_overhead_peak_bytes'],overhead)
    phase['accounted_peak_bytes']=max(phase['accounted_peak_bytes'],accounted)
    phases=deepcopy(budget.phases)
    diagnostics=getattr(exc,'diagnostics',{})
    exc.diagnostics={**diagnostics,'failed_job':{'phases':phases,
        'elapsed_seconds':round(time.monotonic()-budget.started,6),
        'cpu_seconds_since_pass_start':round(time.process_time()-cpu_started,6),
        'traced_current_bytes':current,'traced_peak_bytes':peak,
        'accounted_peak_bytes':max((x['accounted_peak_bytes'] for x in phases.values()),default=0),
        'accounting_scope':'Existing Budget retained phase checks; not process RSS'}}


def reconcile_profile_passes(profile,production,oracle,independent_metrics):
    from fractions import Fraction
    budget=limits.Budget();jobs=[];cpu_started=time.process_time();first_differences={}
    try:
        budget.external=_owned_summary_bytes(production)+_owned_summary_bytes(oracle)
        budget.phase('profile_reconciliation_0')
        for key in ('xml_sha256','shared_strings_sha256','expanded_bytes','header_rows','cell_count','physical_data_rows','last_excel_row','member','xml_revisits'):
            need(production[key]==oracle[key],'PROFILE_PHYSICAL_ORACLE_DISAGREEMENT')
        need(len(production['partitions'])==len(oracle['partitions']),'PROFILE_PARTITION_COUNT')
        manifest=[];groups={};next_row=2;comparisons=0
        def verify_metrics(sums,truth,eligible,rows):
            nonlocal comparisons
            a=profile_calculations(profile,sums,eligible,rows);b=independent_metrics(profile,truth,eligible,rows)
            need(len(a)==len(b),'PROFILE_METRIC_COUNT')
            for left,right in zip(a,b):
                comparisons+=1
                need(all(left[k]==right[k] for k in ('metric','state','input_eligible_rows','input_excluded_rows','definition_ref','definition_sha256')),'PROFILE_METRIC_POPULATION_DISAGREEMENT')
                actual=left.pop('private_value');expected=right['private_value']
                need((actual is None)==(expected is None),'PROFILE_METRIC_STATE_DISAGREEMENT')
                if actual is not None:need(abs(Fraction(actual)-expected)<=max(Fraction(1),abs(expected))*Fraction(1,10**36),'PROFILE_METRIC_ORACLE_DISAGREEMENT')
                left['value_sha256']=p.fingerprint(None if actual is None else format(actual,'f'))
            return a
        for index,(a,b) in enumerate(zip(production['partitions'],oracle['partitions'])):
            budget.check(8_388_608)
            need(a['first_excel_row']==next_row and a['last_excel_row']-a['first_excel_row']+1==a['rows'],'PROFILE_PARTITION_GAP_OR_OVERLAP')
            for key in ('first_excel_row','last_excel_row','rows','cell_count','group','structural_group','states','eligible','eligible_sha256','dispositions','periods','consumed_sha256','row_identity_sha256'):
                need(a[key]==b[key],'PROFILE_SEMANTIC_ORACLE_DISAGREEMENT')
            if profile['source_id']=='workbook:swiggy_ops_master.xlsx::NPS':
                need(a.get('date_encoding_counts')==b.get('date_encoding_counts') and sum(a.get('date_encoding_counts',{}).values())==a['rows'],'NPS_DATE_ENCODING_ORACLE_DISAGREEMENT')
            next_row=a['last_excel_row']+1;sums=[Decimal(x) for x in a['sums']]
            need(all(Fraction(x)==y for x,y in zip(sums,b['sums'])),'PROFILE_NUMERIC_ORACLE_DISAGREEMENT')
            need(sum(a['dispositions'].values())==a['rows'] and all(sum(x)==a['rows'] for x in a['states']),'PROFILE_FIELD_OR_ROW_COUNT')
            group=groups.setdefault(a['group'],{'rows':0,'structural':a['structural_group'],'sums':[Decimal(0)]*len(sums),'truth':[Fraction(0)]*len(sums),
                'eligible':[0]*len(sums),'dispositions':dict.fromkeys(a['dispositions'],0),'states':[[0]*8 for f in profile['fields']],'periods':{}})
            group['rows']+=a['rows']
            for i,(value,expected) in enumerate(zip(sums,b['sums'])):
                previous=group['sums'][i];previous_truth=group['truth'][i]
                group['sums'][i]=worksheet_exact_add(group['sums'][i],value)
                group['truth'][i]+=expected;group['eligible'][i]+=a['eligible'][i]
                key=(a['group'],i)
                if Fraction(group['sums'][i])!=group['truth'][i] and key not in first_differences:
                    field=profile['fields'][profile['numeric_indices'][i]]
                    with localcontext() as check_context:
                        check_context.prec=38
                        exact_rounded=Decimal(group['truth'][i].numerator)/Decimal(group['truth'][i].denominator)
                    first_differences[key]={'field':field['field'],'field_id':field['field_id'],
                        'column_ordinal':field['column_ordinal'],'group':a['group'],'partition_index':index,
                        'first_excel_row':a['first_excel_row'],'last_excel_row':a['last_excel_row'],
                        'periods':sorted(a['periods']),'category':'full_source_numeric_aggregate',
                        'previous_aggregate_exact':Fraction(previous)==previous_truth,'partition_sum_exact':Fraction(value)==expected,
                        'accumulation_policy':'exact aligned Decimal coefficients',
                        'independently_rounded_exact_truth_matches_production':Fraction(exact_rounded)==Fraction(group['sums'][i]),
                        'source_values_retained':False}
            for key,n in a['dispositions'].items():group['dispositions'][key]+=n
            for i,counts in enumerate(a['states']):
                for j,n in enumerate(counts):group['states'][i][j]+=n
            for period,n in a['periods'].items():group['periods'][period]=group['periods'].get(period,0)+n
            part={k:deepcopy(v) for k,v in a.items() if k!='sums'}
            part['calculations']=[] if a['structural_group'] else verify_metrics(sums,b['sums'],a['eligible'],a['rows'])
            manifest.append(part)
            if (index+1)%32==0:jobs.append(worksheet_job_boundary(budget,'profile_reconciliation_'+str(index+1)))
        need(next_row==profile['expected_rows']+2,'PROFILE_SOURCE_RECONCILIATION')
        for group_name,group in groups.items():
            disagreements=[i for i,(x,y) in enumerate(zip(group['sums'],group['truth'])) if Fraction(x)!=y]
            if disagreements:
                raise limits.Blocked('PROFILE_SOURCE_AGGREGATE_DISAGREEMENT',{'mismatches':[first_differences[(group_name,i)] for i in disagreements],
                    'all_partition_checks_passed':True,'physical_data_rows':profile['expected_rows'],
                    'partition_count':len(manifest),'failed_aggregation':'sequential full-group merge of independently exact partition sums'})
            group['calculations']=[] if group['structural'] else verify_metrics(group['sums'],group['truth'],group['eligible'],group['rows'])
            del group['sums'],group['truth']
        jobs.append(budget.summary())
        fields=[]
        for i,field in enumerate(profile['fields']):
            counts=[sum(g['states'][i][j] for g in groups.values()) for j in range(8)]
            fields.append({**field,'validated_state_counts':dict(zip(PROFILE_STATES,counts)),
                           'unit_policy':'original source unit; canonical definition unapproved','physical_position_verified':True})
        return {'physical_data_rows':profile['expected_rows'],'header_rows':1,'physical_cells':production['cell_count'],
                'groups':groups,'fields':fields,'partitions':manifest,'metric_comparisons':comparisons,
                'projection_scope':'Source-qualified transient attributes and numeric observations; private/unresolved fields remain explicit, immutable files are backing evidence.',
                'row_disposition_scope':'Numeric consumed fields plus required primary period; other attributes, withheld and unresolved fields retain separate state ledgers.',
                'projected_numeric_observed_cells':sum(sum(g['states'][i][0] for i in profile['numeric_indices']) for g in groups.values() if not g['structural']),
                'numeric_consumed_slots':profile['expected_rows']*len(profile['numeric_indices']),
                'numeric_observation_slots':sum(g['rows'] for g in groups.values() if not g['structural'])*len(profile['numeric_indices']),
                'xml_sha256':production['xml_sha256'],'jobs':jobs}
    except Exception as exc:
        worksheet_failure_state(budget,exc,cpu_started);raise
    finally:budget.close()


def mapped_worksheet_attempt(auth,resolve_current,artifact_index,worksheet,independent_pass,independent_metrics,*,diagnostic_only=False):
    import gc
    began=time.monotonic();cpu=time.process_time();report={'status':'incomplete','version':PROFILE_VERSION,'automatic_retries':0,
        'artifact_index':artifact_index,'worksheet':worksheet,'scope_sha256':STATIC_SCOPE_SHA,'approval_sha256':STATIC_APPROVAL_SHA,
        'source_values_persisted':False,'private_labels_persisted':False,'bson_processing':False,'builder_integration':False}
    try:
        scope=static_scope(auth,resolve_current);profile=worksheet_source_profile(scope,artifact_index,worksheet)
        path=Path(profile['path']);before=path.stat();stamp=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)
        report['profile']=profile;report['definitions']=p.mapped_worksheet_definitions(profile)
        root=Path(__file__).resolve().parents[1]
        pin_names=('scripts/validate_subway_sales_observations.py','tests/test_sales_observation_projection.py','workflow_api/sales_observation_projection.py')
        pins={name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in pin_names};report['implementation_sha256']=pins
        report['integrity_job']=static_integrity_job(auth,resolve_current,artifact_index)
        need(stamp(path.stat())==stamp(before),'PROFILE_SOURCE_CHANGED_DURING_INTEGRITY')
        def check():
            static_operator_scope(auth,resolve_current);need(stamp(path.stat())==stamp(before),'STATIC_SOURCE_CHANGED')
        production=worksheet_stream_pass(path,worksheet,profile['expected_rows'],check,profile=profile)
        report['production']={k:v for k,v in production.items() if k!='partitions'}
        check();gc.collect()
        oracle=independent_pass(path,worksheet,profile['expected_rows'],check,profile=profile,
                                retained_bytes=_owned_summary_bytes(production)+_owned_summary_bytes(profile))
        report['oracle']={k:v for k,v in oracle.items() if k!='partitions'}
        check();report['coverage']=reconcile_profile_passes(profile,production,oracle,independent_metrics)
        if profile['source_id']=='workbook:swiggy_ops_master.xlsx::NPS':
            for summary in list(report['coverage']['groups'].values())+report['coverage']['partitions']:
                periods=summary.pop('periods')
                summary['period_distribution_sha256']=p.fingerprint(periods)
                summary['rows_with_validated_calendar_component']=sum(periods.values())
                summary['distinct_calendar_components']=len(periods)
        del production,oracle;gc.collect();static_scope(auth,resolve_current);check()
        need(all(hashlib.sha256((root/name).read_bytes()).hexdigest()==sha for name,sha in pins.items()),'STATIC_IMPLEMENTATION_CHANGED')
        report['status']='DIAGNOSTIC_COMPLETE_NO_ACCEPTANCE' if diagnostic_only else 'COMPLETE_MAPPED_WORKSHEET_INDEPENDENTLY_VERIFIED'
    except Exception as exc:
        report['code']=getattr(exc,'code','PROFILE_PARSE_SCHEMA_OR_ORACLE_FAILED');report['diagnostics']=getattr(exc,'diagnostics',{})
    finally:
        report['diagnostic_only']=diagnostic_only
        report['elapsed_seconds']=round(time.monotonic()-began,6);report['cpu_seconds']=round(time.process_time()-cpu,6)
    return report
