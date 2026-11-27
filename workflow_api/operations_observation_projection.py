"""Private source-local Operations attributes using existing ontology/auth/query.
No source I/O, registrations, canonical classifications, stores or cross-source joins.
"""
from copy import deepcopy
from datetime import date
from decimal import Decimal, localcontext
from . import sales_observation_projection as shared
from .data_query_engine import expression, calculate
from .ontology_model import validate_record

VERSION='subway.operations-observation.v1'
CLASSIFICATIONS=('Status','Type','Cohort','LFL','Split')
NUMBERS=('Store Days','Traffic')
STATES=('observed','missing','null','invalid')
MAX_PAGES=24
fingerprint=shared.fingerprint
PROFILES={'SALES_ACTUAL': {'workbook': 'sales_master.xlsx', 'worksheet': 'Actual', 'member': 'xl/worksheets/sheet1.xml', 'sha256': '5944be59f2a0660c6e81da3bbeae9d42e2d795af1ab12206d0a7a045eea95adc', 'period_range': ('2023-04-01', '2026-01-01'), 'source_rows': 30575, 'fields': {'Store Code': 'FIELD:e324ba8392fc297a', 'Status': 'FIELD:04465f8edba28a3b', 'Type': 'FIELD:2289533d6e306da5', 'Cohort': 'FIELD:464ae83efcb5694e', 'LFL': 'FIELD:8523d107469225e4', 'Split': 'FIELD:854e105b470da946', 'Month': 'FIELD:b260ae268389538d', 'Store Days': 'FIELD:56c75866c2bca8e5', 'Traffic': 'FIELD:18fc1c91c4db138a', 'FY': 'FIELD:993e677e2018807a'}}, 'SALES_AOP': {'workbook': 'sales_master.xlsx', 'worksheet': 'AOP', 'member': 'xl/worksheets/sheet3.xml', 'sha256': '5944be59f2a0660c6e81da3bbeae9d42e2d795af1ab12206d0a7a045eea95adc', 'period_range': ('2025-04-01', '2026-03-01'), 'source_rows': 17082, 'fields': {'Store Code': 'FIELD:135c463c6d529d9b', 'Status': 'FIELD:efec28691b0bf702', 'Type': 'FIELD:f2c77679b373e1d3', 'Cohort': 'FIELD:66f157f56b47d306', 'LFL': 'FIELD:58c4d3a64501b63c', 'Split': 'FIELD:d010e93a7ae95385', 'Month': 'FIELD:e597dc87a51958ca', 'Store Days': 'FIELD:12f8cf43af8033f4', 'Traffic': 'FIELD:c7937b42ede9401e', 'FY': 'FIELD:d443e226e5d2fc40'}}, 'PL_ACTUAL': {'workbook': 'actual_master.xlsx', 'worksheet': 'Sheet1', 'member': 'xl/worksheets/sheet1.xml', 'sha256': '00a7b90ef47150fa283332908af3165505778b3620747cf631bf3737f784a6ce', 'period_range': ('2022-06-01', '2026-10-01'), 'source_rows': 19938, 'fields': {'Store Code': 'FIELD:6b6605ac9738925c', 'Month': 'FIELD:dff6919932f74ba1', 'Store Days': 'FIELD:672a14879a6ac834', 'Traffic': 'FIELD:e92fa2f27868904a', 'FY': 'FIELD:4a91ea5fd4a57094'}}, 'PL_AOP': {'workbook': 'aop_master.xlsx', 'worksheet': 'Sheet1', 'member': 'xl/worksheets/sheet1.xml', 'sha256': '24d21b3f9fc7a5b18da55496fc9a55febe17a3b0b20772220c5457d6f33b3028', 'period_range': ('2026-04-01', '2027-03-01'), 'source_rows': 9284, 'fields': {'Store Code': 'FIELD:886609bd9797bdaa', 'Month': 'FIELD:85c453a6d5edb567', 'Store Days': 'FIELD:5c33adf8c44687db', 'Traffic': 'FIELD:849c46658a99afb0', 'FY': 'FIELD:cb48646ac2d4b208'}}}


def fail(code='OPERATIONS_PROJECTION_INVALID',status=422):shared.authority._fail(code,status)


def source(scenario):
    if type(scenario) is not str or scenario not in PROFILES:fail('OPERATIONS_SOURCE_UNSUPPORTED')
    cfg=PROFILES[scenario]
    return {'customer_id':'subway','workspace_id':'client-subway','owner_id':'subway-client',
      'connection_id':'offline-operations-workbooks','source_instance_id':cfg['workbook'],
      'snapshot_id':'sha256:'+cfg['sha256'],'snapshot_sha256':cfg['sha256'],
      'binding_id':'workbook:'+cfg['workbook']+'::'+cfg['worksheet'],'worksheet':cfg['worksheet'],
      'schema_version':'operations-consumed-fields-v1','transform_version':VERSION,
      'identity_version':'worksheet-row-v1','scenario_id':scenario,
      'scenario_kind':'plan' if scenario.endswith('AOP') else 'actual'}


def authorize(auth,resolve,owned,scenario):
    manifest=source(scenario);current=shared.authority._authority(auth,resolve)
    if current['subject']!={'workspace_id':manifest['workspace_id'],'subject_id':manifest['owner_id']}:fail('DATA_SOURCE_NOT_FOUND',404)
    shared.authority._source_access(current,owned,manifest);return current


def identity(scenario,row):
    return fingerprint({'identity_version':'worksheet-row-v1','source':source(scenario),
                        'worksheet':PROFILES[scenario]['worksheet'],'excel_row':row})


def attributes(scenario):return tuple(x for x in CLASSIFICATIONS if x in PROFILES[scenario]['fields'])


def text_value(cell,required=False):
    if type(cell) is not dict or set(cell)!={'state','value'} or cell['state'] not in STATES:fail('OPERATIONS_ATTRIBUTE_SCHEMA')
    state=cell['state'];value=cell['value']
    if state=='observed':
        if type(value) is not str or not value or len(value)>16000:fail('OPERATIONS_ATTRIBUTE_SCHEMA')
    elif value is not None:fail('OPERATIONS_ATTRIBUTE_SCHEMA')
    if state=='invalid' or required and state!='observed':fail('OPERATIONS_ATTRIBUTE_SCHEMA')
    return value,state


def definitions(scenario):
    cfg=PROFILES[scenario];concept='OperationsSourceRow:'+scenario
    # Existing domain enum omits Operations. Organization layer expresses owned
    # source observations without adding a domain or changing shared contracts.
    records=[{'id':concept,'kind':'concept','layer':'organization','domain':None,
      'label':concept,'definition':'Owned source-local dated worksheet row; Operations scope, no canonical store.',
      'dependencies':[],'source_refs':[source(scenario)['binding_id']],'evidence_class':'observed_fact','properties':{}}]
    for field,ref in cfg['fields'].items():
        records.append({'id':ref,'kind':'attribute','layer':'organization','domain':None,'label':field,
          'definition':'Original source attribute; classifications and metric policy remain unapproved.',
          'dependencies':[concept],'source_refs':[ref],'evidence_class':'observed_fact',
          'properties':{'source':concept,'datatype':'number' if field in (*NUMBERS,'FY') else 'date' if field=='Month' else 'string'}})
    for record in records:validate_record(record)
    return {'version':VERSION,'scope':'Operations','records':records,'revision':fingerprint(records)}


def validate_row(scenario,row):
    cfg=PROFILES[scenario]
    if type(row) is not dict or set(row)!={'excel_row','month','fy','store',*NUMBERS,*attributes(scenario)}:fail('OPERATIONS_ROW_SCHEMA')
    if type(row['excel_row']) is not int or not 2<=row['excel_row']<=513:fail('OPERATIONS_IDENTITY_INVALID')
    try:month=date.fromisoformat(row['month']) if type(row['month']) is str else None
    except ValueError:fail('OPERATIONS_PERIOD_INVALID')
    lo,hi=cfg['period_range']
    if month is None or month.isoformat()!=row['month'] or month.day!=1 or not lo<=row['month']<=hi:fail('OPERATIONS_PERIOD_INVALID')
    fy,state=shared.numeric(row['fy'],allow_null=True)
    if state=='invalid' or fy is not None and fy!=fy.to_integral_value():fail('OPERATIONS_FY_SCHEMA')
    text_value(row['store'],True)
    for field in attributes(scenario):text_value(row[field])
    for field in NUMBERS:shared.numeric(row[field],allow_null=True)


def group_key(scenario,row):
    return (row['month'],fingerprint(row['fy']),fingerprint({f:row[f] for f in attributes(scenario)}))


def select(scenario,rows):
    buckets={}
    for row in rows:
        validate_row(scenario,row);key=group_key(scenario,row);bucket=buckets.setdefault(key,[])
        if len(bucket)<12:bucket.append(row)
    keys=sorted(buckets);count=min(MAX_PAGES,len(keys))
    ranks=list(range(count)) if count==len(keys) else [i*(len(keys)-1)//(count-1) for i in range(count)]
    return [(rank,buckets[keys[rank]]) for rank in ranks]


def partition(scenario,rows,rank):
    if type(rows) is not list or not 1<=len(rows)<=12:fail('DATA_QUERY_LIMIT')
    if type(rank) is not int or not 0<=rank<512:fail('OPERATIONS_RANK_INVALID')
    for row in rows:validate_row(scenario,row)
    positions=[r['excel_row'] for r in rows]
    if positions!=sorted(set(positions)):fail('OPERATIONS_IDENTITY_INVALID')
    if len({group_key(scenario,r) for r in rows})!=1:fail('OPERATIONS_POPULATION_INVALID')
    core={'version':VERSION,'scenario':scenario,'snapshot_sha256':PROFILES[scenario]['sha256'],
      'worksheet':PROFILES[scenario]['worksheet'],'rows':positions,'source_month':rows[0]['month'],
      'raw_fy_sha256':fingerprint(rows[0]['fy']),'classification_sha256':group_key(scenario,rows[0])[2],'group_rank':rank}
    return {**core,'id':fingerprint(core)}


def preview(auth,resolve,owned,scenario,rows,rank=0):
    current=authorize(auth,resolve,owned,scenario);manifest=partition(scenario,rows,rank);catalog=definitions(scenario)
    original=fingerprint(rows);records=[];observations=[];refs=[];results=[]
    for row in rows:
        ref=identity(scenario,row['excel_row']);refs.append(ref)
        records.append({'record_ref':ref,'source_store_key':deepcopy(row['store']),'canonical_store_id':None,
          'source_month':row['month'],'raw_source_fy':deepcopy(row['fy']),
          'physical_grain':'raw_worksheet_row','provenance':{'artifact_sha256':PROFILES[scenario]['sha256'],
            'worksheet':PROFILES[scenario]['worksheet'],'excel_row':row['excel_row']}})
        for field in (*NUMBERS,*attributes(scenario)):
            value,state=shared.numeric(row[field],allow_null=True) if field in NUMBERS else text_value(row[field])
            observations.append({'record_ref':ref,'field':field,'field_id':PROFILES[scenario]['fields'][field],
              'definition_version':VERSION,'value':None if value is None else format(value,'f') if field in NUMBERS else value,
              'value_state':state,'source_native_type':'xlsx_number' if field in NUMBERS else 'xlsx_string',
              'native_value_sha256':fingerprint(row[field]),'scenario_id':scenario,'evidence_class':'observed_source_attribute',
              'source_binding':source(scenario)['binding_id'],'policy_approved':False,
              'unit':'source_store_days' if field=='Store Days' else ('sales_source_traffic' if scenario.startswith('SALES') else 'pl_source_traffic') if field=='Traffic' else 'source_classification'})
    for field in NUMBERS:
        total=Decimal(0);states=[]
        for row in rows:
            value,state=shared.numeric(row[field],allow_null=True);states.append(state)
            if value is not None:
                with localcontext() as ctx:ctx.prec=38;total+=value
        valid=all(s=='observed' for s in states)
        if valid:node,_=expression('total',{'total'});total=calculate(node,{'total':total})
        results.append({'field':field,'value':format(total,'f') if valid else None,'value_state':'calculated' if valid else 'withheld',
          'definition':{'version':VERSION,'operation':'sum_original_source_values','field_id':PROFILES[scenario]['fields'][field]},
          'phase':'selected_source_rows_only','population':{'rows':manifest['rows'],'record_refs_sha256':fingerprint(refs),
            'states':{s:states.count(s) for s in STATES},'excluded_rows':0},'policy_approved':False})
    authorize(current,resolve,owned,scenario)
    if original!=fingerprint(rows):fail('OPERATIONS_INPUT_CHANGED')
    out={'version':VERSION,'source':source(scenario),'partition':manifest,'records':records,'observations':observations,
      'results':results,'ontology_revision':catalog['revision'],'coverage':{'scope':'Operations','full_source_population':False,
        'canonical_store_crosswalk':False,'lfl_or_cohort_policy_approved':False,'sales_pl_traffic_equivalence':False,
        'uem_included':False,'business_decisions_closed':0,'remaining_business_decisions':22}}
    if shared.authority._json_size(out)>256*1024:fail('DATA_QUERY_LIMIT')
    return out
