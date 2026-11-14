"""Actual context paths, type-safe draft normalization and bounded correction."""
from copy import deepcopy
from types import SimpleNamespace
import json
import pytest
from workflow_api.action_bindings import supplied_paths,context_paths,binding_value,normalize_context_path
from workflow_api.goal_inputs import bind_internal
from runtime.service import RuntimeFailure
from tests.test_connected_action_plans import connected,composition,investigation,retrieval,knowledge,reference,generation,foundation,auth,release,proposal,bind
from tests.test_overview_planning_queue import queued,google_setup


def normalize(path,value=None,key='source',section='validated_context',target_type='object'):
    kind={'user_values':'literal','validated_context':'context','configuration':'configuration','evidence':'evidence'}[section]
    ctx={k:{} for k in ('user_values','validated_context','configuration','evidence')}
    ctx['validated_context']['goal']='Controlled binding inspection'
    ctx[section][key]={'payload':{'code':'private-business-value'}} if value is None else deepcopy(value)
    b=dict(kind=kind,key=key,path=path,target=['data'])
    actions=[dict(action_id='read',capability_id='tool.fixture',bindings=[b],depends_on=[])]
    contract=dict(kind='tool',supported_operation='fixture.read',input_schema={'type':'object','properties':{'data':{'type':target_type}}})
    bind_internal(actions,{'tool.fixture':contract},ctx,{},lambda *_:'fixture','test')
    return actions[0]['bindings'][0],ctx


@pytest.mark.parametrize('section',['user_values','validated_context','configuration','evidence'])
@pytest.mark.parametrize('wrapper',['key','namespace','root'])
def test_exact_redundant_wrappers_resolve_without_changing_source(section,wrapper):
    prefix=['source'] if wrapper=='key' else [section,'source'] if wrapper=='namespace' else ['binding_context',section,'source']
    b,ctx=normalize(prefix+['payload'],section=section)
    assert b['path']==['payload'] and b['key']=='source'
    assert binding_value(b,ctx,{})=={'code':'private-business-value'}
    records=ctx['validated_context']['binding_path_repairs']
    assert records[0]['original_path']==prefix+['payload'] and records[0]['applied']
    assert 'private-business-value' not in json.dumps(records)


def test_existing_nested_value_wins_over_wrapper_guess():
    b,ctx=normalize(['source','payload'],value={'source':{'payload':{'actual':1}},'payload':{'other':2}})
    assert b['path']==['source','payload']
    assert binding_value(b,ctx,{})=={'actual':1}
    assert not ctx['validated_context'].get('binding_path_repairs')


@pytest.mark.parametrize('path,value,key,target_type',[
    (['missing'],{'payload':{}},'source','object'),
    (['source'],[{'payload':{}}],'source','string'),
])
def test_invalid_incompatible_or_ambiguous_paths_remain_rejected(path,value,key,target_type):
    b,ctx=normalize(path,value=value,key=key,target_type=target_type)
    assert b['path']==path and not ctx['validated_context'].get('binding_path_repairs')
    with pytest.raises(RuntimeFailure):binding_value(b,ctx,{})


def test_actual_paths_have_no_values_or_imagined_array_elements():
    value={'empty':[],'items':[{'id':'secret-content'}],'_private':{'x':1}}
    paths=supplied_paths(value)
    assert ['empty',0] not in paths['paths'] and ['items',0,'id'] in paths['paths']
    assert 'secret-content' not in json.dumps(paths) and '_private' not in json.dumps(paths)
    bounded=supplied_paths(list(range(100)),maximum=4)
    assert bounded['truncated'] and len(bounded['paths'])==4
    assert context_paths({'user_values':{'recipient':'private@example.test'}})['user_values']['recipient']['paths']==[[]]


def test_generated_bad_context_path_gets_exact_bounded_correction(connected):
    f=connected;correct=proposal(f.prepared)
    correct.update(actions=correct['actions'][:2],completion_criteria=['analysis'])
    correct['actions'][1]['bindings']=[bind('literal','data','evidence_input')]
    wrong=deepcopy(correct);wrong['actions'][1]['bindings'][0]['path']=['not_declared']
    contexts=[]
    def selector(goal,ctx):
        contexts.append(deepcopy(ctx))
        return deepcopy(wrong if len(contexts)==1 else correct)
    f.general.planner.provider=SimpleNamespace(plan_actions=selector)
    request=deepcopy(f.request);request.pop('action_plan');request['automatic_inputs']=True
    request['user_values']['evidence_input']={'record':{'code':'private-business-value'}}
    doc=f.c.prepare_actions(f.x.a,request)
    assert doc['composition_id'] and len(contexts)==2
    assert ['record','code'] in contexts[0]['context_binding_paths']['user_values']['evidence_input']['paths']
    issue=contexts[1]['validation_feedback']['binding_issue']
    assert issue['action_id']=='analysis' and issue['path']==['not_declared']
    assert ['record','code'] in issue['supplied_paths']['paths']
    assert 'private-business-value' not in json.dumps(issue)
    assert not f.http.sent and f.http.write_count==0


def test_persistent_bad_path_has_safe_location_and_no_unbounded_retry(connected):
    f=connected;wrong=proposal(f.prepared);wrong.update(actions=wrong['actions'][:2],completion_criteria=['analysis'])
    wrong['actions'][1]['bindings']=[bind('literal','data','evidence_input',path=['missing'])]
    calls=[]
    f.general.planner.provider=SimpleNamespace(plan_actions=lambda *args:(calls.append(args) or deepcopy(wrong)))
    request=deepcopy(f.request);request.pop('action_plan');request.update(automatic_inputs=True)
    request['user_values']['evidence_input']={'record':{'code':'private-business-value'}}
    with pytest.raises(RuntimeFailure) as error:f.c.prepare_actions(f.x.a,request)
    assert len(calls)==2 and error.value.field=='action_plan.actions[1].bindings[0].path'
    assert error.value.code=='ACTION_BINDING_INVALID' and not f.http.sent and f.http.write_count==0


def test_planning_queue_persists_safe_binding_location(queued):
    service,router,auth,jobs,body,request,seen=queued
    def fail(*args,**kwargs):
        error=RuntimeFailure('ACTION_BINDING_INVALID','Binding path does not reference a declared value.',422)
        error.field='action_plan.actions[1].bindings[0].path'
        raise error
    router.handle=fail
    job=jobs.submit(request,auth);assert jobs.tick()
    result=jobs.get(job['job_id'],auth)
    assert result['state']=='failed'
    assert result['result']['data']['error']['field']=='action_plan.actions[1].bindings[0].path'


def test_ambiguous_namespace_is_not_normalized():
    binding=dict(kind='context',key='validated_context',path=['validated_context','validated_context','leaf'],target=['data'])
    context={'validated_context':{'validated_context':{'validated_context':{'leaf':{}},'leaf':{}}}}
    assert normalize_context_path(binding,context,target_schema={'type':'object'}) is None
    assert binding['path']==['validated_context','validated_context','leaf']


def test_draft_path_repair_is_visible_in_compiled_workflow(connected):
    f=connected;request=deepcopy(f.request);request['automatic_inputs']=True
    request['action_plan']['actions']=request['action_plan']['actions'][:2]
    request['action_plan']['completion_criteria']=['analysis']
    request['user_values']['evidence_input']={'record':{'code':'private-business-value'}}
    request['action_plan']['actions'][1]['bindings']=[bind('literal','data','evidence_input',path=['evidence_input','record'])]
    doc=f.c.prepare_actions(f.x.a,request)
    workflow=f.c.workflow(f.x.a,doc['composition_id'])
    repairs=workflow['metadata']['validation_repairs']
    assert any(r['original_path']==['evidence_input','record'] and r['corrected_path']==['record'] for r in repairs)
    assert doc['binding_context']['user_values']['evidence_input']==request['user_values']['evidence_input']
    assert not f.http.sent and f.http.write_count==0


def test_explicit_plan_cannot_use_source_without_declared_dependency(connected):
    f=connected;request=deepcopy(f.request)
    request['action_plan']['actions']=request['action_plan']['actions'][:2]
    request['action_plan']['completion_criteria']=['analysis']
    request['action_plan']['actions'][1]['depends_on']=[]
    with pytest.raises(RuntimeFailure) as error:f.c.prepare_actions(f.x.a,request)
    assert error.value.code=='ACTION_BINDING_INVALID'
    assert not f.http.sent and f.http.write_count==0
