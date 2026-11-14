"""Run before consent: actual graph/Registry/CrewAI and offline provider transports."""
from copy import deepcopy
from types import SimpleNamespace
import pytest
from tests.test_calendar_action_routing import automation,google_setup,source_free_route,propose,router,NOW,GOAL
from tests.test_connected_action_plans import connected,composition,investigation,retrieval,knowledge,reference,generation,foundation,auth,release,decide,stored,action,bind
from tests.test_business_composition import install_external
from workflow_api.run_entry import start
from runtime.service import RuntimeFailure


def begin(f,request):
 a=f.x.a;a['roles']=sorted(set(a['roles'])|{'admin'});a['permissions']=sorted(set(a['permissions'])|{'workflow.validate','workflow.edit'})
 doc=f.c.prepare_actions(a,request);w=f.c.workflow(a,doc['composition_id'])
 saved=f.general.handle(dict(request_id='save_direct',operation='save_workflow_version',idempotency_key='save_direct_1234',payload=dict(workflow_id=w['workflow_id'],workflow_version=1,base_version=0,workflow=w)),a)
 assert saved['status']==200,saved
 f.general.worker_authenticate=lambda workspace,owner:deepcopy(a) if (workspace,owner)==(a['subject']['workspace_id'],a['subject']['subject_id']) else None
 req=dict(request_id='run_direct',operation='execute_workflow',idempotency_key='run_direct_1234',payload=dict(workflow_id=w['workflow_id'],workflow_version=1,inputs={}))
 run=start(f.general,req,a)
 assert run['status']=='queued'
 return w,req,f.runner.advance(run['run_id'],a)


def test_sheet_analysis_finishes_before_first_approval_and_rejection_never_writes(connected):
 f=connected;request=deepcopy(f.request);request['objective']='Read the complaint, analyse it and create a findings spreadsheet.'
 request['action_plan']['actions']=request['action_plan']['actions'][:3];request['action_plan']['completion_criteria']=['sheet']
 w,req,run=begin(f,request)
 assert run['status']=='paused_for_approval' and not f.http.books
 saved=stored(f,run['run_id']);assert saved['node_states']['read']=='completed' and saved['node_states']['analysis']=='completed'
 assert run['approvals'][-1]['resolved_payload']['title']=='Complaint findings'
 assert start(f.general,{**req,'idempotency_key':'duplicate_direct_click'},f.x.a)['run_id']==run['run_id']
 approval=run['approvals'][-1]
 rejected=f.runner.decide(dict(request_id='reject_direct',idempotency_key='reject_direct_123',payload=dict(approval_id=approval['approval_id'],workflow_id=w['workflow_id'],workflow_version=1,decision='rejected')),f.x.a)
 assert rejected['status']=='rejected' and not f.http.books and not f.http.sent


def test_gmail_preparation_runs_first_and_expired_approval_never_sends(connected):
 f=connected;request=deepcopy(f.request);request['objective']='Read the complaint and email the findings to its engineer.'
 actions=request['action_plan']['actions'];email=actions[3];email['depends_on']=['analysis'];email['evidence_references']=['analysis'];email['bindings']=[bind('generated','data',action='analysis'),bind('literal','artifact_url','report_link')]
 request['user_values']['report_link']='https://example.org/controlled-report'
 request['action_plan']['actions']=[actions[0],actions[1],email,actions[4]];request['action_plan']['completion_criteria']=['send']
 w,req,run=begin(f,request)
 assert run['status']=='paused_for_approval' and not f.http.sent and not f.http.books,(stored(f,run['run_id']).get('error_code'),stored(f,run['run_id']).get('node_states'),f.runtime.events(run['run_id'],f.x.a)['items'][-1].get('details'))
 assert stored(f,run['run_id'])['node_states']['email']=='completed'
 assert run['approvals'][-1]['resolved_payload']['to']=='engineer@example.com'
 with f.general.store.transaction() as db:
  saved=f.runtime.load(db,run['run_id'],f.x.a);saved['approval_context']['expires_at']=f.runtime.clock()-1;f.runtime.save(db,saved)
 decision=decide(f,w,run)
 assert decision['status']!='completed' and not f.http.sent
 assert f.runner.advance(run['run_id'],f.x.a)['status']!='completed'


def test_combined_read_research_sheets_email_calendar_only_pause_at_exact_actions(connected):
 from connector_extension.search import SearchConnector
 from connector_extension.catalog import CATALOG
 f=connected;tool,_=install_external(f,'extension_web_search')
 policy=deepcopy(f.registry._policy);policy.version+=1;policy.credential_references['cred_extension_brave_search']=dict(provider_id='brave_search',scopes=list(set(tool['permission_scopes'])|set(tool['authentication']['scopes'])));assert f.registry.update_policy(policy,f.x.a)['status']==200
 assert f.registry.register_tool(tool,f.x.a,'cred_extension_brave_search')['status']==200
 class SearchHTTP:
  calls=[]
  def request(self,*args,**kwargs):
   self.calls.append(args);return {'web':{'results':[{'title':'Public evidence','url':'https://example.org/evidence','description':'Controlled public source.'}]},'query':{'more_results_available':False}}
 http=SearchHTTP();f.connectors[tool['tool_id']]=SearchConnector(tool,http,lambda _:'offline-key')
 request=deepcopy(f.request);request['objective']='Read the complaint, research public information, prepare findings, create a Sheet, email its engineer and create a Calendar review.'
 request['user_values'].update(search='Public engine quality references',calendar='primary',start={'dateTime':'2027-01-04T10:00:00+05:30','timeZone':'Asia/Kolkata'},end={'dateTime':'2027-01-04T10:30:00+05:30','timeZone':'Asia/Kolkata'})
 research=action('research','tool.extension_web_search',[bind('literal','query','search')])
 request['action_plan']['actions'].insert(1,research);analysis=next(a for a in request['action_plan']['actions'] if a['action_id']=='analysis');analysis['depends_on'].append('research');analysis['evidence_references'].append('research')
 request['action_plan']['actions'].append(action('calendar','tool.extension_calendar_create',[bind('literal','calendar_id','calendar'),bind('generated','event.summary',action='email',path=['subject']),bind('generated','event.description',action='email',path=['body']),bind('literal','event.start','start'),bind('literal','event.end','end')],['send','email']))
 request['action_plan']['completion_criteria'].append('calendar')
 w,req,run=begin(f,request)
 assert run['status']=='paused_for_approval' and http.calls and not f.http.books and not f.http.sent and not f.http.events,(stored(f,run['run_id']).get('error_code'),stored(f,run['run_id']).get('node_states'),f.runtime.events(run['run_id'],f.x.a)['items'][-1].get('details'))
 assert stored(f,run['run_id'])['node_states']['analysis']=='completed'
 for expected in ('approve_sheet','approve_send','approve_calendar'):
  assert run['status']=='paused_for_approval';assert stored(f,run['run_id'])['approval_context']['node_id']==expected
  decide(f,w,run)
  # Recreate the runtime/runner to exercise durable resume and fresh Registry evidence.
  from runtime.service import RuntimeService
  from runtime.graph import GraphRunner
  f.adapter._grants.clear();f.adapter._pending_grants.clear()
  f.registry._assignments.clear();f.registry._policy.approval_grants={}
  previous=f.runner;f.runtime=RuntimeService(f.general);f.runner=GraphRunner(f.runtime,agents=previous.agents,connectors=f.connectors);f.general.runtime_runner=f.runner
  run=f.runner.advance(run['run_id'],f.x.a)
 assert run['status']=='completed' and len(f.http.books)==1 and len(f.http.sent)==1 and len(f.http.events)==1
 f.runner.advance(run['run_id'],f.x.a);assert len(f.http.sent)==1 and len(f.http.events)==1


def test_calendar_prepares_exact_time_before_consent_and_cancel_fences_write(automation):
 from tests.test_google_tools import add_scopes
 from workflow_api.calendar_intent import original_request
 f=automation;f.now=NOW;add_scopes(f.manager,f.connection,['calendar.events']);f.general.planner.provider=SimpleNamespace(plan_actions=propose)
 with original_request(NOW):prepared=router(f,source_free_route()).handle(f.x.a,dict(objective=GOAL,request_key='calendar_direct',google_connection_id=f.connection))
 doc=f.c.get(f.x.a,prepared['composition_id']);a=f.x.a;a['roles']=sorted(set(a['roles'])|{'admin'});a['permissions']=sorted(set(a['permissions'])|{'workflow.validate','workflow.edit'})
 w=f.c.workflow(a,doc['composition_id']);saved=f.general.handle(dict(request_id='save_calendar',operation='save_workflow_version',idempotency_key='save_calendar_123',payload=dict(workflow_id=w['workflow_id'],workflow_version=1,base_version=0,workflow=w)),a);assert saved['status']==200,saved
 req=dict(request_id='calendar_direct',idempotency_key='calendar_direct_123',payload=dict(workflow_id=w['workflow_id'],workflow_version=1,inputs={}))
 run=start(f.general,req,a);run=f.runner.advance(run['run_id'],a)
 assert run['status']=='paused_for_approval' and not f.http.events
 assert run['approvals'][-1]['resolved_payload']['event']['start']['dateTime'].endswith('16:00:00+05:30')
 f.runtime.cancel_run(run['run_id'],a)
 with pytest.raises(RuntimeFailure):decide(f,w,run)
 assert f.runner.advance(run['run_id'],a)['status']=='cancelled' and not f.http.events
