"""Conditional evidence is disclosed; unsupported mandatory scope stays blocked."""
from copy import deepcopy
from types import SimpleNamespace
import json
import pytest
from tests.test_workflow_readiness import context,model_issue
from tests.test_connected_action_plans import connected,composition,investigation,retrieval,knowledge,reference,generation,foundation,auth,release
from workflow_api.readiness import assess,review_projection,projection_hash,model_review
from workflow_api.planning_defaults import EVIDENCE_GUIDANCE


def test_projection_preserves_disclosures_and_compiled_policy(context):
    s,w,a=context
    action={'action_id':'report','capability_id':'content.prepare','depends_on':[],'bindings':[]}
    node={'node_id':'report','kind':'agent','agent_id':'reporter'}
    w['nodes'].append(node)
    w['agents'].append({'agent_id':'reporter','instructions':EVIDENCE_GUIDANCE})
    notes=['Only source-wide aggregates; no verified symptom filter.','No authorized bulletin source.']
    p=review_projection(w,[action],{}, {},{'source_query_limitations':notes})
    assert p['source_query_limitations']==notes
    assert p['evidence_handling']['report']['conditional_scope_guidance'] is True
    w['agents'][-1]['instructions']='No scope policy'
    other=review_projection(w,[action],{}, {},{'source_query_limitations':notes})
    assert projection_hash(p)!=projection_hash(other)


def test_old_semantic_cache_is_reassessed(context):
    s,w,a=context;calls=[]
    s.planner.provider.review_requirements=lambda *args:(calls.append(args) or {'issues':[],'covered_requirements':[]})
    with s.store.transaction(write=False) as db:r=assess(s,w,a,db,semantic=True)
    # Reproduce the pre-release projection, which omitted these policy facts.
    p=review_projection(w,[],{}, {},{})
    for k in ('evidence_handling','source_query_limitations','report_limitations','assessment_policy_version'):p.pop(k)
    r['review_projection_sha256']=projection_hash(p)
    w['metadata']['validation_report']=r
    with s.store.transaction(write=False) as db:assert assess(s,w,a,db,semantic=True)['ready']
    assert len(calls)==2


@pytest.mark.parametrize('phase,blocked',[('runtime_evidence',False),('configuration',True)])
def test_conditional_wording_does_not_override_mandatory_findings(context,phase,blocked):
    s,w,a=context
    w['metadata']['original_objective']='Use available evidence; calculate scoped metrics where supported and explain missing evidence.'
    s.planner.provider.review_requirements=lambda *_:{'issues':[model_issue(phase,'Missing source mapping')],'covered_requirements':[]}
    with s.store.transaction(write=False) as db:r=assess(s,w,a,db,semantic=True)
    assert r['ready'] is not blocked


def test_new_content_agents_receive_scope_policy(connected):
    f=connected
    doc=f.c.prepare_actions(f.x.a,deepcopy(f.request))
    w=f.c.workflow(f.x.a,doc['composition_id'])
    nodes={n['node_id']:n for n in w['nodes']}
    agents={a['agent_id']:a for a in w['agents']}
    content=[a for a in w['metadata']['connected_action_plan']['actions'] if a['capability_id']=='content.prepare']
    assert content
    for a in content:assert EVIDENCE_GUIDANCE in agents[nodes[a['action_id']]['agent_id']]['instructions']


def test_model_assessor_gets_original_conditions_and_metadata_only(monkeypatch):
    captured={}
    def respond(client,**kwargs):
        captured.update(kwargs)
        return SimpleNamespace(status='completed',output_text=json.dumps({'issues':[],'covered_requirements':[]}))
    monkeypatch.setattr('runtime.execution_control.controlled_response',respond)
    provider=SimpleNamespace(_client=object(),model='controlled',timeout_seconds=20)
    objective='Use available bulletins and scoped metrics where supported; explain missing evidence.'
    model_review(provider,objective,{'source_query_limitations':['No authorized bulletin source.']})
    assert EVIDENCE_GUIDANCE in captured['input'][0]['content']
    assert json.loads(captured['input'][1]['content'])['objective']==objective
    assert 'NONBLOCKING runtime_evidence' in captured['input'][0]['content']


def test_existing_draft_scope_notes_are_not_lost(context):
    s,w,a=context
    notes=['Unfiltered FOCS metrics are not symptom-specific.']
    w['metadata']['overview_intent']={'simpsons_queries':{'limitations':notes}}
    projection=review_projection(w,[],{}, {},{})
    assert projection['source_query_limitations']==notes
