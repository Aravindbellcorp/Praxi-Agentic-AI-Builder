"""Verify a journaled Sheets creation using reads, then continue the same pinned run."""
from copy import deepcopy
import json
from jsonschema import Draft202012Validator
from .service import RuntimeFailure, digest
from .execution_control import guarded_call

SHEETS={'extension_sheets_create','extension_sheets_create_report','extension_sheets_add_tabs'}


def reconcile(runner, run_id, auth):
    rt=runner.runtime
    with rt.store.transaction(write=False) as db:
        snapshot=rt.load(db,run_id,auth,'workflow.execute')
        if snapshot['subject_id']!=auth['subject']['subject_id']:
            raise RuntimeFailure('SUBJECT_MISMATCH','Only the execution owner can recover this action.',403)
        if snapshot.get('sheet_reconciliation'):
            resumed=snapshot['sheet_reconciliation']['resumed']
            return dict(run=rt.public(snapshot),resumed=resumed,reason='Existing verified receipt retained.' if resumed else 'Sheet verified; original execution limits still prevent continuation.')
        if snapshot['status'] not in {'failed','blocked'} or snapshot.get('lease_until',0)>rt.clock():
            raise RuntimeFailure('RECOVERY_STATE','Wait for the original execution to stop before verifying its Sheet.')
        workflow,grants=rt.execution_revision(db,snapshot,auth)
    nid=snapshot.get('current_node_id')
    node=next((n for n in workflow['nodes'] if n['node_id']==nid and n.get('tool_id') in SHEETS),None)
    if not node or snapshot.get('error_code') not in {'ACTION_EFFECT_UNVERIFIED','UNKNOWN_INVOCATION_RESULT'}:
        raise RuntimeFailure('RECOVERY_UNSUPPORTED','This run has no eligible uncertain Sheets action.')
    item=snapshot.get('action_instances',{}).get(nid,{})
    if item.get('external_effect_status')!='requires_reconciliation':
        raise RuntimeFailure('RECOVERY_STATE','This action does not require reconciliation.')
    connector,grant,agent,params,_=runner.prepare_tool(snapshot,workflow,grants,node,auth)
    if digest(params)!=item.get('input_fingerprint'):
        raise RuntimeFailure('APPROVAL_ACTION_MISMATCH','The original reviewed Sheet input changed.',403)
    reference=run_id+':'+nid
    identifier=connector.pending_identity(params,reference)
    if not identifier:
        raise RuntimeFailure('RECOVERY_RECONCILIATION_REQUIRED','Google has not returned a journaled Sheet ID. Verify the provider outcome manually; do not create another Sheet.')
    action_key=digest(dict(tool_id=node['tool_id'],params=params,workflow_digest=snapshot['workflow_digest']))
    def check():
        current_auth=auth
        if authenticate:=getattr(rt,'authenticate_current',None):
            current_auth=authenticate(auth['subject']['workspace_id'],auth['subject']['subject_id'])
            if current_auth is None or current_auth['subject']!=auth['subject']:
                raise RuntimeFailure('OPERATION_NOT_AUTHORIZED','Recovery authority was revoked.',403)
        with rt.store.transaction(write=False) as db:
            current=rt.load(db,run_id,current_auth,'workflow.execute')
            if digest(current)!=digest(snapshot):
                raise RuntimeFailure('RECOVERY_CONFLICT','Run state changed. Refresh before continuing.')
            pinned,current_grants=rt.execution_revision(db,current,current_auth)
            # Current Registry, account, governance and exact-action authority remain mandatory.
            runner.prepare_tool(current,pinned,current_grants,node,current_auth)
    output=guarded_call(check,lambda:connector.reconcile(params,identifier,effect_id=reference)
        if node['tool_id']=='extension_sheets_create_report' else connector.reconcile(params,identifier),
        timeout=min(120,connector.timeout),timeout_code='SHEET_VERIFICATION_TIMEOUT')
    if list(Draft202012Validator(grant['output_schema']).iter_errors(output)):
        raise RuntimeFailure('ACTION_RECEIPT_INVALID','The reconciled Sheet receipt is invalid.')
    check()
    with rt.store.transaction() as db:
        run=rt.load(db,run_id,auth,'workflow.execute')
        if digest(run)!=digest(snapshot):raise RuntimeFailure('RECOVERY_CONFLICT','Run state changed during verification.')
        effect=db.execute('SELECT state,reference FROM runtime_action_effects WHERE workspace=? AND run_id=? AND action_key=?',
            (run['workspace_id'],run_id,action_key)).fetchone()
        if not effect or effect[1]!=reference:
            raise RuntimeFailure('ACTION_RECEIPT_INVALID','The original runtime write intent is missing.')
        db.execute('UPDATE runtime_action_effects SET state=?,document=? WHERE workspace=? AND run_id=? AND action_key=?',
            ('completed',json.dumps(dict(output=output,output_sha256=digest(output))),run['workspace_id'],run_id,action_key))
        run['uncertain_effects']=[e for e in run.get('uncertain_effects',[]) if e.get('effect_reference')!=reference]
        resumed=True;reason='Sheet verified. Remaining tasks will continue with their existing approvals.'
        try:
            rt.check_deadlines(run,workflow)
            rt.governance.check_run(db,run,workflow)
        except RuntimeFailure as error:
            resumed=False;reason='Sheet verified; the original execution budget or policy prevents continuation: '+error.code
        runner.finish_node(db,run,workflow,node,deepcopy(output),evidence={'reconciled':True})
        action=run['action_instances'][nid]
        for key in ('error_code','verification_error_code','retry_decision'):action.pop(key,None)
        action['verification_state']='verified'
        run['sheet_reconciliation']=dict(node_id=nid,spreadsheet_id=identifier,verified_at=rt.clock(),resumed=resumed)
        if resumed:
            from .timing import transition
            transition(run,'queued',rt.clock())
            run['status']='queued'
            for key in ('error_code','finished_at','outcome_evaluation','worker','lease_until'):run.pop(key,None)
            run['classified_failures']=[f for f in run.get('classified_failures',[]) if f.get('affected_task')!=nid]
        rt.event(db,run,'action.reconciled',dict(node_id=nid,spreadsheet_id=identifier,resumed=resumed,provider_writes=0))
        rt.save(db,run)
        return dict(run=rt.public(run),resumed=resumed,reason=reason)
