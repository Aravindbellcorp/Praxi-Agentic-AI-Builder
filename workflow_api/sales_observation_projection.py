"""Private source-bound Sales observations using existing ontology/query primitives.

No I/O, storage or integration. Financial values are private validation results;
serialize only numeric diagnostics/hashes through the offline validation receipt.
"""
from copy import deepcopy
from decimal import Decimal, InvalidOperation, localcontext
from datetime import date
import re
from . import procurement_reference_preview as authority
from .data_relationships import fingerprint
from .data_query_engine import expression, calculate
from .ontology_model import validate_record

VERSION='subway.sales-actual.observation.v1'
SOURCE_SHA='5944be59f2a0660c6e81da3bbeae9d42e2d795af1ab12206d0a7a045eea95adc'
MAPPING_SHA=authority.MAPPING_SHA256
BINDING='workbook:sales_master.xlsx::Actual'
SCENARIO='SALES_ACTUAL'
FIRST_ROW=2
ROW_COUNT=12
MEASURES=('Revenue','Traffic','Store Days','ADS','ADT','APC')
FIELDS={'Month': 'FIELD:b260ae268389538d', 'ADS': 'FIELD:dcca6b4070155bff', 'ADT': 'FIELD:a59b5a528ab37ca8', 'APC': 'FIELD:7ec2ffc5937f0ad6', 'Store Days': 'FIELD:56c75866c2bca8e5', 'Traffic': 'FIELD:18fc1c91c4db138a', 'Revenue': 'FIELD:18927972070019c9'}
FORMULAS={'ADS': {'formula_id': 'pl:F1475', 'formula_version_sha256': 'd350ccee6202a3eacd53758097f49f6abb5450ca3d98a77db2db55a4a557c3d0', 'evidence_ids': ['E952bc65aabb6'], 'output_unit': 'report_label_INR_per_source_store_day', 'policy_status': 'unapproved_or_definition_pending', 'expression': 'lambda df: df["Revenue"].sum() / df["Store Days"].sum() if df["Store Days"].sum() else 0', 'bound_sources': ['workbook:sales_master.xlsx::Actual', 'workbook:sales_master.xlsx::AOP']}, 'ADT': {'formula_id': 'pl:F1493', 'formula_version_sha256': '9c92412afbd10a9c1c5e6fa69a87a72e24e52d74f4c6025e6bf57ba731c92811', 'evidence_ids': ['E645cfe9fc3b3'], 'output_unit': 'source_traffic_per_store_day', 'policy_status': 'unapproved_or_definition_pending', 'expression': 'lambda df: df["Traffic"].sum() / df["Store Days"].sum() if df["Store Days"].sum() else 0', 'bound_sources': ['workbook:sales_master.xlsx::Actual', 'workbook:sales_master.xlsx::AOP']}, 'APC': {'formula_id': 'pl:F1511', 'formula_version_sha256': 'acb78b9619331780cffeb622888e910a7075d4b521e2250fc7d121c2855fafb8', 'evidence_ids': ['Ed07e86600b14'], 'output_unit': 'report_label_INR_per_source_traffic', 'policy_status': 'unapproved_or_definition_pending', 'expression': 'lambda df: (df["Revenue"].sum() / df["Store Days"].sum()) / (df["Traffic"].sum() / df["Store Days"].sum()) if df["Store Days"].sum() and df["Traffic"].sum() else 0', 'bound_sources': ['workbook:sales_master.xlsx::Actual', 'workbook:sales_master.xlsx::AOP']}}
SOURCE={'customer_id':'subway','workspace_id':'client-subway','owner_id':'subway-client',
 'connection_id':'offline-sales-workbook','source_instance_id':'sales_master.xlsx',
 'snapshot_id':'sha256:'+SOURCE_SHA,'snapshot_sha256':SOURCE_SHA,'binding_id':BINDING,
 'schema_version':'sales-actual-seven-fields-v1','transform_version':VERSION,'scenario_id':SCENARIO}


AOP_VERSION='subway.sales-aop.observation.v1'
AOP_FIELDS={'Month':'FIELD:e597dc87a51958ca','Revenue':'FIELD:5849e23518059aae',
 'Traffic':'FIELD:c7937b42ede9401e','Store Days':'FIELD:12f8cf43af8033f4',
 'ADS':'FIELD:399ca40f0802a15d','ADT':'FIELD:8c1c2b92e7b8152c','APC':'FIELD:f243863f769366ad'}
AOP_SOURCE={**SOURCE,'binding_id':'workbook:sales_master.xlsx::AOP',
 'schema_version':'sales-aop-seven-fields-v1','transform_version':AOP_VERSION,
 'scenario_id':'SALES_AOP','scenario_kind':'plan'}

COVERAGE_VERSION='subway.sales-coverage.v1'
REPORTING_FORMULAS={'Store Days': {'formula_id': 'pl:F1547', 'formula_version_sha256': 'af95c123fc9946a6eac6b1bcf4f1ad859ee2c32f327b08dc796069628ace2caa', 'evidence_ids': ['E1c02e14716d3'], 'output_unit': 'source_store_days', 'policy_status': 'unapproved_or_definition_pending', 'expression': 'lambda df: df["Store Days"].sum()', 'bound_sources': ['workbook:sales_master.xlsx::Actual', 'workbook:sales_master.xlsx::AOP']}, 'Revenue': {'formula_id': 'pl:F1549', 'formula_version_sha256': 'fe166dee11690d14f3a255c85d11aca487f49782758c0164afa81bae71f39445', 'evidence_ids': ['E624215fb5da8'], 'output_unit': 'report_label_INR', 'policy_status': 'unapproved_or_definition_pending', 'expression': 'lambda df: df["Revenue"].sum()', 'bound_sources': ['workbook:sales_master.xlsx::Actual', 'workbook:sales_master.xlsx::AOP']}, 'Traffic': {'formula_id': 'pl:F1555', 'formula_version_sha256': 'd42b1a027769a08833b15face646e2b1fade543762839638d9a4e42f2c860942', 'evidence_ids': ['E72b9dcc4862d'], 'output_unit': 'source_traffic_count', 'policy_status': 'unapproved_or_definition_pending', 'expression': 'lambda df: df["Traffic"].sum()', 'bound_sources': ['workbook:sales_master.xlsx::Actual', 'workbook:sales_master.xlsx::AOP']}}
UEM_FIELDS={'Month': 'FIELD:a4a1e4304a0cf56c', 'ADS': 'FIELD:8d62fe55c03f9333', 'ADT': 'FIELD:542a58b71a2b2d45', 'APC': 'FIELD:66ee16ff15153a53', 'Store Days': 'FIELD:0c28f14cd53eb1f3', 'Traffic': 'FIELD:ee80069baacc464d', 'Revenue': 'FIELD:daa020ddd5972fe4'}


def profile(scenario=SCENARIO):
    # Closed local profiles, never caller-supplied manifests or mutable globals.
    if scenario==SCENARIO:
        return {'source':deepcopy(SOURCE),'fields':dict(FIELDS),'version':VERSION,
                'worksheet':'Actual','expected_rows':30575}
    if scenario=='SALES_AOP':
        return {'source':deepcopy(AOP_SOURCE),'fields':dict(AOP_FIELDS),'version':AOP_VERSION,
                'worksheet':'AOP','expected_rows':17082}
    if scenario in ('SALES_UEM_BEFORE_SUBTOTAL','SALES_UEM_AFTER_SUBTOTAL'):
        block='before_subtotal' if scenario.endswith('BEFORE_SUBTOTAL') else 'after_subtotal'
        source={**SOURCE,'binding_id':'workbook:sales_master.xlsx::UEM','schema_version':'sales-uem-seven-fields-v1',
          'transform_version':'subway.sales-uem.observation.v1','scenario_id':scenario,'scenario_kind':'undated_benchmark_block',
          'block_id':'partition:sales_uem:'+block,'period_status':'undated','benchmark_version':'unresolved'}
        return {'source':source,'fields':dict(UEM_FIELDS),'version':'subway.sales-uem.observation.v1','worksheet':'UEM','expected_rows':1103}
    fail('SALES_SCENARIO_UNSUPPORTED')


def fail(code='SALES_OBSERVATION_INVALID',status=422):
    authority._fail(code,status)


def authorize(auth,resolve,owned,scenario=SCENARIO):
    SOURCE=profile(scenario)['source']
    current=authority._authority(auth,resolve)
    if current['subject']!={'workspace_id':SOURCE['workspace_id'],'subject_id':SOURCE['owner_id']}:
        fail('DATA_SOURCE_NOT_FOUND',404)
    authority._source_access(current,owned,SOURCE)
    return current


def definitions(metadata,scenario=SCENARIO):
    config=profile(scenario);VERSION=config['version'];FIELDS=config['fields'];BINDING=config['source']['binding_id']
    expected={} if config['worksheet']=='UEM' else FORMULAS
    if metadata!=expected:fail('SALES_DEFINITION_STALE',409)
    worksheet=config['worksheet'];concept='Sales'+worksheet+'WorksheetObservation'
    records=[{'id':concept,'kind':'concept','layer':'domain','domain':'Sales','label':concept,
       'definition':('Source-specific undated benchmark block row; applicability unresolved.' if worksheet=='UEM' else 'Source-specific monthly worksheet row; no canonical store or PL identity.'),
       'dependencies':[],'source_refs':[BINDING],'evidence_class':'observed_fact','properties':{}}]
    for field in MEASURES:
        records.append({'id':FIELDS[field],'kind':'attribute','layer':'domain','domain':'Sales','label':field,
         'definition':'Direct Sales '+worksheet+' source attribute, not a canonical business metric.',
         'dependencies':[concept],'source_refs':[FIELDS[field]],'evidence_class':'observed_fact',
         'properties':{'source':concept,'datatype':'number'}})
    for record in records:validate_record(record)
    return {'version':VERSION,'records':records,'revision':fingerprint(records),'formula_lineage':deepcopy(expected)}


def record_identity(row,scenario=SCENARIO):
    config=profile(scenario)
    return fingerprint({'identity_version':'worksheet-row-v1','source':config['source'],'worksheet':config['worksheet'],'excel_row':row})


def numeric(cell,allow_null=False):
    if type(cell) is not dict or set(cell)!={'state','value'} or cell['state'] not in ({'observed','missing','invalid','null'} if allow_null else {'observed','missing','invalid'}):fail()
    state=cell['state'];raw=cell['value']
    if state!='observed':
        if raw is not None:fail()
        return None,state
    if type(raw) is not str or len(raw)>160 or not re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?',raw):return None,'invalid'
    try:value=Decimal(raw)
    except InvalidOperation:return None,'invalid'
    if not value.is_finite() or len(value.as_tuple().digits)>30 or abs(value)>Decimal('1e30') or abs(value.as_tuple().exponent)>100:return None,'invalid'
    return value,'observed'


def preview(auth,resolve,owned,rows,metadata,*,scenario=SCENARIO,partition=None):
    config=profile(scenario);SOURCE=config['source'];FIELDS=config['fields'];VERSION=config['version'];BINDING=SOURCE['binding_id'];SCENARIO=SOURCE['scenario_id']
    current=authorize(auth,resolve,owned,scenario);catalog=definitions(metadata,scenario)
    if type(rows) is not list or (len(rows)!=ROW_COUNT if partition is None else not 1<=len(rows)<=ROW_COUNT):fail('DATA_QUERY_LIMIT')
    uem=config['worksheet']=='UEM'
    if uem and partition is None:fail('SALES_PARTITION_REQUIRED')
    if partition is not None and partition!=partition_manifest(scenario,rows):fail('SALES_PARTITION_INVALID')
    original=fingerprint(rows);observations=[];totals={k:Decimal(0) for k in ('Revenue','Traffic','Store Days')};states={k:[] for k in totals}
    references=[];periods=[]
    for offset,row in enumerate(rows):
        position=FIRST_ROW+offset if partition is None else partition['rows'][offset]
        if type(row) is not dict or set(row)!=({'excel_row','month','month_state',*MEASURES} if uem else {'excel_row','month',*MEASURES}) or type(row['excel_row']) is not int or row['excel_row']!=position:fail('SALES_IDENTITY_INVALID')
        period=row['month']
        if uem and (period is not None or row['month_state'] not in ('missing','null')):fail('SALES_UEM_PERIOD_INVALID')
        if period is not None:
            try:
                if type(period) is not str or date.fromisoformat(period).isoformat()!=period or not period.endswith('-01'):fail('SALES_PERIOD_INVALID')
            except (ValueError,TypeError):fail('SALES_PERIOD_INVALID')
        if scenario=='SALES_AOP' and period is not None and not '2025-04-01'<=period<='2026-03-01':fail('SALES_PERIOD_INVALID')
        periods.append(period);ref=record_identity(position,scenario);references.append(ref)
        for field in MEASURES:
            value,state=numeric(row[field],allow_null=scenario=='SALES_AOP' or partition is not None)
            if field in totals:
                states[field].append(state)
                if value is not None:
                    with localcontext() as ctx:ctx.prec=38;totals[field]+=value
            observations.append({'record_ref':ref,'metric_definition_ref':{'id':FIELDS[field],'version':VERSION,'sha256':fingerprint({'source':BINDING,'field':field})},
              'value':{'type':'decimal','value':None if value is None else format(value,'f'),'value_state':state,'unit_state':'source_assumed','unit':'source_specific_'+field,'currency':None},
              'scenario_id':SCENARIO,'period':period,'physical_grain':'worksheet_row','source_native_type':'xlsx_number',
              'evidence':{'artifact_sha256':SOURCE_SHA,'worksheet':config['worksheet'],'excel_row':position,'field_id':FIELDS[field]},
              'native_value_sha256':fingerprint(row[field])})
            if uem:observations[-1]['period_state']=row['month_state']
    population=fingerprint(references);results=[]
    values={'revenue':totals['Revenue'],'traffic':totals['Traffic'],'days':totals['Store Days']}
    for metric,expr,required in ([] if uem else [('ADS','revenue / days',('Revenue','Store Days')),('ADT','traffic / days',('Traffic','Store Days')),('APC','(revenue / days) / (traffic / days)',('Revenue','Traffic','Store Days'))]):
        if any(state!='observed' for field in required for state in states[field]):value=None;state='withheld'
        elif not totals['Store Days'] or metric=='APC' and not totals['Traffic']:value=None;state='zero_denominator'
        else:
            node,_=expression(expr,set(values));value=calculate(node,values);state='calculated'
        results.append({'metric':metric,'definition_ref':deepcopy(FORMULAS[metric]),'value':None if value is None else format(value,'f'),'value_state':state,
          'unit_state':'source_assumed','currency':None,'scenario_id':SCENARIO,'output_phase':'filtered_base_dataframe_reduction',
          'population':{'numerator_manifest':population,'denominator_manifest':population,'rows':len(rows),'source_binding':BINDING},
          'source_guard_returns_zero':True,'adapter_guard_policy':'explicit_zero_denominator_not_business_zero',
          'precision':'existing_query_engine_decimal_38','business_policy_approved':False})
    if partition is not None and not uem:
        for metric,field in (('Store Days','Store Days'),('Revenue','Revenue'),('Traffic','Traffic')):
            valid=all(state=='observed' for state in states[field]);total=totals[field] if valid else None
            results.append({'metric':metric,'definition_ref':deepcopy(REPORTING_FORMULAS[metric]),
              'value':None if total is None else format(total,'f'),'value_state':'calculated' if valid else 'withheld',
              'scenario_id':SCENARIO,'population':{'numerator_manifest':population,'denominator_manifest':population,'rows':len(rows),'source_binding':BINDING},
              'unit_state':'source_assumed','currency':None,'precision':'existing_query_engine_decimal_38','business_policy_approved':False,
              'calculation_version':COVERAGE_VERSION,'output_phase':'filtered_base_dataframe_reduction'})
    authorize(current,resolve,owned,scenario)
    if fingerprint(rows)!=original:fail('SALES_INPUT_CHANGED',409)
    out={'version':VERSION,'source':deepcopy(SOURCE),'observations':observations,'results':results,'ontology_revision':catalog['revision'],
      'coverage':{'scope_status':'incomplete','requested_scope':'physical_rows_2_through_13','physical_rows':len(rows),'observation_count':len(observations),
       'source_expected_rows_from_evidence':config['expected_rows'],'full_source_scanned':False,'population_manifest':population,'periods':sorted({p for p in periods if p is not None}),
       'unknown_period_rows':sum(p is None for p in periods),'duplicate_policy':'retain_every_physical_row','store_resolution':'unresolved','limitations':['No global/source/store-month complete aggregate.','No PL/AOP/UEM/channel or canonical-store equivalence.','Stored ADS/ADT/APC remain raw observations, not ratio-of-sums results.']}}
    if partition is not None:
        out['coverage'].update({'requested_scope':'deterministic_source_partition','partition':deepcopy(partition),'coverage_version':COVERAGE_VERSION})
        if uem:out['coverage'].update({'period_status':'undated','block_id':SOURCE['block_id'],'calculated_metrics_supported':False})
    if authority._json_size(out)>256*1024:fail('DATA_QUERY_LIMIT')
    return out



def partition_manifest(scenario,rows):
    config=profile(scenario);uem=config['worksheet']=='UEM'
    if type(rows) is not list or not 1<=len(rows)<=ROW_COUNT:fail('SALES_PARTITION_INVALID')
    positions=[];periods=[]
    for row in rows:
        if type(row) is not dict or type(row.get('excel_row')) is not int or 'month' not in row:fail('SALES_PARTITION_INVALID')
        if row['month'] is not None and (type(row['month']) is not str or len(row['month'])!=10):fail('SALES_PERIOD_INVALID')
        positions.append(row['excel_row']);periods.append(row['month'])
    if positions!=sorted(set(positions)) or len(set(periods))!=1:fail('SALES_PARTITION_INVALID')
    lower,upper=(2,25) if scenario=='SALES_UEM_BEFORE_SUBTOTAL' else (464,487) if scenario=='SALES_UEM_AFTER_SUBTOTAL' else (2,513)
    if not all(lower<=x<=upper for x in positions):fail('SALES_PARTITION_INVALID')
    if uem and periods[0] is not None:fail('SALES_UEM_PERIOD_INVALID')
    core={'version':COVERAGE_VERSION,'scenario':scenario,'rows':positions,'period':periods[0],
          'snapshot_sha256':SOURCE_SHA,'source_binding':config['source']['binding_id'],'block_id':config['source'].get('block_id')}
    return {**core,'id':fingerprint(core)}


def mapped_worksheet_definitions(profile):
    """Existing ontology primitives for source-qualified static worksheet fields.

    Pure metadata only. No artifact authority, source registration, KPI approval
    or identity bridge is conferred. Private/unresolved fields stay in the ledger.
    """
    if profile.get('version')!='subway.static-worksheet.profiles.v3':fail('SALES_DEFINITION_STALE',409)
    source=profile['source_id'];concept='WorksheetObservation_'+fingerprint(source)[:20]
    domain='Sales' if 'sales_master' in source else None if 'ops_master' in source else 'Finance'
    layer='organization' if domain is None else 'domain'
    records=[{'id':concept,'kind':'concept','layer':layer,'domain':domain,'label':'Source-qualified worksheet observation',
              'definition':'Original snapshot/worksheet/Excel-row grain; business identities and canonical KPI policies unresolved.',
              'dependencies':[],'source_refs':[source],'evidence_class':'observed_fact','properties':{}}]
    for field in profile['fields']:
        mode=field['projection_mode']
        if mode not in ('numeric','attribute','period','identity'):continue
        dtype='number' if mode=='numeric' else 'date' if mode=='period' and profile['dated'] else 'integer' if field.get('types')=='"int"' else 'string' if field.get('types')=='"str"' else 'unknown'
        records.append({'id':field['field_id'],'kind':'attribute','layer':layer,'domain':domain,'label':field['field'][:160],
                        'definition':'Original source attribute; source-local identity/classification, units and business policy remain evidence-scoped.',
                        'dependencies':[concept],'source_refs':[field['field_id']],'evidence_class':'observed_fact',
                        'properties':{'source':concept,'datatype':dtype}})
    for record in records:validate_record(record)
    return {'version':profile['version'],'revision':fingerprint(records),'records':records,'mapping_sha256':MAPPING_SHA,
            'policy':'observed source attributes only; no canonical KPI, crosswalk, join or runtime grant'}
