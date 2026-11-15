"""Exact link handling and correction of a clamped model pass; no provider calls."""
from copy import deepcopy
from contextlib import contextmanager
from types import SimpleNamespace
import pytest
from runtime.content_links import urls,supply,render
from runtime.action_plans import validate_content
from runtime.graph import GraphRunner
from runtime.service import RuntimeFailure


@pytest.mark.parametrize('text',[
 '[Reference](https://example.org/guide_(diesel)?a=1&b=2).',
 '<a href="https://example.org/guide_(diesel)?a=1&amp;b=2">Reference</a>',
 'Reference: https://example.org/guide_(diesel)?a=1&b=2',
])
def test_formatting_preserves_actual_path_and_query(text):
 assert urls(text)=={'https://example.org/guide_(diesel)?a=1&b=2'}


def inputs():
 return dict(data=dict(results=[dict(url='https://example.org/guide_(diesel)?a=1&b=2')]),instructions='Prepare review',source_references=['search'])


def workflow():return dict(metadata=dict(connected_action_plan=dict(actions=[dict(action_id='content',capability_id='content.prepare')])))


def test_tokens_render_exact_sources_before_validation():
 data=inputs();supply(data);ref=data['data']['source_link_references'][0]
 output=dict(description='Source: '+ref['token'],source_references=['search'],assumptions=[])
 validate_content(workflow(),dict(node_id='content'),output,data)
 assert output['description']=='Source: https://example.org/guide_(diesel)?a=1&b=2'
 again=deepcopy(output);validate_content(workflow(),dict(node_id='content'),output,data);assert output==again


@pytest.mark.parametrize('bad',['https://evil.example/guide','https://example.org/guide_(diesel)?a=1&b=3','https://example.org/guide_(diesel)?a=1&b=2&utm=madeup','{{PRAXI_SOURCE_URL_999}}'])
def test_unknown_links_queries_and_tokens_still_fail(bad):
 data=inputs();supply(data)
 with pytest.raises(RuntimeFailure) as error:validate_content(workflow(),dict(node_id='content'),dict(description=bad,source_references=['search']),data)
 assert error.value.code=='ACTION_CONTENT_UNVERIFIED'


def test_reference_list_cannot_authorize_its_own_invented_link():
 data=inputs();supply(data);data['data']['source_link_references'][0]['url']='https://evil.example'
 assert not render(dict(description='{{PRAXI_SOURCE_URL_001}}'),data)


@pytest.mark.parametrize('calls,repeat',[(1,False),(2,False),(10,True)])
def test_clamped_pass_uses_reviewed_call_allowance_for_one_correction(calls,repeat):
 limits=dict(max_llm_calls=calls,max_tool_calls=0,max_tokens=1000,max_estimated_cost_usd=1,timeout_seconds=300,max_retries=0)
 root=dict(agent_id='agent',limits=limits,output_schema=dict(type='object'))
 w=workflow();w.update(agents=[root],execution_policy=dict(limits=dict(max_llm_calls=20,timeout_seconds=300)))
 w['metadata']['adaptive_control']=dict(kind='workflow-investigation')
 run=dict(workflow_id='wf',workflow_version=1,status='running',created_at=0,usage=dict(agent=dict(llm_calls=0,tokens=0,estimated_cost_usd=0),workflow=dict(llm_calls=0)),execution_preferences={})
 events=[];seen=[]
 class Store:
  @contextmanager
  def transaction(self,**kwargs):yield None
 class Adapter:
  external_write=False
  def reservation(self,a):return dict(llm_calls=1,tokens=a['limits']['max_tokens'],estimated_cost_usd=0)
  def invoke(self,a,params,ref):
   seen.append(a);run['usage']['agent']['llm_calls']+=1;run['usage']['workflow']['llm_calls']+=1
   bad=repeat or len(seen)==1
   return dict(description='https://evil.example' if bad else '{{PRAXI_SOURCE_URL_001}}',source_references=['search'])
 rt=SimpleNamespace(store=Store(),load=lambda *a:run,owns_execution=lambda *a:True,workflows=SimpleNamespace(),revision=lambda *a:None,clock=lambda:0,enforce_usage_budgets=True,save=lambda *a:None,event=lambda db,r,t,details:events.append(t))
 runner=GraphRunner(rt);runner.reserve=lambda *args:None
 data=inputs();supply(data);binding=GraphRunner.model_pass_binding(root,dict(capability_id='content.prepare'),w,run)
 assert binding['limits']['max_llm_calls']==1
 if calls==1 or repeat:
  with pytest.raises(RuntimeFailure):runner.invoke_agent_with_feedback(Adapter(),binding,data,'r',{},'worker',w,dict(node_id='content'),'ref')
 else:
  output=runner.invoke_agent_with_feedback(Adapter(),binding,data,'r',{},'worker',w,dict(node_id='content'),'ref')
  assert output['description'].startswith('https://example.org/')
 assert len(seen)==(1 if calls==1 else 2)
 assert events.count('agent.correction')==(0 if calls==1 else 1)
