"""Original query semantics survive router paraphrase and use one source pin."""
from copy import deepcopy
from tests.test_simpsons_recurring_queries import pipeline,automation,google_setup,connected,composition,investigation,retrieval,knowledge,reference,generation,foundation,auth,release,queries
from workflow_api.query_intent import grouped_counts,covers


def test_original_count_is_not_replaced_by_routed_status_context(pipeline):
    p=pipeline;route=p.router.interpreter('',{})
    route.update(intent_type='one_time',business_goal='Review line category context and available evidence.')
    route['recurrence'].update(kind='none',hour=None)
    p.router.interpreter=lambda *_:deepcopy(route)
    p.body['objective']='Review internal records. Count all lines by categoryID as general context. Search the web for general guidance. Email me the report.'
    seen=[];generate=p.f.general.simpsons_planning.generator
    p.f.general.simpsons_planning.generator=lambda scope,catalog:(seen.append(deepcopy(scope)) or generate(scope,catalog))
    result=p.router.prepare_intent(p.f.x.a,p.body)
    intent=result['intent'];batch=intent['simpsons_queries'];catalog=intent['data_query_catalog']
    assert 'Count all lines by categoryID' in seen[0]['internal_query']
    assert 'Search the web' not in seen[0]['internal_query']
    requirements=grouped_counts(seen[0]['internal_query'],catalog)
    assert requirements, [(d['name'],[f['name'] for f in d['fields']]) for d in catalog['datasets']]
    assert all(any(covers(q,r) for q in batch['queries'].values()) for r in requirements)
    assert {q['base_dataset_id'] for q in batch['queries'].values()} <= {d['dataset_id'] for d in catalog['datasets']}
    assert not p.searches and not p.f.http.sent


def test_missing_grouped_count_is_corrected_before_draft_preparation(queries):
    from types import SimpleNamespace
    from workflow_api.simpsons_planning import SimpsonsPlanning
    from workflow_api.query_intent import count_query
    from tests.test_data_queries import plan
    from tests.test_data_relationships import auth as actor_auth
    actor=actor_auth();catalog=queries.catalogue(actor)
    scope={'internal_query':'Read available line evidence. Count all invoice lines by categoryID as general context.','date_filters':[]}
    detail=plan();detail.update(fields=['pg_lines_categoryID'],metrics=[],group_by=[])
    good=count_query({'dataset_id':'pg_lines','field_id':'pg_lines_categoryID'})
    calls=[]
    def generator(objective,catalog):
        calls.append(deepcopy(objective))
        return {'queries':[deepcopy(detail if len(calls)==1 else good)],'clarification':'','limitations':[]}
    planner=SimpsonsPlanning(SimpleNamespace(workflow_queries=SimpleNamespace(queries=queries)),{},generator=generator)
    result=planner.prepare(actor,scope,catalog)
    assert len(calls)==2 and calls[1]['correction']['details']['requirement']=='grouped_count'
    assert result['queries']['query_0']['metrics'][0]['op']=='count'
    assert not queries.reader.calls
