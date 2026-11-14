"""Shared clock and bounded SDK tests, no live search/model/provider calls."""
from copy import deepcopy
import json,time,threading
from pathlib import Path
from types import SimpleNamespace
import pytest
from runtime.timing import elapsed,agent_elapsed,begin_agent,end_agent,resume_query_clock,transition
from runtime.service import RuntimeFailure
from runtime.supplier_search import SEARCH,SupplierSearchConnector
from tests.test_connected_action_plans import connected,composition,investigation,retrieval,knowledge,reference,generation,foundation,auth,release


def test_agent_counts_only_its_invocations_across_other_agents_and_restart():
 r=dict(created_at=0,timing_mode='active-v1',agent_timing_version=1,inactive_seconds=0)
 begin_agent(r,'master',1);begin_agent(r,'child',2)
 end_agent(r,'child',5);end_agent(r,'master',6)
 r=json.loads(json.dumps(r))
 assert agent_elapsed(r,'master',100)==5 and agent_elapsed(r,'child',100)==3
 begin_agent(r,'child',100);end_agent(r,'child',104)
 assert agent_elapsed(r,'child',1000)==7 and agent_elapsed(r,'master',1000)==5


def test_query_and_approval_waits_do_not_double_count_or_consume_agents():
 r=dict(created_at=0,timing_mode='active-v1',agent_timing_version=1,inactive_seconds=0)
 begin_agent(r,'reader',1);end_agent(r,'reader',3);r['query_inactive_since']=4
 assert elapsed(r,500)==4 and agent_elapsed(r,'reader',500)==2
 transition(r,'paused_for_approval',500)
 assert elapsed(r,1000)==4
 transition(r,'running',1000)
 assert elapsed(r,1002)==6
 begin_agent(r,'reader',1002);end_agent(r,'reader',1004)
 assert agent_elapsed(r,'reader',5000)==4


def test_hung_search_sdk_is_bounded_and_falls_back_without_live_calls(monkeypatch):
 import runtime.execution_control as control
 original=control.guarded_call;release=threading.Event();calls=[]
 class Fake:
  def __enter__(self):return self
  def __exit__(self,*args):pass
  def text(self,*args,**kwargs):
   calls.append(kwargs['backend'])
   if kwargs['backend']=='auto':release.wait(1);raise TimeoutError('SDK advisory timeout ignored')
   return [{'title':'Public evidence','href':'https://example.org/source','body':'Public snippet'}]
 monkeypatch.setattr('ddgs.DDGS',lambda **kwargs:Fake())
 # Scale down only the isolated test's time, keeping the actual bounded-call path.
 def bounded(check,invoke,**kwargs):
  try:return original(check,invoke,**{**kwargs,'timeout':.05})
  except RuntimeFailure:
   release.set();time.sleep(.01);raise
 monkeypatch.setattr(control,'guarded_call',bounded)
 SupplierSearchConnector.next_search=0
 monkeypatch.setattr('runtime.supplier_search.time.sleep',lambda _:None)
 # Avoid rate-delay effects in the fixture.
 class Search(SupplierSearchConnector):search_lock=threading.Lock();next_search=0
 try:
  result=Search(SEARCH).execute(None,dict(query='public engine smoke guidance',region='in-en',max_results=3),'test',time.monotonic()+30)
 finally:release.set()
 assert result['results'][0]['url']=='https://example.org/source' and calls[:2]==['auto','bing']


def test_generated_budgets_cover_every_tool_and_large_multistep_plan(connected):
 f=connected;body=deepcopy(f.request);proposal=body.pop('action_plan')
 f.general.planner.provider=SimpleNamespace(plan_actions=lambda *_:deepcopy(proposal))
 doc=f.c.prepare_actions(f.x.a,body);plan=doc['action_plan']
 assert plan['constraints']['max_seconds']>600
 for a in plan['actions']:
  assert a['budget']['timeout_seconds']>=240
 assert plan['constraints']['max_seconds']==sum(a['budget']['timeout_seconds'] for a in plan['actions'])+30
