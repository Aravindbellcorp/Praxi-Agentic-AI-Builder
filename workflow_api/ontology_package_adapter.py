"""Uninstalled, fixture-only compatibility for four explicit client-package operations.

Trusted dependencies are injected by tests. No source files, DataSources grants,
registration, startup hooks, external providers or free-form question handling.
"""
from copy import deepcopy
from datetime import date
import hashlib
from pathlib import Path
from . import sales_observation_projection as sales
from . import finance_observation_projection as finance
from . import operations_observation_projection as operations
from . import procurement_domain_projection as procurement
from .business_knowledge_model import canonical
from .capability_contracts import contract
from .client_packages import PACKAGE_INPUT, PACKAGE_OUTPUT, PackageEvidenceConnector
from .service import ApiFailure
from runtime.service import RuntimeService

VERSION='ontology-package-store-days.test.v1'
PACKAGE_ID='ontology-store-days-test-v1'
OPERATION='ontology.test.sales_actual.store_days'
SOURCE_ID='synthetic.sales_actual.store_days'
EVIDENCE=SOURCE_ID+'.evidence'
ANSWER=SOURCE_ID+'.answer'
BASELINE_SOURCE=deepcopy(sales.profile()['source'])
BASELINE_FORMULA=deepcopy(sales.REPORTING_FORMULAS['Store Days'])
BASELINE_FIELDS=deepcopy(sales.FIELDS)
sha=sales.fingerprint


def fail(code,status=422):raise ApiFailure(code,'The test-only ontology operation could not be validated.',status)


def code_pins():
    return {name:hashlib.sha256(path.read_bytes()).hexdigest() for name,path in (
      ('compatibility_adapter',Path(__file__)),('sales_adapter',Path(sales.__file__)),('finance_adapter',Path(finance.__file__)),
      ('operations_adapter',Path(operations.__file__)),('procurement_adapter',Path(procurement.__file__)),
      ('reference_helper',Path(procurement.h.__file__)))}


def check_fixture(fixture):
    if type(fixture) is not dict or set(fixture)!={'version','origin','scenario','rows','private_metadata'}:fail('ONTOLOGY_FIXTURE_INVALID')
    if fixture['version']!=VERSION or fixture['origin']!='synthetic_test_fixture' or fixture['scenario']!='SALES_ACTUAL':fail('ONTOLOGY_FIXTURE_SCOPE')
    if len(canonical(fixture).encode())>256*1024:fail('ONTOLOGY_FIXTURE_LIMIT')
    rows=fixture['rows']
    if type(rows) is not list or not 1<=len(rows)<=12:fail('ONTOLOGY_FIXTURE_IDENTITY')
    # Existing Sales partition validation enforces physical row uniqueness and one
    # original month. Equal values at different physical rows are never collapsed.
    page=sales.partition_manifest('SALES_ACTUAL',rows)
    try:month=date.fromisoformat(page['period'])
    except (ValueError,TypeError):fail('ONTOLOGY_FIXTURE_PERIOD')
    if month.day!=1 or not '2023-04-01'<=page['period']<='2026-01-01':fail('ONTOLOGY_FIXTURE_PERIOD')
    return page


def binding(fixture):
    if fixture.get("operation") in CROSS_OPERATIONS:return cross_binding(fixture)
    page=check_fixture(fixture)
    return {'source_id':SOURCE_ID,'mapping_ids':[EVIDENCE,ANSWER],'limit':1,'row_budget_bytes':80000,
      'operation':OPERATION,'version':VERSION,'origin':'synthetic_test_fixture','fixture_sha256':sha(fixture),
      'definition_source_sha256':sha(BASELINE_SOURCE),'definition_formula_sha256':sha(BASELINE_FORMULA),
      'selection_sha256':sha(page),'code_pins':code_pins()}


def build_package(fixture):
    """Return metadata only. Does not publish, install or register anything."""
    pinned=binding(fixture);operation=pinned['operation'];source_id=pinned['source_id']
    package_id=package_for(operation);version=pinned['version'];evidence=source_id+'.evidence';answer=source_id+'.answer'
    concept='SyntheticSourceObservation:'+operation
    cap=contract(operation,'retrieve_explicit_synthetic_partition',
      'Retrieve only the explicitly selected bounded synthetic source operation. Not a canonical KPI, complete population or real-source answer.',
      'tool',tool_operation='business.retrieve_package_evidence',effect='read',inputs=PACKAGE_INPUT,outputs=PACKAGE_OUTPUT,
      verify='mapped_evidence_and_coverage',domain='test_only_source_observations')
    cap['required_ontology']=[concept]
    return {'package_id':package_id,'revision':1,'client_id':'subway','domain':'test_only_source_observations',
      'ontology_version':version,'concepts':[{'id':concept,'label':'Synthetic source-specific test observation',
        'definition':'Source-specific structure; fixture instance evidence is test_only. All business policies remain unapproved.'}],
      'relationships':[],'source_mappings':[{'id':evidence,'concept':concept,'field':'evidence','source':source_id},
        {'id':answer,'concept':concept,'field':'answer','source':source_id}],
      'evidence_requirements':[{'capability_id':operation,'mapping_id':answer}],
      'capability_contracts':{operation:cap},'rules':[],'resource_bindings':{operation:pinned},
      'validation_requirements':['acyclic_dependencies','mapped_evidence','current_source_authority'],
      'memory_policy':{'enabled':False,'max_recommendations':1,'retention_seconds':3600}}


class FixtureStoreDaysProvider:
    """Current-auth provider over an ephemeral owned synthetic fixture only.

    owned_fixture returns the exact server-issued binding; it is not a DataSources
    lookup. The Sales definition manifest is supplied only after fixture authority.
    """
    def __init__(self,fixture,resolve_current,owned_fixture,load_fixture):
        self.expected=binding(fixture);self.resolve=resolve_current;self.owned=owned_fixture;self.load=load_fixture
        self.positions=check_fixture(fixture)['rows'];self.month=check_fixture(fixture)['period']
    def authorize(self,auth,pinned):
        current=sales.authority._authority(auth,self.resolve)
        RuntimeService.authorize(current,'workflow.execute',{'admin','builder'})
        if current['subject']!={'workspace_id':BASELINE_SOURCE['workspace_id'],'subject_id':BASELINE_SOURCE['owner_id']}:fail('ONTOLOGY_FIXTURE_DENIED',403)
        if pinned!=self.expected:fail('ONTOLOGY_BINDING_STALE',409)
        if not callable(self.owned) or self.owned(current,SOURCE_ID)!=self.expected:fail('ONTOLOGY_FIXTURE_DENIED',403)
        if code_pins()!=self.expected['code_pins']:fail('ONTOLOGY_CODE_STALE',409)
        if sales.profile()['source']!=BASELINE_SOURCE or sales.FIELDS!=BASELINE_FIELDS or sales.REPORTING_FORMULAS['Store Days']!=BASELINE_FORMULA:fail('ONTOLOGY_DEFINITION_STALE',409)
        return current
    def __call__(self,auth,pinned):
        current=self.authorize(auth,pinned);fixture=self.load() if callable(self.load) else None
        if fixture is None:
            payload=self.metadata();payload['diagnostics']=['FIXTURE_EVIDENCE_UNAVAILABLE'];payload['observations']=[];payload['calculation']=None
            payload['selected_population']['complete_selected_partition']=False
            answer=None
        else:
            if sha(fixture)!=pinned['fixture_sha256']:fail('ONTOLOGY_FIXTURE_STALE',409)
            page=check_fixture(fixture)
            # Unchanged Sales projection performs its own fresh-authority/source
            # checks. This closed callback represents fixture scope, never a live
            # database connection or permission to open the baseline workbook.
            out=sales.preview(current,self.resolve,lambda *_:deepcopy(BASELINE_SOURCE),deepcopy(fixture['rows']),
              deepcopy(sales.FORMULAS),scenario='SALES_ACTUAL',partition=page)
            observed=[deepcopy(x) for x in out['observations'] if x['metric_definition_ref']['id']==BASELINE_FIELDS['Store Days']]
            result=deepcopy(next(x for x in out['results'] if x['metric']=='Store Days'))
            instance={'origin':'synthetic_test_fixture','assertion_scope':'test_only','fixture_sha256':pinned['fixture_sha256'],'real_source_validation':False}
            for observation in observed:observation['instance_evidence']=deepcopy(instance)
            result['instance_evidence']=deepcopy(instance)
            payload=self.metadata();payload.update(observations=observed,calculation=result,
              adapter_partition=deepcopy(page),diagnostics=sorted({x['value']['value_state'].upper()+'_STORE_DAYS' for x in observed if x['value']['value_state']!='observed'}))
            answer=result['value'] if result['value_state']=='calculated' else None
        payload['technical_answer_ready']=answer is not None
        self.authorize(current,pinned)
        item={'id':sha([VERSION,pinned['fixture_sha256'],self.positions]),'evidence':payload,'answer':answer}
        if len(canonical(item).encode())>80000:fail('ONTOLOGY_EVIDENCE_LIMIT')
        return [item]
    def metadata(self):
        return {'version':VERSION,'origin':'synthetic_test_fixture','assertion_scope':'test_only',
          'instance_snapshot_id':'fixture-sha256:'+self.expected['fixture_sha256'],
          'definition_source':deepcopy(BASELINE_SOURCE),'definition_formula':deepcopy(BASELINE_FORMULA),
          'definition_evidence':'pinned_source_calculation_definition; business_policy_unapproved',
          'instance_evidence':'synthetic_adapter_check; not_real_source_validation',
          'identity_qualification':'adapter record_refs retain baseline source codec; instance identity is additionally fixture-qualified',
          'selected_population':{'excel_rows':list(self.positions),'month':self.month,'complete_selected_partition':True,
            'complete_source_population':False,'fixture_sha256':self.expected['fixture_sha256']},
          'canonical_kpi_approved':False,'business_policy_approved':False,'join_grants':[],
          'remaining_business_decisions':22,'conclusion_ready_meaning':'technical availability for these synthetic rows only'}


class OntologyPackageConnector:
    """Thin wrapper delegates dispatch/binding to existing PackageEvidenceConnector."""
    external_write=False
    retry_safe=True
    timeout=45
    def __init__(self,packages,*,delegate=None):self.packages=packages;self.delegate=delegate or PackageEvidenceConnector(packages)
    def reservation(self,grant):return self.delegate.reservation(grant)
    def bind_context(self,workflow,run,auth,node):
        return OntologyPackageConnector(self.packages,delegate=self.delegate.bind_context(workflow,run,auth,node))
    def invoke(self,grant,inputs,effect_id):
        if (type(inputs) is not dict or set(inputs)!={'package_id','revision','capability_id'}
            or inputs.get('capability_id') not in ALL_OPERATIONS or type(inputs['revision']) is not int
            or inputs['revision']!=1 or inputs['package_id']!=package_for(inputs['capability_id'])):fail('ONTOLOGY_OPERATION_UNSUPPORTED')
        try:return self.delegate.invoke(grant,inputs,effect_id)
        except ApiFailure as exc:
            if exc.code!='CLIENT_SOURCE_UNAVAILABLE':raise
            # Existing delegate already checked workflow package, scope and read
            # permissions. Unavailable transport cannot fabricate an answer.
            package=self.packages.get(self.delegate.auth,inputs['package_id'],1)
            operation=inputs['capability_id'];source_id=source_for(operation)
            return {'version_id':VERSION if operation==OPERATION else CROSS_VERSION,'knowledge_sha256':package['sha256'],'records':[],
              'coverage':{'state':'needs_input','conclusion_ready':False,'basis':'bounded_snapshot_sample','complete_dataset':False,
                'blocking_requirements':[{'fact_id':source_id+'.answer'}],'diagnostics':['PROVIDER_UNAVAILABLE'],
                'conclusion_ready_scope':'Technical availability only; synthetic fixture; no business policy approval.'}}


SUPPORTED_OBJECTIVE='Retrieve only the selected synthetic Sales Actual Store Days partition.'


def prepare_operation(composition,auth,request):
    """Closed internal test entry; never registered as an HTTP/API operation.

    Validate before BusinessComposition replaces tool inputs with package inputs.
    No keyword inference, free-form questions or caller-defined authority accepted.
    """
    required={'objective','request_key','planning_mode','client_package_id','client_package_revision','operations'}
    if type(request) is not dict or set(request)!=required:fail('ONTOLOGY_OPERATION_UNSUPPORTED')
    operation=request['operations'][0].get('capability_id') if type(request['operations']) is list and len(request['operations'])==1 and type(request['operations'][0]) is dict else None
    if type(operation) is not str or operation not in ALL_OPERATIONS:fail('ONTOLOGY_OPERATION_UNSUPPORTED')
    if (request['objective']!=objective_for(operation) or request['planning_mode']!='offline'
        or request['client_package_id']!=package_for(operation) or type(request['client_package_revision']) is not int
        or request['client_package_revision']!=1 or request['operations']!=[{'capability_id':operation,'inputs':{}}]):fail('ONTOLOGY_OPERATION_UNSUPPORTED')
    return composition.prepare(auth,deepcopy(request))


# Closed operation catalog, never registered at application startup.
CROSS_VERSION='ontology-package-cross-domain.test.v1'
CROSS_OPERATIONS={
 'ontology.test.finance_aop.ads':('finance','PL_AOP','ADS'),
 'ontology.test.operations_sales_actual.traffic':('operations','SALES_ACTUAL','Traffic'),
 'ontology.test.procurement.references':('procurement',None,None)}
ALL_OPERATIONS=frozenset({OPERATION,*CROSS_OPERATIONS})
HISTORICAL_PROCUREMENT={
 'receipt_sha256':'95ba6640fe1ec8b607bbed2cab13ceb07580835f6a6578ef5f22f14acd4643cc',
 'acceptance':'RECEIPT-BOUND COMPOSED ACCEPTANCE — NOT MONOLITHIC ACCEPTANCE',
 'matched_observations':73728,'reverse_only_stage_disagreements':27,
 'scope':'historical_real_source_evidence; not reproduced by synthetic fixtures'}


def source_for(operation):return SOURCE_ID if operation==OPERATION else 'synthetic.'+operation.removeprefix('ontology.test.')
def package_for(operation):return PACKAGE_ID if operation==OPERATION else 'ontology-test-'+operation.removeprefix('ontology.test.').replace('.','-')
def objective_for(operation):return SUPPORTED_OBJECTIVE if operation==OPERATION else 'Retrieve only the selected synthetic '+operation+' partition.'


def cross_definition(operation):
    domain,scenario,metric=CROSS_OPERATIONS[operation]
    if domain=='finance':return {'source':finance.source(scenario),'formula':deepcopy(finance.FORMULAS[metric]),'fields':deepcopy(finance.PROFILES[scenario]['fields']),'version':finance.VERSION}
    if domain=='operations':return {'source':operations.source(scenario),'definitions':operations.definitions(scenario),'version':operations.VERSION}
    return {'definitions':deepcopy(procurement.DEFINITIONS),'hashes':deepcopy(procurement.DEFINITION_HASHES),
      'mapping_sha256':procurement.h.MAPPING_SHA256,'architecture_sha256':procurement.h.ARCHITECTURE_SHA256,
      'version':procurement.VERSION,'historical_acceptance':deepcopy(HISTORICAL_PROCUREMENT)}


def cross_check(fixture):
    operation=fixture.get('operation');domain,scenario,_=CROSS_OPERATIONS[operation]
    keys={'version','origin','operation','private_metadata'}|({'sidecar','request'} if domain=='procurement' else {'scenario','rows'})
    if set(fixture)!=keys or fixture['version']!=CROSS_VERSION or fixture['origin']!='synthetic_test_fixture':fail('ONTOLOGY_FIXTURE_SCOPE')
    if len(canonical(fixture).encode())>256*1024:fail('ONTOLOGY_FIXTURE_LIMIT')
    if domain=='finance':
        if fixture['scenario']!=scenario:fail('ONTOLOGY_FIXTURE_SCOPE')
        return finance.partition(scenario,fixture['rows'])
    if domain=='operations':
        if fixture['scenario']!=scenario:fail('ONTOLOGY_FIXTURE_SCOPE')
        return operations.partition(scenario,fixture['rows'],0)
    sidecar=fixture['sidecar'];request=fixture['request']
    if (sidecar.get('version')!=procurement.VERSION or sidecar.get('origin')!='derived_negative_case'
        or any(r.get('assertion_scope')!='test_only' or r.get('instance_validation_basis')!='derived_negative_case' for r in sidecar['relationships'])
        or len(sidecar['records'])>25 or len(sidecar['relationships'])>50):fail('ONTOLOGY_FIXTURE_SCOPE')
    if (set(request)!={'root_record_ref','selected_REL_ids','max_depth','max_records','include_structural'}
        or type(request['max_depth']) is not int or not 0<=request['max_depth']<=2
        or type(request['max_records']) is not int or not 1<=request['max_records']<=25
        or request['include_structural'] is not True or type(request['selected_REL_ids']) is not list
        or not 1<=len(request['selected_REL_ids'])<=7):fail('ONTOLOGY_FIXTURE_SCOPE')
    return {'request':deepcopy(request),'selection_digest':sidecar['snapshot_manifest']['selection_digest']}


def cross_binding(fixture):
    page=cross_check(fixture);operation=fixture['operation'];source_id=source_for(operation)
    return {'source_id':source_id,'mapping_ids':[source_id+'.evidence',source_id+'.answer'],
      'limit':1,'row_budget_bytes':80000,'operation':operation,'version':CROSS_VERSION,
      'origin':'synthetic_test_fixture','fixture_sha256':sha(fixture),'selection_sha256':sha(page),
      'definition_sha256':sha(cross_definition(operation)),'code_pins':code_pins()}


class FixtureDomainProvider:
    """Compatibility only: fresh fixture authority, then unchanged domain resolver.

    Real source manifests below are definition context inside the unchanged adapter;
    only the exact ephemeral fixture is granted. No DataSources or join permission.
    """
    def __init__(self,fixture,resolve_current,owned_fixture,load_fixture):
        self.expected=cross_binding(fixture);self.operation=fixture['operation'];self.resolve=resolve_current
        self.owned=owned_fixture;self.load=load_fixture;self.definition=cross_definition(self.operation)
        self.page=cross_check(fixture)
    def authorize(self,auth,pinned):
        current=sales.authority._authority(auth,self.resolve)
        RuntimeService.authorize(current,'workflow.execute',{'admin','builder'})
        if current['subject']!={'workspace_id':'client-subway','subject_id':'subway-client'}:fail('ONTOLOGY_FIXTURE_DENIED',403)
        if pinned!=self.expected:fail('ONTOLOGY_BINDING_STALE',409)
        if not callable(self.owned) or self.owned(current,pinned['source_id'])!=self.expected:fail('ONTOLOGY_FIXTURE_DENIED',403)
        if code_pins()!=pinned['code_pins']:fail('ONTOLOGY_CODE_STALE',409)
        if sha(cross_definition(self.operation))!=pinned['definition_sha256']:fail('ONTOLOGY_DEFINITION_STALE',409)
        return current
    def __call__(self,auth,pinned):
        current=self.authorize(auth,pinned);fixture=self.load() if callable(self.load) else None
        instance={'origin':'synthetic_test_fixture','assertion_scope':'test_only','fixture_sha256':pinned['fixture_sha256'],'real_source_validation':False}
        payload={'version':CROSS_VERSION,'operation':self.operation,'instance_evidence':instance,
          'instance_snapshot_id':'fixture-sha256:'+pinned['fixture_sha256'],'definition':deepcopy(self.definition),
          'selected_population':deepcopy(self.page),'join_grants':[],'business_decisions_closed':0,
          'remaining_business_decisions':22,'canonical_policy_approved':False,'complete_source_population':False}
        answer=None
        if fixture is None:payload.update(diagnostics=['FIXTURE_EVIDENCE_UNAVAILABLE'],projection=None)
        else:
            if sha(fixture)!=pinned['fixture_sha256']:fail('ONTOLOGY_FIXTURE_STALE',409)
            cross_check(fixture);domain,scenario,metric=CROSS_OPERATIONS[self.operation]
            if domain=='procurement':
                sidecar=deepcopy(fixture['sidecar']);sources=sidecar['sources']
                out=procurement.preview(current,self.resolve,lambda actor,claim:next((deepcopy(s) for s in sources.values() if s['connection_id']==claim),None),sidecar,deepcopy(fixture['request']))
                # Retain the original typed records/parents and source provenance
                # separately from traversal refs; helper validates this closed input.
                payload['selected_records']=sidecar['records'];payload['sources']=sources
                answer='bounded_test_only_reference_traversal'
            else:
                adapter=finance if domain=='finance' else operations
                out=adapter.preview(current,self.resolve,lambda *_:deepcopy(self.definition['source']),scenario,deepcopy(fixture['rows']))
                used={'Revenue','Store Days'} if domain=='finance' else {metric,*operations.attributes(scenario)}
                out['observations']=[x for x in out['observations'] if x['field'] in used]
                out['results']=[x for x in out['results'] if x.get('metric',x.get('field'))==metric]
                calculation=out['results'][0];answer=calculation['value'] if calculation['value_state']=='calculated' else None
                if domain=='operations' and any(x['value_state']!='observed' for x in out['observations']):answer=None
            payload.update(projection=out,diagnostics=[])
        payload['technical_answer_ready']=answer is not None
        self.authorize(current,pinned)
        item={'id':sha([CROSS_VERSION,pinned['fixture_sha256'],self.page]),'evidence':payload,'answer':answer}
        if len(canonical(item).encode())>80000:fail('ONTOLOGY_EVIDENCE_LIMIT')
        return [item]
