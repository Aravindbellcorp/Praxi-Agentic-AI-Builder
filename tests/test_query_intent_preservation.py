"""Original analytical intent, exact counts, stage-scoped notes and one catalogue."""
from copy import deepcopy
from types import SimpleNamespace
import pytest
from jsonschema import Draft202012Validator
from tests.test_data_queries import queries
from tests.test_data_relationships import auth
from tests.test_workflow_readiness import context
from workflow_api.query_intent import grouped_counts,count_query,covers,bind_catalog,ensure_count_actions
from workflow_api.readiness import assess,review_projection
from workflow_api.service import ApiFailure

CATALOG={'datasets':[{'dataset_id':'tickets','name':'tickets','fields':[{'field_id':'ticket_status','name':'status'}]}]}


@pytest.mark.parametrize('text',[
    'Count all tickets by status as general context.',
    'Investigate records. Count all tickets by recorded status, including missing statuses separately.',
])
def test_unambiguous_source_wide_count_has_exact_grouping_and_population(text):
    required=grouped_counts(text,CATALOG)
    assert required==[{'dataset_id':'tickets','field_id':'ticket_status'}]
    query=count_query(required[0])
    assert covers(query,required[0]) and query['metrics'][0]['expression']==''
    for mutation in ('detail','filter','count_field','extra_group'):
        wrong=deepcopy(query)
        if mutation=='detail':wrong.update(fields=['ticket_status'],metrics=[],group_by=[])
        elif mutation=='filter':wrong['filters']=[{'field_id':'ticket_status','op':'not_null','value':None}]
        elif mutation=='count_field':wrong['metrics'][0]['expression']='ticket_status'
        else:wrong['group_by'].append('other')
        assert not covers(wrong,required[0])


@pytest.mark.parametrize('text',[
    'Do not count all tickets by status.',
    'Count all smoke tickets by status as general context.',
    'Count all approved tickets by status.',
    'Count all tickets by status where hours exceed 10.',
    'Last month. Count all tickets by status.',
    'Count all tickets by status and priority.',
])
def test_ambiguous_or_narrower_requests_are_not_broadened(text):
    assert not grouped_counts(text,CATALOG)


def test_source_alias_requires_an_authorized_mapping():
    text='Count all complaint tickets by status as general context.'
    assert not grouped_counts(text,CATALOG)
    catalog=deepcopy(CATALOG);catalog['confirmed_business_mappings']=[{'node_id':'tickets','entity_name':'complaint'}]
    assert grouped_counts(text,catalog)==[{'dataset_id':'tickets','field_id':'ticket_status'}]


@pytest.mark.parametrize('native',[False,True])
def test_count_fallback_feeds_internal_report_and_never_public_query(native):
    cid='tool.subway_query' if native else 'tool.workflow_data_query'
    values={'subway_query_catalog' if native else 'data_query_catalog':{'sources' if native else 'datasets':deepcopy(CATALOG['datasets'])}}
    context={'validated_context':values,'user_values':{},'configuration':{},'evidence':{}}
    read=dict(action_id='internal',capability_id=cid,depends_on=[],bindings=[],optional=False,when=None)
    report=dict(action_id='report',capability_id='content.prepare',depends_on=['internal'],bindings=[],evidence_references=['internal'])
    public=dict(action_id='public_query',capability_id='content.prepare',depends_on=[],bindings=[],evidence_references=[])
    actions=[read,report,public]
    ensure_count_actions(actions,{cid:{}},context,'Count all tickets by status as general context.')
    added=actions[-1];aid=added['action_id']
    assert aid in report['depends_on'] and aid in report['evidence_references']
    assert public['depends_on']==[] and public['evidence_references']==[]
    assert added['required_approvals']==[] and added['budget']['max_retries']==0
    query=values['required_source_counts'][aid]
    if native:
        from workflow_api.subway_queries import QUERY
    else:
        from workflow_api.data_queries import SCHEMA as QUERY
    assert not list(Draft202012Validator(QUERY).iter_errors(query))
    ensure_count_actions(actions,{cid:{}},context,'Count all tickets by status as general context.')
    assert len(actions)==4


def test_rebinding_uses_authorized_snapshot_without_reranking(queries,monkeypatch):
    actor=auth();catalog=queries.catalogue(actor)
    monkeypatch.setattr(queries,'catalogue',lambda *_:pytest.fail('Must not rerank the source subset'))
    assert bind_catalog(queries,actor,catalog)==catalog
    changed=deepcopy(catalog);changed['datasets'][0]['fields'][0]['name']='invented'
    with pytest.raises(ApiFailure) as error:bind_catalog(queries,actor,changed)
    assert error.value.code=='DATA_QUERY_STALE' and not queries.reader.calls


def test_authorized_count_executes_complete_population_including_null(queries):
    actor=auth();catalog=queries.catalogue(actor)
    required=grouped_counts('Count all lines by categoryID as general context.',catalog)
    assert len(required)==1
    queries.reader.rows['pg_lines'].append({'pg_lines_categoryID':None,'pg_lines_price':1,'pg_lines_qty':1,'pg_lines_discount':0})
    query=count_query(required[0]);saved=queries.save_typed_plan(actor,'All line statuses as general context',query,context_hash=catalog['context_hash'])
    result=queries.execute(actor,{'plan_id':saved['plan_id']})
    assert result['matched_rows']==4 and sum(int(r['record_count']) for r in result['rows'])==4
    assert any(r['pg_lines_categoryID'] is None for r in result['rows'])


def test_internal_query_exclusions_are_projected_as_stage_specific(context):
    service,workflow,actor=context
    notes=['Public research and external actions are excluded from internal queries.']
    actions=[dict(action_id='public_search',capability_id='tool.supplier_web_search',depends_on=[],bindings=[])]
    projection=review_projection(workflow,actions,{}, {},{'source_query_limitations':notes})
    assert projection['source_query_limitations']==notes
    assert projection['source_query_limitation_scope']['applies_to']=='internal_source_queries_only'
    assert projection['actions'][0]['action_id']=='public_search'


def test_readiness_blocks_query_outside_the_pinned_catalogue(context):
    service,workflow,actor=context
    service.workflow_queries=SimpleNamespace(queries=SimpleNamespace(context=lambda *_:({},),validate=lambda *_:None))
    workflow['metadata']['action_binding_context']={'validated_context':{'data_query_catalog':{'datasets':[{'dataset_id':'authorized'}]},'reviewed_query':{'base_dataset_id':'other','joins':[]}}}
    with service.store.transaction(write=False) as db:report=assess(service,workflow,actor,db)
    assert not report['ready'] and any(i['resource']=='DATA_QUERY_SCOPE_DENIED' for i in report['issues'])


def test_structural_count_check_does_not_silently_accept_a_detail_sample():
    from workflow_api.query_intent import require_count_coverage
    request='Count all complaint tickets by status as general context.'
    # The modifier is not an authorized alias, so construction is deliberately disabled.
    assert not grouped_counts(request,CATALOG)
    detail={'base_dataset_id':'tickets','fields':['ticket_status'],'group_by':[],'metrics':[],'filters':[],'limit':500}
    with pytest.raises(ApiFailure,match='grouped COUNT'):require_count_coverage(request,[detail],CATALOG)
    # This proves aggregate structure only; it does not authorize a semantic mapping.
    require_count_coverage(request,[count_query({'dataset_id':'tickets','field_id':'ticket_status'})],CATALOG)
