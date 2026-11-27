import {instanceSchema,planSchema} from './orchestration';
import {adaptiveRunSchema} from './adaptive';
import {z} from 'zod';
const text=z.string();
const failure=z.object({error_code:text,category:text,affected_task:text.nullable(),source_or_tool:text.nullable(),retry_eligible:z.boolean(),recovery_strategy:text,human_intervention:z.boolean()});
const finding=z.union([text.transform(statement=>({kind:'narrative',statement,references:[]})),z.object({kind:text,statement:text,references:z.array(z.object({record_id:text,mapping_id:text}))}).passthrough()]);
const result=z.object({summary:text.optional(),findings:z.preprocess(value=>typeof value==='string'?[value]:value,z.array(finding)).optional(),missing_information:z.array(text).optional(),state:text.optional(),classification:text.optional(),coverage:z.record(z.unknown()).optional(),records:z.array(z.object({record_id:text,collection:text.optional(),source_reference:z.unknown().optional(),read_at:text.optional(),values:z.record(z.unknown())})),rule_results:z.array(z.unknown()),tool_receipts:z.array(z.unknown())});
const taskShape=z.object({id:text,label:text,kind:text,state:text,depends_on:z.array(text),capability_id:text,agent_id:text.nullable(),tools:z.array(text),condition:z.union([text,z.record(z.unknown()),z.null()]),result:result.nullable(),errors:z.array(failure),required_evidence:z.array(z.unknown()),completion_criteria:z.array(text),approval_gate:z.object({id:text,label:text,state:text}).nullable().optional()});
export const compositionTaskSchema=z.preprocess(value=>{if(!value||typeof value!=='object')return value;const task=value as Record<string,unknown>;if(task['result']===null||task['result']===undefined)return value;const parsed=result.safeParse(task['result']);if(parsed.success)return value;const raw=task['result'] as Record<string,unknown>;const partial=result.safeParse({...raw,findings:Array.isArray(raw['findings'])?raw['findings'].filter(item=>finding.safeParse(item).success):[]});return {...task,result:partial.success?partial.data:null,unparsed_result:raw,detail_error:'This step returned details in an unsupported format. The saved execution status is still available.'};},taskShape.extend({detail_error:text.optional(),unparsed_result:z.unknown().optional()}));
export const compositionViewSchema=z.object({sequence:z.number().optional(),finished_at:z.number().nullable().optional(),query_concurrency:z.number().nullable().optional(),composition_id:text,workflow_id:text,display_name:text,objective:text,state:text,gaps:z.array(z.record(z.unknown())),created_at:text,tasks:z.array(compositionTaskSchema),master:z.record(z.unknown()).nullable(),workflow_status:text.nullable(),workflow_version:z.number().nullable(),run:z.object({run_id:text,status:text,adaptive:adaptiveRunSchema.optional(),action_plan:planSchema.optional(),action_instances:z.record(instanceSchema).optional(),approvals:z.array(z.object({approval_id:text,resolved_payload:z.record(z.unknown()).optional(),action_digest:text.nullable().optional(),workflow_id:text,workflow_version:z.number(),status:text,allowed_decisions:z.array(z.enum(['approved','rejected'])).default([])}).passthrough()),created_at:z.number(),usage:z.record(z.unknown()),error_code:text.nullable(),diagnostic_reference:text.optional(),previous_failure_feedback:z.array(z.record(z.unknown())).optional(),failures:z.array(failure),recovery_history:z.array(z.record(z.unknown())),outcome:z.record(z.unknown()).nullable(),actions:z.array(z.object({node_id:text,label:text,state:text,inputs:z.record(z.unknown()),receipt:z.record(z.unknown())}))}).nullable(),knowledge:z.record(z.unknown()),memory:z.record(z.unknown()).nullable(),recovery:z.object({eligible:z.boolean(),reason:text,can_clarify:z.boolean().optional(),failure:failure.optional()}),planning:z.object({mode:text,model_calls:z.number(),usage:z.record(z.number()).optional()}),resources:z.record(z.unknown()),request_context:z.record(z.unknown()).optional()});
export const compositionListSchema=z.object({items:z.array(z.object({workflow_id:text,composition_id:text,display_name:text,objective:text,created_at:text,node_count:z.number(),run_id:text.nullable(),status:text,kind:z.literal('composition')}))});
export type CompositionView=z.infer<typeof compositionViewSchema>;
export type CompositionTask=z.infer<typeof compositionTaskSchema>;
export const taskStateLabels:Record<string,string>={pending:'Waiting',ready:'Ready',running:'Running',completed:'Completed',needs_input:'Needs evidence',failed:'Failed',unsupported:'Unsupported',interrupted:'Interrupted',queued:'Queued',blocked:'Blocked',cancelled:'Cancelled',paused_for_approval:'Awaiting approval'};
export function taskEdges(tasks:CompositionTask[]) {return tasks.flatMap(t=>t.depends_on.map(d=>({id:`${d}-${t.id}`,source:d,target:t.id})));}

export function preparationGapMessage(gap:Record<string,unknown>) {
 const reasons=Array.isArray(gap['reasons'])?gap['reasons'].map(String):[String(gap['reason']??'')];
 const messages:Record<string,string>={CASE_IDENTIFIER_REQUIRED:'Add a complaint ID or engine serial to your request.',REQUIRED_RESOURCE_INPUT:'Supply the required fields for the selected connected action.',ENGINEER_REFERENCE_REQUIRED:'Provide the engineer reference for the inspection request.',REGISTERED_TOOL_REQUIRED:'The required tool is not registered in this workspace.',CONNECTOR_NOT_CONFIGURED:'The required connector needs workspace setup.',EXPLICIT_CAPABILITY_NOT_PLANNED:'The generated plan did not include your selected action. Update the request and generate again.',NO_SUPPORTED_CAPABILITY:'No registered capability matches this request.',SCHEMA_INCOMPATIBLE:'The available tool does not accept the inputs required by this task.'};
 return reasons.map(reason=>messages[reason]??(typeof gap['requirement']==='string'?gap['requirement']:'The request requires additional input or authorized workspace capabilities.')).join(' ');
}

export function compositionFailureMessage(code: string | null) {
 if(['SEARCH_UNAVAILABLE','SEARCH_BUSY','SEARCH_BACKEND_TIMEOUT'].includes(code??'')) return 'Public search did not return usable results within its allowed time. Completed work remains saved.';
 if(code==='SEARCH_DEPENDENCY_UNAVAILABLE') return 'Public search requires a missing runtime dependency. Workspace setup must be repaired before retrying.';
 if(code==='ADAPTER_DEPENDENCY_UNAVAILABLE') return 'An execution adapter is missing a runtime dependency. Workspace setup must be repaired before retrying.';
 if(code==='ACTION_EFFECT_UNVERIFIED') return 'An external action has an unconfirmed outcome. Check its saved receipt and provider status before retrying.';
 if(code==='INVESTIGATION_AGENT_REFERENCE') return 'Execution stopped because the agent summary contained an unsupported or missing source citation.';
 if(code==='INVESTIGATION_AGENT_OUTPUT') return 'Execution stopped because the agent summary did not match the required result format.';
 if(code==='DATABASE_BUSY') return 'Execution stopped because the application database was busy.';
 if(code==='INVOCATION_FAILED') return 'Execution stopped because of an internal service failure.';
 return `Execution stopped: ${(code??'unknown failure').replaceAll('_',' ').toLowerCase()}.`;
}

/** Accept persisted revisions monotonically within a run. */
export function newerComposition(previous:CompositionView|null,next:CompositionView):CompositionView {
 return previous?.composition_id===next.composition_id&&previous?.run?.run_id===next.run?.run_id&&(previous.sequence??0)>(next.sequence??0)?previous:next;
}

/** Summarize repeated failures without deleting any durable attempt history. */
export function groupedTaskFailures(errors: CompositionTask['errors']) {
 const groups=new Map<string,CompositionTask['errors'][number]&{count:number}>();
 for(const error of errors) {
  const key=JSON.stringify([error.error_code,error.category,error.source_or_tool,error.recovery_strategy,error.retry_eligible,error.human_intervention]);
  const previous=groups.get(key);
  groups.set(key,{...error,count:(previous?.count??0)+1});
 }
 return [...groups.values()];
}
