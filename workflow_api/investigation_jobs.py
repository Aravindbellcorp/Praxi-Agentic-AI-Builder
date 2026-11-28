"""Durable owner-scoped UI jobs; never replay interrupted paid invocations."""
import json
import logging
from pathlib import Path
from shared.operational_logging import log_event

LOG = logging.getLogger(__name__)
import secrets
from threading import Event,Thread
import time
from .business_knowledge_model import canonical,digest
from .investigation_graph import fail
from .google_connections import now


class InvestigationJobs:
    def __init__(self,service,resolve,clock=time.time,composition=None):
        self.service,self.store,self.resolve,self.clock=service,service.store,resolve,clock
        self.composition=composition
        self.stop_event=Event();self.thread=None;self.health=dict(state='starting',last_success=None,last_error=None)
        with self.store.transaction() as db:
            db.execute('CREATE TABLE IF NOT EXISTS business_investigation_jobs (workspace TEXT NOT NULL,owner TEXT NOT NULL,job_id TEXT NOT NULL,request_key TEXT NOT NULL,fingerprint TEXT NOT NULL,state TEXT NOT NULL,claim TEXT,deadline REAL,document TEXT NOT NULL,PRIMARY KEY(workspace,owner,job_id),UNIQUE(workspace,owner,request_key))')

    @staticmethod
    def public(doc):return {k:v for k,v in doc.items() if k!='payload'}

    def submit(self,auth,body):
        if not isinstance(body,dict) or set(body)!={'request_key','kind','payload'} or body['kind'] not in ('plan','execute','resume','compose','recover'):fail('Choose plan, execute or resume with an explicit request key.')
        from registry.safety import reject_secrets
        reject_secrets(body)
        auth,scope=self.service.authorize(auth,body['kind'] not in ('plan','compose'));key=self.service.key(body)
        if body['kind']=='compose':
            if self.composition is None:fail('Dynamic composition is unavailable.','SERVICE_UNAVAILABLE',503)
            self.composition.authorize(auth)
            payload=body['payload']
            if not isinstance(payload,dict) or set(payload)-{'objective','request_key','business_request','planning_mode','operations','resources','google_connection_id','client_package_id','client_package_revision','recovery_max_retries'} or payload.get('planning_mode','model')!='model':fail('Use configured-model composition with typed inputs.')
            if not isinstance(payload.get('objective'),str) or not 1<=len(payload['objective'].strip())<=4000:fail('Supply a business objective.')
            self.service.key(payload)
        elif body['kind']=='recover':
            if self.composition is None or not self.composition.service.runtime_runner:fail('Runtime recovery is unavailable.','SERVICE_UNAVAILABLE',503)
            if not isinstance(body['payload'],dict) or set(body['payload'])!={'run_id'}:fail('Supply a saved run ID only.')
            runtime=self.composition.service.runtime_runner.runtime
            with self.store.transaction(write=False) as db:
                run=runtime.load(db,body['payload']['run_id'],auth,'workflow.execute')
                if run['subject_id']!=scope[1]:fail('Run is outside this owner.','RUN_NOT_FOUND',404)
        elif body['kind']=='plan':
            if 'workflow.plan' not in auth.get('permissions',[]):fail('Workflow planning permission is required.','INVESTIGATION_DENIED',403)
            payload=body['payload']
            if not isinstance(payload,dict) or set(payload)-{'objective','request_key','inputs','version_id','planning_mode','analysis_mode','wait_for_information','evidence_context'}:fail('Invalid planning payload.')
            from .investigation_graph import requirements
            requirements(payload.get('objective'))
            if payload.get('planning_mode','model')!='model' or payload.get('analysis_mode','crewai')!='crewai':fail('Website jobs use the configured model and CrewAI.')
            self.service.key(payload)
        else:
            if not isinstance(body['payload'],dict) or set(body['payload'])!={'run_id'}:fail('Supply a saved run ID only.')
            self.service.get_run(auth,body['payload']['run_id'])
        fingerprint=digest(body)
        doc=dict(job_id='investigation_job_'+secrets.token_hex(12),kind=body['kind'],state='queued',created_at=now(),updated_at=now(),payload=body['payload'],workflow_id=None,run_id=body['payload'].get('run_id'),error=None)
        with self.store.transaction() as db:
            db.execute('INSERT INTO business_investigation_jobs VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(workspace,owner,request_key) DO NOTHING',(*scope,doc['job_id'],key,fingerprint,'queued',None,None,canonical(doc)))
            row=db.execute('SELECT fingerprint,document FROM business_investigation_jobs WHERE workspace=? AND owner=? AND request_key=?',(*scope,key)).fetchone()
        if row[0]!=fingerprint:fail('Job request key conflict.','INVESTIGATION_CONFLICT',409)
        return self.public(json.loads(row[1]))

    def get(self,auth,job_id):
        auth,scope=self.service.authorize(auth)
        with self.store.transaction(write=False) as db:
            row=db.execute('SELECT document FROM business_investigation_jobs WHERE workspace=? AND owner=? AND job_id=?',(*scope,job_id)).fetchone()
        if not row:fail('Investigation job not found.','INVESTIGATION_NOT_FOUND',404)
        d=json.loads(row[0])
        if d['kind']=='compose' and d.get('composition_id'):self.composition.get(auth,d['composition_id'],revalidate=False)
        elif d['kind']=='recover':
            with self.store.transaction(write=False) as db:
                run=self.composition.service.runtime_runner.runtime.load(db,d['run_id'],auth)
                if run['subject_id']!=scope[1]:fail('Run is outside this owner.','RUN_NOT_FOUND',404)
        else:
            if d['workflow_id']:self.service.get_plan(auth,d['workflow_id'])
            if d['run_id']:self.service.get_run(auth,d['run_id'])
        return self.public(d)

    def list(self,auth):
        auth,scope=self.service.authorize(auth)
        with self.store.transaction(write=False) as db:
            rows=db.execute('SELECT p.document FROM business_investigation_plans p LEFT JOIN business_investigation_metadata m ON m.workspace=p.workspace AND m.owner=p.owner AND m.workflow_id=p.workflow_id WHERE p.workspace=? AND p.owner=? AND m.deleted_at IS NULL ORDER BY p.rowid DESC LIMIT 50',scope).fetchall()
            runs=db.execute('SELECT document FROM business_investigation_runs WHERE workspace=? AND owner=? ORDER BY rowid DESC LIMIT 100',scope).fetchall()
            jobs=db.execute('SELECT document FROM business_investigation_jobs WHERE workspace=? AND owner=? ORDER BY rowid DESC LIMIT 50',scope).fetchall()
            metadata={r[0]:dict(name=r[1],deleted=r[2]) for r in db.execute('SELECT workflow_id,display_name,deleted_at FROM business_investigation_metadata WHERE workspace=? AND owner=?',scope).fetchall()}
        from .workflow_display import display_title
        run_docs=[json.loads(r[0]) for r in runs];items=[]
        for row in rows:
            p=json.loads(row[0]);meta=metadata.get(p['workflow_id'],{})
            if meta.get('deleted'):continue
            r=next((r for r in run_docs if r['workflow_id']==p['workflow_id']),None)
            items.append(dict(workflow_id=p['workflow_id'],display_name=meta.get('name') or display_title(p),objective=p['objective'],created_at=p['created_at'],node_count=len(p['graph']['nodes']),run_id=r['run_id'] if r else None,status=r['status'] if r else 'planned'))
        return dict(items=items,jobs=[self.public(json.loads(r[0])) for r in jobs])

    def _healthy(self, state):
        previous = self.health['state']
        self.health.update(state=state, last_success=now(), last_error=None, consecutive_failures=0)
        if previous != state:
            log_event(LOG, 'investigation.worker.health', status=state, component='InvestigationJobs')

    def _failure(self, exc, **identifiers):
        tb = exc.__traceback__
        while tb and tb.tb_next:tb = tb.tb_next
        code = getattr(exc, 'code', None) or 'INVESTIGATION_WORKER_FAILED'
        # Exception messages and provider payloads never enter diagnostics.
        detail = dict(error_code=code, exception_type=type(exc).__name__,
                      source_file=Path(tb.tb_frame.f_code.co_filename).name if tb else __file__.split('/')[-1],
                      function_name=tb.tb_frame.f_code.co_name if tb else 'tick',
                      retryable=bool(getattr(exc, 'retryable', False)),
                      component='InvestigationJobs', failure_timestamp=now(), **identifiers)
        failures = self.health.get('consecutive_failures', 0) + 1
        state = 'deferred' if code == 'DATABASE_BUSY' else 'unavailable' if failures >= 3 else 'degraded'
        self.health.update(state=state, last_error=code, last_failure=detail, consecutive_failures=failures)
        log_event(LOG, 'investigation.worker.failed', level=logging.WARNING if state == 'deferred' else logging.ERROR,
                  status=state, **detail)

    def poll(self):
        try:
            return self.tick()
        except Exception as exc:
            self._failure(exc)
            return False

    def tick(self):
        # Idle polling must not compete with API/runtime writers. Recheck all
        # candidates under the existing serialized claim transaction below.
        with self.store.transaction(write=False) as db:
            pending = db.execute("SELECT 1 FROM business_investigation_jobs WHERE state='queued' OR (state='running' AND deadline<?) LIMIT 1", (self.clock(),)).fetchone()
        if not pending:
            self._healthy('idle')
            return False
        with self.store.transaction() as db:
            for w,o,j,raw in db.execute("SELECT workspace,owner,job_id,document FROM business_investigation_jobs WHERE state='running' AND deadline<?",(self.clock(),)).fetchall():
                d=json.loads(raw);d.update(state='failed',updated_at=now(),error=dict(code='INVESTIGATION_INTERRUPTED',message='Work was interrupted. Inspect the saved run before explicitly resuming; it was not automatically replayed.'))
                db.execute('UPDATE business_investigation_jobs SET state=?,claim=NULL,document=? WHERE workspace=? AND owner=? AND job_id=?',('failed',canonical(d),w,o,j))
            row=db.execute("SELECT workspace,owner,job_id,document FROM business_investigation_jobs WHERE state='queued' ORDER BY rowid LIMIT 1").fetchone()
            if not row:
                self._healthy('idle')
                return False
            w,o,j,raw=row;d=json.loads(raw);token=secrets.token_hex(16)
            cursor=db.execute("UPDATE business_investigation_jobs SET state='running',claim=?,deadline=? WHERE workspace=? AND owner=? AND job_id=? AND state='queued'",(token,self.clock()+360,w,o,j))
            if cursor.rowcount!=1:return False
            d.update(state='running',updated_at=now());db.execute('UPDATE business_investigation_jobs SET document=? WHERE workspace=? AND owner=? AND job_id=?',(canonical(d),w,o,j))
        self.health.update(state='processing')
        log_event(LOG, 'investigation.job.started', status='processing', workspace_id=w, job_id=j, run_id=d.get('run_id'), component='InvestigationJobs')
        try:
            auth=self.resolve(w,o)
            if not auth or auth['subject']!={'workspace_id':w,'subject_id':o}:fail('Current job authority is unavailable.','INVESTIGATION_DENIED',403)
            self.service.authorize(auth,d['kind'] not in ('plan','compose'))
            if d['kind']=='compose':
                result=self.composition.prepare(auth,d['payload']);d['composition_id']=result['composition_id']
                if result['state']=='ready':
                    workflow=self.composition.workflow(auth,result['composition_id']);wid=workflow['workflow_id']
                    with self.store.transaction(write=False) as db:existing=self.store.get(db,w, wid)
                    if not existing:
                        response=self.composition.service.handle(dict(request_id=j,operation='save_workflow_version',idempotency_key=j+'_save',payload=dict(workflow_id=wid,workflow_version=1,base_version=0,workflow=workflow)),auth)
                        if response['status']>=400:
                            error=response['data']['error'];fail(error['message'],error['error_code'],response['status'])
                    d['workflow_id']=wid
            elif d['kind']=='recover':
                result=self.composition.service.runtime_runner.runtime.recovery.resume(d['run_id'],auth);d['workflow_id']=result['workflow_id']
            elif d['kind']=='plan':
                if 'workflow.plan' not in auth.get('permissions',[]):fail('Workflow planning permission was revoked.','INVESTIGATION_DENIED',403)
                result=self.service.coverage.prepare_plan(auth,d['payload']);d['workflow_id']=result['workflow_id']
            else:
                result=self.service.execute(auth,d['run_id'],{},d['kind']=='resume');d['workflow_id']=result['workflow_id']
            d.update(state='succeeded',error=None)
        except Exception as exc:
            self._failure(exc, workspace_id=w, job_id=j, investigation_id=d.get('workflow_id'), run_id=d.get('run_id'))
            d.update(state='failed',error=dict(code=getattr(exc,'code','INVESTIGATION_JOB_FAILED'),message=getattr(exc,'message',str(exc))[:700] if getattr(exc,'code',None) else 'Investigation work failed. Inspect the saved run and current source/model configuration.'))
        d['updated_at']=now()
        with self.store.transaction() as db:
            db.execute('UPDATE business_investigation_jobs SET state=?,document=?,claim=NULL,deadline=NULL WHERE workspace=? AND owner=? AND job_id=? AND claim=?',(d['state'],canonical(d),w,o,j,token))
        if d['error'] is None:self._healthy('ready')
        log_event(LOG, 'investigation.job.finished', status=d['state'], workspace_id=w, job_id=j, run_id=d.get('run_id'), error_code=d['error']['code'] if d['error'] else None, component='InvestigationJobs')
        return True

    def start(self):
        if self.thread and self.thread.is_alive():return
        self.stop_event.clear()
        def work():
            while not self.stop_event.is_set():
                if not self.poll():self.stop_event.wait(1)
        self.thread=Thread(target=work,daemon=True,name='investigation-jobs');self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:self.thread.join(timeout=5)
