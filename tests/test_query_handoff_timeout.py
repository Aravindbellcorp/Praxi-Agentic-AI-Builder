"""Only persisted read-only query handoffs may turn a dispatch timeout into waiting."""
from types import SimpleNamespace
import pytest
from tests.test_execution_controls import tool_context
from runtime.service import RuntimeFailure
from workflow_api.workflow_queries import QueryPending


@pytest.mark.parametrize('persisted,stricter',[(True,False),(False,False),(True,True)])
def test_dispatch_timeout_yields_only_existing_job(tool_context,monkeypatch,persisted,stricter):
    c=tool_context
    rid=c.queue();paused=c.graph.advance(rid,c.auth)
    c.graph.decide(c.decision(paused,'approved'),c.approver())
    with c.store.transaction() as db:
        run=c.runtime.load(db,rid,c.auth);run.update(status='running',worker='handoff_test',lease_until=c.runtime.clock()+120);c.runtime.save(db,run)
    calls=[]
    if stricter:
        from tests.test_execution_controls import save_policy
        save_policy(c,tool_timeout_seconds=1)
    adapter=SimpleNamespace(external_write=False,durable_query=True,timeout=60,
        pending_job=lambda params,reference:(calls.append(reference) or ({'job_id':'same_persisted_job','state':'succeeded'} if persisted else None)))
    def timeout(*args,**kwargs):raise RuntimeFailure('TOOL_TIMEOUT','Simulated caller deadline after job commit.')
    monkeypatch.setattr('runtime.execution_control.guarded_call',timeout)
    node=next(n for n in c.workflow['nodes'] if n['kind']=='tool')
    with pytest.raises(QueryPending if persisted and not stricter else RuntimeFailure) as error:
        c.runtime.invoke_guarded(rid,c.auth,'handoff_test',lambda:pytest.fail('No resubmission'),kind='tool',adapter=adapter,reference=rid+':'+node['node_id'],tool_node=node)
    if persisted and not stricter:assert error.value.job['job_id']=='same_persisted_job'
    else:assert error.value.code=='TOOL_TIMEOUT'
    assert calls==([] if stricter else [rid+':'+node['node_id']]) and not c.invocations
