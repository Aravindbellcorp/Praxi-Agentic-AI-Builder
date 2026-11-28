"""Real graph/Registry and offline Google: recover a receipt without repeating a write."""
from copy import deepcopy
import pytest
from tests.test_direct_action_run import (connected,composition,investigation,retrieval,knowledge,reference,generation,foundation,auth,release,begin,stored,decide)
from runtime.service import RuntimeFailure,RuntimeService
from runtime.graph import GraphRunner
from runtime.sheet_recovery import reconcile
from runtime.timing import elapsed,agent_elapsed,transition


def test_active_clock_excludes_approval_and_recovery_wait_but_preserves_legacy():
 r=dict(created_at=100,timing_mode='active-v1',inactive_seconds=0,agent_active_started={'master':5},agent_started_at={'master':105})
 transition(r,'paused_for_approval',110)
 assert elapsed(r,1000)==10 and agent_elapsed(r,'master',1000)==5
 transition(r,'running',1000)
 assert elapsed(r,1008)==18 and agent_elapsed(r,'master',1008)==13
 transition(r,'blocked',1010)
 assert elapsed(r,5000)==20
 transition(r,'queued',5000)
 assert elapsed(r,5001)==21
 legacy=dict(created_at=100,agent_started_at={'master':105})
 transition(legacy,'paused_for_approval',110)
 assert elapsed(legacy,1000)==900 and agent_elapsed(legacy,'master',1000)==895


def blocked_sheet(f):
 w,req,run=begin(f,deepcopy(f.request))
 assert run['status']=='paused_for_approval'
 f.http.fail_verification=True
 decide(f,w,run)
 failed=f.runner.advance(run['run_id'],f.x.a)
 assert failed['status']=='blocked'
 saved=stored(f,run['run_id']);assert saved['error_code']=='ACTION_EFFECT_UNVERIFIED'
 assert saved['action_instances']['sheet']['verification_state']=='pending'
 from workflow_api.composition_presentation import CompositionPresentation
 from tests.test_connected_action_plans import proposal
 doc=f.c.get(f.x.a,w['metadata']['composition_id'])
 summary=CompositionPresentation(f.c).summary(doc,w,saved,0,f.x.a)
 assert summary['run']['action_instances']['sheet']['verification_state']=='pending'
 assert summary['run']['action_instances']['sheet']['capability_id']=='tool.extension_sheets_create_report'
 assert len(f.http.books)==1 and not f.http.sent
 f.http.fail_verification=False
 return w,failed,saved


def test_verify_after_restart_resumes_same_run_and_preserves_email_review(connected):
 f=connected;w,run,saved=blocked_sheet(f);rid=run['run_id']
 # Simulate long human recovery waiting without consuming active execution budget.
 base=f.runtime.clock();f.runtime=RuntimeService(f.general,clock=lambda:base+1000)
 f.runner=GraphRunner(f.runtime,agents=f.general.runtime_runner.agents,connectors=f.connectors);f.general.runtime_runner=f.runner
 result=reconcile(f.runner,rid,f.x.a)
 assert result['resumed'] and result['run']['status']=='queued'
 assert stored(f,rid)['action_instances']['sheet']['verified_receipt']
 assert reconcile(f.runner,rid,f.x.a)['resumed']
 waiting=f.runner.advance(rid,f.x.a)
 assert waiting['status']=='paused_for_approval' and not f.http.sent
 assert len(f.http.books)==1
 assert waiting['approvals'][-1]['resolved_payload']['to']=='engineer@example.com'
 decide(f,w,waiting);done=f.runner.advance(rid,f.x.a)
 assert done['status']=='completed' and len(f.http.sent)==1 and len(f.http.books)==1
 assert len([c for c in f.http.calls if c['method']=='POST' and c['url'].endswith('/spreadsheets')])==1


def test_modified_sheet_and_foreign_owner_cannot_resume(connected):
 f=connected;w,run,saved=blocked_sheet(f)
 foreign=deepcopy(f.x.a);foreign['subject']['workspace_id']='different-tenant'
 with pytest.raises(RuntimeFailure):reconcile(f.runner,run['run_id'],foreign)
 book=next(iter(f.http.books.values()));book['sheets'][0]['business_rows'][0][0]='Changed since review'
 with pytest.raises(RuntimeFailure) as error:reconcile(f.runner,run['run_id'],f.x.a)
 assert error.value.code=='SHEETS_REPORT_VERIFICATION_FAILED'
 assert stored(f,run['run_id'])['status']=='blocked' and not f.http.sent and len(f.http.books)==1


def test_expired_legacy_budget_can_verify_but_never_reset_deadline(connected):
 f=connected;w,run,saved=blocked_sheet(f);rid=run['run_id']
 with f.general.store.transaction() as db:
  s=f.runtime.load(db,rid,f.x.a);s.pop('timing_mode',None);s['created_at']-=10000;f.runtime.save(db,s)
 result=reconcile(f.runner,rid,f.x.a)
 assert result['resumed'] is False and result['run']['status']=='blocked' and 'RUN_TIMEOUT' in result['reason']
 assert stored(f,rid)['action_instances']['sheet']['verified_receipt'] and not f.http.sent and len(f.http.books)==1


def test_generated_sheets_agent_gets_240_and_plan_sizes_its_tasks(connected):
 from types import SimpleNamespace
 f=connected;body=deepcopy(f.request);proposal=body.pop('action_plan')
 f.general.planner.provider=SimpleNamespace(plan_actions=lambda *_:deepcopy(proposal))
 doc=f.c.prepare_actions(f.x.a,body)
 sheet=next(a for a in doc['action_plan']['actions'] if a['action_id']=='sheet')
 assert sheet['budget']['timeout_seconds']==240
 assert doc['action_plan']['constraints']['max_seconds']==sum(a['budget']['timeout_seconds'] for a in doc['action_plan']['actions'])+30
 assert f.connectors['extension_sheets_create_report'].timeout==120


def test_google_http_uses_remaining_extended_operation_bound():
 import time
 from connector_extension.google import GoogleAPI
 calls=[]
 class HTTP:
  def request(self,*args,**kwargs):calls.append(kwargs['timeout']);return {}
 GoogleAPI(lambda *_:'controlled',HTTP()).request('sheets','GET','spreadsheets/existing',['spreadsheets.readonly'],deadline=time.monotonic()+110)
 assert 100<calls[0]<=110


def test_missing_resource_checkpoint_never_creates_a_replacement(connected):
 f=connected;w,run,saved=blocked_sheet(f)
 connector=f.connectors['extension_sheets_create_report']
 from workflow_api.auxiliary_database import connection
 with connection(connector.resources.path) as db:db.execute('DELETE FROM observations')
 with pytest.raises(RuntimeFailure) as error:reconcile(f.runner,run['run_id'],f.x.a)
 assert error.value.code=='RECOVERY_RECONCILIATION_REQUIRED'
 assert len(f.http.books)==1 and not f.http.sent
