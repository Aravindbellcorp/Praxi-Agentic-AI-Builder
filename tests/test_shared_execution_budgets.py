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
 import json, subprocess
 import runtime.supplier_search as search
 original=search.backend_search;calls=[];processes=[]
 class Process:
  stdin=stdout=SimpleNamespace(close=lambda:None)
  def __init__(self):self.returncode=None;self.backend=None;self.killed=False
  def communicate(self,input=None,**kwargs):
   if input is not None:self.backend=json.loads(input)['backend'];calls.append(self.backend)
   if self.backend=='bing_rss':raise subprocess.TimeoutExpired('isolated-worker',.01)
   self.returncode=0
   return json.dumps({'outcome':'success','rows':[{'title':'Public evidence','href':'https://example.org/source','body':'Public snippet'}]}),''
  def poll(self):return self.returncode
  def kill(self):self.killed=True;self.returncode=-9
  def wait(self,**kwargs):return self.returncode
 def launch(*args,**kwargs):
  process=Process();processes.append(process);return process
 monkeypatch.setattr(subprocess,'Popen',launch)
 monkeypatch.setattr(search,'backend_search',lambda inputs,backend,deadline,diagnostic:original(inputs,backend,min(deadline,time.monotonic()+.05),diagnostic))
 class Search(SupplierSearchConnector):search_lock=threading.Lock();next_search=0
 result=Search(SEARCH).execute(None,dict(query='public engine smoke guidance',region='in-en',max_results=3),'test',time.monotonic()+5)
 assert result['results'][0]['url']=='https://example.org/source' and calls[:2]==['bing_rss','yahoo']
 assert processes[0].killed and processes[0].poll()==-9


def test_generated_budgets_cover_every_tool_and_large_multistep_plan(connected):
 f=connected;body=deepcopy(f.request);proposal=body.pop('action_plan')
 f.general.planner.provider=SimpleNamespace(plan_actions=lambda *_:deepcopy(proposal))
 doc=f.c.prepare_actions(f.x.a,body);plan=doc['action_plan']
 assert plan['constraints']['max_seconds']>600
 for a in plan['actions']:
  assert a['budget']['timeout_seconds']>=240
 assert plan['constraints']['max_seconds']==sum(a['budget']['timeout_seconds'] for a in plan['actions'])+30
