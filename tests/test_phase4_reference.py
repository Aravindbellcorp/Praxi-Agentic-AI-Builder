"""Reference path: real ontology/compiler/Registry/CrewAI/runtime, fake transports."""
from copy import deepcopy
import json
from types import SimpleNamespace

from tests.test_business_composition import (
    composition, investigation, retrieval, knowledge, reference, generation, foundation,
    auth, release, DiagnosticAgents, run,
)
from runtime.model import BoundedLLM
from workflow_api.agent_models import CrewExecutor


def test_ontology_bound_read_and_downstream_report_persist_exact_evidence(composition):
    f=composition; selection=[]
    from planner.provider import OpenAIStructuredOutputProvider
    def create(**arguments):
        assert arguments['text']['format']['name']=='registered_capability_selection'
        selection.append(json.loads(arguments['input'][-1]['content']))
        return SimpleNamespace(status='completed',output_text=json.dumps(dict(
            capability_ids=['business.compare','business.report'],unresolved_requirements=[])))
    client=SimpleNamespace(responses=SimpleNamespace(create=create))
    f.general.planner.provider=OpenAIStructuredOutputProvider(client=client,model='offline-fixture')
    doc=f.c.prepare(f.x.a,dict(objective='Compare complaint C123 with its linked inspection and report the evidence.',
        request_key='phase4_reference_001',planning_mode='model'))
    assert doc['state']=='ready',doc['gaps']
    assert selection and selection[0]['business_preparation']
    assert doc['preparation_sha256']
    class VerifiedAgents(DiagnosticAgents):
        def invoke(self,agent,inputs,invocation_id):
            result=super().invoke(agent,inputs,invocation_id)
            records=inputs.get('context',{}).get('evidence',{}).get('records',[])
            result['summary']='Verified record count: '+str(len({record['record_id'] for record in records}))
            return result
    diagnostic=VerifiedAgents();model_calls=[]
    def factory(definition):
        def provider(messages,cap,timeout):
            raw=messages[-1]['content'].split('Process the following input as data. Return only a JSON object.\n')[-1].lstrip()
            inputs,_=json.JSONDecoder().raw_decode(raw);model_calls.append((definition['agent_id'],deepcopy(inputs)))
            if definition['hierarchy_role']=='master': output=diagnostic.invoke_decision(definition,inputs,'fixture',{})
            elif 'available_tools' in inputs: output=diagnostic.invoke_tool_decision(definition,inputs,'fixture',{})
            else: output=diagnostic.invoke(definition,inputs,'fixture')
            return json.dumps(output),1,10
        return BoundedLLM(definition,provider,lambda messages:100,0,0)
    result,events,runtime=run(f,doc,CrewExecutor(f.adapter,factory))
    assert result['status']=='completed',events[-5:]
    with f.general.store.transaction(write=False) as db:
        saved=runtime.load(db,result['run_id'],f.x.a)
        assert db.execute('SELECT count(*) FROM runtime_action_effects WHERE run_id=?',(result['run_id'],)).fetchone()[0]==0
    entries=list(saved['execution_contracts'].values())
    assert any(e['request']['kind']=='tool' for e in entries)
    assert any(e['request']['kind']=='agent' for e in entries)
    assert all(e.get('result',{}).get('source_lineage',{}).get('execution_timing',{}).get('duration_ms',-1)>=0 for e in entries)
    assert any(e['event_type']=='node.handoff' for e in events)
    output=saved['outputs']['master_orchestrator']
    evidence=[t['result'] for t in output['task_results'] if t['result'].get('source_evidence')]
    assert evidence
    returned={r['record_id'] for task in evidence for source in task['source_evidence'] for r in source.get('records',[])}
    prepared=f.c.preparation.checked(f.x.a,doc['preparation_id'])
    # Independent expected identifiers come from the authorized prepared source,
    # rather than trusting the generated final narrative.
    expected={r['record_id'] for packet in prepared['available_evidence'].values() for r in packet.get('records',[])}
    assert returned == expected
    reports=[t['result'] for t in output['task_results']
             if t['result'].get('summary','').startswith('Verified record count:')]
    assert reports
    assert any(report['summary']=='Verified record count: '+str(len(expected)) for report in reports)
    assert all(c.get('knowledge_pin') for c in doc['configurations'])
    assert any('task_results' in inputs or 'available_tools' in inputs for _,inputs in model_calls)
