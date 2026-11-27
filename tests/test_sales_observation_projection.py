"""Safe synthetic gates and explicitly enabled, single offline prefix acceptance."""
from copy import deepcopy
from collections import Counter
from datetime import date
from decimal import Decimal, localcontext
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
from scripts import validate_subway_sales_observations as d
from workflow_api import sales_observation_projection as p
from workflow_api.service import ApiFailure


def need(ok,code='SALES_ORACLE_DISAGREEMENT'):
    if not ok:raise AssertionError(code)


def independent_read(path,budget,*,scenario='SALES_ACTUAL',coverage=False):
    """Separate raw XML parser/selection; no production projector/numeric/date helper."""
    need(scenario in ('SALES_ACTUAL','SALES_AOP','SALES_UEM_BEFORE_SUBTOTAL','SALES_UEM_AFTER_SUBTOTAL'),'ORACLE_UNSUPPORTED_SCENARIO')
    uem=scenario.startswith('SALES_UEM_')
    worksheet='xl/worksheets/sheet2.xml' if uem else 'xl/worksheets/sheet3.xml' if scenario=='SALES_AOP' else 'xl/worksheets/sheet1.xml'
    if not coverage:budget.begin_pass('oracle')
    output=[];columns={};namespace='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
    with zipfile.ZipFile(path) as archive:
        with archive.open(worksheet) as stream:
            class Reader:
                count=0
                def read(self,amount):
                    need(0<=amount<=65536,'ORACLE_UNBOUNDED_READ');budget.check(4_194_304)
                    raw=stream.read(amount);self.count+=len(raw)
                    need(self.count<=2097152,'ORACLE_PREFIX_BOUND');budget.passes['oracle']['expanded_bytes']+=len(raw)
                    need(budget.passes['oracle']['expanded_bytes']<=64000000,'ORACLE_PASS_BOUND')
                    return raw
            for event,row in ET.iterparse(Reader(),events=('end',)):
                if row.tag!=namespace+'row':continue
                cells={}
                for cell in row:
                    address=cell.attrib['r'];col=''.join(c for c in address if c.isalpha())
                    need(col not in cells,'ORACLE_DUPLICATE_CELL');cells[col]=cell
                ordinal=int(row.attrib['r'])
                if ordinal==1:
                    for col,cell in cells.items():
                        label=''.join(cell.itertext()) if cell.attrib.get('t')=='inlineStr' else None
                        if label in ('Month','Revenue','Traffic','Store Days','ADS','ADT','APC'):
                            need(label not in columns,'ORACLE_HEADER_DUPLICATE');columns[label]=col
                    need(len(columns)==7,'ORACLE_HEADER_MISSING')
                else:
                    need(ordinal==len(output)+2,'ORACLE_ROW_GAP');values={}
                    for label,col in columns.items():
                        cell=cells.get(col)
                        raw=None if cell is None else cell.findtext(namespace+'v')
                        formula=cell is not None and cell.find(namespace+'f') is not None
                        state='missing' if cell is None or raw is None and cell.attrib.get('t','n')=='n' and not formula else 'observed' if cell.attrib.get('t','n')=='n' and not formula else 'invalid'
                        if (scenario=='SALES_AOP' or coverage) and cell is not None and raw is None and cell.attrib.get('t','n')=='n' and not formula:state='null'
                        if coverage and cell is not None and cell.attrib.get('t')=='inlineStr' and not formula and not any(cell.itertext()):state='null'
                        if label=='Month' and uem:
                            need(state in ('missing','null'),'ORACLE_UEM_DATE')
                            values['month']=None;values['month_state']=state
                        elif label=='Month':
                            need(state=='observed' and raw.isdigit(),'ORACLE_PERIOD_TYPE')
                            n=int(raw);need(61<=n<=100000,'ORACLE_PERIOD_RANGE')
                            period=date.fromordinal(date(1899,12,31).toordinal()+n-1).isoformat()
                            need(period[-3:]=='-01','ORACLE_PERIOD_GRAIN')
                            if scenario=='SALES_AOP':need('2025-04-01'<=period<='2026-03-01','ORACLE_AOP_PERIOD')
                            values['month']=period
                            if coverage:
                                values['month_state']=state
                                if scenario=='SALES_ACTUAL':need('2023-04-01'<=period<='2026-01-01','ORACLE_ACTUAL_PERIOD')
                        else:
                            number=None
                            if coverage:values.setdefault('__native_fields',{})[label]={'state':state,'value':raw if state=='observed' else None}
                            if state=='observed':
                                valid=len(raw)<=160 and re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?',raw) is not None
                                if not valid:
                                    if not coverage:need(False,'ORACLE_NUMERIC_SCHEMA')
                                    state='invalid'
                                else:
                                    number=Fraction(raw)
                                    if coverage:
                                        dec=Decimal(raw)
                                        if len(dec.as_tuple().digits)>30 or abs(number)>10**30 or abs(dec.as_tuple().exponent)>100:state='invalid';number=None
                            values[label]=(state,number)
                    output.append((ordinal,values));budget.passes['oracle']['documents']+=1
                row.clear();budget.check(4_194_304)
                if len(output)==((494 if uem else 512) if coverage else 12):break
    need(len(output)==((494 if uem else 512) if coverage else 12),'ORACLE_MISSING_ROWS');return output


def independent_compare(result,truth,*,scenario='SALES_ACTUAL',partition=False):
    uem=scenario.startswith('SALES_UEM_')
    need(scenario in ('SALES_ACTUAL','SALES_AOP','SALES_UEM_BEFORE_SUBTOTAL','SALES_UEM_AFTER_SUBTOTAL'),'ORACLE_UNSUPPORTED_SCENARIO')
    source=p.SOURCE if scenario=='SALES_ACTUAL' else {**p.SOURCE,'binding_id':'workbook:sales_master.xlsx::AOP','schema_version':'sales-aop-seven-fields-v1','transform_version':'subway.sales-aop.observation.v1','scenario_id':'SALES_AOP','scenario_kind':'plan'}
    if uem:
        source={**p.SOURCE,'binding_id':'workbook:sales_master.xlsx::UEM','schema_version':'sales-uem-seven-fields-v1',
          'transform_version':'subway.sales-uem.observation.v1','scenario_id':scenario,'scenario_kind':'undated_benchmark_block',
          'block_id':'partition:sales_uem:'+('before_subtotal' if scenario=='SALES_UEM_BEFORE_SUBTOTAL' else 'after_subtotal'),
          'period_status':'undated','benchmark_version':'unresolved'}
    worksheet='UEM' if uem else 'AOP' if scenario=='SALES_AOP' else 'Actual'
    fields=p.FIELDS if scenario=='SALES_ACTUAL' else {'Month':'FIELD:e597dc87a51958ca','Revenue':'FIELD:5849e23518059aae','Traffic':'FIELD:c7937b42ede9401e','Store Days':'FIELD:12f8cf43af8033f4','ADS':'FIELD:399ca40f0802a15d','ADT':'FIELD:8c1c2b92e7b8152c','APC':'FIELD:f243863f769366ad'}
    if uem:fields={'Month':'FIELD:a4a1e4304a0cf56c','Revenue':'FIELD:daa020ddd5972fe4','Traffic':'FIELD:ee80069baacc464d','Store Days':'FIELD:0c28f14cd53eb1f3','ADS':'FIELD:8d62fe55c03f9333','ADT':'FIELD:542a58b71a2b2d45','APC':'FIELD:66ee16ff15153a53'}
    need(result['source']==source,'ORACLE_SOURCE_SCENARIO')
    need(len(result['observations'])==len(truth)*6 and len(result['results'])==(0 if uem else 6 if partition else 3),'ORACLE_OUTPUT_COUNT')
    refs=[];totals={k:Fraction(0) for k in ('Revenue','Traffic','Store Days')};states={k:[] for k in totals}
    for offset,(ordinal,values) in enumerate(truth):
        identity={'identity_version':'worksheet-row-v1','source':source,'worksheet':worksheet,'excel_row':ordinal}
        ref=hashlib.sha256(json.dumps(identity,sort_keys=True,separators=(',',':')).encode()).hexdigest();refs.append(ref)
        for j,field in enumerate(('Revenue','Traffic','Store Days','ADS','ADT','APC')):
            observation=result['observations'][6*offset+j];state,value=values[field]
            need(observation['record_ref']==ref and observation['period']==values['month'],'ORACLE_IDENTITY_PERIOD')
            need(observation['value']['value_state']==state,'ORACLE_VALUE_STATE')
            need((observation['value']['value'] is None and value is None) or Fraction(observation['value']['value'])==value,'ORACLE_RAW_VALUE')
            need(observation['scenario_id']==scenario and observation['physical_grain']=='worksheet_row','ORACLE_SCENARIO_GRAIN')
            need(observation['evidence']=={'artifact_sha256':p.SOURCE_SHA,'worksheet':worksheet,'excel_row':ordinal,'field_id':fields[field]},'ORACLE_PROVENANCE')
            if uem:need(observation.get('period_state')==values['month_state'],'ORACLE_UNDATED_STATE')
            if partition:
                native=values['__native_fields'][field]
                need(observation['native_value_sha256']==hashlib.sha256(json.dumps(native,sort_keys=True,separators=(',',':')).encode()).hexdigest(),'ORACLE_NATIVE_LEXEME')
                expected_definition={'id':fields[field],'version':source['transform_version'],'sha256':hashlib.sha256(json.dumps({'source':source['binding_id'],'field':field},sort_keys=True,separators=(',',':')).encode()).hexdigest()}
                need(observation['metric_definition_ref']==expected_definition,'ORACLE_FIELD_DEFINITION')
            need(observation['value']['currency'] is None and observation['value']['unit_state']=='source_assumed','ORACLE_UNIT')
            if field in totals:
                states[field].append(state)
                if value is not None:totals[field]+=value
    population=hashlib.sha256(json.dumps(refs,sort_keys=True,separators=(',',':')).encode()).hexdigest()
    for metric,result_row in zip(() if uem else ('ADS','ADT','APC'),result['results']):
        required=('Revenue','Store Days') if metric=='ADS' else ('Traffic','Store Days') if metric=='ADT' else tuple(totals)
        expected_state='withheld' if any(s!='observed' for key in required for s in states[key]) else 'zero_denominator' if not totals['Store Days'] or metric=='APC' and not totals['Traffic'] else 'calculated'
        need(result_row['metric']==metric and result_row['value_state']==expected_state,'ORACLE_RATIO_STATE')
        need(result_row['population']['numerator_manifest']==population==result_row['population']['denominator_manifest'],'ORACLE_POPULATION')
        need(result_row['scenario_id']==scenario and result_row['population']['source_binding']==source['binding_id'],'ORACLE_RATIO_SCENARIO')
        need(result_row['definition_ref']==p.FORMULAS[metric] and result_row['business_policy_approved'] is False,'ORACLE_LINEAGE')
        if expected_state=='calculated':
            expected=(totals['Revenue'] if metric!='ADT' else totals['Traffic'])/(totals['Traffic'] if metric=='APC' else totals['Store Days'])
            actual=Fraction(result_row['value']);need(abs(actual-expected)<=max(abs(expected),Fraction(1))*Fraction(1,10**36),'ORACLE_RATIO')
        else:need(result_row['value'] is None,'ORACLE_FABRICATED_ZERO')
    if partition:
        for metric,row in zip(() if uem else ('Store Days','Revenue','Traffic'),result['results'][3:]):
            valid=all(state=='observed' for state in states[metric])
            need(row['metric']==metric and row['value_state']==('calculated' if valid else 'withheld'),'ORACLE_REPORTING_STATE')
            need(row['definition_ref']==p.REPORTING_FORMULAS[metric] and row['calculation_version']=='subway.sales-coverage.v1','ORACLE_REPORTING_LINEAGE')
            need(row['scenario_id']==scenario and row['population']=={'numerator_manifest':population,'denominator_manifest':population,'rows':len(truth),'source_binding':source['binding_id']},'ORACLE_REPORTING_POPULATION')
            need(row['business_policy_approved'] is False and row['currency'] is None and row['unit_state']=='source_assumed','ORACLE_REPORTING_POLICY')
            need(Fraction(row['value'])==totals[metric] if valid else row['value'] is None,'ORACLE_REPORTING_TOTAL')
        core={'version':'subway.sales-coverage.v1','scenario':scenario,'rows':[n for n,_ in truth],'period':truth[0][1]['month'],
              'snapshot_sha256':p.SOURCE_SHA,'source_binding':source['binding_id'],'block_id':source.get('block_id')}
        expected={**core,'id':hashlib.sha256(json.dumps(core,sort_keys=True,separators=(',',':')).encode()).hexdigest()}
        need(result['coverage']['partition']==expected,'ORACLE_PARTITION_RANKING')
        return {'observations':len(truth)*6,'ratios':0 if uem else 3,'totals':0 if uem else 3,'identities':len(truth),'periods':len(truth)}
    return {'observations':72,'ratios':3,'identities':12,'periods':12}


def rows():
    return [{'excel_row':i,'month':'2025-04-01',**{k:{'state':'observed','value':str(i*10 if k=='Revenue' else i if k=='Traffic' else 2 if k=='Store Days' else 999)} for k in p.MEASURES}} for i in range(2,14)]


def run(data=None,**kwargs):
    auth,resolve,owned=d.trusted_callbacks()
    return p.preview(kwargs.get('auth',auth),kwargs.get('resolve',resolve),kwargs.get('owned',owned),data if data is not None else rows(),kwargs.get('metadata',deepcopy(p.FORMULAS)))


def reject(call):
    try:call()
    except (ApiFailure,d.limits.Blocked,AssertionError):return
    raise AssertionError('EXPECTED_SAFE_REJECTION')


@pytest.fixture(autouse=True)
def guard(monkeypatch,request):
    def deny(*a,**kw):raise AssertionError('FORBIDDEN_EXTERNAL_IO')
    monkeypatch.setattr(socket.socket,'connect',deny);monkeypatch.setattr(sqlite3,'connect',deny)
    import psycopg,pymongo
    from workflow_api.storage import WorkflowStore
    monkeypatch.setattr(psycopg,'connect',deny);monkeypatch.setattr(pymongo,'MongoClient',deny);monkeypatch.setattr(WorkflowStore,'__init__',deny)
    if request.node.name not in ('test_actual_sales_prefix','test_aop_schema_preflight','test_actual_aop_prefix','test_real_sales_coverage'):
        original=Path.open
        protected_workbook=d.WORKBOOK.resolve()
        def safe(path,*args,**kw):
            if path.resolve()==protected_workbook:raise AssertionError('SYNTHETIC_READ_REAL_SOURCE')
            return original(path,*args,**kw)
        monkeypatch.setattr(Path,'open',safe)


def test_values_identity_grain_lineage_and_ratio_of_sums():
    data=rows();before=deepcopy(data);out=run(data)
    need(data==before);need(len(out['observations'])==72 and len(set(o['record_ref'] for o in out['observations']))==12)
    need(out['results'][0]['value']==str(Decimal(900)/Decimal(24)))
    need(out['results'][1]['value']=='3.75' and out['results'][2]['value']=='10')
    need(out['coverage']['scope_status']=='incomplete' and out['coverage']['full_source_scanned'] is False)
    need(len(p.definitions(deepcopy(p.FORMULAS))['records'])==7)


@pytest.mark.parametrize('state',['missing','invalid'])
def test_incomplete_inputs_withhold_affected_formulas(state):
    data=rows();data[0]['Revenue']={'state':state,'value':None};out=run(data)
    need([r['value_state'] for r in out['results']]==['withheld','calculated','withheld'])


@pytest.mark.parametrize('field',['Store Days','Traffic'])
def test_zero_denominator_is_not_invented_business_zero(field):
    data=rows()
    for row in data:row[field]['value']='0'
    out=run(data);need(out['results'][2]['value_state']=='zero_denominator' and out['results'][2]['value'] is None)


@pytest.mark.parametrize('raw',[True,3.14,'NaN','Infinity','1e101','1e31','PRIVATE_CANARY'])
def test_incompatible_numeric_types_are_explicit(raw):
    data=rows();data[0]['Revenue']['value']=raw;out=run(data)
    need(out['observations'][0]['value']['value_state']=='invalid' and out['results'][0]['value_state']=='withheld')
    need('PRIVATE_CANARY' not in json.dumps(out))


def test_sign_and_exact_decimal_lexeme_preserved():
    data=rows();data[0]['Revenue']['value']='-0.12345678901234567890123456789'
    need(run(data)['observations'][0]['value']['value']=='-0.12345678901234567890123456789')


@pytest.mark.parametrize('variant',['tenant','truthy','stale','resolver','revoked','scenario','metadata','duplicate','gap','extra','period','limit'])
def test_closed_admission_and_authority(variant):
    data=rows();kwargs={}
    if variant=='tenant':
        auth,_,_=d.trusted_callbacks();auth['subject']['workspace_id']='client-simpsons';kwargs={'auth':auth,'resolve':lambda *_:auth}
    elif variant=='truthy':kwargs['owned']=lambda *_:True
    elif variant=='stale':kwargs['owned']=lambda *_:{**p.SOURCE,'snapshot_id':'other'}
    elif variant=='resolver':kwargs['resolve']=None
    elif variant=='revoked':
        auth,_,_=d.trusted_callbacks();calls=[]
        def revoke(*_):calls.append(1);return auth if len(calls)==1 else None
        kwargs['resolve']=revoke
    elif variant=='scenario':data[0]['scenario']='SALES_AOP'
    elif variant=='metadata':kwargs['metadata']={}
    elif variant=='duplicate':data[1]['excel_row']=2
    elif variant=='gap':data[0]['excel_row']=3
    elif variant=='extra':data[0]['store']='PRIVATE_CANARY'
    elif variant=='period':data[0]['month']='2025-04-02'
    else:data.pop()
    reject(lambda:run(data,**kwargs))


def xml_fixture():
    headers=('Month',*p.MEASURES);text=['<worksheet xmlns="'+d.NS[1:-1]+'"><sheetData><row r="1">']
    for i,key in enumerate(headers):text.append(f'<c r="{chr(65+i)}1" t="inlineStr"><is><t>{key}</t></is></c>')
    text.append('</row>')
    for row in rows():
        n=row['excel_row'];text.append(f'<row r="{n}">')
        for i,key in enumerate(headers):
            value='45748' if key=='Month' else row[key]['value']
            text.append(f'<c r="{chr(65+i)}{n}"><v>{value}</v></c>')
        text.append('</row>')
    text.append('</sheetData></worksheet>');buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,'w') as z:
        z.writestr(d.SHEET,''.join(text));z.writestr('xl/workbook.xml','<workbook xmlns="'+d.NS[1:-1]+'" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Actual" r:id="rId1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels','<Relationships><Relationship Id="rId1" Target="/'+d.SHEET+'"/></Relationships>')
    return buffer.getvalue()


def test_independent_xml_equivalence_faults_and_budget(monkeypatch):
    artifact=xml_fixture();budget=d.limits.Budget()
    try:
        monkeypatch.setattr(d,'WORKBOOK',io.BytesIO(artifact))
        projected=d.read_prefix(budget);out=run(projected)
        truth=independent_read(io.BytesIO(artifact),budget);need(independent_compare(out,truth)['ratios']==3)
        for variant in ('value','identity','provenance','lineage','population','drop','state','period'):
            bad=deepcopy(out)
            if variant=='value':bad['observations'][0]['value']['value']='123'
            elif variant=='identity':bad['observations'][0]['record_ref']='0'*64
            elif variant=='provenance':bad['observations'][0]['evidence']['excel_row']=999
            elif variant=='lineage':bad['results'][0]['definition_ref']={}
            elif variant=='population':bad['results'][0]['population']['denominator_manifest']='0'*64
            elif variant=='drop':bad['observations'].pop()
            elif variant=='state':bad['observations'][0]['value']['value_state']='missing'
            else:bad['observations'][0]['period']='2025-05-01'
            reject(lambda:independent_compare(bad,truth))
        need(budget.summary()['whole_run_accounted_peak_bytes']<64000000)
        reject(lambda:budget.begin_pass('oracle'));reject(lambda:budget.check(64000000))
    finally:budget.close()


def test_oracle_does_not_reuse_production(monkeypatch):
    artifact=xml_fixture();budget=d.limits.Budget()
    try:
        def deny(*a,**kw):raise AssertionError('ORACLE_REUSED_PRODUCTION')
        monkeypatch.setattr(d,'read_prefix',deny);monkeypatch.setattr(p,'numeric',deny);monkeypatch.setattr(p,'record_identity',deny);monkeypatch.setattr(p,'calculate',deny)
        need(len(independent_read(io.BytesIO(artifact),budget))==12)
    finally:budget.close()


@pytest.mark.skipif(os.environ.get('SUBWAY_SALES_REAL')!='1',reason='Explicit offline attempt only; synthetic tests are not source evidence')
def test_actual_sales_prefix():
    d.install_guard();report=d.validate(independent_read,independent_compare)
    need(report['status']=='bounded_offline_slice_verified','REAL_SALES_VALIDATION_INCOMPLETE')


def test_frozen_lineage_matches_pinned_mapping():
    path=d.EVIDENCE/'consolidated-business-mapping-v1/consolidated-mapping.json'
    raw=path.read_bytes();need(hashlib.sha256(raw).hexdigest()==p.MAPPING_SHA,'MAPPING_PIN')
    mapping=json.loads(raw)
    formulas={r['formula_id']:r for r in mapping['Formula definitions']}
    for metadata in p.FORMULAS.values():
        actual=formulas[metadata['formula_id']]
        need({key:actual[key] for key in metadata}==metadata,'LINEAGE_NOT_MAPPING')
    fields={r['column']:r['field_id'] for r in mapping['Workbook columns'] if r['source_id']==p.BINDING}
    need(all(fields[k]==v for k,v in p.FIELDS.items()),'FIELD_MAPPING')


@pytest.mark.parametrize('variant',['formula','text','boolean','missing','header','duplicate_cell','row_gap'])
def test_xml_schema_and_states(monkeypatch,variant):
    artifact=xml_fixture()
    with zipfile.ZipFile(io.BytesIO(artifact)) as z:
        contents={n:z.read(n) for n in z.namelist()}
    xml=contents[d.SHEET].decode()
    original='<c r="B2"><v>20</v></c>'
    replacement={'formula':'<c r="B2"><f>10+10</f><v>20</v></c>',
       'text':'<c r="B2" t="inlineStr"><is><t>PRIVATE_CANARY</t></is></c>',
       'boolean':'<c r="B2" t="b"><v>1</v></c>','missing':'',
       'duplicate_cell':original+original}.get(variant,original)
    xml=xml.replace(original,replacement)
    if variant=='header':xml=xml.replace('<t>Revenue</t>','<t>Other</t>')
    if variant=='row_gap':xml=xml.replace('<row r="2">','<row r="3">')
    contents[d.SHEET]=xml.encode();buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,'w') as z:
        for key,value in contents.items():z.writestr(key,value)
    monkeypatch.setattr(d,'WORKBOOK',io.BytesIO(buffer.getvalue()));budget=d.limits.Budget()
    try:
        if variant in ('header','duplicate_cell','row_gap'):reject(lambda:d.read_prefix(budget))
        else:
            projected=d.read_prefix(budget);out=run(projected)
            need(out['observations'][0]['value']['value_state']==('missing' if variant=='missing' else 'invalid'))
            truth=independent_read(io.BytesIO(buffer.getvalue()),budget);independent_compare(out,truth)
            need('PRIVATE_CANARY' not in json.dumps(out))
    finally:budget.close()



def run_aop(data=None,**kwargs):
    auth,resolve,owned=d.trusted_callbacks('SALES_AOP')
    return p.preview(kwargs.get('auth',auth),kwargs.get('resolve',resolve),kwargs.get('owned',owned),
      data if data is not None else rows(),kwargs.get('metadata',deepcopy(p.FORMULAS)),scenario=kwargs.get('scenario','SALES_AOP'))


def aop_xml():
    # Existing in-memory fixture, with separately bound worksheet metadata.
    original=xml_fixture();buffer=io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(original)) as z,zipfile.ZipFile(buffer,'w') as out:
        for name in z.namelist():
            raw=z.read(name)
            if name==d.SHEET:name='xl/worksheets/sheet3.xml'
            elif name=='xl/workbook.xml':raw=raw.replace(b'name="Actual"',b'name="AOP"')
            elif name=='xl/_rels/workbook.xml.rels':raw=raw.replace(b'sheet1.xml',b'sheet3.xml')
            out.writestr(name,raw)
    return buffer.getvalue()


def test_aop_actual_golden_preservation_and_scenario_identity():
    need(p.fingerprint(run())=='245d6d7d1e1cd340842ec649786ab87aeee4872cf0501c6cfb563a5c48c2f273','ACTUAL_OUTPUT_CHANGED')
    actual=run();aop=run_aop()
    need(aop['source']['scenario_kind']=='plan' and aop['source']['scenario_id']=='SALES_AOP')
    need({r['record_ref'] for r in actual['observations']}.isdisjoint(r['record_ref'] for r in aop['observations']))
    need(aop['coverage']['source_expected_rows_from_evidence']==17082 and aop['coverage']['scope_status']=='incomplete')
    need([r['value'] for r in actual['results']]==[r['value'] for r in aop['results']])
    need(len(p.definitions(deepcopy(p.FORMULAS),'SALES_AOP')['records'])==7)


@pytest.mark.parametrize('state',['missing','null','invalid'])
def test_aop_quality_states_are_distinct_and_withhold(state):
    data=rows();data[0]['Revenue']={'state':state,'value':None};out=run_aop(data)
    need(out['observations'][0]['value']['value_state']==state)
    need([r['value_state'] for r in out['results']]==['withheld','calculated','withheld'])


@pytest.mark.parametrize('variant',['zero_days','zero_traffic','signed_fraction','equal_rows','duplicate_position','wrong_manifest','foreign','uem','mixed_scenario','null_payload','date','missing_period'])
def test_aop_boundaries_and_native_values(variant):
    data=rows()
    if variant in ('zero_days','zero_traffic'):
        for row in data:row['Store Days' if variant=='zero_days' else 'Traffic']['value']='0'
        need(run_aop(data)['results'][2]['value_state']=='zero_denominator')
    elif variant=='signed_fraction':
        data[0]['Traffic']['value']='-0.123456789';need(run_aop(data)['observations'][1]['value']['value']=='-0.123456789')
    elif variant=='equal_rows':
        for row in data:
            for key in p.MEASURES:row[key]['value']='2'
        need(len(set(x['record_ref'] for x in run_aop(data)['observations']))==12)
    elif variant=='duplicate_position':data[1]['excel_row']=2;reject(lambda:run_aop(data))
    elif variant=='wrong_manifest':reject(lambda:run_aop(owned=lambda *_:deepcopy(p.SOURCE)))
    elif variant=='foreign':
        auth,_,_=d.trusted_callbacks();auth['subject']['workspace_id']='client-simpsons'
        reject(lambda:run_aop(auth=auth,resolve=lambda *_:auth))
    elif variant=='uem':reject(lambda:run_aop(scenario='SALES_UEM'))
    elif variant=='mixed_scenario':data[0]['scenario']='SALES_ACTUAL';reject(lambda:run_aop(data))
    elif variant=='null_payload':data[0]['Revenue']={'state':'null','value':'PRIVATE_CANARY'};reject(lambda:run_aop(data))
    elif variant=='date':data[0]['month']='2023-04-01';reject(lambda:run_aop(data))
    else:data[0]['month']=None;need(run_aop(data)['coverage']['unknown_period_rows']==1)


def test_aop_mapping_and_receipts_preserved():
    mapping=json.loads((d.EVIDENCE/'consolidated-business-mapping-v1/consolidated-mapping.json').read_text())
    fields={r['column']:r['field_id'] for r in mapping['Workbook columns'] if r['source_id']=='workbook:sales_master.xlsx::AOP'}
    need(all(fields[k]==v for k,v in p.AOP_FIELDS.items()))
    need(hashlib.sha256(d.ACTUAL_RECEIPT.read_bytes()).hexdigest()==d.ACTUAL_RECEIPT_SHA)
    need(hashlib.sha256(d.PRESERVED.read_bytes()).hexdigest()==d.PRESERVED_SHA)


def test_aop_independent_equivalence_and_faults(monkeypatch):
    artifact=aop_xml();budget=d.limits.Budget()
    try:
        monkeypatch.setattr(d,'WORKBOOK',io.BytesIO(artifact));data=d.read_prefix(budget,'SALES_AOP');out=run_aop(data)
        truth=independent_read(io.BytesIO(artifact),budget,scenario='SALES_AOP')
        need(independent_compare(out,truth,scenario='SALES_AOP')=={'identities':12,'observations':72,'periods':12,'ratios':3})
        for variant in ('value','identity','drop','scenario','lineage','parent_scope','state','population','date'):
            bad=deepcopy(out)
            if variant=='value':bad['observations'][0]['value']['value']='999'
            elif variant=='identity':bad['observations'][0]['record_ref']=p.record_identity(2)
            elif variant=='drop':bad['observations'].pop()
            elif variant=='scenario':bad['source']=deepcopy(p.SOURCE)
            elif variant=='lineage':bad['results'][0]['definition_ref']={}
            elif variant=='parent_scope':bad['observations'][0]['evidence']['worksheet']='Actual'
            elif variant=='state':bad['observations'][0]['value']['value_state']='null'
            elif variant=='population':bad['results'][0]['population']['denominator_manifest']='0'*64
            else:bad['observations'][0]['period']='2025-05-01'
            reject(lambda:independent_compare(bad,truth,scenario='SALES_AOP'))
        need(budget.summary()['whole_run_accounted_peak_bytes']<64000000)
    finally:budget.close()


@pytest.mark.parametrize('variant',['ordinary','null','missing','text','formula','duplicate_cell','wrong_date_system','wrong_scenario','wrong_period','gap'])
def test_aop_full_preflight_gate_on_synthetic_sheet(monkeypatch,variant):
    with zipfile.ZipFile(io.BytesIO(aop_xml())) as z:contents={name:z.read(name) for name in z.namelist()}
    name='xl/worksheets/sheet3.xml';xml=contents[name].decode();original='<c r="B2"><v>20</v></c>'
    if variant=='null':xml=xml.replace(original,'<c r="B2"/>')
    elif variant=='missing':xml=xml.replace(original,'')
    elif variant=='text':xml=xml.replace(original,'<c r="B2" t="inlineStr"><is><t>PRIVATE_CANARY</t></is></c>')
    elif variant=='formula':xml=xml.replace(original,'<c r="B2"><f>10+10</f><v>20</v></c>')
    elif variant=='duplicate_cell':xml=xml.replace(original,original+original)
    elif variant=='wrong_period':xml=xml.replace('<v>45748</v>','<v>45017</v>')
    elif variant=='gap':xml=xml.replace('<row r="2">','<row r="3">')
    contents[name]=xml.encode()
    if variant=='wrong_date_system':contents['xl/workbook.xml']=contents['xl/workbook.xml'].replace(b'<sheets>',b'<workbookPr date1904="1"/><sheets>')
    if variant=='wrong_scenario':contents['xl/workbook.xml']=contents['xl/workbook.xml'].replace(b'name="AOP"',b'name="Actual"')
    buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,'w') as z:
        for name,raw in contents.items():z.writestr(name,raw)
    monkeypatch.setattr(d,'WORKBOOK',io.BytesIO(buffer.getvalue()));profile=p.profile
    monkeypatch.setattr(p,'profile',lambda scenario=p.SCENARIO:{**profile(scenario),'expected_rows':12})
    budget=d.limits.Budget()
    try:
        if variant in ('duplicate_cell','wrong_date_system','wrong_scenario','wrong_period','gap'):reject(lambda:d.read_prefix(budget,'SALES_AOP',preflight=True))
        else:
            result=d.read_prefix(budget,'SALES_AOP',preflight=True)
            need(result['compatible']==(variant not in ('text','formula')))
            if variant in ('null','missing'):need(result['fields']['Revenue'][variant]==1)
            need('PRIVATE_CANARY' not in json.dumps(result))
    finally:budget.close()


def test_aop_oracle_independence(monkeypatch):
    budget=d.limits.Budget()
    try:
        def deny(*a,**kw):raise AssertionError('ORACLE_REUSED_PRODUCTION')
        for obj,name in ((d,'read_prefix'),(p,'numeric'),(p,'record_identity'),(p,'calculate'),(p,'profile')):monkeypatch.setattr(obj,name,deny)
        need(len(independent_read(io.BytesIO(aop_xml()),budget,scenario='SALES_AOP'))==12)
    finally:budget.close()


@pytest.mark.skipif(os.environ.get('SUBWAY_AOP_PREFLIGHT')!='1',reason='Explicit single AOP source-schema preflight only')
def test_aop_schema_preflight():
    d.install_guard('SALES_AOP');report=d.preflight_aop()
    need(report['status']=='aop_schema_preflight_passed','ACTUAL_AOP_PREFLIGHT_BLOCKED')


@pytest.mark.skipif(os.environ.get('SUBWAY_AOP_REAL')!='1',reason='Explicit AOP two-prefix acceptance after preflight only')
def test_actual_aop_prefix():
    d.install_guard('SALES_AOP');report=d.validate(independent_read,independent_compare,scenario='SALES_AOP')
    need(report['status']=='bounded_offline_slice_verified','ACTUAL_AOP_ACCEPTANCE_BLOCKED')



@pytest.mark.parametrize('variant',['valid','status','version','code','source','count','period','missing_field','ambiguous','cap','deadline','scenario'])
def test_aop_preflight_receipt_rejection(variant):
    gate={'status':'aop_schema_preflight_passed','version':p.AOP_VERSION,
      'source_pins':{str(k.relative_to(d.ROOT)):v for k,v in {**d.PINS,d.ACTUAL_RECEIPT:d.ACTUAL_RECEIPT_SHA}.items()},
      'implementation_sha256':d.implementation_pins(),
      'memory':{'cap_bytes':64000000,'whole_run_accounted_peak_bytes':5000000,'elapsed_seconds':1},
      'schema':{'compatible':True,'physical_rows':17082,'worksheet':'AOP','scenario_id':'SALES_AOP','scenario_kind':'plan','date_system':'1900',
       'fields':{f:{'observed':17082,'missing':0,'null':0,'invalid':0} for f in p.AOP_FIELDS},
       'periods':[f'2025-{m:02}-01' for m in range(4,13)]+[f'2026-{m:02}-01' for m in range(1,4)]}}
    if variant=='status':gate['status']='incomplete'
    elif variant=='version':gate['version']='old'
    elif variant=='code':gate['implementation_sha256']={}
    elif variant=='source':gate['source_pins']={}
    elif variant=='count':gate['schema']['fields']['Revenue']['observed']-=1
    elif variant=='period':gate['schema']['periods'].pop()
    elif variant=='missing_field':gate['schema']['fields'].pop('Traffic')
    elif variant=='ambiguous':gate['schema']['fields']['Revenue']['invalid']=1
    elif variant=='cap':gate['memory']['whole_run_accounted_peak_bytes']=64000001
    elif variant=='deadline':gate['memory']['elapsed_seconds']=46
    elif variant=='scenario':gate['schema']['scenario_id']='SALES_ACTUAL'
    if variant=='valid':d.require_preflight(gate)
    else:reject(lambda:d.require_preflight(gate))



def coverage_oracle_read(path,budget):
    return {sheet:independent_read(path,budget,scenario=scenario,coverage=True) for sheet,scenario in (
      ('Actual','SALES_ACTUAL'),('AOP','SALES_AOP'),('UEM','SALES_UEM_BEFORE_SUBTOTAL'))}


def coverage_oracle_compare(outputs,truth,schema):
    # Independent month/row predicates over this oracle's own raw observations.
    selected=[]
    for sheet,scenario in (('Actual','SALES_ACTUAL'),('AOP','SALES_AOP')):
        months=sorted({values['month'] for _,values in truth[sheet]})
        for month in months:selected.append((scenario,[(n,v) for n,v in truth[sheet] if v['month']==month][:12]))
    before=[(n,v) for n,v in truth['UEM'] if 2<=n<=25]
    after=[(n,v) for n,v in truth['UEM'] if 464<=n<=487]
    for scenario,rows in (('SALES_UEM_BEFORE_SUBTOTAL',before),('SALES_UEM_AFTER_SUBTOTAL',after)):
        need(len(rows)==24,'ORACLE_UEM_COVERAGE')
        selected.append((scenario,rows[:12]));selected.append((scenario,rows[12:]))
    need(len(outputs)==len(selected),'ORACLE_PARTITION_COUNT')
    counts={'partitions':len(outputs),'observations':0,'ratios':0,'totals':0,'identities':0,'periods':0}
    by_scenario={}
    for out,(scenario,rows) in zip(outputs,selected):
        checked=independent_compare(out,rows,scenario=scenario,partition=True)
        for key,value in checked.items():counts[key]+=value
        entry=by_scenario.setdefault(scenario,{'rows':0,'observations':0,'ratios':0,'totals':0,'partitions':0})
        entry['rows']+=checked['identities'];entry['observations']+=checked['observations'];entry['ratios']+=checked['ratios'];entry['totals']+=checked['totals'];entry['partitions']+=1
    for sheet,rows in truth.items():
        fields={field:{state:0 for state in ('observed','missing','null','invalid')} for field in ('Month','Revenue','Traffic','Store Days','ADS','ADT','APC')}
        for _,values in rows:
            fields['Month'][values['month_state']]+=1
            for field in ('Revenue','Traffic','Store Days','ADS','ADT','APC'):fields[field][values[field][0]]+=1
        expected={'physical_rows':len(rows),'row_range':[2,495 if sheet=='UEM' else 513],'fields':fields,
          'periods':sorted({v['month'] for _,v in rows if v['month'] is not None}),'full_source_scanned':False,
          'source_expected_rows':{'Actual':30575,'AOP':17082,'UEM':1103}[sheet]}
        need(schema[sheet]==expected,'ORACLE_SCHEMA_COUNTS')
    counts['by_scenario']=by_scenario
    counts['structural_schema_only']={str(n):{state:sum(v[field][0]==state for field in ('Revenue','Traffic','Store Days','ADS','ADT','APC')) for state in ('observed','missing','null','invalid')} for n,v in truth['UEM'] if n in (461,462,463)}
    return counts


@pytest.mark.skipif(os.environ.get('SUBWAY_SALES_COVERAGE_REAL')!='1',reason='One explicit bounded coverage acceptance only')
def test_real_sales_coverage():
    d.install_guard(coverage=True);report=d.validate_coverage(coverage_oracle_read,coverage_oracle_compare)
    need(report['status']=='bounded_sales_coverage_independently_verified','REAL_SALES_COVERAGE_BLOCKED')


def coverage_xml(quality=False):
    buffer=io.BytesIO();headers=('Month','Revenue','Traffic','Store Days','ADS','ADT','APC')
    with zipfile.ZipFile(buffer,'w') as z:
        z.writestr('xl/workbook.xml','<workbook xmlns="'+d.NS[1:-1]+'" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'+''.join(f'<sheet name="{name}" r:id="rId{i}"/>' for i,name in ((1,'Actual'),(2,'UEM'),(3,'AOP')))+'</sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels','<Relationships>'+''.join(f'<Relationship Id="rId{i}" Target="/xl/worksheets/sheet{i}.xml"/>' for i in (1,2,3))+'</Relationships>')
        for sheet_index in (1,2,3):
            parts=['<worksheet xmlns="'+d.NS[1:-1]+'"><sheetData><row r="1">']
            for i,key in enumerate(headers):parts.append(f'<c r="{chr(65+i)}1" t="inlineStr"><is><t>{key}</t></is></c>')
            parts.append('</row>')
            for n in range(2,496 if sheet_index==2 else 514):
                parts.append(f'<row r="{n}">')
                for col,key in enumerate(headers):
                    if key=='Month' and sheet_index==2:
                        if n==2:parts.append('<c r="A2"/>')
                        if n==3:parts.append('<c r="A3" t="inlineStr"/>')
                        continue
                    if sheet_index==2 and n in (461,462):continue
                    if quality and key=='Revenue' and n==2:continue
                    address=f'{chr(65+col)}{n}'
                    if quality and key=='Revenue' and n==3:parts.append(f'<c r="{address}"/>');continue
                    if quality and key=='Revenue' and n==5:parts.append(f'<c r="{address}" t="inlineStr"/>');continue
                    if quality and key=='Revenue' and n==6:parts.append(f'<c r="{address}"><v>NaN</v></c>');continue
                    if quality and key=='Revenue' and n==4:parts.append(f'<c r="{address}" t="inlineStr"><is><t>PRIVATE_COVERAGE_CANARY</t></is></c>');continue
                    value='45748' if n%2==0 else '45778'
                    if key!='Month':value='20.125' if key=='Revenue' else '2.5' if key=='Traffic' else '2' if key=='Store Days' else '999'
                    parts.append(f'<c r="{address}"><v>{value}</v></c>')
                parts.append('</row>')
            parts.append('</sheetData></worksheet>');z.writestr(f'xl/worksheets/sheet{sheet_index}.xml',''.join(parts))
    return buffer.getvalue()


def synthetic_coverage(monkeypatch,quality=False):
    artifact=coverage_xml(quality);budget=d.limits.Budget()
    try:
        monkeypatch.setattr(d,'WORKBOOK',io.BytesIO(artifact));budget.begin_pass('production')
        candidates={sheet:d.read_prefix(budget,scenario,coverage=True) for sheet,scenario in (
            ('Actual','SALES_ACTUAL'),('AOP','SALES_AOP'),('UEM','SALES_UEM_BEFORE_SUBTOTAL'))}
        schema={sheet:data['schema'] for sheet,data in candidates.items()};outputs=[]
        for scenario,data in d.select_coverage(candidates):
            auth,resolve,owned=d.trusted_callbacks(scenario);budget.check(8_388_608)
            outputs.append(p.preview(auth,resolve,owned,data,{} if scenario.startswith('SALES_UEM_') else deepcopy(p.FORMULAS),
              scenario=scenario,partition=p.partition_manifest(scenario,data)))
        budget.begin_pass('oracle');truth=coverage_oracle_read(io.BytesIO(artifact),budget)
        checked=coverage_oracle_compare(outputs,truth,schema)
        need(budget.summary()['whole_run_accounted_peak_bytes']<64000000)
        need(all(v['documents']==1518 for v in budget.passes.values()))
        return outputs,truth,schema,checked,artifact
    finally:budget.close()


@pytest.mark.parametrize('quality',[False,True])
def test_coverage_full_three_member_equivalence(monkeypatch,quality):
    outputs,truth,schema,checked,_=synthetic_coverage(monkeypatch,quality)
    need(checked['partitions']==8 and checked['observations']==576 and checked['ratios']==12 and checked['totals']==12)
    need(checked['identities']==96 and len(checked['by_scenario'])==4)
    need(checked['structural_schema_only']['461']['missing']==6 and checked['structural_schema_only']['462']['missing']==6)
    need(all(not out['results'] and all(o['period'] is None for o in out['observations']) for out in outputs if out['source']['scenario_id'].startswith('SALES_UEM_')))
    need('PRIVATE_COVERAGE_CANARY' not in json.dumps(outputs))
    if quality:
        need(any(o['value']['value_state']=='missing' for out in outputs for o in out['observations']))
        need(any(o['value']['value_state']=='null' for out in outputs for o in out['observations']))
        need(any(o['value']['value_state']=='invalid' for out in outputs for o in out['observations']))
        need(any(r['value_state']=='withheld' for out in outputs for r in out['results']))


@pytest.mark.parametrize('variant',['drop_partition','drop_row','identity','native','provenance','ranking','scenario','block','date','sum','population','lineage','field_definition','structural_fact'])
def test_coverage_oracle_fault_injection(monkeypatch,variant):
    outputs,truth,schema,_,_=synthetic_coverage(monkeypatch);bad=deepcopy(outputs)
    if variant=='drop_partition':bad.pop()
    elif variant=='drop_row':bad[0]['observations'].pop()
    elif variant=='identity':bad[0]['observations'][0]['record_ref']='0'*64
    elif variant=='native':bad[0]['observations'][0]['native_value_sha256']='0'*64
    elif variant=='provenance':bad[0]['observations'][0]['evidence']['worksheet']='UEM'
    elif variant=='ranking':bad[0],bad[1]=bad[1],bad[0]
    elif variant=='scenario':bad[0]['source']['scenario_id']='SALES_AOP'
    elif variant=='block':bad[-1]['source']['block_id']='partition:sales_uem:before_subtotal'
    elif variant=='date':bad[-1]['observations'][0]['period']='2025-04-01'
    elif variant=='sum':bad[0]['results'][3]['value']='0'
    elif variant=='population':bad[0]['results'][3]['population']['denominator_manifest']='0'*64
    elif variant=='lineage':bad[0]['results'][3]['definition_ref']={}
    elif variant=='field_definition':bad[0]['observations'][0]['metric_definition_ref']['id']='other'
    else:bad[-1]['coverage']['partition']['rows'][0]=463
    reject(lambda:coverage_oracle_compare(bad,truth,schema))


def test_coverage_oracle_remains_independent(monkeypatch):
    outputs,truth,schema,_,artifact=synthetic_coverage(monkeypatch)
    def deny(*a,**kw):raise AssertionError('ORACLE_REUSED_PRODUCTION')
    for obj,name in ((d,'select_coverage'),(d,'read_prefix'),(p,'profile'),(p,'partition_manifest'),(p,'record_identity'),(p,'numeric'),(p,'calculate')):monkeypatch.setattr(obj,name,deny)
    budget=d.limits.Budget()
    try:
        budget.begin_pass('oracle');other=coverage_oracle_read(io.BytesIO(artifact),budget)
        need(coverage_oracle_compare(outputs,other,schema)['observations']==576)
    finally:budget.close()


@pytest.mark.parametrize('variant',['duplicate_position','cross_block','structural','dated','formula','oversized','cross_period','cross_scenario','revoked','stale','zero'])
def test_coverage_closed_boundaries(variant):
    data=rows();scenario='SALES_ACTUAL'
    if variant in ('cross_block','structural','dated','formula'):
        scenario='SALES_UEM_BEFORE_SUBTOTAL'
        for row in data:row['month']=None;row['month_state']='missing'
        if variant=='cross_block':data[0]['excel_row']=464
        elif variant=='structural':data[0]['excel_row']=461
        elif variant=='dated':data[0]['month']='2025-04-01'
    if variant=='duplicate_position':data[1]['excel_row']=2
    elif variant=='oversized':data.append({**deepcopy(data[-1]),'excel_row':14})
    elif variant=='cross_period':data[0]['month']='2025-05-01'
    auth,resolve,owned=d.trusted_callbacks(scenario)
    def call():
        manifest=p.partition_manifest(scenario,data)
        if variant=='cross_scenario':manifest['scenario']='SALES_AOP'
        actual_owned=(lambda *_:deepcopy(p.AOP_SOURCE)) if variant=='stale' else owned
        current=(lambda *_:None) if variant=='revoked' else resolve
        return p.preview(auth,current,actual_owned,data,p.FORMULAS if variant=='formula' or not scenario.startswith('SALES_UEM_') else {},scenario=scenario,partition=manifest)
    if variant=='zero':
        for row in data:row['Store Days']['value']='0'
        out=call();need(all(r['value_state']=='zero_denominator' for r in out['results'][:3]))
        need(out['results'][3]['value']=='0' and out['results'][3]['value_state']=='calculated')
    else:reject(call)


def test_coverage_frozen_reporting_definitions_and_evidence():
    mapping=json.loads((d.EVIDENCE/'consolidated-business-mapping-v1/consolidated-mapping.json').read_text())
    formulas={r['formula_id']:r for r in mapping['Formula definitions']}
    for definition in p.REPORTING_FORMULAS.values():
        need({key:formulas[definition['formula_id']][key] for key in definition}==definition,'REPORTING_DEFINITION_PIN')
        need(definition['bound_sources']==['workbook:sales_master.xlsx::Actual','workbook:sales_master.xlsx::AOP'])
    fields={r['column']:r['field_id'] for r in mapping['Workbook columns'] if r['source_id']=='workbook:sales_master.xlsx::UEM'}
    need(all(fields[k]==v for k,v in p.UEM_FIELDS.items()))
    need(hashlib.sha256(d.AOP_REPORT.read_bytes()).hexdigest()==d.AOP_RECEIPT_SHA)
    need(p.fingerprint(run())=='245d6d7d1e1cd340842ec649786ab87aeee4872cf0501c6cfb563a5c48c2f273')


@pytest.fixture
def static_integrity_fixture(tmp_path, monkeypatch):
    """Synthetic bytes only; no real workbook/archive is opened by these tests."""
    approval=tmp_path/'operator-approval.txt';approval.write_text('explicit synthetic operator approval')
    payload=tmp_path/'synthetic.bin';payload.write_bytes(bytes(range(256))*8193)
    artifacts=[{'path':str(payload),'kind':'synthetic','expected_sha256':hashlib.sha256(payload.read_bytes()).hexdigest(),
                'bytes_metadata_only':payload.stat().st_size}]
    artifacts += [{**artifacts[0], 'path':str(tmp_path/f'unused-{i}.bin')} for i in range(27)]
    scope=tmp_path/'scope.json';scope.write_text(json.dumps({'artifacts':artifacts}))
    monkeypatch.setattr(d,'ROOT',tmp_path);monkeypatch.setattr(d,'STATIC_SCOPE',scope)
    monkeypatch.setattr(d,'STATIC_SCOPE_SHA',hashlib.sha256(scope.read_bytes()).hexdigest())
    monkeypatch.setattr(d,'STATIC_APPROVAL',approval)
    monkeypatch.setattr(d,'STATIC_APPROVAL_SHA',hashlib.sha256(approval.read_bytes()).hexdigest())
    auth={'subject':{'workspace_id':'client-subway','subject_id':'subway-client'},'scopes':['workspace:read'],
          'roles':['viewer'],'permissions':['tools.read'],'decision':'allow'}
    return auth,payload,approval,scope


def test_static_integrity_complete_two_passes(static_integrity_fixture):
    auth,payload,_,_=static_integrity_fixture
    result=d.static_integrity_job(auth,lambda *_:deepcopy(auth),0)
    assert result['bytes_per_pass']==[payload.stat().st_size]*2
    assert result['actual_sha256']==result['independent_sha256']==hashlib.sha256(payload.read_bytes()).hexdigest()
    assert result['memory']['whole_run_accounted_peak_bytes']<64_000_000
    assert result['memory']['elapsed_seconds']<45
    assert result['status']=='integrity_verified_population_pending'
    assert not result['business_values_retained']
    assert 'synthetic operator approval' not in json.dumps(result)


@pytest.mark.parametrize('fault',['approval','scope','bytes','size','missing','symlink','foreign','revoked','continuation','unsupported'])
def test_static_integrity_fail_closed_before_composition(static_integrity_fixture,monkeypatch,fault):
    auth,payload,approval,scope=static_integrity_fixture
    if fault=='approval':approval.write_text('stale approval')
    elif fault=='scope':scope.write_text('{}')
    elif fault=='bytes':
        raw=bytearray(payload.read_bytes());raw[0]=255;payload.write_bytes(raw)
    elif fault=='size':payload.write_bytes(b'wrong')
    elif fault=='missing':payload.unlink()
    elif fault=='symlink':
        target=payload.with_suffix('.target');payload.rename(target);payload.symlink_to(target)
    elif fault=='foreign':auth['subject']['workspace_id']='other'
    current=deepcopy(auth);calls=0
    def resolve(*_):
        nonlocal calls
        calls+=1
        if fault=='revoked' or fault=='continuation' and calls>=4:current['scopes']=[]
        return deepcopy(current)
    with pytest.raises((d.limits.Blocked,ApiFailure)) as rejected:
        d.static_integrity_job(auth,resolve,28 if fault=='unsupported' else 0)
    expected={'approval':'STATIC_APPROVAL_STALE','scope':'STATIC_SCOPE_STALE','bytes':'STATIC_SOURCE_PIN_MISMATCH',
              'size':'STATIC_SOURCE_SIZE_MISMATCH','missing':'STATIC_ARTIFACT_MISSING','symlink':'STATIC_PATH_DENIED',
              'foreign':'STATIC_OPERATOR_OWNER_DENIED','revoked':'OPERATION_NOT_AUTHORIZED',
              'continuation':'OPERATION_NOT_AUTHORIZED','unsupported':'STATIC_ARTIFACT_UNSUPPORTED'}
    assert rejected.value.code==expected[fault]
    import tracemalloc
    assert not tracemalloc.is_tracing()


def independent_static_sales_schema(path,member,worksheet,continuation):
    """Independent stdlib scan of every physical row; never adapter decisions."""
    fields=('ADS','ADT','APC','Month','Revenue','Store Days','Traffic')
    states=('observed','missing','null','formula','error','unsupported')
    totals={field:dict.fromkeys(states,0) for field in fields}
    columns={};rows=0;structure=0;cells_total=0;last=0;digest=hashlib.sha256()
    ns='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
    with zipfile.ZipFile(path) as archive:
        with archive.open(member) as stream:
            class Reader:
                def read(self,size):
                    assert 0<=size<=65536;continuation();return stream.read(size)
            events=ET.iterparse(Reader(),events=('start','end'));_,root=next(events)
            for event,element in events:
                if event!='end' or element.tag!=ns+'row':continue
                position=int(element.attrib['r']);assert position==last+1;last=position
                by_column={}
                for cell in element:
                    address=cell.attrib['r'];assert re.fullmatch('[A-Z]{1,3}'+str(position),address)
                    col=address.rstrip('0123456789');assert col not in by_column;by_column[col]=cell
                cells_total+=len(by_column)
                if position==1:
                    for col,cell in by_column.items():
                        label=''.join(cell.itertext()) if cell.attrib.get('t')=='inlineStr' else None
                        if label in fields:assert label not in columns;columns[label]=col
                    assert set(columns)==set(fields)
                else:
                    rows+=1
                    if worksheet=='UEM' and position in (461,462,463):structure+=1
                    else:
                        for field in sorted(fields):
                            cell=by_column.get(columns[field]);value=None if cell is None else cell.findtext(ns+'v')
                            if cell is None:state='missing'
                            elif any(c.tag==ns+'f' for c in cell):state='formula'
                            elif cell.attrib.get('t')=='e':state='error'
                            elif cell.attrib.get('t','n')=='n':
                                if value is None:state='null'
                                else:
                                    try:
                                        number=Decimal(value);state='observed' if number.is_finite() and re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?',value) else 'unsupported'
                                    except Exception:state='unsupported'
                            elif cell.attrib.get('t')=='inlineStr' and ''.join(cell.itertext())=='':state='null'
                            else:state='unsupported'
                            totals[field][state]+=1
                            digest.update(json.dumps([position,field,state,value if state=='observed' else None],separators=(',',':')).encode());digest.update(b'\n')
                element.clear();root.clear()
    return {'physical_data_rows':rows,'header_rows':1,'structural_rows':structure,'cell_count':cells_total,
            'consumed_fields':totals,'private_consumed_digest_sha256':digest.hexdigest(),'last_excel_row':last}


@pytest.mark.parametrize('fault',[None,'unsupported','oracle','row_gap','revocation'])
def test_static_complete_schema_gate_synthetic(static_integrity_fixture,monkeypatch,fault):
    auth,payload,approval,scope_path=static_integrity_fixture
    fields=('Month','ADS','ADT','APC','Store Days','Traffic','Revenue')
    header=''.join(f'<c r="{chr(65+i)}1" t="inlineStr"><is><t>{field}</t></is></c>' for i,field in enumerate(fields))
    body=[]
    for row in range(2,8):
        ordinal=9 if fault=='row_gap' and row==7 else row
        cells=''.join(f'<c r="{chr(65+i)}{ordinal}"><v>{45047 if i==0 else row}</v></c>' for i in range(7))
        if fault=='unsupported' and row==7:cells=cells.replace('<c r="B7"><v>7</v></c>','<c r="B7" t="inlineStr"><is><t>private-canary</t></is></c>')
        body.append(f'<row r="{ordinal}">{cells}</row>')
    with zipfile.ZipFile(payload,'w') as z:
        z.writestr('xl/worksheets/sheet1.xml',f'<worksheet xmlns="{d.NS[1:-1]}"><sheetData><row r="1">{header}</row>{"".join(body)}</sheetData></worksheet>')
        z.writestr('xl/workbook.xml',f'<workbook xmlns="{d.NS[1:-1]}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Actual" r:id="r1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels','<Relationships><Relationship Id="r1" Target="/xl/worksheets/sheet1.xml"/></Relationships>')
    sha=hashlib.sha256(payload.read_bytes()).hexdigest();monkeypatch.setattr(p,'SOURCE_SHA',sha);monkeypatch.setattr(d,'WORKBOOK',payload)
    scope=json.loads(scope_path.read_text());scope['artifacts'][5]={**scope['artifacts'][0],'expected_sha256':sha,'bytes_metadata_only':payload.stat().st_size,
                                                               'worksheets':[{'worksheet':'Actual','rows':6}]}
    scope['artifacts'][0]['path']=str(payload.with_suffix('.unused'))
    scope_path.write_text(json.dumps(scope));monkeypatch.setattr(d,'STATIC_SCOPE_SHA',hashlib.sha256(scope_path.read_bytes()).hexdigest())
    receipt=d.static_integrity_job(auth,lambda *_:deepcopy(auth),5)
    def oracle(*args):
        result=independent_static_sales_schema(*args)
        if fault=='oracle':result['physical_data_rows']-=1
        if fault=='revocation':approval.unlink()
        return result
    if fault:
        with pytest.raises(d.limits.Blocked) as rejected:
            d.static_sales_schema_job(auth,lambda *_:deepcopy(auth),'Actual',oracle,receipt)
        assert rejected.value.code=={'unsupported':'STATIC_CONSUMED_SCHEMA_INCOMPATIBLE','oracle':'STATIC_SCHEMA_ORACLE_DISAGREEMENT',
                                    'row_gap':'STATIC_ROW_GAP','revocation':'STATIC_APPROVAL_UNAVAILABLE'}[fault]
    else:
        result=d.static_sales_schema_job(auth,lambda *_:deepcopy(auth),'Actual',oracle,receipt)
        assert result['coverage']['physical_data_rows']==6
        assert result['coverage']['consumed_fields']['Revenue']['observed']==6
        assert result['independent_comparison']=='exact'


def independent_worksheet_stream(path,worksheet,expected_rows,check_authority,*,partition_rows=1024,profile=None,retained_bytes=0):
    """Independent stdlib XML/Fraction population calculator; no projector helpers."""
    import struct,time
    from datetime import timedelta
    ns='{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
    fields=('Month','Revenue','Traffic','Store Days','ADS','ADT','APC')
    modes=None if profile is None else oracle_profile_modes(profile)
    budget=d.limits.Budget();budget.external=retained_bytes;parts=[];jobs=[];cpu=time.process_time()
    def boundary(name):
        jobs.append(budget.summary());budget.started=time.monotonic();budget.deadline=budget.started+45
        budget.phases={};budget.phase(name)
    try:
        check_authority();budget.phase('oracle_initialization')
        with zipfile.ZipFile(path) as z:
            assert len(z.namelist())==len(set(z.namelist()))
            book=ET.fromstring(z.read('xl/workbook.xml'));rels=ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))
            sheet=[x for x in book.iter(ns+'sheet') if x.attrib.get('name')==worksheet];assert len(sheet)==1
            props=book.find(ns+'workbookPr');assert props is None or props.attrib.get('date1904','0') in ('0','false')
            rid=sheet[0].attrib['{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id']
            target=[x.attrib['Target'] for x in rels if x.attrib.get('Id')==rid];assert len(target)==1
            member=target[0].lstrip('/');member=member if member.startswith('xl/') else 'xl/'+member
            assert member.startswith('xl/worksheets/') and '..' not in member.split('/')
            strings=[];shared=None
            if 'xl/sharedStrings.xml' in z.namelist():
                assert z.getinfo('xl/sharedStrings.xml').file_size<=2097152
                raw=z.read('xl/sharedStrings.xml');shared=hashlib.sha256(raw).hexdigest()
                strings=[''.join(x.itertext()) for x in ET.fromstring(raw) if x.tag==ns+'si'];del raw
            def cell_info(cell):
                if cell is None:return ['missing',None,None,None]
                value=cell.findtext(ns+'v');formula=cell.findtext(ns+'f');kind=cell.attrib.get('t','n');text=None
                if kind=='inlineStr':text=''.join(cell.itertext())
                if kind=='s':assert value is not None and value.isdigit() and int(value)<len(strings);text=strings[int(value)]
                if formula is not None:return ['formula',value,formula,text]
                if kind=='e':return ['error',value,None,None]
                if kind in ('s','inlineStr'):return ['null' if text=='' else 'unsupported',None,None,text]
                if kind!='n':return ['unsupported',value,None,None]
                if value is None:return ['null',None,None,None]
                valid=len(value)<=160 and re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?',value)
                return ['observed' if valid else 'unsupported',value,None,None]
            boundary('oracle_partition_0');columns={};part=None;last=0;totalcells=0;rawhash=hashlib.sha256();expanded=0;reads=0
            class Reader:
                tail=b''
                def read(self,amount):
                    nonlocal expanded,reads
                    assert 0<=amount<=65536;check_authority();budget.check(8388608)
                    raw=stream.read(amount);assert b'<!DOCTYPE' not in self.tail+raw;self.tail=(self.tail+raw)[-32:]
                    rawhash.update(raw);expanded+=len(raw);reads+=1;return raw
            with z.open(member) as stream:
                events=ET.iterparse(Reader(),events=('start','end'));_,root=next(events)
                sheet_data=None
                for event,row in events:
                    if event=='start' and row.tag==ns+'sheetData':sheet_data=row
                    if event!='end' or row.tag!=ns+'row':continue
                    position=int(row.attrib['r']);assert position==last+1;last=position;cells={}
                    for cell in row:
                        address=cell.attrib['r'];col=address.rstrip('0123456789')
                        assert col.isascii() and col.isalpha() and col.isupper() and len(col)<=3 and address[len(col):]==str(position)
                        assert col not in cells;cells[col]=cell
                    totalcells+=len(cells)
                    if profile is not None:
                        if position==1:columns=oracle_profile_headers(profile,cells,cell_info)
                        else:
                            if part is not None and part['group']!=oracle_profile_group(profile,position)[0]:
                                parts.append(oracle_profile_finish(part));part=None;check_authority();boundary('oracle_partition_'+str(len(parts)))
                            if part is None:part=oracle_profile_part(profile,position)
                            oracle_profile_row(profile,modes,part,cells,columns,cell_info,position)
                    else:
                        if position==1:
                            for col,cell in cells.items():
                                text=cell_info(cell)[3]
                                if text in fields:assert text not in columns;columns[text]=col
                            assert set(columns)==set(fields)
                        else:
                            if part is None:
                                part={'first_excel_row':position,'last_excel_row':position-1,'rows':0,'cell_count':0,
                                      'states':{f:dict.fromkeys(('observed','missing','null','formula','error','unsupported'),0) for f in fields},
                                      'dispositions':dict.fromkeys(('represented','derived','unresolved','structural','error','withheld'),0),
                                      'sums':{f:Fraction(0) for f in ('Store Days','Traffic','Revenue')},
                                      'eligible':dict.fromkeys(('Store Days','Traffic','Revenue'),0),'periods':{},'_digest':hashlib.sha256(),'_identity':hashlib.sha256()}
                            values=[cell_info(cells.get(columns[f])) for f in fields]
                            part['rows']+=1;part['last_excel_row']=position;part['cell_count']+=len(cells)
                            for field,value in zip(fields,values):part['states'][field][value[0]]+=1
                            period=None
                            if values[0][0]=='observed':
                                raw=values[0][1];assert raw.isdigit() and 61<=int(raw)<=100000
                                period=(date(1899,12,30)+timedelta(days=int(raw))).isoformat()
                                assert period.endswith('-01') and '2023-04-01'<=period<='2026-01-01'
                                part['periods'][period]=part['periods'].get(period,0)+1
                            nums={}
                            for field,value in zip(fields[1:],values[1:]):
                                state=value[0];number=None
                                if state=='observed':
                                    decimal=Decimal(value[1])
                                    if not decimal.is_finite() or len(decimal.as_tuple().digits)>30 or abs(decimal.as_tuple().exponent)>100 or abs(decimal)>Decimal('1e30'):
                                        state='unsupported';number=None;part['states'][field]['observed']-=1;part['states'][field]['unsupported']+=1
                                    else:number=Fraction(value[1])
                                nums[field]=(number,state)
                            if any(v[0] in ('error','unsupported') and v[3] is None for v in values) or any(s=='unsupported' for n,s in nums.values()):status='error'
                            elif any(v[0]=='formula' for v in values):status='withheld'
                            elif not cells:status='structural'
                            elif period is None or any(s!='observed' for n,s in nums.values()):status='unresolved'
                            else:status='represented'
                            part['dispositions'][status]+=1
                            for field in part['sums']:
                                number,state=nums[field]
                                if period is not None and state=='observed':part['sums'][field]+=number;part['eligible'][field]+=1
                            part['_digest'].update(json.dumps([position,values],separators=(',',':')).encode());part['_digest'].update(b'\n');part['_identity'].update(struct.pack('>I',position))
                    row.clear()
                    # root.clear alone detaches sheetData but leaves cleared row
                    # objects retained by the parser's still-open parent.
                    assert sheet_data is not None
                    sheet_data.remove(row);root.clear()
                    if part is not None and part['rows']==partition_rows:
                        if profile is None:
                            part['consumed_sha256']=part.pop('_digest').hexdigest();part['row_identity_sha256']=part.pop('_identity').hexdigest();parts.append(part)
                        else:parts.append(oracle_profile_finish(part))
                        part=None
                        check_authority();boundary('oracle_partition_'+str(len(parts)))
            if part is not None:
                if profile is None:
                    part['consumed_sha256']=part.pop('_digest').hexdigest();part['row_identity_sha256']=part.pop('_identity').hexdigest();parts.append(part)
                else:parts.append(oracle_profile_finish(part))
            assert last==expected_rows+1 and sum(x['rows'] for x in parts)==expected_rows
            check_authority();jobs.append(budget.summary())
            return {'partitions':parts,'xml_sha256':rawhash.hexdigest(),'shared_strings_sha256':shared,'expanded_bytes':expanded,
                    'read_calls':reads,'header_rows':1,'cell_count':totalcells,'physical_data_rows':last-1,
                    'last_excel_row':last,'member':member,'jobs':jobs,'cpu_seconds':round(time.process_time()-cpu,6),'xml_revisits':0}
    except Exception as exc:
        # Accounting metadata only; independent row/numeric logic stays separate.
        d.worksheet_failure_state(budget,exc,cpu);raise
    finally:budget.close()


@pytest.fixture
def worksheet_population_fixture(static_integrity_fixture,monkeypatch):
    auth,path,approval,scope_path=static_integrity_fixture
    def build(count=2050,*,fault=None,shared=False,columns=36):
        def column(i):
            out='';i+=1
            while i:i,k=divmod(i-1,26);out=chr(65+k)+out
            return out
        labels=['Month','Revenue','Traffic','Store Days','ADS','ADT','APC']+['Private Label']+[f'Unused{i}' for i in range(8,columns)]
        with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr('xl/workbook.xml',f'<workbook xmlns="{d.NS[1:-1]}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Actual" r:id="r1"/></sheets></workbook>')
            z.writestr('xl/_rels/workbook.xml.rels','<Relationships><Relationship Id="r1" Target="/xl/worksheets/sheet1.xml"/></Relationships>')
            if shared:
                strings=['Wrong Month' if fault=='shared_header' and label=='Month' else label for label in labels]
                z.writestr('xl/sharedStrings.xml',f'<sst xmlns="{d.NS[1:-1]}">'+''.join(f'<si><t>{label}</t></si>' for label in strings)+'</sst>')
            with z.open('xl/worksheets/sheet1.xml','w') as stream:
                stream.write(f'<worksheet xmlns="{d.NS[1:-1]}"><sheetData><row r="1">'.encode())
                for i,label in enumerate(labels):
                    text=f'<c r="{column(i)}1" t="s"><v>{i}</v></c>' if shared else f'<c r="{column(i)}1" t="inlineStr"><is><t>{label}</t></is></c>'
                    stream.write(text.encode())
                stream.write(b'</row>')
                for position in range(2,count+2):
                    ordinal=position+1 if fault=='gap' and position==1025 else position-1 if fault=='duplicate' and position==1025 else position
                    attr='' if fault=='missing_index' and position==1025 else f' r="{ordinal}"'
                    stream.write(f'<row{attr}>'.encode())
                    for i in range(columns):
                        field=labels[i];address=column(i)+str(ordinal)
                        value='45048' if fault=='date' and position==1025 and i==0 else '45047' if i==0 else '31' if field=='Store Days' else '0' if fault=='zero' and field=='Traffic' else str(position+100) if field=='Revenue' else '10'
                        if i==7:text=f'<c r="{address}" t="inlineStr"><is><t>PRIVATE_STORE_CANARY</t></is></c>'
                        else:text=f'<c r="{address}"><v>{value}</v></c>'
                        if fault=='quality' and position in (1024,1025,1026,1027) and i==1:
                            text='' if position==1024 else f'<c r="{address}"/>' if position==1025 else f'<c r="{address}" t="e"><v>#N/A</v></c>' if position==1026 else f'<c r="{address}"><f>SUM(J{position}:K{position})</f><v>99</v></c>'
                        if fault in ('formula','cache') and position==1025 and i==1:text=f'<c r="{address}"><f>SUM(J{position}:K{position})</f><v>{99 if fault=="formula" else 98}</v></c>'
                        stream.write(text.encode())
                    stream.write(b'</row>')
                stream.write(b'</sheetData>' if fault=='malformed' else b'</sheetData></worksheet>')
        sha=hashlib.sha256(path.read_bytes()).hexdigest();monkeypatch.setattr(p,'SOURCE_SHA',sha);monkeypatch.setattr(d,'WORKBOOK',path)
        scope=json.loads(scope_path.read_text());scope['artifacts'][0]['path']=str(path.with_suffix('.unused'))
        scope['artifacts'][5]={'path':str(path),'kind':'synthetic workbook','expected_sha256':sha,'bytes_metadata_only':path.stat().st_size,
                                'worksheets':[{'worksheet':'Actual','rows':count}]}
        scope_path.write_text(json.dumps(scope));monkeypatch.setattr(d,'STATIC_SCOPE_SHA',hashlib.sha256(scope_path.read_bytes()).hexdigest())
        return auth,path,approval,count
    return build


@pytest.mark.parametrize('rows',[0,1,1023,1024,1025,2048,2050])
def test_worksheet_stream_boundaries_and_independent_populations(worksheet_population_fixture,rows):
    auth,path,_,count=worksheet_population_fixture(rows)
    check=lambda:d.static_operator_scope(auth,lambda *_:deepcopy(auth))
    production=d.worksheet_stream_pass(path,'Actual',count,check)
    oracle=independent_worksheet_stream(path,'Actual',count,check)
    result=d.reconcile_worksheet_passes(production,oracle)
    assert result['processed_data_rows']==rows
    assert result['dispositions']['represented']==rows
    assert len(result['partitions'])==(rows+1023)//1024
    assert result['observation_slots']==rows*6
    assert sum(x['rows'] for x in result['partitions'])==rows
    assert production['xml_revisits']==oracle['xml_revisits']==0
    assert 'PRIVATE_STORE_CANARY' not in json.dumps(result)
    assert all(job['elapsed_seconds']<45 and job['whole_run_accounted_peak_bytes']<64_000_000 for job in production['jobs']+oracle['jobs'])


@pytest.mark.parametrize('fault',['quality','zero','formula','cache'])
def test_worksheet_stream_missing_null_errors_formulas_and_zero(worksheet_population_fixture,fault):
    _,path,_,count=worksheet_population_fixture(fault=fault)
    production=d.worksheet_stream_pass(path,'Actual',count,lambda:None)
    oracle=independent_worksheet_stream(path,'Actual',count,lambda:None)
    result=d.reconcile_worksheet_passes(production,oracle)
    if fault=='quality':
        assert result['dispositions']=={'represented':2046,'unresolved':2,'error':1,'withheld':1,'structural':0,'derived':0}
        assert result['source_metrics']['Revenue']['state']=='withheld'
        assert result['field_states']['Revenue']['formula']==1
    elif fault=='zero':assert result['source_metrics']['APC']['state']=='zero_denominator'
    else:assert result['dispositions']['withheld']==1


@pytest.mark.parametrize('fault',['gap','duplicate','missing_index','date','malformed','shared_header'])
def test_worksheet_stream_rejects_schema_and_boundaries(worksheet_population_fixture,fault):
    _,path,_,count=worksheet_population_fixture(fault=fault,shared=True)
    with pytest.raises(Exception):d.worksheet_stream_pass(path,'Actual',count,lambda:None)
    with pytest.raises(Exception):independent_worksheet_stream(path,'Actual',count,lambda:None)
    import tracemalloc
    assert not tracemalloc.is_tracing()


def test_worksheet_stream_shared_string_equivalence(worksheet_population_fixture):
    _,path,_,count=worksheet_population_fixture(shared=True)
    a=d.worksheet_stream_pass(path,'Actual',count,lambda:None);b=independent_worksheet_stream(path,'Actual',count,lambda:None)
    assert a['shared_strings_sha256'] and a['shared_strings_sha256']==b['shared_strings_sha256']
    assert d.reconcile_worksheet_passes(a,b)['dispositions']['represented']==count


@pytest.mark.parametrize('fault',['pin','revocation','oracle','deadline','memory'])
def test_worksheet_attempt_authority_oracle_and_resource_fail_closed(worksheet_population_fixture,monkeypatch,fault):
    auth,path,approval,count=worksheet_population_fixture(40)
    if fault=='pin':
        scope=json.loads(d.STATIC_SCOPE.read_text());scope['artifacts'][5]['expected_sha256']='0'*64
        d.STATIC_SCOPE.write_text(json.dumps(scope));monkeypatch.setattr(d,'STATIC_SCOPE_SHA',hashlib.sha256(d.STATIC_SCOPE.read_bytes()).hexdigest())
    elif fault=='revocation':approval.unlink()
    elif fault in ('deadline','memory'):
        original=d.limits.Budget
        class Limited(original):
            def phase(self,name):
                if name.startswith('production_partition'):
                    if fault=='deadline':self.deadline=0
                    else:self.external=64_000_000
                return super().phase(name)
        monkeypatch.setattr(d.limits,'Budget',Limited)
    def oracle(*args,**kwargs):
        result=independent_worksheet_stream(*args,**kwargs)
        if fault=='oracle':result['partitions'][0]['rows']-=1
        return result
    result=d.sales_actual_worksheet_attempt(auth,lambda *_:deepcopy(auth),oracle)
    assert result['status']=='incomplete'
    assert result['automatic_retries']==0
    assert 'coverage' not in result
    assert 'PRIVATE_STORE_CANARY' not in json.dumps(result)
    if fault=='deadline':assert result['code']=='OFFLINE_DEADLINE'
    if fault=='memory':assert result['code']=='OFFLINE_INDEX_LIMIT'


def test_worksheet_formula_cached_value_evidence_differs(worksheet_population_fixture):
    _,path,_,count=worksheet_population_fixture(fault='formula')
    first=d.worksheet_stream_pass(path,'Actual',count,lambda:None)
    _,path,_,count=worksheet_population_fixture(fault='cache')
    second=d.worksheet_stream_pass(path,'Actual',count,lambda:None)
    assert first['xml_sha256']!=second['xml_sha256']
    assert first['partitions'][0]['consumed_sha256']!=second['partitions'][0]['consumed_sha256']


def test_worksheet_profile_legacy_and_streaming(worksheet_population_fixture):
    """Synthetic-only reproducible profile; never another real-source attempt."""
    import cProfile,time,pstats
    auth,path,_,count=worksheet_population_fixture(1024)
    check=lambda:d.static_operator_scope(auth,lambda *_:deepcopy(auth))
    receipt=d.static_integrity_job(auth,lambda *_:deepcopy(auth),5)
    profile=cProfile.Profile();began=time.perf_counter();profile.enable()
    legacy=d.static_sales_schema_job(auth,lambda *_:deepcopy(auth),'Actual',independent_static_sales_schema,receipt)
    profile.disable();old_elapsed=time.perf_counter()-began
    began=time.perf_counter();production=d.worksheet_stream_pass(path,'Actual',count,check)
    oracle=independent_worksheet_stream(path,'Actual',count,check)
    result=d.reconcile_worksheet_passes(production,oracle);new_elapsed=time.perf_counter()-began
    assert result['processed_data_rows']==legacy['coverage']['physical_data_rows']==1024
    rows=[]
    for (file,line,name),(primitive,calls,exclusive,inclusive,callers) in pstats.Stats(profile).stats.items():
        if any(token in name for token in ('compile','check','dumps','read','find','iterparse','update','stat','authority','numeric')):
            rows.append({'function':name,'calls':calls,'exclusive_seconds':round(exclusive,6),'inclusive_seconds':round(inclusive,6)})
    report={'synthetic_rows':1024,'synthetic_columns':36,'legacy_instrumented_seconds':round(old_elapsed,6),
            'legacy_phases':legacy['phase_seconds'],'streaming_two_pass_and_reconciliation_seconds':round(new_elapsed,6),
            'streaming_production_phases':production['timing_seconds'],
            'legacy_hotspots':sorted(rows,key=lambda x:x['exclusive_seconds'],reverse=True)[:22],
            'timing_caveat':'Legacy has cProfile plus tracemalloc; streaming has tracemalloc and explicit timers. Not an unbiased speed ratio or a profile of real private values.',
            'shared_string_lookup':'Absent from inline-string fixture; covered separately by shared-string equivalence tests.',
            'xml_traversals_per_implementation':2}
    Path('/tmp/subway-worksheet-synthetic-profile.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')


def test_worksheet_changed_source_bytes_denied(worksheet_population_fixture):
    auth,path,_,count=worksheet_population_fixture(10)
    raw=bytearray(path.read_bytes());raw[-30]^=1;path.write_bytes(raw)
    result=d.sales_actual_worksheet_attempt(auth,lambda *_:deepcopy(auth),independent_worksheet_stream)
    assert result['status']=='incomplete' and result['code']=='STATIC_SOURCE_PIN_MISMATCH'
    assert 'production' not in result


def test_worksheet_source_scale_synthetic_resource_gate(worksheet_population_fixture):
    import time
    _,path,_,count=worksheet_population_fixture(30575)
    began=time.monotonic();a=d.worksheet_stream_pass(path,'Actual',count,lambda:None)
    b=independent_worksheet_stream(path,'Actual',count,lambda:None)
    result=d.reconcile_worksheet_passes(a,b)
    assert result['processed_data_rows']==30575 and len(result['partitions'])==30
    assert result['dispositions']['represented']==30575
    assert result['independent_metric_comparisons']==186
    for job in a['jobs']+b['jobs']+[result['memory']]:
        assert job['elapsed_seconds']<45 and job['whole_run_accounted_peak_bytes']<64_000_000
    Path('/tmp/subway-worksheet-synthetic-resource.json').write_text(json.dumps({
        'rows':count,'columns':36,'partitions':30,'elapsed_seconds':round(time.monotonic()-began,6),
        'production_timing_seconds':a['timing_seconds'],'production_cpu_seconds':a['cpu_seconds'],'oracle_cpu_seconds':b['cpu_seconds'],
        'production_jobs':a['jobs'],'oracle_jobs':b['jobs'],'reconciliation_memory':result['memory'],
        'expanded_bytes_per_pass':a['expanded_bytes'],'xml_revisits_per_pass':0,'independent_metric_comparisons':186},sort_keys=True,indent=2)+'\n')


def test_worksheet_single_attempt_synthetic_success_and_privacy(worksheet_population_fixture):
    auth,_,_,count=worksheet_population_fixture(50,shared=True)
    report=d.sales_actual_worksheet_attempt(auth,lambda *_:deepcopy(auth),independent_worksheet_stream)
    assert report['status']=='SALES_ACTUAL_COMPLETE_WORKSHEET_POPULATION_INDEPENDENTLY_VERIFIED'
    assert report['coverage']['processed_data_rows']==count
    assert 'PRIVATE_STORE_CANARY' not in json.dumps(report)
    assert not report['business_values_persisted']


def test_worksheet_oracle_detects_wrong_production_numeric_decisions(worksheet_population_fixture,monkeypatch):
    _,path,_,count=worksheet_population_fixture(30)
    original=p.numeric
    def wrong(cell,**kwargs):
        number,state=original(cell,**kwargs)
        return (number+1 if number is not None else None),state
    monkeypatch.setattr(p,'numeric',wrong)
    production=d.worksheet_stream_pass(path,'Actual',count,lambda:None)
    oracle=independent_worksheet_stream(path,'Actual',count,lambda:None)
    with pytest.raises(d.limits.Blocked) as rejected:d.reconcile_worksheet_passes(production,oracle)
    assert rejected.value.code=='STATIC_SUM_ORACLE_DISAGREEMENT'


def oracle_profile_modes(profile):
    classes={'Status','Type','Cohort','Region','Tier','Circle','City','Format','LFL','Split','Outlier','Pricing Cohort','Tier Modified','Cohort Modified','ADT Bucket','Category','Franchise','Box'}
    modes=[]
    for f in profile['fields']:
        name=f['field'];role=f['role'].lower();kind=f.get('types')
        if any(x in role for x in ('personal','person name','free-text')) or name in ('AM','Area Manager','Customer No','Customer Name'):mode='withheld'
        elif 'store' in role and ('identity' in role or 'dimension' in role) or name.lower() in ('id','oid','order_id','restaurant_id'):mode='identity'
        elif name in ('Month','Date') or 'calendar' in role or 'period dimension' in role:mode='period' if name==('Date' if 'ops_master' in profile['source_id'] else 'Month') else 'attribute'
        elif 'financial/sales measure' in role or kind in ('"int"','"float"'):mode='numeric'
        elif name in classes:mode='attribute'
        else:mode='unresolved'
        assert mode==f['projection_mode'];modes.append(mode)
    assert [i for i,m in enumerate(modes) if m=='numeric']==profile['numeric_indices']
    return modes


def oracle_profile_headers(profile,cells,decode):
    columns={};duplicates={}
    for index,f in enumerate(profile['fields']):
        n=index+1;column=''
        while n:n,digit=divmod(n-1,26);column=chr(65+digit)+column
        text=decode(cells.get(column))[3]
        if text is None or text=='':
            text='Unnamed: '+str(index)
            if f['field'].startswith('Blank') and f['role']=='Unspecified source column':text=f['field']
        previous=duplicates.get(text,0);duplicates[text]=previous+1
        if previous:text=text+'.'+str(previous)
        assert text==f['field'];columns[text]=column
    assert set(cells)<=set(columns.values())
    return columns


def oracle_profile_group(profile,position):
    matches=[(name,structural) for first,last,name,structural in profile['blocks'] if first<=position<=last]
    assert len(matches)==1
    return matches[0]


def oracle_profile_part(profile,first):
    group,structural=oracle_profile_group(profile,first)
    return {'first_excel_row':first,'last_excel_row':first-1,'rows':0,'cell_count':0,'group':group,'structural_group':structural,
            'states':[[0]*8 for f in profile['fields']],
            'dispositions':dict.fromkeys(('represented','derived','unresolved','structural','error','withheld'),0),
            'sums':[Fraction(0) for i in profile['numeric_indices']],'eligible':[0]*len(profile['numeric_indices']),
            '_masks':[hashlib.sha256() for i in profile['numeric_indices']],
            '_digest':hashlib.sha256(),'_identity':hashlib.sha256(),'periods':{}}


def oracle_nps_calendar(info,profile):
    """Independent exact rational timestamp/calendar interpretation."""
    quality,text,_,label=info
    if quality=='observed':
        coefficient=Decimal(text).as_tuple()
        assert len(coefficient.digits)<=30 and -100<=coefficient.exponent<=100
        serial=Fraction(text);assert Fraction(61)<=serial<Fraction(100001)
        whole,remainder=divmod(serial.numerator,serial.denominator)
        from datetime import timedelta
        calendar=(date(1900,1,1)+timedelta(days=whole-2)).isoformat()
        assert profile['period_bounds'][0]<=calendar<=profile['period_bounds'][1]
        return calendar,'observed','numeric_fractional' if remainder else 'numeric_integral'
    if quality=='unsupported':
        category='unsupported'
        if label is not None:
            pieces=re.split(r'[/.-]',label)
            ambiguous=len(pieces)==3 and all(x.isdigit() for x in pieces) and 1<=len(pieces[0])<=2 and 1<=len(pieces[1])<=2 and 2<=len(pieces[2])<=4
            if ambiguous:category='ambiguous'
            elif re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}(?:[T ].*)?',label):
                try:date.fromisoformat(label[:10])
                except ValueError:category='malformed'
            else:category='malformed'
        return None,'unresolved',category
    return None,quality,quality


def oracle_profile_row(profile,modes,part,cells,columns,decode,position):
    import struct
    from datetime import timedelta
    states=('observed','missing','null','formula','error','unsupported','withheld','unresolved')
    assert set(cells)<=set(columns.values())
    packed=struct.pack('>I',position);tokens=[];numbers={};period=None
    group,structural=oracle_profile_group(profile,position);assert group==part['group']
    for i,(f,mode) in enumerate(zip(profile['fields'],modes)):
        cell=cells.get(columns[f['field']])
        if mode=='withheld':info=['withheld',None,None,None];state='withheld'
        else:
            info=decode(cell);state=info[0]
            if mode=='numeric' and state=='observed':
                decimal=Decimal(info[1])
                if not decimal.is_finite() or len(decimal.as_tuple().digits)>30 or abs(decimal.as_tuple().exponent)>100 or abs(decimal)>Decimal('1e30'):state='unsupported'
                else:numbers[i]=Fraction(info[1])
            elif mode in ('identity','attribute') and state=='unsupported' and info[3] is not None:state='observed'
            elif mode=='unresolved' and state not in ('missing','null','error','formula'):state='unresolved'
            elif mode=='period':
                if not profile['dated']:assert structural or state in ('missing','null')
                elif profile['source_id']=='workbook:swiggy_ops_master.xlsx::NPS':
                    period,state,encoding=oracle_nps_calendar(info,profile)
                    counts=part.setdefault('date_encoding_counts',{})
                    counts[encoding]=counts.get(encoding,0)+1
                elif state=='observed':
                    text=info[1];assert text is not None and text.isdigit() and 61<=int(text)<=100000
                    period=(date(1899,12,30)+timedelta(days=int(text))).isoformat()
                    assert not profile['monthly'] or period.endswith('-01')
                    assert profile['period_bounds'][0]<=period<=profile['period_bounds'][1]
                elif state=='unsupported':state='unresolved'
        part['states'][i][states.index(state)]+=1
        tokens.append([None if cell is None else cell.attrib.get('t','n'),state,info])
    if period is not None:part['periods'][period]=part['periods'].get(period,0)+1
    for j,i in enumerate(profile['numeric_indices']):
        if i in numbers and not structural and (period is not None or not profile['require_period_for_calculation']):
            part['sums'][j]+=numbers[i];part['eligible'][j]+=1;part['_masks'][j].update(packed)
    quality=[tokens[i][1] for i in profile['numeric_indices']]
    if structural or not cells:state='structural'
    elif any(x in ('error','unsupported') for x in quality):state='error'
    elif 'formula' in quality:state='withheld'
    elif any(x!='observed' for x in quality) or profile['dated'] and period is None:state='unresolved'
    else:state='represented'
    part['dispositions'][state]+=1;part['rows']+=1;part['last_excel_row']=position;part['cell_count']+=len(cells)
    part['_digest'].update(json.dumps([position,tokens],separators=(',',':')).encode());part['_digest'].update(b'\n');part['_identity'].update(packed)


def oracle_profile_finish(part):
    part['eligible_sha256']=[x.hexdigest() for x in part.pop('_masks')]
    part['consumed_sha256']=part.pop('_digest').hexdigest();part['row_identity_sha256']=part.pop('_identity').hexdigest()
    return part


def independent_profile_metrics(profile,sums,eligible,rows):
    indices={profile['fields'][i]['field']:j for j,i in enumerate(profile['numeric_indices'])};results=[]
    for calculation in profile['calculations']:
        values=[sums[indices[f]] for f in calculation['fields']];counts=[eligible[indices[f]] for f in calculation['fields']]
        op=calculation['operation'];value=None
        if calculation['policy']=='complete_input' and any(n!=rows for n in counts):state='withheld'
        elif op in ('ratio','ratio_sum') and values[-1]==0 or op=='apc' and (values[1]==0 or values[2]==0) or op=='mean' and counts[0]==0:state='zero_denominator'
        else:
            state='calculated'
            if op=='sum':value=values[0]
            elif op=='mean':value=values[0]/counts[0]/calculation['scale']
            elif op=='ratio':value=values[0]/values[1]/calculation['scale']
            elif op=='apc':value=(values[0]/values[2])/(values[1]/values[2])
            else:assert op=='ratio_sum';value=sum(values[:-1])/values[-1]
        results.append({'metric':calculation['metric'],'state':state,'private_value':value,
                        'input_eligible_rows':counts,'input_excluded_rows':[rows-n for n in counts],
                        'definition_ref':calculation['definition']['formula_id'],
                        'definition_sha256':calculation['definition']['formula_version_sha256']})
    return results


@pytest.fixture
def mapped_profile_fixture(static_integrity_fixture,monkeypatch):
    auth,path,approval,scope_path=static_integrity_fixture
    original=json.loads((Path(__file__).resolve().parents[1]/'openspec/changes/subway-full-static-ontology/STATIC-ARTIFACT-SCOPE.json').read_text())
    def build(index=5,worksheet='Actual',rows=35,fault=None):
        scope=deepcopy(original);profile=d.worksheet_source_profile(scope,index,worksheet)
        fields=profile['fields'];ns=d.NS[1:-1]
        def col(index):
            index+=1;result=''
            while index:index,n=divmod(index-1,26);result=chr(65+n)+result
            return result
        from xml.sax.saxutils import escape
        with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED) as z:
            z.writestr('xl/workbook.xml',f'<workbook xmlns="{ns}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="{worksheet}" r:id="r1"/></sheets></workbook>')
            z.writestr('xl/_rels/workbook.xml.rels','<Relationships><Relationship Id="r1" Target="/xl/worksheets/sheet1.xml"/></Relationships>')
            with z.open('xl/worksheets/sheet1.xml','w') as stream:
                stream.write(f'<worksheet xmlns="{ns}"><sheetData><row r="1">'.encode())
                for i,f in enumerate(fields):
                    label=f['field'];label=label.split('.')[0] if label.startswith('Blank.') else label
                    if fault=='header' and i==0:label='WRONG_HEADER'
                    stream.write(f'<c r="{col(i)}1" t="inlineStr"><is><t>{escape(label)}</t></is></c>'.encode())
                stream.write(b'</row>')
                for ordinal in range(2,rows+2):
                    stream.write(f'<row r="{ordinal}">'.encode())
                    for i,f in enumerate(fields):
                        address=col(i)+str(ordinal);mode=f['projection_mode'];name=f['field']
                        if mode=='period':
                            if not profile['dated']:text=f'<c r="{address}"/>'
                            else:
                                value=(date.fromisoformat(profile['period_bounds'][0])-date(1899,12,30)).days
                                if fault=='period' and ordinal==3:value+=1
                                text=f'<c r="{address}"><v>{value}</v></c>'
                        elif mode=='numeric':
                            value='31' if name=='Store Days' else '10' if name=='Traffic' else '100'
                            if fault=='precision' and name=='Dine-in Revenue':value='1e30' if ordinal==2 else '1e-100'
                            if fault=='zero' and name=='Traffic':value='0'
                            text=f'<c r="{address}"><v>{value}</v></c>'
                            if fault=='quality' and ordinal in (2,3,4,5) and name=='Revenue':
                                text='' if ordinal==2 else f'<c r="{address}"/>' if ordinal==3 else f'<c r="{address}" t="e"><v>#N/A</v></c>' if ordinal==4 else f'<c r="{address}"><f>SUM(A1:B1)</f><v>9</v></c>'
                        elif mode in ('withheld','identity'):
                            text=f'<c r="{address}" t="inlineStr"><is><t>{"PRIVATE_PERSON_CANARY" if mode=="withheld" else "PRIVATE_STORE_CANARY"}</t></is></c>'
                        elif f.get('types')=='"int"':text=f'<c r="{address}"><v>2025</v></c>'
                        else:text=f'<c r="{address}" t="inlineStr"><is><t>SOURCE_CLASSIFICATION</t></is></c>'
                        stream.write(text.encode())
                    stream.write(b'</row>')
                stream.write(b'</sheetData></worksheet>')
        scope['artifacts'][index]['path']=str(path);scope['artifacts'][index]['expected_sha256']=hashlib.sha256(path.read_bytes()).hexdigest();scope['artifacts'][index]['bytes_metadata_only']=path.stat().st_size
        for sheet in scope['artifacts'][index]['worksheets']:
            if sheet['worksheet']==worksheet:sheet['rows']=rows
        scope_path.write_text(json.dumps(scope));monkeypatch.setattr(d,'STATIC_SCOPE_SHA',hashlib.sha256(scope_path.read_bytes()).hexdigest())
        profile=d.worksheet_source_profile(scope,index,worksheet)
        return auth,path,profile
    return build


@pytest.mark.parametrize('index,sheet',[(5,'Actual'),(5,'AOP'),(5,'UEM'),(0,'Sheet1'),(1,'Sheet1'),(2,'Sheet1'),(3,'Sheet1'),(4,'S-Ratings'),(4,'S-Funnel'),(4,'S-KPT'),(4,'S-Serviceability'),(4,'S-MFR'),(4,'S-RDC'),(4,'NPS'),(4,'igcc')])
def test_mapped_profile_complete_equivalence(mapped_profile_fixture,index,sheet):
    _,path,profile=mapped_profile_fixture(index,sheet,35)
    production=d.worksheet_stream_pass(path,sheet,35,lambda:None,profile=profile)
    oracle=independent_worksheet_stream(path,sheet,35,lambda:None,profile=profile)
    result=d.reconcile_profile_passes(profile,production,oracle,independent_profile_metrics)
    assert result['physical_data_rows']==35
    assert len(result['fields'])==profile['columns']
    assert all(sum(f['validated_state_counts'].values())==35 for f in result['fields'])
    text=json.dumps(result)
    assert 'PRIVATE_PERSON_CANARY' not in text and 'PRIVATE_STORE_CANARY' not in text and 'SOURCE_CLASSIFICATION' not in text
    assert d.p.mapped_worksheet_definitions(profile)['records']


def test_mapped_profile_uem_blocks_no_combination(mapped_profile_fixture):
    _,path,profile=mapped_profile_fixture(5,'UEM',1103)
    a=d.worksheet_stream_pass(path,'UEM',1103,lambda:None,profile=profile)
    b=independent_worksheet_stream(path,'UEM',1103,lambda:None,profile=profile)
    result=d.reconcile_profile_passes(profile,a,b,independent_profile_metrics)
    assert [p['rows'] for p in result['partitions']]==[459,3,641]
    assert result['groups']['SALES_UEM_STRUCTURAL']['dispositions']['structural']==3
    assert result['numeric_observation_slots']==1100*len(profile['numeric_indices'])
    assert result['numeric_consumed_slots']==1103*len(profile['numeric_indices'])
    assert all(g['periods']=={} and g['calculations']==[] for g in result['groups'].values())


@pytest.mark.parametrize('fault',['header','period','quality','zero','classification','numeric'])
def test_mapped_profile_faults_and_quality(mapped_profile_fixture,monkeypatch,fault):
    _,path,profile=mapped_profile_fixture(5,'AOP',35,fault if fault not in ('classification','numeric') else None)
    if fault in ('header','period'):
        with pytest.raises(d.limits.Blocked):d.worksheet_stream_pass(path,'AOP',35,lambda:None,profile=profile)
        with pytest.raises(AssertionError):independent_worksheet_stream(path,'AOP',35,lambda:None,profile=profile)
        return
    if fault=='classification':
        profile['fields'][0]['projection_mode']='numeric'
        with pytest.raises(AssertionError):independent_worksheet_stream(path,'AOP',35,lambda:None,profile=profile)
        return
    if fault=='numeric':
        original=p.numeric
        def wrong(cell,**kwargs):
            number,state=original(cell,**kwargs);return (None if number is None else number+1),state
        monkeypatch.setattr(p,'numeric',wrong)
    a=d.worksheet_stream_pass(path,'AOP',35,lambda:None,profile=profile);b=independent_worksheet_stream(path,'AOP',35,lambda:None,profile=profile)
    if fault=='numeric':
        with pytest.raises(d.limits.Blocked):d.reconcile_profile_passes(profile,a,b,independent_profile_metrics)
    else:
        result=d.reconcile_profile_passes(profile,a,b,independent_profile_metrics)
        metric={x['metric']:x for x in result['groups']['SALES_AOP']['calculations']}
        assert metric['Revenue']['state']=='withheld' if fault=='quality' else metric['APC']['state']=='zero_denominator'


def test_mapped_profile_guarded_attempt_synthetic(mapped_profile_fixture):
    auth,_,_=mapped_profile_fixture(5,'AOP',35)
    result=d.mapped_worksheet_attempt(auth,lambda *_:deepcopy(auth),5,'AOP',independent_worksheet_stream,independent_profile_metrics)
    assert result['status']=='COMPLETE_MAPPED_WORKSHEET_INDEPENDENTLY_VERIFIED'
    assert result['coverage']['physical_data_rows']==35


def test_mapped_profile_wide_partition_resource_gate(mapped_profile_fixture):
    _,path,profile=mapped_profile_fixture(0,'Sheet1',1025)
    a=d.worksheet_stream_pass(path,'Sheet1',1025,lambda:None,profile=profile)
    b=independent_worksheet_stream(path,'Sheet1',1025,lambda:None,profile=profile)
    result=d.reconcile_profile_passes(profile,a,b,independent_profile_metrics)
    assert [x['rows'] for x in result['partitions']]==[1024,1]
    assert len(result['fields'])==107
    for job in a['jobs']+b['jobs']+result['jobs']:
        assert job['elapsed_seconds']<45
        assert job['whole_run_accounted_peak_bytes']<64_000_000


@pytest.mark.parametrize('fault',['pin','revocation','oracle','deadline','memory'])
def test_mapped_profile_guarded_failure(mapped_profile_fixture,monkeypatch,fault):
    auth,_,_=mapped_profile_fixture(5,'AOP',35)
    # Mutations below are confined to fixture-owned temporary controls.
    assert d.STATIC_SCOPE.parent==d.ROOT and d.STATIC_APPROVAL.parent==d.ROOT
    assert not d.STATIC_SCOPE.is_relative_to(Path(__file__).resolve().parents[1])
    if fault=='pin':
        scope=json.loads(d.STATIC_SCOPE.read_text());scope['artifacts'][5]['expected_sha256']='0'*64
        d.STATIC_SCOPE.write_text(json.dumps(scope));monkeypatch.setattr(d,'STATIC_SCOPE_SHA',hashlib.sha256(d.STATIC_SCOPE.read_bytes()).hexdigest())
    elif fault=='revocation':d.STATIC_APPROVAL.unlink()
    elif fault in ('deadline','memory'):
        original=d.limits.Budget
        class Limited(original):
            def phase(self,name):
                if name.startswith('production_partition'):
                    if fault=='deadline':self.deadline=0
                    else:self.external=64_000_000
                return super().phase(name)
        monkeypatch.setattr(d.limits,'Budget',Limited)
    def oracle(*args,**kwargs):
        result=independent_worksheet_stream(*args,**kwargs)
        if fault=='oracle':result['partitions'][0]['rows']-=1
        return result
    result=d.mapped_worksheet_attempt(auth,lambda *_:deepcopy(auth),5,'AOP',oracle,independent_profile_metrics)
    assert result['status']=='incomplete' and result['automatic_retries']==0
    assert 'coverage' not in result
    assert 'PRIVATE_PERSON_CANARY' not in json.dumps(result)
    if fault=='deadline':assert result['code']=='OFFLINE_DEADLINE'
    if fault=='memory':assert result['code']=='OFFLINE_INDEX_LIMIT'
    if fault in ('deadline','memory'):
        failed=result['diagnostics']['failed_job']
        assert failed['accounted_peak_bytes']>0 and failed['phases']
        assert failed['elapsed_seconds']>=0


@pytest.mark.parametrize('partition_rows',[1,1024])
def test_profile_aggregate_diagnosis_precision(mapped_profile_fixture,partition_rows):
    _,path,profile=mapped_profile_fixture(5,'Actual',2,'precision')
    a=d.worksheet_stream_pass(path,'Actual',2,lambda:None,profile=profile,partition_rows=partition_rows)
    b=independent_worksheet_stream(path,'Actual',2,lambda:None,profile=profile,partition_rows=partition_rows)
    # Independent exact oracle includes both admitted lexemes, without rounding.
    j=next(j for j,i in enumerate(profile['numeric_indices']) if profile['fields'][i]['field']=='Dine-in Revenue')
    assert sum((part['sums'][j] for part in b['partitions']),Fraction(0))==Fraction('1e30')+Fraction('1e-100')
    with localcontext() as context:
        context.prec=38;legacy=Decimal('1e30')+Decimal('1e-100')
    assert Fraction(legacy)!=Fraction('1e30')+Fraction('1e-100')
    result=d.reconcile_profile_passes(profile,a,b,independent_profile_metrics)
    assert result['physical_data_rows']==2
    assert all(Fraction(part['sums'][j])==expected['sums'][j] for part,expected in zip(a['partitions'],b['partitions']))


@pytest.mark.parametrize('values',[
    ['10000000','1.234567890123456e-16'],['1e30','1e-100','-1e30'],
    ['-1e30','-1e-100','1e30'],['0','-0','0.0000'],['9.99','0.01','-10'],
    ['1e-100']*1025+['1e30','-1e30']])
def test_exact_worksheet_add_matches_independent_rationals(values):
    expected=sum((Fraction(x) for x in values),Fraction(0))
    with localcontext() as context:
        context.prec=6
        result=Decimal(0)
        for value in values:result=d.worksheet_exact_add(result,Decimal(value))
    assert Fraction(result)==expected


def test_oracle_largest_worksheet_row_retention_bound(tmp_path,monkeypatch):
    count=830529;path=tmp_path/'source-scale.bin';ns=d.NS[1:-1]
    with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr('xl/workbook.xml',f'<workbook xmlns="{ns}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Actual" r:id="r1"/></sheets></workbook>')
        z.writestr('xl/_rels/workbook.xml.rels','<Relationships><Relationship Id="r1" Target="/xl/worksheets/sheet1.xml"/></Relationships>')
        with z.open('xl/worksheets/sheet1.xml','w') as stream:
            stream.write(f'<worksheet xmlns="{ns}"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>X</t></is></c></row>'.encode())
            for row in range(2,count+2):stream.write(f'<row r="{row}"><c r="A{row}"><v>1</v></c></row>'.encode())
            stream.write(b'</sheetData></worksheet>')
    profile={'source_id':'synthetic','fields':[{'field':'X','role':'Financial/sales measure','types':'"int"','projection_mode':'numeric'}],
             'numeric_indices':[0],'dated':False,'monthly':False,'require_period_for_calculation':False,'blocks':[(2,count+1,'TEST',False)]}
    original=ET.iterparse;peak=[0]
    def observed(*args,**kwargs):
        parent=None
        for event,node in original(*args,**kwargs):
            if event=='start' and node.tag==d.NS+'sheetData':parent=node
            yield event,node
            if parent is not None:
                peak[0]=max(peak[0],len(parent))
                assert len(parent)<4096 # read-ahead is allowed, row history is not.
    monkeypatch.setattr(ET,'iterparse',observed)
    result=independent_worksheet_stream(path,'Actual',count,lambda:None,profile=profile)
    assert result['physical_data_rows']==count and sum(p['rows'] for p in result['partitions'])==count
    assert sum((p['sums'][0] for p in result['partitions']),Fraction(0))==count
    assert len(result['partitions'])==812 and peak[0]<4096
    assert all(j['elapsed_seconds']<45 and j['whole_run_accounted_peak_bytes']<64_000_000 for j in result['jobs'])


def _nps_replace_dates(path,changes):
    # Synthetic fixture only. Original approved source is never mutated.
    assert path.suffix=='.bin' and 'pytest-' in str(path)
    with zipfile.ZipFile(path) as z:members={name:z.read(name) for name in z.namelist()}
    root=ET.fromstring(members['xl/worksheets/sheet1.xml']);ns=d.NS
    for row in root.iter(ns+'row'):
        ordinal=int(row.attrib['r'])
        if ordinal not in changes:continue
        old=next(c for c in row if c.attrib['r']=='AD'+str(ordinal));row.remove(old)
        replacement=changes[ordinal]
        if replacement is not None:row.append(ET.fromstring(f'<c xmlns="{ns[1:-1]}" r="AD{ordinal}" {replacement}</c>'))
    members['xl/worksheets/sheet1.xml']=ET.tostring(root)
    with zipfile.ZipFile(path,'w',compression=zipfile.ZIP_DEFLATED) as z:
        for name,value in members.items():z.writestr(name,value)


@pytest.mark.parametrize('raw,day,encoding',[
    ('45901.5','2025-09-01','numeric_fractional'),('45901.000000001','2025-09-01','numeric_fractional'),
    ('45901.999999999999','2025-09-01','numeric_fractional'),('46040.999999','2026-01-18','numeric_fractional'),
    ('45901.0','2025-09-01','numeric_integral'),('4.5901e4','2025-09-01','numeric_integral'),
])
def test_nps_timestamp_exact_calendar_component(raw,day,encoding):
    profile={'period_bounds':['2025-09-01','2026-01-18']};info=('observed',raw,None,None)
    assert d.nps_calendar_component(info,profile)==oracle_nps_calendar(info,profile)==(day,'observed',encoding)
    assert info[1]==raw # Native fractional timestamp is preserved, never rounded.


@pytest.mark.parametrize('raw',['60.999','100001','-1','NaN','1e999999','45900.99','46041.000001','45901.'+'1'*31])
def test_nps_timestamp_invalid_bounds_and_precision(raw):
    profile={'period_bounds':['2025-09-01','2026-01-18']};info=('observed',raw,None,None)
    with pytest.raises(Exception):d.nps_calendar_component(info,profile)
    with pytest.raises(Exception):oracle_nps_calendar(info,profile)


@pytest.mark.parametrize('info,expected',[
    (('missing',None,None,None),'missing'),(('null',None,None,None),'null'),
    (('unsupported',None,None,'01/02/2025'),'ambiguous'),(('unsupported',None,None,'2025-09-01'),'unsupported'),
    (('unsupported',None,None,'2025-02-30'),'malformed'),(('unsupported',None,None,'PRIVATE_DATE_CANARY'),'malformed'),
    (('unsupported','1',None,None),'unsupported'),(('formula','45901.5','A1',None),'formula'),(('error','#VALUE!',None,None),'error'),
])
def test_nps_timestamp_missing_malformed_and_mixed_types(info,expected):
    profile={'period_bounds':['2025-09-01','2026-01-18']}
    a=d.nps_calendar_component(info,profile);b=oracle_nps_calendar(info,profile)
    assert a==b and a[0] is None and a[2]==expected


def test_nps_full_partition_boundary_duplicates_privacy_and_oracle(mapped_profile_fixture,monkeypatch):
    _,path,profile=mapped_profile_fixture(4,'NPS',1025)
    changes={2:'><v>45901.5</v>',3:'><v>45901.5</v>',1025:'><v>46040.999999</v>',1026:'><v>46040.999999</v>',
             4:'/>',5:None,6:'t="inlineStr"><is><t>01/02/2025</t></is>',7:'t="inlineStr"><is><t>PRIVATE_DATE_CANARY</t></is>',
             8:'t="inlineStr"><is><t>2025-09-01</t></is>',9:'><f>A1</f><v>45901.5</v>',10:'t="e"><v>#VALUE!</v>',11:'t="b"><v>1</v>'}
    # Empty element fixture uses an explicit paired tag for consistent XML.
    changes[4]='>'
    _nps_replace_dates(path,changes)
    a=d.worksheet_stream_pass(path,'NPS',1025,lambda:None,profile=profile)
    b=independent_worksheet_stream(path,'NPS',1025,lambda:None,profile=profile)
    result=d.reconcile_profile_passes(profile,a,b,independent_profile_metrics)
    assert [x['rows'] for x in result['partitions']]==[1024,1]
    enc=Counter()
    for part in result['partitions']:enc.update(part['date_encoding_counts'])
    assert enc['numeric_fractional']==4 and enc['null']==enc['missing']==enc['ambiguous']==enc['malformed']==1
    assert sum(enc.values())==1025
    assert 'PRIVATE_DATE_CANARY' not in json.dumps(result) and 'PRIVATE_PERSON_CANARY' not in json.dumps(result)
    for job in a['jobs']+b['jobs']+result['jobs']:
        assert job['elapsed_seconds']<45 and job['whole_run_accounted_peak_bytes']<64_000_000
    b['partitions'][0]['date_encoding_counts']['numeric_fractional']-=1
    with pytest.raises(d.limits.Blocked) as failure:d.reconcile_profile_passes(profile,a,b,independent_profile_metrics)
    assert failure.value.code=='NPS_DATE_ENCODING_ORACLE_DISAGREEMENT'


def test_nps_guarded_receipt_hides_calendar_values(mapped_profile_fixture):
    auth,path,profile=mapped_profile_fixture(4,'NPS',35)
    report=d.mapped_worksheet_attempt(auth,lambda *_:deepcopy(auth),4,'NPS',independent_worksheet_stream,independent_profile_metrics)
    assert report['status']=='COMPLETE_MAPPED_WORKSHEET_INDEPENDENTLY_VERIFIED'
    for summary in list(report['coverage']['groups'].values())+report['coverage']['partitions']:
        assert 'periods' not in summary
        assert summary['rows_with_validated_calendar_component']==35
        assert len(summary['period_distribution_sha256'])==64
    assert 'PRIVATE_PERSON_CANARY' not in json.dumps(report)
