"""Private Finance synthetic gates and separately enabled one-shot offline gates."""
from copy import deepcopy
from datetime import date
from decimal import Decimal
from fractions import Fraction
import hashlib
import io
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import xml.etree.ElementTree as ET
import zipfile
import pytest
from scripts import validate_subway_finance_observations as d
from workflow_api import finance_observation_projection as p
from workflow_api.service import ApiFailure

EXPECTED={'PL_ACTUAL': {'workbook': 'actual_master.xlsx', 'sha256': '00a7b90ef47150fa283332908af3165505778b3620747cf631bf3737f784a6ce', 'period': ('2022-06-01', '2026-10-01'), 'fields': {'Store Code': 'FIELD:6b6605ac9738925c', 'Month': 'FIELD:dff6919932f74ba1', 'ADS': 'FIELD:bb393d6bc1a4e8f6', 'ADT': 'FIELD:7b912ff457768237', 'APC': 'FIELD:2372e8e9a0e6d05a', 'Store Days': 'FIELD:672a14879a6ac834', 'Traffic': 'FIELD:e92fa2f27868904a', 'Revenue': 'FIELD:51dae6ea45cc5bd4', 'COGS': 'FIELD:6eda4cb4cb2d1030', 'FY': 'FIELD:4a91ea5fd4a57094'}}, 'PL_AOP': {'workbook': 'aop_master.xlsx', 'sha256': '24d21b3f9fc7a5b18da55496fc9a55febe17a3b0b20772220c5457d6f33b3028', 'period': ('2026-04-01', '2027-03-01'), 'fields': {'Store Code': 'FIELD:886609bd9797bdaa', 'Month': 'FIELD:85c453a6d5edb567', 'ADS': 'FIELD:e930d3c8866d1641', 'ADT': 'FIELD:589532ae77abc9c6', 'APC': 'FIELD:6c33063728d60ae8', 'Store Days': 'FIELD:5c33adf8c44687db', 'Traffic': 'FIELD:849c46658a99afb0', 'Revenue': 'FIELD:e6523379517f3708', 'COGS': 'FIELD:59453dad00fc4c7f', 'FY': 'FIELD:cb48646ac2d4b208'}}}
FIELDS=('Month','FY','Store Code','Revenue','Traffic','Store Days','ADS','ADT','APC','COGS')
NUMBERS=('Revenue','Traffic','Store Days','ADS','ADT','APC','COGS')
NS='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'


def need(ok,code='FINANCE_INDEPENDENT_DISAGREEMENT'):
    if not ok:raise AssertionError(code)


def sha(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def expected_source(scenario):
    cfg=EXPECTED[scenario]
    return {'customer_id':'subway','workspace_id':'client-subway','owner_id':'subway-client','connection_id':'offline-pl-workbooks',
      'source_instance_id':cfg['workbook'],'snapshot_id':'sha256:'+cfg['sha256'],'snapshot_sha256':cfg['sha256'],
      'binding_id':'workbook:'+cfg['workbook']+'::Sheet1','worksheet':'Sheet1','schema_version':'pl-ten-fields-v1',
      'transform_version':'subway.finance-observation.v1','scenario_id':scenario,'scenario_kind':'actual' if scenario=='PL_ACTUAL' else 'plan','identity_version':'worksheet-row-v1'}


def oracle_member(path,scenario,budget):
    """Separate stdlib decoder, projection and exact rational numbers; no projector calls."""
    cfg=EXPECTED[scenario];decoded=[];columns={};stats={f:{s:0 for s in ('observed','missing','null','invalid')} for f in FIELDS}
    with zipfile.ZipFile(path) as z:
        class Reader:
            def __init__(self,stream):self.stream=stream;self.count=0
            def read(self,size):
                need(0<=size<=65536,'ORACLE_READ_BOUND');budget.check(4194304);raw=self.stream.read(size);self.count+=len(raw)
                need(self.count<=2097152,'ORACLE_PREFIX_BOUND');budget.passes['oracle']['expanded_bytes']+=len(raw)
                need(budget.passes['oracle']['expanded_bytes']<=64000000,'ORACLE_PASS_BOUND');return raw
        strings=[]
        with z.open('xl/sharedStrings.xml') as stream:
            for _,item in ET.iterparse(Reader(stream),events=('end',)):
                if item.tag==NS+'si':strings.append(''.join(t.text or '' for t in item.iter(NS+'t')));item.clear()
        def word(cell):
            need(cell is not None and cell.find(NS+'f') is None,'ORACLE_STRING')
            if cell.attrib.get('t')=='inlineStr':return ''.join(t.text or '' for t in cell.iter(NS+'t'))
            raw=cell.findtext(NS+'v');need(cell.attrib.get('t')=='s' and raw is not None and raw.isdigit() and int(raw)<len(strings),'ORACLE_STRING')
            return strings[int(raw)]
        def numeric(cell):
            if cell is None:return {'state':'missing','value':None},None
            raw=cell.findtext(NS+'v');kind=cell.attrib.get('t','n')
            if cell.find(NS+'f') is not None:state='invalid'
            elif raw is None and (kind=='n' or kind=='inlineStr' and not any(cell.itertext())):state='null'
            else:state='observed' if kind=='n' and raw is not None else 'invalid'
            native={'state':state,'value':raw if state=='observed' else None};number=None
            if state=='observed':
                valid=len(raw)<=160 and re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?',raw) is not None
                if valid:
                    dec=Decimal(raw);number=Fraction(raw)
                    if len(dec.as_tuple().digits)>30 or abs(number)>10**30 or abs(dec.as_tuple().exponent)>100:valid=False
                if not valid:state='invalid';number=None
            return native,(state,number)
        with z.open('xl/worksheets/sheet1.xml') as stream:
            for _,item in ET.iterparse(Reader(stream),events=('end',)):
                if item.tag!=NS+'row':continue
                ordinal=int(item.attrib['r']);need(ordinal==len(decoded)+2 if columns else ordinal==1,'ORACLE_ROW_GAP');cells={}
                for cell in item:
                    address=cell.attrib['r'];need(re.fullmatch(r'[A-Z]{1,3}'+str(ordinal),address) is not None,'ORACLE_CELL_POSITION')
                    column=''.join(c for c in address if c.isalpha());need(column not in cells,'ORACLE_DUPLICATE_CELL');cells[column]=cell
                if ordinal==1:
                    for col,cell in cells.items():
                        if cell.attrib.get('t') not in ('s','inlineStr'):continue
                        label=word(cell)
                        if label in FIELDS:need(label not in columns,'ORACLE_HEADER_DUPLICATE');columns[label]=col
                    need(set(columns)==set(FIELDS),'ORACLE_HEADER')
                else:
                    row={'excel_row':ordinal,'numbers':{},'native':{}}
                    for field,col in columns.items():
                        cell=cells.get(col)
                        if field=='Store Code':row['store']=word(cell);need(bool(row['store']),'ORACLE_STORE');stats[field]['observed']+=1
                        elif field=='Month':
                            native,pair=numeric(cell);need(pair is not None and pair[0]=='observed' and native['value'].isdigit(),'ORACLE_MONTH')
                            serial=int(native['value']);need(61<=serial<=100000,'ORACLE_DATE')
                            period=date.fromordinal(date(1899,12,31).toordinal()+serial-1).isoformat();lo,hi=cfg['period']
                            need(period.endswith('-01') and lo<=period<=hi,'ORACLE_PERIOD');row['month']=period;stats[field]['observed']+=1
                        else:
                            native,pair=numeric(cell)
                            state,number=(native['state'],None) if pair is None else pair
                            if field=='FY' and number is not None and number.denominator!=1:state='invalid'
                            stats[field][state]+=1
                            if field=='FY':row['fy']=native
                            else:row['native'][field]=native;row['numbers'][field]=(state,number)
                    decoded.append(row);budget.document('oracle',0)
                item.clear();budget.check(4194304)
                if len(decoded)==512:break
    need(len(decoded)==512,'ORACLE_MISSING_ROWS')
    schema={'candidate_rows':[2,513],'physical_rows':512,'fields':stats,'periods':sorted({v['month'] for v in decoded}),
      'compatible':all(v['invalid']==0 for v in stats.values()),'full_workbook_schema_checked':False,'source_rows':19938 if scenario=='PL_ACTUAL' else 9284}
    return decoded,schema


def oracle_read(budget):return {scenario:oracle_member(d.EVIDENCE/cfg['workbook'],scenario,budget) for scenario,cfg in EXPECTED.items()}


def oracle_compare(outputs,truth,schema):
    selected=[]
    for scenario,(allrows,summary) in truth.items():
        need(summary==schema[scenario],'ORACLE_SCHEMA')
        for key in sorted({(r['month'],sha(r['fy'])) for r in allrows}):selected.append((scenario,[r for r in allrows if (r['month'],sha(r['fy']))==key][:12]))
    need(len(outputs)==len(selected),'ORACLE_PARTITION_COUNT')
    totals={'partitions':len(outputs),'observations':0,'identities':0,'aggregates':0,'ratios':0,'period_fy_store_checks':0,'by_scenario':{}}
    for out,(scenario,rows) in zip(outputs,selected):
        source=expected_source(scenario);need(out['source']==source,'ORACLE_SOURCE')
        expected_partition={'version':'subway.finance-observation.v1','scenario':scenario,'snapshot_sha256':EXPECTED[scenario]['sha256'],
          'rows':[r['excel_row'] for r in rows],'source_month':rows[0]['month'],'raw_source_fy':rows[0]['fy']}
        need(out['partition']=={**expected_partition,'id':sha(expected_partition)},'ORACLE_SELECTION')
        need(len(out['records'])==len(rows) and len(out['observations'])==len(rows)*7 and len(out['results'])==7,'ORACLE_COUNT')
        references=[];sums={f:Fraction(0) for f in ('Revenue','Traffic','Store Days','COGS')};states={f:[] for f in sums}
        for index,row in enumerate(rows):
            ref=sha({'identity_version':'worksheet-row-v1','source':source,'worksheet':'Sheet1','excel_row':row['excel_row']});references.append(ref)
            record=out['records'][index]
            need(record=={'record_ref':ref,'physical_grain':'raw_worksheet_row','source_store_key':{'type':'string','value':row['store']},'canonical_store_id':None,
              'source_month':row['month'],'raw_source_fy':row['fy'],'provenance':{'artifact_sha256':EXPECTED[scenario]['sha256'],'worksheet':'Sheet1','excel_row':row['excel_row']}},'ORACLE_IDENTITY_DIMENSIONS')
            for j,field in enumerate(NUMBERS):
                actual=out['observations'][7*index+j];state,value=row['numbers'][field]
                need(actual['record_ref']==ref and actual['field']==field and actual['field_id']==EXPECTED[scenario]['fields'][field],'ORACLE_FIELD_ID')
                need(actual['value_state']==state and (actual['value'] is None if value is None else Fraction(actual['value'])==value),'ORACLE_RAW_VALUE')
                need(actual['native_value_sha256']==sha(row['native'][field]) and actual['scenario_id']==scenario and actual['source_binding']==source['binding_id'],'ORACLE_NATIVE_SCOPE')
                need(actual['currency'] is None and actual['evidence_class']=='observed_source_attribute','ORACLE_EVIDENCE')
                if field in sums:
                    states[field].append(state)
                    if value is not None:sums[field]+=value
        pop={'numerator_manifest':sha(references),'denominator_manifest':sha(references),'rows':[r['excel_row'] for r in rows],'source':source};signed={}
        for field,result in zip(('Revenue','Traffic','Store Days','COGS'),out['results'][:4]):
            valid=all(s=='observed' for s in states[field]);raw=sums[field] if valid else None;signed[field]=(-raw if field=='COGS' else raw) if raw is not None else None
            need(result['metric']==field and result['population']==pop and result['phase']=='raw_sum_then_configured_signed_base','ORACLE_BASE_PHASE')
            need(result['value_state']==('calculated' if valid else 'withheld') and result['configured_multiplier']==(-1 if field=='COGS' else 1),'ORACLE_BASE_STATE')
            need((result['raw_sum'] is None and result['value'] is None) if raw is None else Fraction(result['raw_sum'])==raw and Fraction(result['value'])==signed[field],'ORACLE_SIGN')
            need(result['definition_ref']==p.BASE_RULE and result['policy_approved'] is False and result['currency'] is None,'ORACLE_BASE_LINEAGE')
        for metric,result in zip(('ADS','ADT','APC'),out['results'][4:]):
            required=('Revenue','Store Days') if metric=='ADS' else ('Traffic','Store Days') if metric=='ADT' else ('Revenue','Traffic','Store Days')
            state='withheld' if any(signed[f] is None for f in required) else 'zero_denominator' if not signed['Store Days'] or metric=='APC' and not signed['Traffic'] else 'calculated'
            need(result['metric']==metric and result['population']==pop and result['phase']=='aggregated_signed_base_to_intermediate','ORACLE_RATIO_SCOPE')
            need(result['value_state']==state and result['definition_ref']==p.FORMULAS[metric] and result['policy_approved'] is False,'ORACLE_RATIO_LINEAGE')
            if state=='calculated':
                expected=signed['Revenue']/signed['Traffic'] if metric=='APC' else signed['Revenue' if metric=='ADS' else 'Traffic']/signed['Store Days']
                need(abs(Fraction(result['value'])-expected)<=max(abs(expected),Fraction(1))*Fraction(1,10**36),'ORACLE_RATIO')
            else:need(result['value'] is None,'ORACLE_FABRICATED_ZERO')
        totals['observations']+=7*len(rows);totals['identities']+=len(rows);totals['aggregates']+=4;totals['ratios']+=3;totals['period_fy_store_checks']+=len(rows)
        entry=totals['by_scenario'].setdefault(scenario,{'partitions':0,'rows':0,'observations':0,'aggregates':0,'ratios':0})
        entry['partitions']+=1;entry['rows']+=len(rows);entry['observations']+=7*len(rows);entry['aggregates']+=4;entry['ratios']+=3
    return totals


def rows(scenario='PL_ACTUAL'):
    return [{'excel_row':i,'month':'2023-04-01' if scenario=='PL_ACTUAL' else '2026-04-01','fy':{'state':'observed','value':'2023' if scenario=='PL_ACTUAL' else '2026'},
      'store':'SYNTHETIC-STORE',**{f:{'state':'observed','value':'100' if f=='Revenue' else '5' if f=='Traffic' else '2' if f=='Store Days' else '10' if f=='COGS' else '999'} for f in NUMBERS}} for i in range(2,14)]


def run(data=None,scenario='PL_ACTUAL',**kwargs):
    a,r,o=d.callbacks(scenario)
    return p.preview(kwargs.get('auth',a),kwargs.get('resolve',r),kwargs.get('owned',o),scenario,data if data is not None else rows(scenario))


def reject(call):
    try:call()
    except (ApiFailure,d.LIMIT.Blocked,AssertionError):return
    raise AssertionError('EXPECTED_SAFE_REJECTION')


@pytest.fixture(autouse=True)
def private_io(monkeypatch,request):
    def deny(*a,**kw):raise AssertionError('FORBIDDEN_EXTERNAL_IO')
    monkeypatch.setattr(sqlite3,'connect',deny);monkeypatch.setattr(socket.socket,'connect',deny)
    import psycopg,pymongo
    from workflow_api.storage import WorkflowStore
    monkeypatch.setattr(psycopg,'connect',deny);monkeypatch.setattr(pymongo,'MongoClient',deny);monkeypatch.setattr(WorkflowStore,'__init__',deny)
    if request.node.name not in ('test_finance_schema_preflight','test_finance_real_acceptance'):
        original=Path.open
        def safe(path,*a,**kw):
            if path.resolve() in {(d.EVIDENCE/cfg['workbook']).resolve() for cfg in EXPECTED.values()}:raise AssertionError('SYNTHETIC_OPENED_FINANCE_SOURCE')
            return original(path,*a,**kw)
        monkeypatch.setattr(Path,'open',safe)


def test_raw_stored_ratios_and_calculation_phases():
    data=rows();original=deepcopy(data);out=run(data)
    need(data==original and len(out['observations'])==84 and len(p.definitions('PL_ACTUAL')['records'])==8)
    need([r['value'] for r in out['results']]==['1200','60','24','-120','50','2.5','20'])
    need(out['observations'][3]['value']=='999' and out['results'][4]['value']=='50')
    need(out['coverage']['full_source_or_month_population'] is False)


@pytest.mark.parametrize('field',['Revenue','Traffic','Store Days','COGS'])
@pytest.mark.parametrize('state',['missing','null','invalid'])
def test_quality_separation_and_withholding(field,state):
    data=rows();data[0][field]={'state':state,'value':None};out=run(data)
    need(next(r for r in out['results'] if r['metric']==field)['value_state']=='withheld')
    need(out['observations'][NUMBERS.index(field)]['value_state']==state)


@pytest.mark.parametrize('value',['-3','0','2.5'])
def test_sign_flip_is_not_absolute_value(value):
    data=rows()
    for row in data:row['COGS']['value']=value
    result=run(data)['results'][3];need(Fraction(result['value'])==-12*Fraction(value))


@pytest.mark.parametrize('field',['Store Days','Traffic'])
def test_zero_denominators(field):
    data=rows()
    for row in data:row[field]['value']='0'
    result=run(data)['results'][-1];need(result['value_state']=='zero_denominator' and result['value'] is None)


@pytest.mark.parametrize('value',[True,2.5,'NaN','Infinity','1e31','PRIVATE_FINANCE_CANARY'])
def test_numeric_type_privacy(value):
    data=rows();data[0]['Revenue']['value']=value;out=run(data)
    need(out['observations'][0]['value_state']=='invalid' and 'PRIVATE_FINANCE_CANARY' not in json.dumps(out))


@pytest.mark.parametrize('variant',['duplicate','outside','fy_fraction','mixed_fy','mixed_month','period','extra','store_number','store_empty','wrong_source','foreign','resolver','revoked','old_generation','too_many','fy_null'])
def test_source_identity_fiscal_authority_boundaries(variant):
    data=rows();kwargs={}
    if variant=='duplicate':data[1]['excel_row']=2
    elif variant=='outside':data[0]['excel_row']=514
    elif variant=='fy_fraction':data[0]['fy']['value']='2023.5'
    elif variant=='mixed_fy':data[0]['fy']['value']='2022'
    elif variant=='mixed_month':data[0]['month']='2023-05-01'
    elif variant=='period':data[0]['month']='2026-11-01'
    elif variant=='extra':data[0]['person']='PRIVATE_FINANCE_CANARY'
    elif variant=='store_number':data[0]['store']=123
    elif variant=='store_empty':data[0]['store']=''
    elif variant=='wrong_source':kwargs['owned']=lambda *_:p.source('PL_AOP')
    elif variant=='foreign':
        a,_,_=d.callbacks('PL_ACTUAL');a['subject']['workspace_id']='client-simpsons';kwargs.update(auth=a,resolve=lambda *_:a)
    elif variant=='resolver':kwargs['resolve']=None
    elif variant=='revoked':
        a,_,_=d.callbacks('PL_ACTUAL');calls=[]
        def revoke(*_):calls.append(1);return a if len(calls)==1 else None
        kwargs['resolve']=revoke
    elif variant=='old_generation':reject(lambda:p.source('finance_v1'));return
    elif variant=='too_many':data.append({**deepcopy(data[-1]),'excel_row':14})
    else:
        for row in data:row['fy']={'state':'null','value':None}
        need(run(data)['records'][0]['raw_source_fy']['state']=='null');return
    reject(lambda:run(data,**kwargs))


def xml_fixture(scenario,quality=False):
    headers=list(FIELDS);strings=[*headers,'SYNTHETIC-STORE'];buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,'w') as z:
        z.writestr('xl/sharedStrings.xml','<sst xmlns="'+NS[1:-1]+'">'+''.join('<si><t>'+s+'</t></si>' for s in strings)+'</sst>')
        z.writestr('xl/workbook.xml','<workbook xmlns="'+NS[1:-1]+'" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Sheet1" r:id="rId1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels','<Relationships><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>')
        parts=['<worksheet xmlns="'+NS[1:-1]+'"><sheetData><row r="1">']
        for j,_ in enumerate(headers):parts.append(f'<c r="{chr(65+j)}1" t="s"><v>{j}</v></c>')
        parts.append('</row>')
        for n in range(2,514):
            parts.append(f'<row r="{n}">')
            for j,field in enumerate(headers):
                address=f'{chr(65+j)}{n}'
                if field=='Store Code':parts.append(f'<c r="{address}" t="s"><v>{len(headers)}</v></c>');continue
                if quality and field=='COGS' and n==2:continue
                if quality and field=='COGS' and n==3:parts.append(f'<c r="{address}"/>');continue
                if quality and field=='COGS' and n==4:parts.append(f'<c r="{address}" t="inlineStr"><is><t>PRIVATE_FINANCE_CANARY</t></is></c>');continue
                if field=='Month':value=str(date(2023 if scenario=='PL_ACTUAL' else 2026,4 if n%2==0 else 5,1).toordinal()-date(1899,12,30).toordinal())
                elif field=='FY':value='2023' if scenario=='PL_ACTUAL' else '2026'
                else:value='100.125' if field=='Revenue' else '2.5' if field=='Traffic' else '2' if field=='Store Days' else '-3' if field=='COGS' and n%2 else '10' if field=='COGS' else '999'
                parts.append(f'<c r="{address}"><v>{value}</v></c>')
            parts.append('</row>')
        parts.append('</sheetData></worksheet>');z.writestr('xl/worksheets/sheet1.xml',''.join(parts))
    return buffer.getvalue()


def synthetic_compare(quality=False):
    artifacts={s:xml_fixture(s,quality) for s in EXPECTED};budget=d.LIMIT.Budget()
    try:
        budget.begin_pass('production');outputs=[];schema={}
        for scenario in EXPECTED:
            values,summary=d.read_candidates(io.BytesIO(artifacts[scenario]),scenario,budget,'production');schema[scenario]=summary
            for selected in d.select(values):outputs.append(run(selected,scenario))
        budget.begin_pass('oracle');truth={s:oracle_member(io.BytesIO(artifacts[s]),s,budget) for s in EXPECTED}
        checks=oracle_compare(outputs,truth,schema);need(budget.summary()['whole_run_accounted_peak_bytes']<64000000)
        return outputs,truth,schema,checks
    finally:budget.close()


@pytest.mark.parametrize('quality',[False,True])
def test_independent_source_replay_and_schema_states(quality):
    outputs,truth,schema,checked=synthetic_compare(quality)
    need(checked['partitions']==4 and checked['observations']==336 and checked['aggregates']==16 and checked['ratios']==12)
    if quality:need(schema['PL_ACTUAL']['fields']['COGS']=={'observed':509,'missing':1,'null':1,'invalid':1})
    need('PRIVATE_FINANCE_CANARY' not in json.dumps(outputs))


@pytest.mark.parametrize('variant',['raw','identity','store','fy','sign','phase','ratio','drop','population','scenario','rank','lineage'])
def test_oracle_fault_injection(variant):
    outputs,truth,schema,_=synthetic_compare();bad=deepcopy(outputs)
    if variant=='raw':bad[0]['observations'][0]['value']='0'
    elif variant=='identity':bad[0]['records'][0]['record_ref']='0'*64
    elif variant=='store':bad[0]['records'][0]['source_store_key']['value']='OTHER'
    elif variant=='fy':bad[0]['records'][0]['raw_source_fy']['value']='1900'
    elif variant=='sign':bad[0]['results'][3]['value']=bad[0]['results'][3]['raw_sum']
    elif variant=='phase':bad[0]['results'][3]['phase']='final_policy'
    elif variant=='ratio':bad[0]['results'][-1]['value']='0'
    elif variant=='drop':bad.pop()
    elif variant=='population':bad[0]['results'][0]['population']['denominator_manifest']='0'*64
    elif variant=='scenario':bad[0]['source']=expected_source('PL_AOP')
    elif variant=='rank':bad[0],bad[1]=bad[1],bad[0]
    else:bad[0]['results'][-1]['definition_ref']={}
    reject(lambda:oracle_compare(bad,truth,schema))


def test_independence_and_unchanged_caps(monkeypatch):
    outputs,truth,schema,_=synthetic_compare()
    def deny(*a,**kw):raise AssertionError('ORACLE_REUSED_PRODUCTION')
    for obj,name in ((d,'select'),(d,'read_candidates'),(p,'source'),(p,'identity'),(p,'partition'),(p.sales,'numeric'),(p,'calculate')):monkeypatch.setattr(obj,name,deny)
    budget=d.LIMIT.Budget()
    try:
        budget.begin_pass('oracle');other={s:oracle_member(io.BytesIO(xml_fixture(s)),s,budget) for s in EXPECTED}
        need(oracle_compare(outputs,other,schema)['observations']==336)
        need(d.LIMIT.MAX_BYTES==64000000 and d.LIMIT.DEADLINE_SECONDS==45)
        reject(lambda:budget.check(64000000));budget.deadline=0;reject(lambda:budget.check())
    finally:budget.close()


def test_frozen_mapping_lineage_and_preserved_receipts():
    mapping=json.loads((d.EVIDENCE/'consolidated-business-mapping-v1/consolidated-mapping.json').read_text())
    for definition in p.FORMULAS.values():
        original=next(v for v in mapping['Formula definitions'] if v['formula_id']==definition['formula_id'])
        need({k:original[k] for k in definition}==definition)
    need(p.BASE_RULE==next(v for v in mapping['Calculation rules'] if v['rule_id']=='PL_BASE_SIGNS'))
    for path,digest in d.PRESERVED.items():need(hashlib.sha256(path.read_bytes()).hexdigest()==digest)


@pytest.mark.skipif(os.environ.get('SUBWAY_FINANCE_PREFLIGHT')!='1',reason='One explicitly enabled complete candidate preflight')
def test_finance_schema_preflight():
    d.guard();report=d.preflight();need(report['status']=='finance_preflight_passed','REAL_FINANCE_PREFLIGHT_BLOCKED')


@pytest.mark.skipif(os.environ.get('SUBWAY_FINANCE_REAL')!='1',reason='One explicitly enabled two-pass acceptance after preflight')
def test_finance_real_acceptance():
    d.guard();report=d.validate(oracle_read,oracle_compare);need(report['status']=='bounded_finance_independently_verified','REAL_FINANCE_ACCEPTANCE_BLOCKED')



@pytest.mark.parametrize('variant',['valid','version','code','pin','cap','deadline','count','boolean_count','required_dimension','scope'])
def test_preflight_binding_rejections(variant):
    fields={f:{'observed':512,'missing':0,'null':0,'invalid':0} for f in FIELDS}
    gate={'status':'finance_preflight_passed','version':p.VERSION,'source_pins':{str(k.relative_to(d.ROOT)):v for k,v in d.PINS.items()},
      'implementation_sha256':d.implementation(),'schema':{s:{'compatible':True,'physical_rows':512,'candidate_rows':[2,513],'fields':deepcopy(fields)} for s in EXPECTED},
      'memory':{'cap_bytes':64000000,'whole_run_accounted_peak_bytes':10000000,'elapsed_seconds':1}}
    if variant=='version':gate['version']='stale'
    elif variant=='code':gate['implementation_sha256']={}
    elif variant=='pin':gate['source_pins']={}
    elif variant=='cap':gate['memory']['whole_run_accounted_peak_bytes']=64000001
    elif variant=='deadline':gate['memory']['elapsed_seconds']=46
    elif variant=='count':gate['schema']['PL_ACTUAL']['fields']['COGS']['observed']=511
    elif variant=='boolean_count':gate['schema']['PL_ACTUAL']['fields']['COGS']={'observed':True,'missing':511,'null':0,'invalid':0}
    elif variant=='required_dimension':gate['schema']['PL_ACTUAL']['fields']['Month']={'observed':511,'missing':1,'null':0,'invalid':0}
    elif variant=='scope':gate['schema'].pop('PL_AOP')
    if variant=='valid':d.require_preflight(gate)
    else:reject(lambda:d.require_preflight(gate))


@pytest.mark.parametrize('variant',['date_system','header','reference','duplicate','missing_month','fy_fraction','fy_null','unsupported_numeric'])
def test_schema_preflight_variants(variant):
    original=xml_fixture('PL_ACTUAL')
    with zipfile.ZipFile(io.BytesIO(original)) as z:contents={n:z.read(n) for n in z.namelist()}
    xml=contents['xl/worksheets/sheet1.xml'].decode()
    if variant=='date_system':contents['xl/workbook.xml']=contents['xl/workbook.xml'].replace(b'<sheets>',b'<workbookPr date1904="1"/><sheets>')
    elif variant=='header':xml=xml.replace('<c r="J1" t="s"><v>9</v></c>','')
    elif variant=='reference':xml=xml.replace('<c r="C2" t="s"><v>10</v></c>','<c r="C2" t="s"><v>99999</v></c>')
    elif variant=='duplicate':xml=xml.replace('<c r="J2"><v>10</v></c>','<c r="J2"><v>10</v></c><c r="J2"><v>10</v></c>')
    elif variant=='missing_month':xml=xml.replace('<c r="A2"><v>45017</v></c>','')
    elif variant=='fy_fraction':xml=xml.replace('<c r="B2"><v>2023</v></c>','<c r="B2"><v>2023.5</v></c>')
    elif variant=='fy_null':xml=xml.replace('<c r="B2"><v>2023</v></c>','<c r="B2"/>')
    else:xml=xml.replace('<c r="J2"><v>10</v></c>','<c r="J2" t="b"><v>1</v></c>')
    contents['xl/worksheets/sheet1.xml']=xml.encode();buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,'w') as z:
        for key,value in contents.items():z.writestr(key,value)
    budget=d.LIMIT.Budget()
    try:
        budget.begin_pass('production')
        if variant in ('date_system','header','reference','duplicate','missing_month'):reject(lambda:d.read_candidates(io.BytesIO(buffer.getvalue()),'PL_ACTUAL',budget,'production'))
        else:
            values,schema=d.read_candidates(io.BytesIO(buffer.getvalue()),'PL_ACTUAL',budget,'production')
            need(schema['compatible']==(variant=='fy_null'))
            if variant=='fy_null':need(schema['fields']['FY']['null']==1)
    finally:budget.close()


def test_finance_sales_and_database_identities_never_alias():
    need(p.identity('PL_ACTUAL',2)!=p.identity('PL_AOP',2))
    need(p.identity('PL_ACTUAL',2)!=p.sales.record_identity(2))
    reject(lambda:run(owned=lambda *_:deepcopy(p.sales.SOURCE)))
    reject(lambda:p.source('finance_v2'))


def test_pinned_reporting_sign_configuration_without_execution():
    import ast
    path=d.EVIDENCE/'pl.py';raw=path.read_bytes()
    need(hashlib.sha256(raw).hexdigest()==d.PINS[path],'REPORTING_SOURCE_PIN')
    tree=ast.parse(raw.decode());values={}
    for node in tree.body:
        if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):
            name=node.targets[0].id
            if name=='base_metrics':values[name]=ast.literal_eval(node.value)
            elif name=='_negative_metrics':values[name]=set(ast.literal_eval(node.value.args[0]))
    need(all(f in values['base_metrics'] for f in ('Revenue','Traffic','Store Days','COGS')))
    need('COGS' in values['_negative_metrics'] and all(f not in values['_negative_metrics'] for f in ('Revenue','Traffic','Store Days','ADS','ADT','APC')))
