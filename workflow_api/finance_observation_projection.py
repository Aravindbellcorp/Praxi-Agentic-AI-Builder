"""Thin private P&L adapter: existing ontology, Sales numeric/auth and query primitives.
No storage, source I/O, canonical stores, finance-generation joins or integration.
"""
from copy import deepcopy
from datetime import date
from decimal import Decimal, localcontext
from . import sales_observation_projection as sales
from .data_query_engine import expression, calculate
from .ontology_model import validate_record

VERSION='subway.finance-observation.v1'
MEASURES=(*sales.MEASURES,'COGS')
PROFILES={'PL_ACTUAL': {'workbook': 'actual_master.xlsx', 'sha256': '00a7b90ef47150fa283332908af3165505778b3620747cf631bf3737f784a6ce', 'period_range': ('2022-06-01', '2026-10-01'), 'source_rows': 19938, 'fields': {'Store Code': 'FIELD:6b6605ac9738925c', 'Month': 'FIELD:dff6919932f74ba1', 'ADS': 'FIELD:bb393d6bc1a4e8f6', 'ADT': 'FIELD:7b912ff457768237', 'APC': 'FIELD:2372e8e9a0e6d05a', 'Store Days': 'FIELD:672a14879a6ac834', 'Traffic': 'FIELD:e92fa2f27868904a', 'Revenue': 'FIELD:51dae6ea45cc5bd4', 'COGS': 'FIELD:6eda4cb4cb2d1030', 'FY': 'FIELD:4a91ea5fd4a57094'}}, 'PL_AOP': {'workbook': 'aop_master.xlsx', 'sha256': '24d21b3f9fc7a5b18da55496fc9a55febe17a3b0b20772220c5457d6f33b3028', 'period_range': ('2026-04-01', '2027-03-01'), 'source_rows': 9284, 'fields': {'Store Code': 'FIELD:886609bd9797bdaa', 'Month': 'FIELD:85c453a6d5edb567', 'ADS': 'FIELD:e930d3c8866d1641', 'ADT': 'FIELD:589532ae77abc9c6', 'APC': 'FIELD:6c33063728d60ae8', 'Store Days': 'FIELD:5c33adf8c44687db', 'Traffic': 'FIELD:849c46658a99afb0', 'Revenue': 'FIELD:e6523379517f3708', 'COGS': 'FIELD:59453dad00fc4c7f', 'FY': 'FIELD:cb48646ac2d4b208'}}}
FORMULAS={'ADS': {'formula_id': 'pl:F0087', 'formula_version_sha256': 'd65a53a9732c6c897cceed08c08c26b4521002b35328e542edf0d52e2d6a56b1', 'expression': 'lambda r: r.get("Revenue", 0)/r.get("Store Days", 0) if r.get("Store Days", 0) else 0', 'calculation_phase': 'aggregated_signed_base_to_intermediate', 'bound_sources': ['workbook:actual_master.xlsx::Sheet1', 'workbook:aop_master.xlsx::Sheet1', 'workbook:uem_master.xlsx::Sheet1'], 'output_unit': 'report_assumed_currency_per_source_store_day', 'evidence_ids': ['E66b8b27902cb'], 'policy_status': 'unapproved_or_definition_pending'}, 'ADT': {'formula_id': 'pl:F0093', 'formula_version_sha256': '0f8761bd5cd99eb4264cab0098912a7692c6cebeba2169715ad056ffce296dd2', 'expression': 'lambda r: r.get("Traffic", 0)/r.get("Store Days", 0) if r.get("Store Days", 0) else 0', 'calculation_phase': 'aggregated_signed_base_to_intermediate', 'bound_sources': ['workbook:actual_master.xlsx::Sheet1', 'workbook:aop_master.xlsx::Sheet1', 'workbook:uem_master.xlsx::Sheet1'], 'output_unit': 'source_traffic_per_store_day', 'evidence_ids': ['E0409d3b48c24'], 'policy_status': 'unapproved_or_definition_pending'}, 'APC': {'formula_id': 'pl:F0099', 'formula_version_sha256': '90f7f9ce83efbf1b1f58a571cbb864eb06b6db3e0fa157feb26d4456442aa5fd', 'expression': 'lambda r: (r.get("Revenue", 0)/r.get("Store Days", 0))/(r.get("Traffic", 0)/r.get("Store Days", 0)) if r.get("Store Days", 0) and r.get("Traffic", 0) else 0', 'calculation_phase': 'aggregated_signed_base_to_intermediate', 'bound_sources': ['workbook:actual_master.xlsx::Sheet1', 'workbook:aop_master.xlsx::Sheet1', 'workbook:uem_master.xlsx::Sheet1'], 'output_unit': 'report_assumed_currency_per_source_traffic', 'evidence_ids': ['E067416a7b488'], 'policy_status': 'unapproved_or_definition_pending'}}
BASE_RULE={'rule_id': 'PL_BASE_SIGNS', 'definition': 'Sum numeric configured base columns, multiply configured sums by -1. Derived configured negative metrics can flip again; errors in derived helper become0.', 'input_bindings': ['workbook:actual_master.xlsx::Sheet1', 'workbook:aop_master.xlsx::Sheet1', 'workbook:uem_master.xlsx::Sheet1'], 'output_concept': 'rule_output:PL_BASE_SIGNS', 'output_unit': 'source report sign convention', 'evidence_ids': ['E4d98cc5f8741'], 'limitations': 'Not universal -abs. Original signed values and missing/error quality state must remain visible.', 'finding_ids': ['V12'], 'status': 'observed_code_behavior_not_policy_approval'}
fingerprint=sales.fingerprint


def fail(code='FINANCE_PROJECTION_INVALID',status=422):sales.authority._fail(code,status)


def source(scenario):
    if scenario not in PROFILES:fail('FINANCE_SCENARIO_UNSUPPORTED')
    cfg=PROFILES[scenario]
    return {'customer_id':'subway','workspace_id':'client-subway','owner_id':'subway-client',
      'connection_id':'offline-pl-workbooks','source_instance_id':cfg['workbook'],'snapshot_id':'sha256:'+cfg['sha256'],
      'snapshot_sha256':cfg['sha256'],'binding_id':'workbook:'+cfg['workbook']+'::Sheet1','worksheet':'Sheet1',
      'schema_version':'pl-ten-fields-v1','transform_version':VERSION,'scenario_id':scenario,
      'scenario_kind':'actual' if scenario=='PL_ACTUAL' else 'plan','identity_version':'worksheet-row-v1'}


def authorize(auth,resolve,owned,scenario):
    manifest=source(scenario);current=sales.authority._authority(auth,resolve)
    if current['subject']!={'workspace_id':manifest['workspace_id'],'subject_id':manifest['owner_id']}:fail('DATA_SOURCE_NOT_FOUND',404)
    sales.authority._source_access(current,owned,manifest);return current


def identity(scenario,row):
    return fingerprint({'identity_version':'worksheet-row-v1','source':source(scenario),'worksheet':'Sheet1','excel_row':row})


def definitions(scenario):
    manifest=source(scenario);concept='FinancialWorksheetObservation'
    records=[{'id':concept,'kind':'concept','layer':'domain','domain':'Finance','label':concept,
      'definition':'Source-specific P&L worksheet observation; no canonical store or KPI policy.',
      'dependencies':[],'source_refs':[manifest['binding_id']],'evidence_class':'observed_fact','properties':{}}]
    for field in MEASURES:
        records.append({'id':PROFILES[scenario]['fields'][field],'kind':'attribute','layer':'domain','domain':'Finance',
          'label':field,'definition':'Original P&L source measure; unit semantics not approved.',
          'dependencies':[concept],'source_refs':[PROFILES[scenario]['fields'][field]],'evidence_class':'observed_fact',
          'properties':{'source':concept,'datatype':'number'}})
    for record in records:validate_record(record)
    return {'version':VERSION,'records':records,'revision':fingerprint(records)}


def partition(scenario,rows):
    source(scenario)
    if type(rows) is not list or not 1<=len(rows)<=12:fail('DATA_QUERY_LIMIT')
    for row in rows:
        if type(row) is not dict or set(row)!={'excel_row','month','fy','store',*MEASURES}:fail()
        if type(row['excel_row']) is not int or not 2<=row['excel_row']<=513:fail('FINANCE_IDENTITY_INVALID')
        if type(row['month']) is not str:fail('FINANCE_PERIOD_INVALID')
        try:month=date.fromisoformat(row['month'])
        except ValueError:fail('FINANCE_PERIOD_INVALID')
        lo,hi=PROFILES[scenario]['period_range']
        if month.isoformat()!=row['month'] or month.day!=1 or not lo<=row['month']<=hi:fail('FINANCE_PERIOD_INVALID')
        value,state=sales.numeric(row['fy'],allow_null=True)
        if state=='invalid' or value is not None and value!=value.to_integral_value():fail('FINANCE_FISCAL_SCHEMA')
        if type(row['store']) is not str or not row['store'] or len(row['store'])>16000:fail('FINANCE_STORE_SCHEMA')
    positions=[r['excel_row'] for r in rows]
    if positions!=sorted(set(positions)):fail('FINANCE_IDENTITY_INVALID')
    if len({(r['month'],fingerprint(r['fy'])) for r in rows})!=1:fail('FINANCE_POPULATION_INVALID')
    core={'version':VERSION,'scenario':scenario,'snapshot_sha256':PROFILES[scenario]['sha256'],
      'rows':positions,'source_month':rows[0]['month'],'raw_source_fy':deepcopy(rows[0]['fy'])}
    return {**core,'id':fingerprint(core)}


def preview(auth,resolve,owned,scenario,rows):
    current=authorize(auth,resolve,owned,scenario);manifest=partition(scenario,rows);catalog=definitions(scenario)
    original=fingerprint(rows);records=[];observations=[];refs=[];totals={f:Decimal(0) for f in ('Revenue','Traffic','Store Days','COGS')};quality={f:[] for f in totals}
    for row in rows:
        ref=identity(scenario,row['excel_row']);refs.append(ref)
        records.append({'record_ref':ref,'physical_grain':'raw_worksheet_row','source_store_key':{'type':'string','value':row['store']},
          'canonical_store_id':None,'source_month':row['month'],'raw_source_fy':deepcopy(row['fy']),
          'provenance':{'artifact_sha256':PROFILES[scenario]['sha256'],'worksheet':'Sheet1','excel_row':row['excel_row']}})
        for field in MEASURES:
            value,state=sales.numeric(row[field],allow_null=True)
            if field in totals:
                quality[field].append(state)
                if value is not None:
                    with localcontext() as ctx:ctx.prec=38;totals[field]+=value
            observations.append({'record_ref':ref,'field_id':PROFILES[scenario]['fields'][field],'definition_version':VERSION,
              'source_binding':source(scenario)['binding_id'],'scenario_id':scenario,'field':field,
              'value':None if value is None else format(value,'f'),'value_state':state,'source_native_type':'xlsx_number',
              'unit_state':'source_assumed_or_unconfirmed','currency':None,'evidence_class':'observed_source_attribute',
              'native_value_sha256':fingerprint(row[field])})
    population=fingerprint(refs);results=[];signed={}
    def scope():return {'numerator_manifest':population,'denominator_manifest':population,'rows':manifest['rows'],'source':source(scenario)}
    for field in totals:
        valid=all(s=='observed' for s in quality[field]);raw=totals[field] if valid else None
        signed[field]=(-raw if field=='COGS' else raw) if raw is not None else None
        # Existing scalar evaluator enforces its numeric extent on reporting output.
        if raw is not None:
            node,_=expression('base',{'base'});raw=calculate(node,{'base':raw})
        results.append({'metric':field,'phase':'raw_sum_then_configured_signed_base','raw_sum':None if raw is None else format(raw,'f'),
          'value':None if signed[field] is None else format(signed[field],'f'),'value_state':'calculated' if valid else 'withheld',
          'configured_multiplier':-1 if field=='COGS' else 1,'definition_ref':deepcopy(BASE_RULE),'population':scope(),
          'policy_approved':False,'unit_state':'source_assumed_or_unconfirmed','currency':None})
    values={'revenue':signed['Revenue'],'traffic':signed['Traffic'],'days':signed['Store Days']}
    for name,expr,required in (('ADS','revenue / days',('Revenue','Store Days')),('ADT','traffic / days',('Traffic','Store Days')),('APC','(revenue / days) / (traffic / days)',('Revenue','Traffic','Store Days'))):
        if any(signed[f] is None for f in required):value=None;state='withheld'
        elif not signed['Store Days'] or name=='APC' and not signed['Traffic']:value=None;state='zero_denominator'
        else:node,_=expression(expr,set(values));value=calculate(node,values);state='calculated'
        results.append({'metric':name,'phase':'aggregated_signed_base_to_intermediate','value':None if value is None else format(value,'f'),
          'value_state':state,'definition_ref':deepcopy(FORMULAS[name]),'population':scope(),'policy_approved':False,
          'source_zero_guard_returns_zero':True,'source_helper_exception_returns_zero':True,
          'adapter_quality_policy':'withhold_missing_null_invalid; explicit_zero_denominator; no exception masking',
          'unit_state':'source_assumed_or_unconfirmed','currency':None})
    authorize(current,resolve,owned,scenario)
    if fingerprint(rows)!=original:fail('FINANCE_INPUT_CHANGED')
    out={'version':VERSION,'source':source(scenario),'partition':manifest,'records':records,'observations':observations,'results':results,
      'ontology_revision':catalog['revision'],'coverage':{'full_source_or_month_population':False,'canonical_kpi_approval':False,
      'source_fy_is_observed_not_reassigned':True,'store_key_is_candidate':True,'remaining_business_decisions':22,
      'finance_generation_join':False,'sales_traffic_equivalence':False}}
    if sales.authority._json_size(out)>256*1024:fail('DATA_QUERY_LIMIT')
    return out
