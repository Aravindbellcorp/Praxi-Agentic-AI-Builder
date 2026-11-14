"""Server-only Run attestations; no workflow or external-action approval is invented."""
import hashlib,json,time
from runtime.service import digest,RuntimeFailure


def token(kind,workflow,auth):
 return kind+'_'+hashlib.sha256(json.dumps([auth['subject'],workflow['workflow_id'],workflow['version']],sort_keys=True).encode()).hexdigest()


def manual_review(workflow):
 # Signed compositions historically set this lifecycle flag unconditionally.
 # Their explicit graph review gates remain authoritative and unchanged.
 return bool(workflow['execution_policy']['requires_review_before_execution'] and not workflow.get('metadata',{}).get('composition_id'))


def attested(db,workflow,auth):
 row=db.execute('SELECT fingerprint FROM mutations WHERE workspace=? AND subject=? AND key=?',(auth['subject']['workspace_id'],auth['subject']['subject_id'],token('run_checked',workflow,auth))).fetchone()
 return bool(row and row[0]==digest(workflow))


def attest(runtime,db,workflow,auth,expected):
 if workflow is None or digest(workflow)!=expected:raise RuntimeFailure('REVISION_CONFLICT','Workflow changed during Run checks.',409)
 if workflow['status'] in ('approved','published'):return
 if workflow['status']!='validated' or manual_review(workflow):raise RuntimeFailure('WORKFLOW_REVIEW_REQUIRED','Awaiting review under this workflow’s pre-execution policy.',409)
 from .readiness import enforce
 from .business_composition import verify_composition
 enforce(runtime.workflows,workflow,auth,db);verify_composition(db,auth,workflow)
 scope=auth['subject'];record=dict(workflow_digest=expected,checked_by=scope['subject_id'],at=time.time())
 db.execute('INSERT INTO mutations VALUES (?,?,?,?,?) ON CONFLICT(workspace,subject,key) DO UPDATE SET fingerprint=excluded.fingerprint,response=excluded.response',(scope['workspace_id'],scope['subject_id'],token('run_checked',workflow,auth),expected,json.dumps(record)))


def record_consent(runtime,db,run,workflow,node,approver,approval):
 if not node or node.get('kind')!='tool':return
 context=run['approval_context'];remaining=context['expires_at']-runtime.clock()
 if remaining<=0:raise RuntimeFailure('APPROVAL_EXPIRED','The action approval expired.',403)
 record=dict(run_id=run['run_id'],workflow_digest=run['workflow_digest'],tool_id=node['tool_id'],agent_id=node.get('agent_id'),approval_id=approval['approval_id'],action_digest=approval['action_digest'],reviewer=approver['subject']['subject_id'],expires_at=time.time()+remaining,required_roles=run['approval_decisions'][approval['approval_id']]['required_roles'])
 key='action_consent_'+approval['approval_id']
 db.execute('INSERT INTO mutations VALUES (?,?,?,?,?)',(run['workspace_id'],run['subject_id'],key,digest(record),json.dumps(record)))


def assignments(runtime,db,workflow,auth):
 adapter=runtime.workflows.registry_adapter;scope=auth['subject'];consents=[]
 rows=db.execute("SELECT response FROM mutations WHERE workspace=? AND subject=? AND key LIKE 'action_consent_%'",(scope['workspace_id'],scope['subject_id'])).fetchall()
 resolver=getattr(runtime,'authenticate_current',None) or getattr(runtime.workflows,'worker_authenticate',None)
 for row in rows:
  item=json.loads(row[0])
  if item['workflow_digest']!=digest(workflow) or item['expires_at']<=time.time():continue
  saved=db.execute('SELECT document FROM runtime_runs WHERE workspace=? AND run_id=?',(scope['workspace_id'],item['run_id'])).fetchone()
  run=json.loads(saved[0]) if saved else {};decision=run.get('approval_decisions',{}).get(item['approval_id'],{})
  if run.get('workflow_digest')!=item['workflow_digest'] or decision.get('decision')!='approved' or decision.get('action_digest')!=item['action_digest'] or decision.get('subject')!=item['reviewer']:continue
  reviewer=auth if item['reviewer']==scope['subject_id'] else resolver(scope['workspace_id'],item['reviewer']) if resolver else None
  if not reviewer or reviewer.get('decision')!='allow' or reviewer.get('subject')!={'workspace_id':scope['workspace_id'],'subject_id':item['reviewer']} or 'workflow.approve' not in reviewer.get('permissions',[]) or not set(item['required_roles'])&set(reviewer.get('roles',[])):continue
  consents.append({**item,'approver':reviewer})
 return adapter.execution_assignments_for_run(workflow,auth,consents) if hasattr(adapter,'execution_assignments_for_run') else adapter.execution_assignments(workflow,auth)
