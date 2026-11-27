"""Private Operations synthetic gates and separately enabled one-shot source gates.
Oracle uses stdlib XML and Fraction; no adapter/parser/matcher for expectations.
"""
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
from scripts import validate_subway_operations_observations as d
from workflow_api import operations_observation_projection as p
from workflow_api.service import ApiFailure

EXPECTED={'SALES_ACTUAL': {'workbook': 'sales_master.xlsx', 'worksheet': 'Actual', 'member': 'xl/worksheets/sheet1.xml', 'sha256': '5944be59f2a0660c6e81da3bbeae9d42e2d795af1ab12206d0a7a045eea95adc', 'period_range': ('2023-04-01', '2026-01-01'), 'source_rows': 30575, 'fields': {'Store Code': 'FIELD:e324ba8392fc297a', 'Status': 'FIELD:04465f8edba28a3b', 'Type': 'FIELD:2289533d6e306da5', 'Cohort': 'FIELD:464ae83efcb5694e', 'LFL': 'FIELD:8523d107469225e4', 'Split': 'FIELD:854e105b470da946', 'Month': 'FIELD:b260ae268389538d', 'Store Days': 'FIELD:56c75866c2bca8e5', 'Traffic': 'FIELD:18fc1c91c4db138a', 'FY': 'FIELD:993e677e2018807a'}}, 'SALES_AOP': {'workbook': 'sales_master.xlsx', 'worksheet': 'AOP', 'member': 'xl/worksheets/sheet3.xml', 'sha256': '5944be59f2a0660c6e81da3bbeae9d42e2d795af1ab12206d0a7a045eea95adc', 'period_range': ('2025-04-01', '2026-03-01'), 'source_rows': 17082, 'fields': {'Store Code': 'FIELD:135c463c6d529d9b', 'Status': 'FIELD:efec28691b0bf702', 'Type': 'FIELD:f2c77679b373e1d3', 'Cohort': 'FIELD:66f157f56b47d306', 'LFL': 'FIELD:58c4d3a64501b63c', 'Split': 'FIELD:d010e93a7ae95385', 'Month': 'FIELD:e597dc87a51958ca', 'Store Days': 'FIELD:12f8cf43af8033f4', 'Traffic': 'FIELD:c7937b42ede9401e', 'FY': 'FIELD:d443e226e5d2fc40'}}, 'PL_ACTUAL': {'workbook': 'actual_master.xlsx', 'worksheet': 'Sheet1', 'member': 'xl/worksheets/sheet1.xml', 'sha256': '00a7b90ef47150fa283332908af3165505778b3620747cf631bf3737f784a6ce', 'period_range': ('2022-06-01', '2026-10-01'), 'source_rows': 19938, 'fields': {'Store Code': 'FIELD:6b6605ac9738925c', 'Month': 'FIELD:dff6919932f74ba1', 'Store Days': 'FIELD:672a14879a6ac834', 'Traffic': 'FIELD:e92fa2f27868904a', 'FY': 'FIELD:4a91ea5fd4a57094'}}, 'PL_AOP': {'workbook': 'aop_master.xlsx', 'worksheet': 'Sheet1', 'member': 'xl/worksheets/sheet1.xml', 'sha256': '24d21b3f9fc7a5b18da55496fc9a55febe17a3b0b20772220c5457d6f33b3028', 'period_range': ('2026-04-01', '2027-03-01'), 'source_rows': 9284, 'fields': {'Store Code': 'FIELD:886609bd9797bdaa', 'Month': 'FIELD:85c453a6d5edb567', 'Store Days': 'FIELD:5c33adf8c44687db', 'Traffic': 'FIELD:849c46658a99afb0', 'FY': 'FIELD:cb48646ac2d4b208'}}}
NS='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
NUMBERS=('Store Days','Traffic')
CLASSES=('Status','Type','Cohort','LFL','Split')
STATES=('observed','missing','null','invalid')


def need(ok,code='OPERATIONS_INDEPENDENT_DISAGREEMENT'):
    if not ok:raise AssertionError(code)


def sha(value):return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def expected_source(scenario):
    cfg=EXPECTED[scenario]
    return {'customer_id':'subway','workspace_id':'client-subway','owner_id':'subway-client',
      'connection_id':'offline-operations-workbooks','source_instance_id':cfg['workbook'],
      'snapshot_id':'sha256:'+cfg['sha256'],'snapshot_sha256':cfg['sha256'],
      'binding_id':'workbook:'+cfg['workbook']+'::'+cfg['worksheet'],'worksheet':cfg['worksheet'],
      'schema_version':'operations-consumed-fields-v1','transform_version':'subway.operations-observation.v1',
      'identity_version':'worksheet-row-v1','scenario_id':scenario,'scenario_kind':'plan' if scenario.endswith('AOP') else 'actual'}


def classes(scenario):return tuple(f for f in CLASSES if f in EXPECTED[scenario]['fields'])


def oracle_member(path,scenario,budget):
    cfg=EXPECTED[scenario];decoded=[];columns={};stats={f:{s:0 for s in STATES} for f in cfg['fields']}
    with zipfile.ZipFile(path) as z:
        class Reader:
            def __init__(self,stream):self.stream=stream;self.count=0
            def read(self,size):
                need(0<=size<=65536,'ORACLE_READ_BOUND');budget.check(4194304)
                raw=self.stream.read(size);self.count+=len(raw);need(self.count<=2097152,'ORACLE_MEMBER_BOUND')
                budget.passes['oracle']['expanded_bytes']+=len(raw)
                need(budget.passes['oracle']['expanded_bytes']<=64000000,'ORACLE_PASS_BOUND');return raw
        strings=[]
        if 'xl/sharedStrings.xml' in z.namelist():
            with z.open('xl/sharedStrings.xml') as stream:
                for _,item in ET.iterparse(Reader(stream),events=('end',)):
                    if item.tag==NS+'si':strings.append(''.join(t.text or '' for t in item.iter(NS+'t')));item.clear()
        def word(cell):
            if cell is None:return {'state':'missing','value':None}
            if cell.find(NS+'f') is not None:return {'state':'invalid','value':None}
            kind=cell.attrib.get('t','n');raw=cell.findtext(NS+'v')
            if kind=='inlineStr':value=''.join(t.text or '' for t in cell.iter(NS+'t'))
            elif kind=='s':
                need(raw is not None and raw.isdigit() and int(raw)<len(strings),'ORACLE_STRING_INDEX');value=strings[int(raw)]
            else:return {'state':'null' if raw is None else 'invalid','value':None}
            need(len(value)<=16000,'ORACLE_STRING_BOUND')
            return {'state':'observed','value':value} if value else {'state':'null','value':None}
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
                    valid=dec.is_finite() and len(dec.as_tuple().digits)<=30 and abs(number)<=10**30 and abs(dec.as_tuple().exponent)<=100
                if not valid:state='invalid';number=None
            return native,(state,number) if number is not None else None
        with z.open(cfg['member']) as stream:
            for _,item in ET.iterparse(Reader(stream),events=('end',)):
                if item.tag!=NS+'row':continue
                ordinal=int(item.attrib['r']);need(ordinal==len(decoded)+2 if columns else ordinal==1,'ORACLE_ROW_GAP');cells={}
                for cell in item:
                    address=cell.attrib.get('r','');need(re.fullmatch(r'[A-Z]{1,3}'+str(ordinal),address) is not None,'ORACLE_CELL_POSITION')
                    col=''.join(c for c in address if c.isalpha());need(col not in cells,'ORACLE_DUPLICATE_CELL');cells[col]=cell
                if ordinal==1:
                    for col,cell in cells.items():
                        label=word(cell)['value']
                        if label in cfg['fields']:need(label not in columns,'ORACLE_DUPLICATE_HEADER');columns[label]=col
                    need(set(columns)==set(cfg['fields']),'ORACLE_HEADER')
                else:
                    row={'excel_row':ordinal,'numbers':{},'native':{}}
                    for field,col in columns.items():
                        cell=cells.get(col)
                        if field=='Store Code' or field in CLASSES:
                            val=word(cell);need(val['state']!='invalid' and (field!='Store Code' or val['state']=='observed'),'ORACLE_ATTRIBUTE')
                            row['store' if field=='Store Code' else field]=val;stats[field][val['state']]+=1
                        elif field=='Month':
                            native,pair=numeric(cell);need(pair is not None and native['value'].isdigit(),'ORACLE_MONTH')
                            serial=int(native['value']);need(61<=serial<=100000,'ORACLE_DATE')
                            month=date.fromordinal(date(1899,12,31).toordinal()+serial-1).isoformat();lo,hi=cfg['period_range']
                            need(month.endswith('-01') and lo<=month<=hi,'ORACLE_PERIOD');row['month']=month;stats[field]['observed']+=1
                        else:
                            native,pair=numeric(cell);state,number=(native['state'],None) if pair is None else pair
                            if native['state']=='observed' and pair is None:state='invalid'
                            if field=='FY' and number is not None and number.denominator!=1:state='invalid'
                            stats[field][state]+=1
                            if field=='FY':row['fy']=native
                            else:row['native'][field]=native;row['numbers'][field]=(state,number)
                    decoded.append(row);budget.document('oracle',0)
                item.clear();budget.check(4194304)
                if len(decoded)==512:break
    need(len(decoded)==512,'ORACLE_ROW_COUNT')
    return decoded,{'candidate_rows':[2,513],'physical_rows':512,'fields':stats,'periods':sorted({r['month'] for r in decoded}),
      'compatible':all(x['invalid']==0 for x in stats.values()),'full_workbook_schema_checked':False,'source_rows':cfg['source_rows']}


def oracle_read(budget):
    return {s:oracle_member(d.shared.WORKBOOK if c['workbook']=='sales_master.xlsx' else d.EVIDENCE/c['workbook'],s,budget) for s,c in EXPECTED.items()}


def oracle_compare(outputs,truth,schema):
    selected=[];classification_counts={};candidate_business_duplicates={}
    for scenario,(allrows,summary) in truth.items():
        need(summary==schema[scenario],'ORACLE_SCHEMA');buckets={};business={}
        for row in allrows:
            key=(row['month'],sha(row['fy']),sha({f:row[f] for f in classes(scenario)}));buckets.setdefault(key,[]).append(row)
            local=(row['month'],sha(row['store']));business[local]=business.get(local,0)+1
        candidate_business_duplicates[scenario]=sum(n-1 for n in business.values())
        keys=sorted(buckets);n=len(keys);ranks=list(range(n)) if n<=24 else [int(Fraction(i*(n-1),23)) for i in range(24)]
        selected += [(scenario,rank,buckets[keys[rank]][:12]) for rank in ranks]
        classification_counts[scenario]={f:len({sha(r[f]) for r in allrows}) for f in classes(scenario)}
    need(len(outputs)==len(selected),'ORACLE_PARTITION_COUNT')
    totals={'partitions':len(outputs),'identities':0,'observations':0,'classifications':0,'aggregates':0,'by_scenario':{},
      'candidate_classification_state_distinct_counts':classification_counts,'candidate_same_full_store_month_extras':candidate_business_duplicates}
    for out,(scenario,rank,rows) in zip(outputs,selected):
        src=expected_source(scenario);need(out['source']==src and out['version']=='subway.operations-observation.v1','ORACLE_SOURCE')
        core={'version':'subway.operations-observation.v1','scenario':scenario,'snapshot_sha256':EXPECTED[scenario]['sha256'],
          'worksheet':EXPECTED[scenario]['worksheet'],'rows':[r['excel_row'] for r in rows],'source_month':rows[0]['month'],
          'raw_fy_sha256':sha(rows[0]['fy']),'classification_sha256':sha({f:rows[0][f] for f in classes(scenario)}),'group_rank':rank}
        need(out['partition']=={**core,'id':sha(core)},'ORACLE_SELECTION_RANK')
        fields=(*NUMBERS,*classes(scenario));need(len(out['records'])==len(rows) and len(out['observations'])==len(rows)*len(fields) and len(out['results'])==2,'ORACLE_COUNTS')
        references=[]
        for i,row in enumerate(rows):
            ref=sha({'identity_version':'worksheet-row-v1','source':src,'worksheet':EXPECTED[scenario]['worksheet'],'excel_row':row['excel_row']});references.append(ref)
            need(out['records'][i]=={'record_ref':ref,'source_store_key':row['store'],'canonical_store_id':None,
              'source_month':row['month'],'raw_source_fy':row['fy'],'physical_grain':'raw_worksheet_row',
              'provenance':{'artifact_sha256':EXPECTED[scenario]['sha256'],'worksheet':EXPECTED[scenario]['worksheet'],'excel_row':row['excel_row']}},'ORACLE_IDENTITY_ATTRIBUTES')
            for j,field in enumerate(fields):
                actual=out['observations'][i*len(fields)+j];native=row['native'][field] if field in NUMBERS else row[field]
                state,value=row['numbers'][field] if field in NUMBERS else (native['state'],native['value'])
                need(actual['record_ref']==ref and actual['field']==field and actual['field_id']==EXPECTED[scenario]['fields'][field],'ORACLE_FIELD')
                need(actual['definition_version']=='subway.operations-observation.v1' and actual['native_value_sha256']==sha(native),'ORACLE_VERSION_NATIVE')
                need(actual['value_state']==state and (actual['value'] is None if value is None else Fraction(actual['value'])==value if field in NUMBERS else actual['value']==value),'ORACLE_RAW_VALUE')
                need(actual['source_native_type']==('xlsx_number' if field in NUMBERS else 'xlsx_string') and actual['scenario_id']==scenario and actual['source_binding']==src['binding_id'],'ORACLE_SCOPE_TYPE')
                need(actual['evidence_class']=='observed_source_attribute' and actual['policy_approved'] is False,'ORACLE_EVIDENCE')
                unit='source_store_days' if field=='Store Days' else ('sales_source_traffic' if scenario.startswith('SALES') else 'pl_source_traffic') if field=='Traffic' else 'source_classification'
                need(actual['unit']==unit,'ORACLE_UNIT')
        for field,result in zip(NUMBERS,out['results']):
            states=[row['numbers'][field][0] for row in rows];valid=all(s=='observed' for s in states)
            need(result['field']==field and result['population']=={'rows':core['rows'],'record_refs_sha256':sha(references),'states':{s:states.count(s) for s in STATES},'excluded_rows':0},'ORACLE_POPULATION')
            need(result['phase']=='selected_source_rows_only' and result['definition']=={'version':'subway.operations-observation.v1','operation':'sum_original_source_values','field_id':EXPECTED[scenario]['fields'][field]},'ORACLE_LINEAGE')
            need(result['value_state']==('calculated' if valid else 'withheld') and result['policy_approved'] is False,'ORACLE_RESULT_STATE')
            need(Fraction(result['value'])==sum((row['numbers'][field][1] for row in rows),Fraction(0)) if valid else result['value'] is None,'ORACLE_SUM')
        entry=totals['by_scenario'].setdefault(scenario,{'partitions':0,'rows':0,'observations':0,'classifications':0,'aggregates':0})
        for key,n in [('partitions',1),('rows',len(rows)),('observations',len(rows)*len(fields)),('classifications',len(rows)*len(classes(scenario))),('aggregates',2)]:entry[key]+=n
        totals['identities']+=len(rows);totals['observations']+=len(rows)*len(fields);totals['classifications']+=len(rows)*len(classes(scenario));totals['aggregates']+=2
    return totals


def rows(scenario='SALES_ACTUAL'):
    month=EXPECTED[scenario]['period_range'][0]
    return [{'excel_row':i,'month':month,'fy':{'state':'observed','value':month[:4]},'store':{'state':'observed','value':'SYNTHETIC-STORE'},
      **{f:{'state':'observed','value':'2' if f=='Store Days' else '7.25'} for f in NUMBERS},
      **{f:{'state':'observed','value':'SYNTHETIC-'+f} for f in classes(scenario)}} for i in range(2,14)]


def run(data=None,scenario='SALES_ACTUAL',**kw):
    a,r,o=d.callbacks(scenario)
    return p.preview(kw.get('auth',a),kw.get('resolve',r),kw.get('owned',o),scenario,data if data is not None else rows(scenario),kw.get('rank',0))


def reject(call):
    try:call()
    except (ApiFailure,d.LIMIT.Blocked,AssertionError,ValueError):return
    raise AssertionError('EXPECTED_REJECTION')


@pytest.fixture(autouse=True)
def private_io(monkeypatch,request):
    def deny(*a,**kw):raise AssertionError('FORBIDDEN_EXTERNAL_IO')
    monkeypatch.setattr(socket.socket,'connect',deny);monkeypatch.setattr(sqlite3,'connect',deny)
    import psycopg,pymongo
    from workflow_api.storage import WorkflowStore
    monkeypatch.setattr(psycopg,'connect',deny);monkeypatch.setattr(pymongo,'MongoClient',deny);monkeypatch.setattr(WorkflowStore,'__init__',deny)
    if request.node.name not in ('test_operations_schema_preflight','test_operations_real_acceptance'):
        opened=Path.open;forbidden={d.shared.WORKBOOK.resolve()}|{(d.EVIDENCE/c['workbook']).resolve() for c in EXPECTED.values() if c['workbook']!='sales_master.xlsx'}
        def safe(path,*args,**kw):
            if path.resolve() in forbidden:raise AssertionError('SYNTHETIC_SOURCE_OPEN')
            return opened(path,*args,**kw)
        monkeypatch.setattr(Path,'open',safe)


def xml_fixture(scenario,quality=False,groupcount=4):
    cfg=EXPECTED[scenario];headers=list(cfg['fields']);buffer=io.BytesIO()
    def cell(col,n,text=None,num=None,empty=False):
        pos=f'{chr(65+col)}{n}'
        return f'<c r="{pos}"/>' if empty else f'<c r="{pos}" t="inlineStr"><is><t>{text}</t></is></c>' if text is not None else f'<c r="{pos}"><v>{num}</v></c>'
    with zipfile.ZipFile(buffer,'w') as z:
        z.writestr('xl/workbook.xml',f'<workbook xmlns="{NS[1:-1]}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="{cfg["worksheet"]}" r:id="rId1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels',f'<Relationships><Relationship Id="rId1" Target="/{cfg["member"]}"/></Relationships>')
        parts=[f'<worksheet xmlns="{NS[1:-1]}"><sheetData><row r="1">']
        parts.extend(cell(j,1,text=f) for j,f in enumerate(headers));parts.append('</row>')
        for n in range(2,514):
            parts.append(f'<row r="{n}">')
            for j,f in enumerate(headers):
                if quality and f in ('Traffic','Cohort') and n==2:continue
                if quality and f in ('Traffic','Cohort') and n==3:parts.append(cell(j,n,empty=True));continue
                if quality and f=='Traffic' and n==4:parts.append(cell(j,n,text='PRIVATE_OPERATIONS_CANARY'));continue
                if f=='Store Code':parts.append(cell(j,n,text='SYNTHETIC-STORE'));continue
                if f in CLASSES:parts.append(cell(j,n,text=f'SYNTHETIC-{f}-{n%groupcount}'));continue
                if f=='Month':
                    year=int(cfg['period_range'][0][:4]);month=int(cfg['period_range'][0][5:7])+(n%2)
                    num=str(date(year,month,1).toordinal()-date(1899,12,30).toordinal())
                elif f=='FY':num=cfg['period_range'][0][:4]
                else:num='2' if f=='Store Days' else '7.25'
                parts.append(cell(j,n,num=num))
            parts.append('</row>')
        parts.append('</sheetData></worksheet>');z.writestr(cfg['member'],''.join(parts))
    return buffer.getvalue()


def synthetic_compare(quality=False,groupcount=4):
    artifacts={s:xml_fixture(s,quality,groupcount) for s in EXPECTED};budget=d.LIMIT.Budget()
    try:
        outputs=[];schema={};budget.begin_pass('production')
        for scenario in EXPECTED:
            data,findings=d.read_candidates(io.BytesIO(artifacts[scenario]),scenario,budget,'production');schema[scenario]=findings
            for rank,selected in p.select(scenario,data):outputs.append(run(selected,scenario,rank=rank))
        budget.begin_pass('oracle');truth={s:oracle_member(io.BytesIO(artifacts[s]),s,budget) for s in EXPECTED}
        checked=oracle_compare(outputs,truth,schema);need(budget.summary()['whole_run_accounted_peak_bytes']<=64000000)
        return outputs,truth,schema,checked
    finally:budget.close()


@pytest.fixture(scope='module')
def replay():return synthetic_compare()


@pytest.mark.parametrize('scenario',list(EXPECTED))
def test_original_source_observations(scenario):
    out=run(scenario=scenario);need(len(out['records'])==12 and out['results'][1]['value']=='87.00')
    need(out['source']['scenario_id']==scenario and out['coverage']['sales_pl_traffic_equivalence'] is False)
    need(all(x['policy_approved'] is False for x in out['observations']))


@pytest.mark.parametrize('field',['Traffic','Store Days','Type','Cohort','LFL','Split','Status','fy'])
@pytest.mark.parametrize('state',['missing','null'])
def test_missing_null_states(field,state):
    data=rows()
    for row in data:row[field]={'state':state,'value':None}
    out=run(data);need(len(out['records'])==12)
    if field in NUMBERS:need(next(x for x in out['results'] if x['field']==field)['value_state']=='withheld')
    elif field!='fy':need(all(x['value_state']==state for x in out['observations'] if x['field']==field))


@pytest.mark.parametrize('variant',['duplicate_row','missing_store','null_store','numeric_store','outside','boolrow','extra','badmonth','dateday','dateend','fyfraction','crossmonth','crossclass','crossfy','wrongsource','tenant','stale','revoked','oldgeneration','uem','many','rank'])
def test_identity_period_classification_authority_rejections(variant):
    data=rows();kw={}
    if variant=='duplicate_row':data[1]['excel_row']=2
    elif variant=='missing_store':data[0]['store']={'state':'missing','value':None}
    elif variant=='null_store':data[0]['store']={'state':'null','value':None}
    elif variant=='numeric_store':data[0]['store']['value']=12
    elif variant=='outside':data[0]['excel_row']=514
    elif variant=='boolrow':data[0]['excel_row']=True
    elif variant=='extra':data[0]['payload']='PRIVATE_OPERATIONS_CANARY'
    elif variant=='badmonth':data[0]['month']='not-a-date'
    elif variant=='dateday':data[0]['month']='2023-04-02'
    elif variant=='dateend':data[0]['month']='2026-02-01'
    elif variant=='fyfraction':data[0]['fy']['value']='2023.5'
    elif variant=='crossmonth':data[0]['month']='2023-05-01'
    elif variant=='crossclass':data[0]['Type']['value']='OTHER'
    elif variant=='crossfy':data[0]['fy']['value']='2024'
    elif variant=='wrongsource':kw['owned']=lambda *_:p.source('PL_ACTUAL')
    elif variant=='tenant':
        a,_,_=d.callbacks('SALES_ACTUAL');a['subject']['workspace_id']='client-simpsons';kw.update(auth=a,resolve=lambda *_:a)
    elif variant=='stale':kw['owned']=lambda *_:{**p.source('SALES_ACTUAL'),'snapshot_id':'stale'}
    elif variant=='revoked':
        a,_,_=d.callbacks('SALES_ACTUAL');calls=[]
        def revoked(*_):calls.append(1);return a if len(calls)==1 else None
        kw['resolve']=revoked
    elif variant=='oldgeneration':reject(lambda:p.source('finance_v1'));return
    elif variant=='uem':reject(lambda:p.source('SALES_UEM'));return
    elif variant=='many':data.append({**deepcopy(data[-1]),'excel_row':14})
    else:kw['rank']=True
    reject(lambda:run(data,**kw))


@pytest.mark.parametrize('value',[True,7.25,'NaN','Infinity','1e31','PRIVATE_OPERATIONS_CANARY'])
def test_invalid_numeric_privacy(value):
    data=rows();data[0]['Traffic']['value']=value;out=run(data)
    need(out['results'][1]['value_state']=='withheld' and 'PRIVATE_OPERATIONS_CANARY' not in json.dumps(out))


def test_zero_and_duplicate_store_not_deduplicated():
    data=rows()
    for row in data:row['Traffic']['value']='0'
    out=run(data);need(len(out['records'])==12 and len({x['record_ref'] for x in out['records']})==12)
    need(out['results'][1]['value']=='0' and out['results'][1]['population']['excluded_rows']==0)


def test_independent_replay_and_realistic_states(replay):
    outputs,truth,schema,checked=replay;need(checked['identities']==144 and checked['observations']==768)
    outputs,truth,schema,checked=synthetic_compare(True)
    need(schema['SALES_ACTUAL']['fields']['Cohort']=={'observed':510,'missing':1,'null':1,'invalid':0})
    need(schema['SALES_ACTUAL']['fields']['Traffic']=={'observed':509,'missing':1,'null':1,'invalid':1})
    need('PRIVATE_OPERATIONS_CANARY' not in json.dumps(outputs))


@pytest.mark.parametrize('variant',['identity','store','month','fy','classification','state','value','unit','scenario','native','provenance','duplicate','drop','rank','lineage','population','sum','policy'])
def test_oracle_fault_injection(replay,variant):
    outputs,truth,schema,_=replay;bad=deepcopy(outputs)
    if variant=='identity':bad[0]['records'][0]['record_ref']='0'*64
    elif variant=='store':bad[0]['records'][0]['source_store_key']['value']='OTHER'
    elif variant=='month':bad[0]['records'][0]['source_month']='1900-01-01'
    elif variant=='fy':bad[0]['records'][0]['raw_source_fy']['value']='1900'
    elif variant=='classification':bad[0]['observations'][2]['value']='OTHER'
    elif variant=='state':bad[0]['observations'][2]['value_state']='null'
    elif variant=='value':bad[0]['observations'][0]['value']='0'
    elif variant=='unit':bad[0]['observations'][1]['unit']='canonical_traffic'
    elif variant=='scenario':bad[0]['source']=expected_source('PL_ACTUAL')
    elif variant=='native':bad[0]['observations'][0]['native_value_sha256']='0'*64
    elif variant=='provenance':bad[0]['records'][0]['provenance']['worksheet']='other'
    elif variant=='duplicate':bad[0]['records'][1]=bad[0]['records'][0]
    elif variant=='drop':bad.pop()
    elif variant=='rank':bad[0]['partition']['group_rank']+=1
    elif variant=='lineage':bad[0]['results'][0]['definition']={}
    elif variant=='population':bad[0]['results'][0]['population']['excluded_rows']=1
    elif variant=='sum':bad[0]['results'][0]['value']='0'
    else:bad[0]['observations'][0]['policy_approved']=True
    reject(lambda:oracle_compare(bad,truth,schema))


def test_independence_caps_and_catalog(replay,monkeypatch):
    outputs,truth,schema,_=replay
    def denied(*a,**kw):raise AssertionError('ORACLE_REUSED_PRODUCTION')
    for obj,name in ((p,'select'),(p,'source'),(p,'identity'),(p,'preview'),(p.shared,'numeric'),(p,'calculate'),(d,'read_candidates')):monkeypatch.setattr(obj,name,denied)
    budget=d.LIMIT.Budget()
    try:
        budget.begin_pass('oracle');other={s:oracle_member(io.BytesIO(xml_fixture(s)),s,budget) for s in EXPECTED}
        need(oracle_compare(outputs,other,schema)['observations']==768)
        need(d.LIMIT.MAX_BYTES==64000000 and d.LIMIT.DEADLINE_SECONDS==45)
        reject(lambda:budget.check(64000000));budget.deadline=0;reject(lambda:budget.check())
    finally:budget.close()


def test_pinned_mapping_and_no_contract_change():
    mapping=d.EVIDENCE/'consolidated-business-mapping-v1/consolidated-mapping.json'
    need(hashlib.sha256(mapping.read_bytes()).hexdigest()==p.shared.MAPPING_SHA)
    m=json.loads(mapping.read_text())
    for scenario,cfg in EXPECTED.items():
        need({r['column']:r['field_id'] for r in m['Workbook columns'] if r['source_id']==expected_source(scenario)['binding_id'] and r['column'] in cfg['fields']}==cfg['fields'])
        catalog=p.definitions(scenario);need(all(r['layer']=='organization' and r['domain'] is None for r in catalog['records']))
    for path,digest in d.PRESERVED.items():need(hashlib.sha256(path.read_bytes()).hexdigest()==digest,'PRESERVED_RECEIPT_CHANGED')


@pytest.mark.skipif(os.environ.get('SUBWAY_OPERATIONS_PREFLIGHT')!='1',reason='Separate explicitly enabled consumed-field source gate')
def test_operations_schema_preflight():
    d.guard();report=d.preflight();need(report['status']=='operations_preflight_passed',report.get('code','PREFLIGHT_FAILED'))


@pytest.mark.skipif(os.environ.get('SUBWAY_OPERATIONS_REAL')!='1',reason='Separate explicitly enabled one-shot source acceptance')
def test_operations_real_acceptance():
    d.guard();report=d.validate(oracle_read,oracle_compare);need(report['status']=='bounded_operations_independently_verified',report.get('code','ACCEPTANCE_FAILED'))


def test_many_groups_even_rank_selection_independent():
    outputs,truth,schema,checked=synthetic_compare(groupcount=40)
    need(checked['by_scenario']['SALES_ACTUAL']['partitions']==24)
    ranks=[o['partition']['group_rank'] for o in outputs if o['source']['scenario_id']=='SALES_ACTUAL']
    need(ranks==[i*39//23 for i in range(24)],'DETERMINISTIC_SPREAD_CHANGED')


@pytest.mark.parametrize('variant',['status','source','version','code','scope','fields','negative','bool','invalid','required','cap','deadline','privacy'])
def test_preflight_binding_rejections(replay,variant):
    schema=replay[2]
    gate={'status':'operations_preflight_passed','version':p.VERSION,'source_pins':{str(k.relative_to(d.ROOT)):v for k,v in d.PINS.items()},
      'implementation_sha256':d.implementation(),'schema':deepcopy(schema),
      'memory':{'cap_bytes':64000000,'whole_run_accounted_peak_bytes':1000000,'elapsed_seconds':1},
      'privacy_check':{'status':'no_persistent_exposure_found_in_checked_artifacts'}}
    d.require_preflight(gate)
    if variant=='status':gate['status']='incomplete'
    elif variant=='source':gate['source_pins']={}
    elif variant=='version':gate['version']='old'
    elif variant=='code':gate['implementation_sha256']={}
    elif variant=='scope':gate['schema'].pop('PL_AOP')
    elif variant=='fields':gate['schema']['PL_AOP']['fields'].pop('Traffic')
    elif variant in ('negative','bool','invalid'):
        counts=gate['schema']['PL_AOP']['fields']['Traffic'];counts['observed']=-1 if variant=='negative' else True if variant=='bool' else 511
        if variant=='invalid':counts['invalid']=1
    elif variant=='required':gate['schema']['PL_AOP']['fields']['Store Code']={'observed':511,'missing':1,'null':0,'invalid':0}
    elif variant=='cap':gate['memory']['whole_run_accounted_peak_bytes']=64000001
    elif variant=='deadline':gate['memory']['elapsed_seconds']=45.01
    else:gate['privacy_check']['status']='possible_persistent_exposure_requires_review'
    reject(lambda:d.require_preflight(gate))


@pytest.mark.parametrize('variant',['header','date1904','rows','position','string_type'])
def test_xml_consumed_schema_negatives(variant):
    raw=xml_fixture('SALES_ACTUAL');source=zipfile.ZipFile(io.BytesIO(raw));target=io.BytesIO()
    with source,zipfile.ZipFile(target,'w') as z:
        for item in source.infolist():
            body=source.read(item.filename)
            if item.filename=='xl/workbook.xml' and variant=='date1904':body=body.replace(b'<sheets>',b'<workbookPr date1904="1"/><sheets>')
            if item.filename==EXPECTED['SALES_ACTUAL']['member']:
                if variant=='header':body=body.replace(b'<t>Traffic</t>',b'<t>Unsupported</t>',1)
                elif variant=='rows':body=body.replace(b'<row r="2">',b'<row r="3">',1)
                elif variant=='position':body=body.replace(b'r="A2"',b'r="A3"',1)
                elif variant=='string_type':body=body.replace(b'<t>SYNTHETIC-STORE</t>',b'<t></t>',1)
            z.writestr(item.filename,body)
    budget=d.LIMIT.Budget()
    try:
        budget.begin_pass('production');reject(lambda:d.read_candidates(io.BytesIO(target.getvalue()),'SALES_ACTUAL',budget,'production'))
    finally:budget.close()


def test_focused_privacy_check_has_safe_metadata_only():
    result=d.privacy_check();need(result['status']=='no_persistent_exposure_found_in_checked_artifacts')
    need(result['known_profile_amount_tokens_checked']>0 and result['sensitive_values_printed_or_persisted_by_check'] is False)
    need('source_store_key' not in json.dumps(result) and 'numeric_sum' not in json.dumps(result))
