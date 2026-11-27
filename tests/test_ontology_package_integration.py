"""Single synthetic integration; real composition, Registry, grants and graph runtime."""
from copy import deepcopy
from fractions import Fraction
import hashlib
import json
import socket
from pathlib import Path
from types import SimpleNamespace
import pytest
from planner import PlannerService
from planner.provider import RuleBasedStructuredOutputProvider
from registry import RegistryService,WorkspacePolicy
from registry.contracts import RegistryError
from runtime import RuntimeService
from runtime.graph import GraphRunner
from runtime.service import RuntimeFailure
from workflow_api import ontology_package_adapter as a
from workflow_api.business_composition import BusinessComposition
from workflow_api.business_preparation import SharedBusinessPreparation
from workflow_api.business_investigations import BusinessInvestigations
from workflow_api.business_sources import BusinessSources
from workflow_api.client_packages import package_tool_definition
from workflow_api.registry_adapter import RegistryAdapter
from workflow_api.service import WorkflowService,ApiFailure
from workflow_api.storage import WorkflowStore

ROOT=Path(__file__).resolve().parents[1]
FIXTURE=ROOT/'tests/fixtures/ontology-package-integration-v1.json'
PRIVATE=('PRIVATE_ONTOLOGY_LABEL_CANARY','PRIVATE_ONTOLOGY_PAYLOAD_CANARY','918273645.125')


def need(ok,code='INTEGRATION_COMPARISON_FAILED'):
    if not ok:raise AssertionError(code)


def reject(call):
    try:call()
    except (ApiFailure,RuntimeFailure,RegistryError):return
    raise AssertionError('EXPECTED_DENIAL')


def fixture_data():return json.loads(FIXTURE.read_text())


def principal():
    return {'subject':{'workspace_id':'client-subway','subject_id':'subway-client'},'roles':['admin','approver'],
      'permissions':['workflow.plan','workflow.view','workflow.edit','workflow.execute','workflow.approve',
        'workflow.read_input','tools.read','tools.manage','tools.assign','runs.view'],
      'scopes':['workspace:read','workspace:write','tools.read'],'decision':'allow'}


@pytest.fixture(autouse=True)
def no_external(monkeypatch,tmp_path,caplog):
    def denied(*args,**kw):raise AssertionError('FORBIDDEN_EXTERNAL_SOURCE')
    monkeypatch.setattr(socket.socket,'connect',denied)
    import psycopg,pymongo
    monkeypatch.setattr(psycopg,'connect',denied);monkeypatch.setattr(pymongo,'MongoClient',denied)
    opened=Path.open
    def safe(path,*args,**kw):
        if path.suffix.lower() in ('.xlsx','.bson','.zip') and path.is_relative_to(ROOT):denied()
        return opened(path,*args,**kw)
    monkeypatch.setattr(Path,'open',safe)
    yield
    for path in tmp_path.rglob('*'):
        if path.is_file():need(all(token.encode() not in path.read_bytes() for token in PRIVATE),'PRIVATE_TEMP_ARTIFACT_LEAK')
    need(all(token not in caplog.text for token in PRIVATE),'PRIVATE_LOG_LEAK')


def make_harness(tmp_path,data=None):
    data=deepcopy(data if data is not None else fixture_data());auth=principal()
    operation=data.get('operation',a.OPERATION);source_id=a.source_for(operation)
    h=SimpleNamespace(auth=auth,current=deepcopy(auth),data=data,loads=0,access=True,operation=operation,source_id=source_id,package_id=a.package_for(operation))
    def resolve(workspace,owner):return deepcopy(h.current) if h.current and h.current['subject']=={'workspace_id':workspace,'subject_id':owner} else None
    h.resolve=resolve;h.store=WorkflowStore(tmp_path/'test.sqlite3')
    policy=WorkspacePolicy('client-subway',agent_permissions={'workflow.read_input','tools.read'},approved_providers={'builder_business'},remaining_quota={'client_package_read':100})
    h.registry=RegistryService(policy);need(h.registry.register_tool(package_tool_definition(),auth)['status']==200,'TOOL_REGISTRATION_FAILED')
    h.adapter=RegistryAdapter(h.registry)
    h.service=WorkflowService(h.store,PlannerService(RuleBasedStructuredOutputProvider()),registry_adapter=h.adapter)
    # Authentication is a deterministic test resolver. The existing source and
    # investigation authorization methods below run unchanged; no grants mocked.
    sources=SimpleNamespace(resolve=resolve)
    sources.authorize=lambda actor:BusinessSources.authorize(sources,actor)
    investigations=BusinessInvestigations(SimpleNamespace(sources=sources,ontology=None,store=h.store))
    prep=investigations.coverage.preparation
    h.connectors={};h.composition=BusinessComposition(h.service,prep,h.connectors,model_id='deterministic-test-only');h.service.business_composition=h.composition
    package=a.build_package(data);h.binding=deepcopy(package['resource_bindings'][operation])
    def owned(actor,source):
        return deepcopy(h.binding) if h.access and source==source_id and actor['subject']==auth['subject'] else None
    def load():h.loads+=1;return deepcopy(h.data)
    provider=a.FixtureStoreDaysProvider if operation==a.OPERATION else a.FixtureDomainProvider
    h.provider=provider(data,resolve,owned,load)
    h.composition.packages.publish(auth,package)  # Temporary test store only.
    h.composition.packages.register_source(auth,source_id,h.provider)
    h.connectors['client_package_read']=a.OntologyPackageConnector(h.composition.packages)
    return h


@pytest.fixture
def harness(tmp_path):return make_harness(tmp_path)


def prepare(h,operation=None,**overrides):
    operation=operation or h.operation
    body={'objective':a.objective_for(h.operation),
      'request_key':'test_prepare_001','planning_mode':'offline','client_package_id':h.package_id,'client_package_revision':1,
      'operations':[{'capability_id':operation,'inputs':{}}]};body.update(overrides)
    return a.prepare_operation(h.composition,h.auth,body)


class Agents:
    retry_safe=external_write=False
    def __init__(self):self.contexts=[]
    def reservation(self,agent):return {'llm_calls':1,'tokens':10,'estimated_cost_usd':0}
    def invoke_decision(self,agent,inputs,invocation_id,schema):
        need(all(token not in json.dumps(inputs) for token in PRIVATE),'PRIVATE_MODEL_CONTEXT_LEAK');self.contexts.append(deepcopy(inputs))
        if inputs['available_agents']:
            return {'action':'delegate','reason':'Execute registered test tasks.','tasks':[{'agent_id':x['agent_id'],'inputs':{'task_id':x['input_schema']['properties']['task_id']['const']},'reason':'Required task.'} for x in inputs['available_agents']]}
        return {'action':'finish','reason':'Tasks returned.','output':{'summary':'Synthetic bounded evidence only.'}}
    def invoke_tool_decision(self,agent,inputs,invocation_id,schema):
        need(all(token not in json.dumps(inputs) for token in PRIVATE),'PRIVATE_MODEL_CONTEXT_LEAK');self.contexts.append(deepcopy(inputs))
        if not inputs['tool_results']:return {'action':'tool','reason':'Read pinned test evidence.','tool_id':'client_package_read','inputs':inputs['request']['context']['operation_inputs']}
        return {'action':'finish','reason':'Read returned.','output':{'summary':'Synthetic fixture evidence.','findings':[],'missing_information':[]}}
    def invoke(self,agent,inputs,invocation_id):
        need(all(token not in json.dumps(inputs) for token in PRIVATE),'PRIVATE_MODEL_CONTEXT_LEAK');self.contexts.append(deepcopy(inputs));return {'summary':'Technical readiness only.','findings':[],'missing_information':[]}


def approved(h,doc):
    w=h.composition.workflow(h.auth,doc['composition_id'])
    WorkflowService.authorize(h.auth,'approve_workflow')
    review=h.adapter.review(w,h.auth);need(review['ready'],'REGISTRY_REVIEW_FAILED')
    h.grants=h.adapter.execution_assignments(w,h.auth)
    for agent in w['agents']:agent['allowed_tool_ids']=[g['tool_id'] for g in h.grants if g['agent_id']==agent['agent_id']]
    w['status']='approved';w['metadata'].update(approved_by=h.auth['subject']['subject_id'],validation_state='validated')
    with h.store.transaction() as db:h.store.put(db,'client-subway',w)
    return w


def execute(h,doc=None,before_advance=None):
    doc=doc or prepare(h);w=approved(h,doc);h.agents=Agents();h.runtime=RuntimeService(h.service)
    h.runtime.authenticate_current=h.resolve
    run=h.runtime.create_run({'request_id':'test_run','operation':'execute_workflow','idempotency_key':'test_run_001',
      'payload':{'workflow_id':w['workflow_id'],'workflow_version':1,'inputs':{}}},h.auth)
    if before_advance:before_advance()
    result=GraphRunner(h.runtime,agents=h.agents,connectors=h.connectors).advance(run['run_id'],h.auth)
    h.result=result
    return result


def read(h):return h.composition.packages.read(h.auth,{'package_id':h.package_id,'revision':1,'capability_id':h.operation})


def payload(evidence):return evidence['records'][0]['values'][a.EVIDENCE]


def all_artifacts(h):
    texts=[]
    with h.store.transaction(write=False) as db:
        for name, in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
            quoted='"'+name.replace('"','""')+'"'
            for row in db.execute('SELECT * FROM '+quoted).fetchall():texts.extend(str(v) for v in row if v is not None)
    texts.append(json.dumps(getattr(getattr(h,'agents',None),'contexts',[])))
    for path in Path(h.store.path).parent.iterdir():
        if path.is_file():texts.append(path.read_bytes().decode('utf-8',errors='ignore'))
    return '\n'.join(texts)


def test_actual_builder_path_and_independent_expectations(harness,caplog,monkeypatch):
    path=[];original_connector=a.PackageEvidenceConnector.invoke;original_sales=a.sales.preview
    def connector_call(*args,**kwargs):path.append('PackageEvidenceConnector');return original_connector(*args,**kwargs)
    def sales_call(*args,**kwargs):path.append('Sales_observation_adapter');return original_sales(*args,**kwargs)
    monkeypatch.setattr(a.PackageEvidenceConnector,'invoke',connector_call);monkeypatch.setattr(a.sales,'preview',sales_call)
    h=harness;doc=prepare(h);need(doc['state']=='ready' and doc['planning']['model_calls']==0)
    need(h.loads==0,'PLANNING_READ_FIXTURE');result=execute(h,doc);need(result['status']=='completed','RUNTIME_NOT_COMPLETED')
    need(h.loads==1,'UNEXPECTED_READ_COUNT');need(path==['PackageEvidenceConnector','Sales_observation_adapter'],'EXISTING_DISPATCH_PATH_NOT_EXERCISED')
    need(len(h.grants)==1 and h.grants[0]['tool_id']=='client_package_read' and h.grants[0]['authorization_state']=='authorized')
    # Source expectation is direct fixture arithmetic, not adapter output.
    evidence=execution_evidence(h);p=payload(evidence);expected=sum(Fraction(x['Store Days']['value']) for x in fixture_data()['rows'])
    need(Fraction(evidence['records'][0]['values'][a.ANSWER])==expected==78)
    need([Fraction(x['value']['value']) for x in p['observations']]==[Fraction(i) for i in range(1,13)])
    need(p['selected_population']['excel_rows']==list(range(2,14)) and p['selected_population']['complete_source_population'] is False)
    need(p['calculation']['definition_ref']['formula_id']=='pl:F1547' and p['calculation']['business_policy_approved'] is False)
    need(p['origin']=='synthetic_test_fixture' and p['assertion_scope']=='test_only' and p['join_grants']==[])
    need(p['instance_snapshot_id']=='fixture-sha256:'+a.sha(fixture_data()))
    for row,observation in zip(fixture_data()['rows'],p['observations']):
        ref=a.sha({'identity_version':'worksheet-row-v1','source':p['definition_source'],'worksheet':'Actual','excel_row':row['excel_row']})
        need(observation['record_ref']==ref and observation['evidence']['excel_row']==row['excel_row'])
        need(observation['value']['unit']=='source_specific_Store Days' and observation['value']['value_state']=='observed')
        need(observation['instance_evidence']['assertion_scope']=='test_only' and observation['instance_evidence']['real_source_validation'] is False)
    artifact=all_artifacts(h)+caplog.text
    need(all(token not in artifact for token in PRIVATE),'PRIVATE_ARTIFACT_LEAK')
    need(not any(pth.suffix=='.xlsx' for pth in Path(h.store.path).parent.iterdir()))
    with h.store.transaction(write=False) as db:
        names={x[0] for x in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        need('data_source_connections' not in names,'OFFLINE_FIXTURE_REGISTERED_AS_CONNECTION')
        calls=db.execute('SELECT * FROM runtime_invocations').fetchall() if 'runtime_invocations' in names else []
    events=h.runtime.events(result['run_id'],h.auth)['items'];need(any(e['event_type']=='agent.spawned' for e in events))



def execution_evidence(h):
    with h.store.transaction(write=False) as db:run=h.runtime.load(db,h.result['run_id'],h.auth)
    return run['outputs']['master_orchestrator']['task_results'][0]['result']['tool_results'][0]['output']


@pytest.mark.parametrize('variant',['unknown','aop','finance','canonical','source_compare','workspace','freeform','version','operation_input'])
def test_unsupported_requests_rejected_before_composition_or_read(harness,variant):
    h=harness;kw={}
    if variant=='unknown':kw['operation']='unknown.operation'
    elif variant in ('aop','finance','canonical','source_compare'):kw['operation']='ontology.test.'+variant
    elif variant=='workspace':kw['workspace_id']='client-simpsons'
    elif variant=='freeform':kw['objective']='Compare all stores and approve a canonical KPI.'
    elif variant=='version':kw['client_package_revision']=2
    else:kw['operations']=[{'capability_id':a.OPERATION,'inputs':{'scenario':'SALES_AOP'}}]
    reject(lambda:prepare(h,**kw));need(h.loads==0)
    with h.store.transaction(write=False) as db:need(db.execute('SELECT COUNT(*) FROM business_compositions').fetchone()[0]==0)


@pytest.mark.parametrize('state',['missing','null','invalid'])
def test_incomplete_observations_need_input_and_no_numeric_answer(tmp_path,state,caplog):
    data=fixture_data();data['rows'][0]['Store Days']={'state':state,'value':None}
    h=make_harness(tmp_path,data);e=read(h);p=payload(e)
    need(e['coverage']['state']=='needs_input' and e['coverage']['conclusion_ready'] is False)
    need(e['records'][0]['values'][a.ANSWER] is None and p['calculation']['value'] is None)
    need(p['observations'][0]['value']['value_state']==state and p['diagnostics']==[state.upper()+'_STORE_DAYS'])
    need(all(token not in all_artifacts(h)+caplog.text for token in PRIVATE))


def test_missing_fixture_needs_input_without_fabricated_zero(harness):
    h=harness;h.data=None;e=read(h)
    need(e['coverage']['state']=='needs_input' and e['records'][0]['values'][a.ANSWER] is None)
    need(payload(e)['diagnostics']==['FIXTURE_EVIDENCE_UNAVAILABLE'])


def test_unavailable_provider_through_existing_connector_returns_needs_input(harness):
    h=harness;doc=prepare(h);h.composition.packages.providers.clear();r=execute(h,doc)
    need(r['status']=='completed','UNAVAILABLE_HANDLING_FAILED')
    e=execution_evidence(h);need(e['coverage']['state']=='needs_input' and e['records']==[] and e['coverage']['conclusion_ready'] is False)
    need(h.loads==0)


def test_missing_values_propagate_through_real_runtime(tmp_path):
    data=fixture_data();data['rows'][0]['Store Days']={'state':'null','value':None};h=make_harness(tmp_path,data)
    r=execute(h);need(r['status']=='completed');e=execution_evidence(h)
    need(e['coverage']['state']=='needs_input' and e['records'][0]['values'][a.ANSWER] is None)


@pytest.mark.parametrize('variant',['repeated_physical_row','missing_physical_row','bool_physical_row','out_of_window','missing_month','day_boundary','past_source','mixed_month','wrong_scenario','wrong_origin'])
def test_ambiguous_or_unsupported_fixture_identity_is_denied(variant):
    data=fixture_data()
    if variant=='repeated_physical_row':data['rows'][1]['excel_row']=2
    elif variant=='missing_physical_row':data['rows'][0].pop('excel_row')
    elif variant=='bool_physical_row':data['rows'][0]['excel_row']=True
    elif variant=='out_of_window':data['rows'][0]['excel_row']=514
    elif variant=='missing_month':data['rows'][0]['month']=None
    elif variant=='day_boundary':
        for row in data['rows']:row['month']='2023-04-02'
    elif variant=='past_source':
        for row in data['rows']:row['month']='2022-04-01'
    elif variant=='mixed_month':data['rows'][0]['month']='2023-05-01'
    elif variant=='wrong_scenario':data['scenario']='SALES_AOP'
    else:data['origin']='offline_snapshot_slice'
    reject(lambda:a.build_package(data))


def test_duplicate_values_remain_twelve_physical_occurrences(tmp_path):
    data=fixture_data()
    for row in data['rows']:row['Store Days']['value']='5'
    h=make_harness(tmp_path,data);p=payload(read(h))
    need(len(p['observations'])==12 and len({o['record_ref'] for o in p['observations']})==12)
    need(Fraction(p['calculation']['value'])==60)


@pytest.mark.parametrize('variant',['foreign_tenant','foreign_owner','revoked_identity','revoked_permission','revoked_scope','revoked_execution','revoked_fixture','forged_binding','stale_fixture','stale_code','stale_source','stale_formula','stale_package'])
def test_authority_and_pin_denials(harness,monkeypatch,variant):
    h=harness
    if variant=='foreign_tenant':h.auth['subject']['workspace_id']='client-simpsons'
    elif variant=='foreign_owner':h.auth['subject']['subject_id']='another-owner'
    elif variant=='revoked_identity':h.current=None
    elif variant=='revoked_permission':h.current['permissions'].remove('tools.read')
    elif variant=='revoked_scope':h.current['scopes'].remove('workspace:read')
    elif variant=='revoked_execution':h.current['permissions'].remove('workflow.execute')
    elif variant=='revoked_fixture':h.access=False
    elif variant=='forged_binding':h.binding['origin']='live_source'
    elif variant=='stale_fixture':h.data['rows'][0]['Store Days']['value']='99'
    elif variant=='stale_code':monkeypatch.setattr(a,'code_pins',lambda:{'compatibility_adapter':'0'*64,'sales_adapter':'0'*64})
    elif variant=='stale_source':
        real=a.sales.profile
        def changed(*args,**kwargs):
            cfg=real(*args,**kwargs);cfg['source']['snapshot_sha256']='0'*64;return cfg
        monkeypatch.setattr(a.sales,'profile',changed)
    elif variant=='stale_formula':monkeypatch.setitem(a.sales.REPORTING_FORMULAS,'Store Days',{})
    else:
        with h.store.transaction() as db:
            db.execute("UPDATE client_knowledge_packages SET document=json_set(document,'$.revision',2)")
    reject(lambda:read(h))
    need(h.loads<=1 and all(token not in all_artifacts(h) for token in PRIVATE))


@pytest.mark.parametrize('variant',['permission','scope','fixture','registry_quota'])
def test_actual_runtime_revocation_before_dispatch(harness,variant):
    h=harness
    def revoke():
        if variant=='permission':h.current['permissions'].remove('workflow.execute')
        elif variant=='scope':h.current['scopes'].remove('workspace:read')
        elif variant=='fixture':h.access=False
        else:h.registry._policy.remaining_quota['client_package_read']=0
    try:r=execute(h,before_advance=revoke)
    except RuntimeFailure:r={'status':'denied'}
    need(r['status']!='completed' and h.loads==0,'REVOKED_DISPATCH_RETURNED_EVIDENCE')


@pytest.mark.parametrize('change',['package','revision','capability','workspace'])
def test_connector_rejects_forged_or_cross_scope_input(harness,change):
    h=harness;doc=prepare(h);w=h.composition.workflow(h.auth,doc['composition_id'])
    connector=h.connectors['client_package_read'].bind_context(w,{},h.auth,{})
    inputs={'package_id':a.PACKAGE_ID,'revision':1,'capability_id':a.OPERATION}
    if change=='package':inputs['package_id']='other'
    elif change=='revision':inputs['revision']=2
    elif change=='capability':inputs['capability_id']='ontology.test.sales_aop.store_days'
    else:inputs['workspace_id']='client-simpsons'
    reject(lambda:connector.invoke({'tool_id':'client_package_read'},inputs,'test_effect'));need(h.loads==0)


def test_stale_workflow_package_pin_denied(harness):
    h=harness;doc=prepare(h);w=h.composition.workflow(h.auth,doc['composition_id']);w['metadata']['client_package_pin']['package_sha256']='0'*64
    reject(lambda:h.connectors['client_package_read'].bind_context(w,{},h.auth,{}));need(h.loads==0)


def test_current_registry_grant_is_required(harness):
    h=harness;doc=prepare(h);w=approved(h,doc);h.registry._policy.remaining_quota['client_package_read']=0
    runtime=RuntimeService(h.service)
    reject(lambda:runtime.create_run({'request_id':'denied_run','operation':'execute_workflow','idempotency_key':'denied_run_001',
      'payload':{'workflow_id':w['workflow_id'],'workflow_version':1,'inputs':{}}},h.auth));need(h.loads==0)


def test_bounded_resource_path_and_sanitized_receipt(tmp_path,caplog):
    from scripts.validate_subway_reference_snapshot import Budget,MAX_BYTES,DEADLINE_SECONDS
    budget=Budget()
    try:
        budget.phase('test_builder_composition_and_execution');budget.check(8_388_608)
        h=make_harness(tmp_path);r=execute(h);need(r['status']=='completed')
        budget.check(8_388_608);need(all(token not in all_artifacts(h)+caplog.text for token in PRIVATE))
        measured=budget.summary();need(MAX_BYTES==64000000 and DEADLINE_SECONDS==45)
        need(measured['elapsed_seconds']<=45 and measured['whole_run_accounted_peak_bytes']<=64000000)
    finally:budget.close()
    report={'status':'single_synthetic_builder_path_passed_pending_final_regressions','origin':'synthetic_test_fixture','real_source_validation':False,
      'supported_operations':1,'synthetic_observations':12,'synthetic_source_specific_sums':1,'independent_comparison':'direct fixture Fraction arithmetic; original row/provenance/unit checks',
      'execution_path':['explicit_operation','BusinessComposition','Registry_assignment','RuntimeService','PackageEvidenceConnector','Sales_adapter','mapped_evidence'],
      'memory':measured,'provider_reads':h.loads,'external_model_calls':0,'real_workbook_or_archive_reads':0,'private_artifacts_checked':True,
      'canonical_kpi_or_policy_approval':False,'source_or_customer_activation':False,'business_decisions_closed':0}
    path=ROOT/'.local/gap-evidence-20261124/ontology-package-integration-v1/VALIDATION-REPORT.json'
    # Historical accepted receipt is immutable; tests do not refresh acceptance.
    if not path.exists():path.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')


CROSS_FIXTURE=ROOT/'tests/fixtures/ontology-package-cross-domain-v1.json'
DOMAINS=('finance','operations','procurement')


def domain_fixture(domain):return json.loads(CROSS_FIXTURE.read_text())[domain]
def domain_payload(h,evidence):return evidence['records'][0]['values'][h.source_id+'.evidence']


@pytest.mark.parametrize('domain',DOMAINS)
def test_cross_domain_actual_security_path_and_independent_fixture(tmp_path,monkeypatch,domain):
    calls=[];original=a.PackageEvidenceConnector.invoke
    def dispatched(*args,**kw):calls.append('package');return original(*args,**kw)
    monkeypatch.setattr(a.PackageEvidenceConnector,'invoke',dispatched)
    adapter={'finance':a.finance,'operations':a.operations,'procurement':a.procurement}[domain];preview=adapter.preview
    def projected(*args,**kw):calls.append(domain);return preview(*args,**kw)
    monkeypatch.setattr(adapter,'preview',projected)
    h=make_harness(tmp_path,domain_fixture(domain));doc=prepare(h);need(h.loads==0)
    result=execute(h,doc);need(result['status']=='completed');evidence=execution_evidence(h);out=domain_payload(h,evidence)
    need(calls==['package',domain] and h.loads==1 and len(h.grants)==1,'FULL_SECURITY_PATH')
    need(out['instance_evidence']['assertion_scope']=='test_only' and not out['instance_evidence']['real_source_validation'])
    need(out['remaining_business_decisions']==22 and out['join_grants']==[])
    projection=out['projection']
    if domain=='finance':
        # Independent literal fixture arithmetic: (100+200+300)/(2+4+6).
        expected=(Fraction(100)+200+300)/(Fraction(2)+4+6)
        calculation=projection['results'][0]
        need(Fraction(calculation['value'])==expected==50,'FINANCE_FIXTURE_RATIO')
        need(calculation['population']['rows']==[2,3,4] and calculation['population']['numerator_manifest']==calculation['population']['denominator_manifest'])
        need(calculation['definition_ref']['formula_id']=='pl:F0087' and calculation['definition_ref']['output_unit']=='report_assumed_currency_per_source_store_day')
        need(projection['source']['scenario_id']=='PL_AOP' and projection['source']['scenario_kind']=='plan')
        need(projection['partition']['source_month']=='2026-04-01' and len(projection['observations'])==6)
    elif domain=='operations':
        need(Fraction(projection['results'][0]['value'])==Fraction(10)+20+30==60,'OPERATIONS_FIXTURE_SUM')
        need(projection['results'][0]['population']['rows']==[2,3,4] and projection['results'][0]['population']['excluded_rows']==0)
        need({x['unit'] for x in projection['observations'] if x['field']=='Traffic'}=={'sales_source_traffic'})
        need({x['value'] for x in projection['observations'] if x['field']=='Type'}=={'FOFO'})
        need(all(x['canonical_store_id'] is None for x in projection['records']))
    else:
        # Manual expected physical topology, independent of projector matching.
        edges=projection['verified_edges']+projection['structural_edges']
        need({e['REL_id'] for e in edges}=={'REL0066','REL0157','REL0160','REL0161','REL0162','REL0164','REL0165'})
        need(len(edges)==7 and len(projection['record_refs'])==6,'REFERENCE_FIXTURE_TOPOLOGY')
        need(all(e['assertion_scope']=='test_only' for e in edges))
        need({e['definition_evidence_tier'] for e in projection['structural_edges']}=={'supported_derivation'})
        need(out['definition']['historical_acceptance']['reverse_only_stage_disagreements']==27)
        records=out['selected_records'];po=next(r for r in records if r['concept_id']=='PurchaseOrder')
        need(po['native_key']=={'type':'integer','value':'1'})
        line=next(r for r in records if r['concept_id']=='POLine')
        need(line['native_key']=={'type':'string','value':'line'} and line['parent'] is not None and line['index']==0)
        source=out['sources']['finance']
        def independent_ref(record):
            value={'identity_version':'subway.procurement-approval.reference.v1',
              'scope':{k:source[k] for k in ('customer_id','workspace_id','owner_id','source_instance_id','snapshot_id','schema_version','transform_version','identity_version')},
              'binding':{'PurchaseOrder':'finance_v2.purchaseorders','GoodsReceipt':'finance_v2.grns','ApprovalCycle':'finance_v2.approvals','ApprovalStage':'finance_v2.stages','POLine':'nested:finance_v2.purchaseorders.items[]','POCharge':'nested:finance_v2.purchaseorders.extraCharges[]','ReceiptLine':'nested:finance_v2.grns.receivedItems[]','ReceivedCharge':'nested:finance_v2.grns.receivedExtraCharges[]'}[record['concept_id']],
              'native_key':record['native_key'],'parent':record['parent'],'path':record['path'],'index':record['index']}
            return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()
        kinds={independent_ref(r):r['concept_id'] for r in records}
        need({(e['REL_id'],kinds[e['subject_ref']],kinds[e['object_ref']]) for e in edges}=={
          ('REL0066','GoodsReceipt','PurchaseOrder'),('REL0157','PurchaseOrder','POLine'),
          ('REL0160','GoodsReceipt','ReceiptLine'),('REL0161','PurchaseOrder','POCharge'),
          ('REL0162','GoodsReceipt','ReceivedCharge'),('REL0164','ReceiptLine','POLine'),
          ('REL0165','ReceivedCharge','POCharge')},'INDEPENDENT_TYPED_EDGES')
        for edge in edges:
            original=next(r for r in h.data['sidecar']['relationships'] if r['REL_id']==edge['REL_id'])
            expected_provenance=hashlib.sha256(json.dumps(original['provenance'],sort_keys=True,separators=(',',':')).encode()).hexdigest()
            need(edge['provenance_ref']==expected_provenance and edge['definition_evidence_refs']==original['definition_evidence_refs'])
    if domain!='procurement':
        need([r['provenance']['excel_row'] for r in projection['records']]==[2,3,4])
        need(len({r['record_ref'] for r in projection['records']})==3)
    need(all(token not in all_artifacts(h) for token in PRIVATE),'PRIVATE_RUNTIME_ARTIFACT')


@pytest.mark.parametrize('domain',DOMAINS)
@pytest.mark.parametrize('variant',['fixture','binding','code','definition','revoked','foreign','owner','permission','scope','owned','unavailable','package','version','source'])
def test_cross_domain_current_authority_pins_and_needs_input(tmp_path,monkeypatch,domain,variant):
    h=make_harness(tmp_path,domain_fixture(domain))
    if variant=='fixture':h.data['private_metadata']['changed']=True
    elif variant=='binding':h.provider.expected['fixture_sha256']='0'*64
    elif variant=='code':monkeypatch.setattr(a,'code_pins',lambda:{})
    elif variant=='definition':monkeypatch.setattr(a,'cross_definition',lambda _: {})
    elif variant=='revoked':h.current=None
    elif variant=='foreign':h.auth['subject']['workspace_id']='client-simpsons'
    elif variant=='owner':h.auth['subject']['subject_id']='foreign-owner'
    elif variant=='permission':h.current['permissions'].remove('workflow.execute')
    elif variant=='scope':h.current['scopes'].remove('workspace:read')
    elif variant=='package':
        with h.store.transaction() as db:db.execute("UPDATE client_knowledge_packages SET document=json_set(document,'$.revision',2)")
    elif variant=='version':h.binding['version']='stale'
    elif variant=='source':h.binding['source_id']='foreign-source'
    elif variant=='owned':h.access=False
    elif variant=='unavailable':
        h.data=None;execute(h);need(execution_evidence(h)['coverage']['state']=='needs_input');return
    reject(lambda:read(h))


@pytest.mark.parametrize('domain',['finance','operations'])
@pytest.mark.parametrize('state',['missing','null','invalid','zero','duplicate'])
def test_cross_domain_population_quality(tmp_path,domain,state):
    data=domain_fixture(domain);field='Store Days' if domain=='finance' else 'Traffic'
    if state=='duplicate':
        data['rows'][1]['excel_row']=data['rows'][0]['excel_row'];reject(lambda:make_harness(tmp_path,data));return
    if state=='zero':
        for row in data['rows']:row[field]={'state':'observed','value':'0'}
    else:data['rows'][0][field]={'state':state,'value':None}
    h=make_harness(tmp_path,data);execute(h);evidence=execution_evidence(h);out=domain_payload(h,evidence)
    if domain=='operations' and state=='zero':need(evidence['coverage']['state']=='ready' and out['projection']['results'][0]['value']=='0')
    else:need(evidence['coverage']['state']=='needs_input' and out['projection']['results'][0]['value'] is None)


@pytest.mark.parametrize('domain',DOMAINS)
def test_cross_domain_runtime_revocation_and_closed_request(tmp_path,domain):
    h=make_harness(tmp_path,domain_fixture(domain))
    reject(lambda:prepare(h,operations=[{'capability_id':h.operation,'inputs':{'source_id':'forged'}}]))
    reject(lambda:prepare(h,objective='Compare Actual with AOP across canonical stores'))
    reject(lambda:prepare(h,client_package_id=a.PACKAGE_ID))
    execute(h,before_advance=lambda:setattr(h,'current',None))
    need(h.loads==0 and h.result['status']!='completed','RUNTIME_REVOCATION')


@pytest.mark.parametrize('domain',DOMAINS)
def test_cross_domain_bounded_runtime_and_artifacts(tmp_path,domain):
    from scripts.validate_subway_reference_snapshot import Budget
    budget=Budget()
    try:
        budget.phase(domain+'_composition_registry_runtime');budget.check(8_388_608)
        h=make_harness(tmp_path,domain_fixture(domain));need(execute(h)['status']=='completed')
        need(all(token not in all_artifacts(h) for token in PRIVATE))
        budget.check(8_388_608);summary=budget.summary()
        need(summary['elapsed_seconds']<=45 and summary['whole_run_accounted_peak_bytes']<=64_000_000)
    finally:budget.close()
    # Safe numerical diagnostics only; final receipt is written after all gates.
    path=tmp_path/(domain+'-resources.json');path.write_text(json.dumps(summary))
    print('CROSS_DOMAIN_RESOURCE',domain,json.dumps(summary,sort_keys=True))


@pytest.mark.parametrize('variant',['stage_disagreement','missing','null','dangling','wrong_parent','duplicate_key','duplicate_identity','stale_snapshot','tier_promotion'])
def test_procurement_typed_scope_issues_and_evidence(tmp_path,variant):
    data=domain_fixture('procurement');sidecar=data['sidecar'];helper=a.procurement.h
    source=sidecar['sources']['finance']
    if variant=='stage_disagreement':
        data['request']['selected_REL_ids']=['REL0064','REL0069','REL0149']
        data['request']['root_record_ref']=next(helper.record_identity(source,r) for r in sidecar['records'] if r['concept_id']=='ApprovalCycle')
    else:
        rel=next(r for r in sidecar['relationships'] if r['REL_id']=='REL0164')
        if variant in ('missing','null'):
            rel['target']=None;rel['provenance']['selector_state']=variant;rel['instance_validation_extent']['matched_count']=0
        elif variant=='dangling':rel['target']['native_key']['value']='absent-line';rel['instance_validation_extent']['matched_count']=0
        elif variant=='wrong_parent':rel['target']['parent']='0'*64;rel['instance_validation_extent']['matched_count']=0
        elif variant in ('duplicate_key','duplicate_identity'):
            line=deepcopy(next(r for r in sidecar['records'] if r['concept_id']=='POLine'))
            if variant=='duplicate_key':line['index']=1;rel['instance_validation_extent']['matched_count']=2
            sidecar['records'].append(line)
        elif variant=='stale_snapshot':source['snapshot_id']='sha256:'+'0'*64
        elif variant=='tier_promotion':
            next(r for r in sidecar['relationships'] if r['REL_id']=='REL0157')['instance_evidence_tier']='verified_reference'
        a.procurement.seal(sidecar)
    h=make_harness(tmp_path,data)
    if variant in ('duplicate_identity','stale_snapshot','tier_promotion'):reject(lambda:read(h));return
    execute(h);out=domain_payload(h,execution_evidence(h));issues=out['projection']['reference_issues']
    expected='array_reverse_disagreement' if variant=='stage_disagreement' else 'absent' if variant in ('missing','null') else 'ambiguous' if variant=='duplicate_key' else 'dangling'
    need(any(i['code']==expected for i in issues),'UNRESOLVED_REFERENCE_LOST')
    need(out['definition']['historical_acceptance']['reverse_only_stage_disagreements']==27)
    if variant=='stage_disagreement':need(sum(i['code']=='array_reverse_disagreement' for i in issues)==1,'SYNTHETIC_IS_NOT_HISTORICAL_27')


@pytest.mark.parametrize('domain',DOMAINS)
def test_cross_domain_package_and_registry_pins(tmp_path,domain):
    h=make_harness(tmp_path,domain_fixture(domain));doc=prepare(h)
    approved(h,doc);h.registry._policy.remaining_quota['client_package_read']=0
    runtime=RuntimeService(h.service)
    reject(lambda:runtime.create_run({'request_id':'denied_run','operation':'execute_workflow','idempotency_key':'denied_run_001',
      'payload':{'workflow_id':h.composition.workflow(h.auth,doc['composition_id'])['workflow_id'],'workflow_version':1,'inputs':{}}},h.auth))
    need(h.loads==0)


@pytest.mark.parametrize('domain',DOMAINS)
def test_cross_domain_stale_workflow_package(tmp_path,domain):
    h=make_harness(tmp_path,domain_fixture(domain));doc=prepare(h);w=h.composition.workflow(h.auth,doc['composition_id'])
    w['metadata']['client_package_pin']['package_sha256']='0'*64
    reject(lambda:h.connectors['client_package_read'].bind_context(w,{},h.auth,{}));need(h.loads==0)


@pytest.mark.parametrize('domain',['finance','operations'])
def test_cross_domain_repeated_store_keys_preserve_physical_population(tmp_path,domain):
    data=domain_fixture(domain)
    for row in data['rows']:row['store']=deepcopy(data['rows'][0]['store'])
    h=make_harness(tmp_path,data);out=domain_payload(h,read(h))['projection']
    need(len(out['records'])==3 and len({r['record_ref'] for r in out['records']})==3)
    need(out['results'][0]['value']==('50' if domain=='finance' else '60'))


def test_operations_missing_classification_is_not_policy_inference(tmp_path):
    data=domain_fixture('operations')
    for row in data['rows']:row['Type']={'state':'missing','value':None}
    h=make_harness(tmp_path,data);execute(h);evidence=execution_evidence(h)
    need(evidence['coverage']['state']=='needs_input')
    need(all(x['value'] is None for x in domain_payload(h,evidence)['projection']['observations'] if x['field']=='Type'))
