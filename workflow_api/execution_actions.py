"""Connected-plan hooks for GraphRunner; execution and effect ownership stay there."""
from copy import deepcopy
import logging
from jsonschema import Draft202012Validator,FormatChecker
from workflow_api.action_bindings import resolve_inputs,binding_value,deny
from runtime.service import digest


def action_for(workflow,node_id):
    return next((a for a in workflow.get('metadata',{}).get('connected_action_plan',{}).get('actions',[]) if a['action_id']==node_id),None)



def check_frozen(workflow, node, inputs, *, now=None):
    """Recheck live validity without resolving or changing an approved payload."""
    plan = workflow.get('metadata', {}).get('connected_action_plan')
    if not plan:
        return
    deadline = plan['constraints'].get('deadline')
    if deadline:
        from datetime import datetime, timezone
        current = datetime.now(timezone.utc) if now is None else datetime.fromtimestamp(now, timezone.utc)
        if current >= datetime.fromisoformat(deadline.replace('Z', '+00:00')):
            deny('Plan deadline has expired.', 'ACTION_DEADLINE_EXCEEDED')
    action = action_for(workflow, node['node_id'])
    if action:
        from workflow_api.calendar_intent import check_runtime
        check_runtime(workflow, action, inputs)


def params(workflow,node,run,*,now=None):
    metadata=workflow.get('metadata',{});plan=metadata.get('connected_action_plan')
    if not plan:return None
    if plan['constraints'].get('deadline'):
        from datetime import datetime,timezone
        if datetime.now(timezone.utc)>=datetime.fromisoformat(plan['constraints']['deadline'].replace('Z','+00:00')):deny('Plan deadline has expired.','ACTION_DEADLINE_EXCEEDED')
    context=metadata['action_binding_context'];actions={a['action_id']:a for a in plan['actions']}
    pin=metadata.get('overview_intent',{}).get('calendar_occurrence')
    if pin and run.get('automation_reference'):
        from workflow_api.calendar_occurrences import values
        context=deepcopy(context)
        context['validated_context'].update(values(pin,run['automation_reference'].get('scheduled_due')))
    if node['node_id']=='workflow_output':
        for aid in plan['completion_criteria']:
            if run.get('action_instances',{}).get(aid,{}).get('state')!='completed':deny('Plan completion criteria are not satisfied.','ACTION_INCOMPLETE')
        return {'actions':deepcopy(run.get('action_instances',{}))}
    if node['node_id'].startswith('condition_'):
        action=actions.get(node['node_id'].removeprefix('condition_'))
        if action:
            return {'condition':binding_value(action['when']['binding'],context,actions,run)==action['when']['equals']}
    action=actions.get(node['node_id'])
    if not action:return None
    review=metadata.get('overview_intent',{}).get('communication',{}).get('review')
    if review and action['capability_id'] in metadata.get('connected_contracts',{}) and metadata['connected_contracts'][action['capability_id']].get('supported_operation')=='calendar.create':
        import time
        from workflow_api.communication_timing import runtime_values
        context=deepcopy(context)
        context['validated_context'].update(runtime_values(review,run,node['node_id'],time.time() if now is None else now,
            run.get('automation_reference',{}).get('scheduled_due')))
    result=resolve_inputs(action,context,actions,run)
    from workflow_api.calendar_intent import check_runtime
    check_runtime(workflow,action,result)
    if action['capability_id']=='tool.subway_query':
        from workflow_api.descriptive_measures import pin,check
        resolution=pin(context.get('validated_context',{}).get('subway_query_catalog',{}))
        if resolution:check(result.get('query',{}),resolution)
    if workflow.get('metadata',{}).get('adaptive_control',{}).get('kind')=='workflow-investigation' and action['capability_id']=='subway.plan_query':
        result.setdefault('context',{})['user_values']=deepcopy(context['user_values'])
        result.setdefault('context',{})['investigation_task']=dict(objective=plan['goal'],instructions=action['instructions'],
            assessment=deepcopy(run.get('adaptive',{}).get('assessment')),plan_revision=plan['revision'])
    overview=metadata.get('overview_intent',{})
    if action['capability_id']=='subway.plan_query' and run.get('automation_reference',{}).get('trigger',{}).get('kind')=='event':
        result.setdefault('context',{})['trigger_event']=deepcopy(run['automation_reference']['trigger'])
        result['context']['subway_event_filters']=deepcopy(run['automation_reference']['trigger'].get('query_filters',[]))
    if action['capability_id']=='subway.plan_query' and overview.get('subway_temporal'):
        from workflow_api.subway_automation import date_filters
        result.setdefault('context',{})['subway_date_filters']=date_filters(overview,run)
    branch=deepcopy(context.get('validated_context',{}).get('subway_filter_branches',{}).get(action['action_id']))
    if branch:
        extra=deepcopy(context.get('validated_context',{}).get('subway_date_filters',[]))
        if overview.get('subway_temporal'):
            from workflow_api.subway_automation import date_filters
            extra=date_filters(overview,run)
        extra+=deepcopy(run.get('automation_reference',{}).get('trigger',{}).get('query_filters',[]))
        for predicate in extra:
            if predicate not in branch['filters']:branch['filters'].append(predicate)
        if action['capability_id']=='subway.plan_query':result.setdefault('context',{})['subway_filter_branch']=branch
        elif action['capability_id']=='tool.subway_query':
            from workflow_api.query_branches import check
            check(result.get('query',{}),branch)
    if action['capability_id']=='tool.workflow_data_query' and overview.get('query'):
        if result.get('query')!=overview['query']:deny('Query differs from the reviewed automation template.','AUTOMATION_SCOPE_DENIED')
        if overview.get('temporal_pin'):
            from workflow_api.temporal_queries import resolve
            reference=run.get('automation_reference')
            due=reference.get('scheduled_due') if reference else overview['prepared_at']
            if due is None:deny('Logical occurrence time is missing.','AUTOMATION_SCOPE_DENIED')
            result['query']=resolve(overview['query'],overview['temporal_pin'],due)
    if action['capability_id'] in {'content.prepare','simpsons.assess'}:
        required=context.get('validated_context',{}).get('subway_filter_reports',{}).get(action['action_id'],[])
        if any(aid not in action['depends_on'] or run.get('action_instances',{}).get(aid,{}).get('state')!='completed' for aid in required):
            deny('Every pinned alternative must complete and feed the report.','ACTION_INCOMPLETE')
        if metadata.get('goal_planning'):
            upstream={aid:deepcopy(run['action_instances'][aid]['output']) for aid in action['depends_on'] if run['action_instances'][aid]['output']!=result.get('data')}
            if upstream:result['data']={'primary':result['data'],'upstream_results':upstream}
        categories={aid:deepcopy(pin) for aid,pin in context.get('validated_context',{}).get('subway_filter_branches',{}).items() if aid in action['depends_on'] and actions[aid]['capability_id']=='tool.subway_query'}
        if categories:
            data=result['data']
            result['data']={**data,'filter_categories':categories} if isinstance(data,dict) else {'primary':data,'filter_categories':categories}
        from workflow_api.descriptive_measures import pin as measure_pin
        catalog=context.get('validated_context',{}).get('subway_query_catalog',{})
        resolution=measure_pin(catalog)
        if resolution:
            basis=dict(resolution=deepcopy(resolution),fields=[dict(field_id=f['field_id'],source=d['label'],name=f['name']) for d in catalog['sources'] for f in d['fields'] if f['field_id'] in {m['field_id'] for m in resolution['metrics']}])
            basis['queries']={}
            for aid in action['depends_on']:
                if actions[aid]['capability_id']=='tool.subway_query':
                    query=resolve_inputs(actions[aid],context,actions,run)['query']
                    basis['queries'][aid]=dict(query_id=run['action_instances'][aid]['output']['query_id'],metrics=deepcopy(query['metrics']),group_by=deepcopy(query['group_by']))
            data=result['data']
            result['data']={**data,'descriptive_measure_basis':basis} if isinstance(data,dict) else {'primary':data,'descriptive_measure_basis':basis}
            action=deepcopy(action)
            action['instructions']+=' Label every recorded measure separately using descriptive_measure_basis. Preserve each requested statistic and currency group; do not infer measure equivalence, an approved basis or policy outcomes.'
        if action['capability_id']=='simpsons.assess':
            result['data']={'primary':result['data'],'saved_business_definitions':deepcopy(context.get('validated_context',{}).get('simpsons_business_knowledge',{}))}
        result['instructions']=action['instructions']
        if context.get('validated_context',{}).get('demo_context'):
            from workflow_api.subway_presentation import GUIDANCE
            result['instructions']+=' '+GUIDANCE
        if run.get('automation_reference') and 'tool.subway_query' in metadata['connected_contracts']:
            result['data']={'primary':result['data'],'automation_trigger':deepcopy(run['automation_reference']),'original_objective':plan['goal'],'assessment':deepcopy(run.get('adaptive',{}).get('assessment'))}
            result['instructions']+=' Include the original objective, reporting period, actual source freshness, verified calculations, cited evidence, completeness, limitations and execution status. Historical snapshots do not establish current business activity; unknown sync coverage is a limitation.'
        detail_pages={aid:dict(query_id=item['output'].get('query_id'),coverage=deepcopy(item['output']['coverage']))
            for aid in action['depends_on']
            for item in [run.get('action_instances',{}).get(aid,{})]
            if actions[aid]['capability_id']=='tool.subway_query' and item.get('state')=='completed'
            and item.get('output',{}).get('coverage',{}).get('has_more')
            and not item['output']['coverage'].get('aggregate_complete')}
        if detail_pages:
            result['data']={'primary':result['data'],'query_detail_pages':detail_pages}
            result['instructions']+=' Disclose returned_rows, total_result_rows, matched_records and has_more for each query_detail_pages entry. Detail rows are an incomplete page, not an exhaustive comparison. Do not infer population totals, exception rates or absence of exceptions from a page. Use only executed complete aggregates for population statistics; clearly identify requested analysis that remains unsupported by the returned detail.'
        result['source_references']=deepcopy(action['evidence_references'])
        from workflow_api.aggregate_math import percentages,GUIDANCE
        query_inputs={aid:resolve_inputs(actions[aid],context,actions,run).get('query') for aid in action['depends_on'] if run['action_instances'][aid].get('capability_id')=='tool.subway_query' and run['action_instances'][aid]['state']=='completed'}
        derived=percentages([{**run['action_instances'][aid],'action_id':aid} for aid in action['depends_on']],
            dict(workspace_id=run['workspace_id'],subject_id=run['subject_id']),subway_context=catalog,queries=query_inputs)
        if query_inputs and (catalog.get('interpretation') or {}).get('percentage_basis','none')!='none' and not derived:
            deny('Requested percentages require complete compatible verified numerator and denominator counts.','ACTION_CONTENT_UNVERIFIED')
        if derived:
            result['data']={'primary':result['data'],'verified_aggregate_math':derived}
            result['instructions']+=' '+GUIDANCE
        from runtime.report_tables import context as table_context,GUIDANCE as TABLE_GUIDANCE
        tables=table_context(plan,action,run.get('action_instances',{}),metadata['connected_contracts'])
        if tables:
            data=result['data']
            result['data']={**data,'report_table_context':tables} if isinstance(data,dict) else {'primary':data,'report_table_context':tables}
            result['instructions']+=' '+TABLE_GUIDANCE
    if node['kind']=='agent' and action['capability_id'] in {'content.prepare','simpsons.assess'}:
        from runtime.content_links import supply
        supply(result)
    if node['kind']=='agent' and action['capability_id'] not in {'content.prepare','simpsons.assess','subway.plan_query','data.plan_query'}:
        from workflow_api.investigation_agents import packet
        sources=[e for dep in action['depends_on'] for e in run.get('task_checkpoints',{}).get(dep,{}).get('result',{}).get('source_evidence',[])]
        result.setdefault('context',{})['evidence']=packet(sources)
        result['context']['task']={'task_id':action['action_id'],'capability_id':action['capability_id']}
    agent=next(a for a in workflow['agents'] if a['agent_id']==node['agent_id'])
    if node['kind']=='tool':
        if plan.get('scope',{}).get('workspace_id')=='client-subway' and context.get('validated_context',{}).get('demo_context'):
            from workflow_api.subway_presentation import prepare_delivery
            result=prepare_delivery(result,action['capability_id'])
        # Exact Registry schema will be checked again by prepare_tool immediately before dispatch.
        c=metadata['connected_contracts'][action['capability_id']];schema=c['input_schema']
    else:schema=agent['input_schema']
    if list(Draft202012Validator(schema,format_checker=FormatChecker()).iter_errors(result)):deny('Resolved payload violates the registered input schema.','ACTION_INPUT_INVALID')
    return result


def validate_content_tables(workflow,node,output):
    action=action_for(workflow,node['node_id'])
    if not action or action['capability_id'] not in {'content.prepare','simpsons.assess'}:return
    for tab in output.get('tabs',[]):
        if any(len(row)!=len(tab['headers']) for row in tab['rows']):
            from runtime.service import RuntimeFailure
            error=RuntimeFailure('AGENT_OUTPUT_INVALID','Generated report rows must match their headers.')
            error.invalid_model_output=True
            error.validation_field='tabs/rows'
            error.validation_hint='Every report row must contain exactly one cell for each header, in the same order. Use null for unavailable values, including missing middle columns. Preserve all source citations and evidence qualifications. Never drop a column or shift values.'
            raise error


def content_urls(value):
    from runtime.content_links import urls
    return urls(value)


def validate_content(workflow,node,output,inputs):
    action=action_for(workflow,node['node_id'])
    if action and action['capability_id']=='subway.plan_query' and isinstance(output,dict) and 'query' in output:
        from workflow_api.subway_query_model import canonical_projection
        output['query']=canonical_projection(output['query'])
        from workflow_api.subway_queries import SubwayQueries
        from workflow_api.service import ApiFailure
        catalog=inputs.get('context',{}).get('subway_query_catalog',{})
        datasets={d['dataset_id']:d for d in catalog.get('sources',[])}
        fields={f['field_id']:{**f,'dataset_id':d['dataset_id']} for d in datasets.values() for f in d['fields']}
        relationships={r['relationship_id']:r for r in catalog.get('relationships',[])}
        try:
            SubwayQueries.validate(None,output['query'],dict(datasets=datasets,fields=fields,relationships=relationships))
            from workflow_api.descriptive_measures import pin,check as check_measures
            resolution=pin(catalog)
            if resolution:check_measures(output['query'],resolution)
            if inputs.get('context',{}).get('subway_filter_branch'):
                from workflow_api.query_branches import check
                check(output['query'],inputs['context']['subway_filter_branch'])
            for expected in inputs.get('context',{}).get('subway_date_filters',[])+inputs.get('context',{}).get('subway_event_filters',[]):
                if output['query']['filters'].count(expected)!=1:
                    raise ApiFailure('SUBWAY_QUERY_INVALID','Preserve the exact reporting-period filters.',422)
        except ApiFailure as exc:
            from runtime.service import RuntimeFailure
            error=RuntimeFailure('AGENT_OUTPUT_INVALID','Subway query does not match the selected metadata or reporting requirements.',422)
            error.invalid_model_output=True
            error.validation_field='query'
            error.validation_hint=exc.code+': '+str(exc)
            raise error from None
    if action and action['capability_id']=='data.plan_query' and isinstance(output,dict) and 'query' in output:
        from workflow_api.data_queries import canonical_model_projection,DataQueries
        from workflow_api.service import ApiFailure
        output['query']=canonical_model_projection(output['query'])
        catalog=inputs.get('context',{}).get('data_query_catalog',{})
        datasets={d['dataset_id']:d for d in catalog.get('datasets',[])}
        fields={f['field_id']:{**f,'dataset_id':d['dataset_id']} for d in datasets.values() for f in d['fields']}
        relationships={r['relationship_id']:r for r in catalog.get('relationships',[])}
        try:DataQueries.validate(None,output['query'],({},datasets,fields,relationships))
        except ApiFailure as exc:
            from runtime.service import RuntimeFailure
            error=RuntimeFailure('AGENT_OUTPUT_INVALID','Generated query does not match the reviewed catalogue.',422)
            error.invalid_model_output=True;error.validation_field='query'
            error.validation_hint=('Typed-query validation: '+str(exc)+
                ' Correct that rule using the supplied catalogue. Fields must belong to the base or authorized join target. '
                'Preserve requested scope; never invent IDs, joins or filters. Use clarification for unsupported requirements.')[:400]
            raise error
        return
    if not action or action['capability_id'] not in {'content.prepare','simpsons.assess'}:return
    from runtime.report_tables import normalize,validate
    data=inputs.get('data',{})
    tables=data.get('report_table_context') if isinstance(data,dict) else None
    normalize(output,tables)
    validate(output,tables)
    validate_content_tables(workflow,node,output)
    def invalid(field,hint):
        from runtime.service import RuntimeFailure
        error=RuntimeFailure('ACTION_CONTENT_UNVERIFIED','Generated content must use only supplied source references and verified URLs.',422)
        error.invalid_model_output=True;error.validation_field=field;error.validation_hint=hint
        raise error
    from runtime.content_links import render
    if not render(output,inputs):
        invalid('content_urls','Use only the supplied PRAXI_SOURCE_URL tokens. Unknown tokens and invented links cannot be delivered.')
    refs=output.get('source_references',[])
    if not set(refs)<=set(inputs['source_references']) or inputs['source_references'] and not refs:
        invalid('source_references','Copy the exact supplied source reference tokens. Do not invent references or omit all required citations.')
    url=inputs.get('artifact_url')
    if url and url not in output.get('body','') and url not in output.get('summary',''):
        invalid('body','Include the exact supplied artifact_url in body or summary. Do not shorten, rewrite, replace or invent an artifact URL.')
    if content_urls(output)-content_urls(inputs):
        logging.getLogger(__name__).warning('Connected content rejected: unprovided_url')
        invalid('content_urls','Use only exact URLs present in the supplied inputs or verified upstream receipts. Preserve their host, path and query. Do not invent links or append sharing parameters.')


def verify(workflow,node,output,inputs):
    action=action_for(workflow,node['node_id'])
    if not action:return
    if (action['capability_id']=='content.prepare' and workflow.get('metadata',{}).get('connected_action_plan',{}).get('scope',{}).get('workspace_id')=='client-subway'
            and workflow.get('metadata',{}).get('action_binding_context',{}).get('validated_context',{}).get('demo_context')):
        from workflow_api.subway_presentation import prepare_content
        prepared=prepare_content(output)
        output.clear();output.update(prepared)
    validate_content(workflow,node,output,inputs)
    if node['kind']=='agent' and action['capability_id'] not in {'content.prepare','simpsons.assess','subway.plan_query','data.plan_query'}:
        from workflow_api.investigation_agents import validate_analysis
        from workflow_api.service import ApiFailure
        try:checked=validate_analysis(output,inputs['context']['evidence'])
        except ApiFailure as exc:deny('Specialist findings cite unprovided evidence.',exc.code)
        output.clear();output.update(checked)
    if node['kind']=='tool':
        if action['capability_id']=='tool.subway_query':
            from workflow_api.business_knowledge_model import digest as query_digest
            pin=workflow.get('metadata',{}).get('client_package_pin',{})
            scope=workflow['metadata']['connected_action_plan']['scope']
            if (output.get('query_sha256')!=query_digest(inputs.get('query')) or
                    output.get('ontology_version')!=workflow['metadata']['action_binding_context']['validated_context'].get('subway_query_catalog',{}).get('ontology_version',pin.get('ontology_version')) or
                    output.get('scope')!={'workspace_id':scope['workspace_id'],'owner_id':scope['owner_id']} or
                    output.get('coverage',{}).get('complete_scan') is not True):
                deny('Subway receipt does not verify this exact scoped query.','ACTION_RECEIPT_INVALID')
        if action['capability_id']=='tool.subway_assess':
            from workflow_api.business_knowledge_model import digest as assessment_digest
            pin=workflow.get('metadata',{}).get('client_package_pin',{})
            scope=workflow['metadata']['connected_action_plan']['scope']
            if (output.get('input_sha256')!=assessment_digest(inputs) or output.get('ontology_version')!=workflow['metadata']['action_binding_context']['validated_context'].get('subway_query_catalog',{}).get('ontology_version',pin.get('ontology_version'))
                    or output.get('scope')!={'workspace_id':scope['workspace_id'],'owner_id':scope['owner_id']}
                    or output.get('report',{}).get('provenance',{}).get('mode')!=('modeled_demonstration' if workflow['metadata']['action_binding_context']['validated_context'].get('demo_context') else 'source_records')):
                deny('Assessment receipt does not verify this scoped request.','ACTION_RECEIPT_INVALID')
        if output.get('status') in ('failed','error','rejected'):deny('Connector did not confirm the operation.','ACTION_RECEIPT_INVALID')
        if 'spreadsheet_id' in output and 'spreadsheet_url' in output:
            from urllib.parse import urlsplit
            url=urlsplit(output['spreadsheet_url'])
            if url.scheme!='https' or url.netloc!='docs.google.com' or url.path.rstrip('/') not in ('/spreadsheets/d/'+output['spreadsheet_id'],'/spreadsheets/d/'+output['spreadsheet_id']+'/edit'):
                deny('Spreadsheet receipt URL does not identify the created artifact.','ACTION_RECEIPT_INVALID')


def observed(workflow,node,run,inputs):
    plan=workflow.get('metadata',{}).get('connected_action_plan')
    if not plan:return
    for action in plan['actions']:
        run.setdefault('action_instances',{}).setdefault(action['action_id'],dict(state='pending',capability_id=action['capability_id'],depends_on=deepcopy(action['depends_on']),external_effect_status='not_started'))
    action=action_for(workflow,node['node_id'])
    if not action:return
    plan=workflow['metadata']['connected_action_plan']
    run['action_plan_reference']={'plan_id':plan['plan_id'],'revision':plan['revision'],'fingerprint':plan['fingerprint'],'scope':deepcopy(plan['scope'])}
    run.setdefault('action_instances',{}).setdefault(action['action_id'],{}).update(state='executing',capability_id=action['capability_id'],
        depends_on=deepcopy(action['depends_on']),resolved_inputs=deepcopy(inputs),input_fingerprint=digest(inputs),
        approval_references=[a['approval_id'] for a in run['approvals'] if a['status']=='approved' and a.get('action_digest')==digest({'node_id':node['node_id'],'kind':node['kind'],'tool_id':node.get('tool_id'),'agent_id':node.get('agent_id'),'params':inputs})],
        external_effect_status='intent_persisted' if action['required_approvals'] else 'not_applicable')
    from workflow_api.action_bindings import content_target
    run['action_instances'][action['action_id']]['input_provenance']=[dict(field=b['target'],binding_kind=b['kind'],
        provenance_type='SYNTHETIC' if b['kind']=='evidence' and workflow.get('metadata',{}).get('business_preparation',{}).get('evidence_context') else 'INFERRED' if b['kind']=='generated' else run.get('action_instances',{}).get(b.get('action_id'),{}).get('provenance_type','DERIVED') if b['kind']=='output' else 'ACTUAL',
        authority_classification='generated_content' if action['capability_id']=='content.prepare' or content_target(b['target']) else 'execution_input',
        source_reference=dict(action_id=b['action_id'],path=b['path']) if 'action_id' in b else dict(key=b['key'],path=b['path'])) for b in action['bindings']]


def completed(workflow,node,run,output):
    action=action_for(workflow,node['node_id'])
    if not action:return
    item=run.setdefault('action_instances',{}).setdefault(action['action_id'],{})
    scenario=bool(workflow.get('metadata',{}).get('business_preparation',{}).get('evidence_context'))
    source_read=workflow['metadata']['connected_contracts'][action['capability_id']].get('retrieval_task')
    item.update(state='completed',output=deepcopy(output),output_fingerprint=digest(output),
        verified_receipt=node['kind']=='tool',provenance_type='SYNTHETIC' if scenario and source_read else 'ACTUAL' if node['kind']=='tool' else 'INFERRED',
        source_references=deepcopy(action['evidence_references']),assumptions=[dict(value=v,provenance_type='SYNTHETIC',permitted_uses=['analytical_continuation']) for v in (output or {}).get('assumptions',[])],external_effect_status='connector_confirmed' if action['required_approvals'] else 'not_applicable')
    if run.get('adaptive',{}).get('kind')=='workflow-investigation':
        item['plan_revision']=run['adaptive']['revision']
        item['action_plan_fingerprint']=workflow['metadata']['connected_action_plan']['fingerprint']
        if action['capability_id']=='tool.subway_documents':
            item['document_evidence']=[{k:deepcopy(r[k]) for k in ('source_id','version_id','source_sha256','excerpt_sha256','location','scope') if k in r} for r in output.get('records',[])]
    from workflow_api.workflow_knowledge import completed_usage
    item['ontology_usage']=completed_usage(workflow,action,run)
    # Existing checkpoint/recovery storage is reused with stable action-specific keys.
    checkpoint_result=deepcopy(output)
    checkpoint_result['state']='completed'
    sources=[e for dep in action['depends_on'] for e in run.get('task_checkpoints',{}).get(dep,{}).get('result',{}).get('source_evidence',[])]
    if node['kind']=='tool' and 'records' in output and 'coverage' in output:sources.append(deepcopy(output))
    if sources:checkpoint_result['source_evidence']=list({digest(e):deepcopy(e) for e in sources}.values())
    run.setdefault('task_checkpoints',{})[action['action_id']]={'state':'completed','result':checkpoint_result,'action_plan_id':workflow['metadata']['connected_action_plan']['plan_id']}


def preflight(connector,inputs):
    # Only local validation here: never contact a provider before approval.
    recipient=getattr(connector,'recipient',None)
    if callable(recipient) and 'to' in inputs:recipient(inputs['to'])
    if getattr(connector,'definition',{}).get('provider_id')=='google_calendar' and 'event' in inputs:
        from connector_extension.calendar import validate_event
        validate_event(inputs['event'])
    calendars=getattr(connector,'calendars',None)
    if calendars and inputs.get('calendar_id') not in calendars:deny('Calendar is outside current connector restrictions.','DESTINATION_NOT_AUTHORIZED')
