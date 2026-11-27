import { render, screen, cleanup } from "@testing-library/react";
import { afterEach, expect, test } from "vitest";
import { NodeTrace } from "./NodeTrace";
import type { WorkflowTrace } from "./useWorkflowTrace";
import { traceAttempts } from "./trace-attempts";
afterEach(cleanup);
const node = { id: "choose", type: "mesh" as const, position: { x: 0, y: 0 }, data: { kind: "condition" as const, label: "Choose" } };
const run = { run_id: "run_one", workflow_id: "workflow", workflow_version: 1, status: "completed" as const, approvals: [] };
const trace = { available: true,hasMoreRuns:false,loadMoreRuns:()=>{},hasMoreEvents:false,loadMoreEvents:()=>{}, runs: [run], runId: run.run_id, run, events: [], runState: {}, activeEdges: new Set<string>(), error: null, loading: false, revision: null, retry: () => {}, selectRun: () => {} } satisfies WorkflowTrace;
test("historical missing evidence is explicit and unrelated nodes are excluded", () => {
  render(<NodeTrace node={node} trace={{ ...trace, events: [{ event_id: "evt", run_id: run.run_id, workflow_id: "workflow", workflow_version: 1, timestamp: "2026-10-11T09:00:00Z", source: "runtime", event_type: "node.completed", details: { node_id: "other", output: "unrelated private data" } }] }} />);
  expect(screen.getAllByText("Not captured for this run.").length).toBeGreaterThan(0);
  expect(screen.queryByText(/unrelated private data/)).toBeNull();
});
test("branch evidence shows actual observation, rule and outcome", () => {
  const events = [
    { event_type: "node.observed", details: { node_id: "choose", observation: { ticket: "T002" } } },
    { event_type: "node.completed", details: { node_id: "choose", expression: "input.status == 'open'", evaluated_value: true, outcome: "yes", explanation: "Both required conditions matched.", next_nodes: ["analyze"] } },
  ].map((event, i) => ({ ...event, event_id: `evt_${i}`, run_id: run.run_id, workflow_id: "workflow", workflow_version: 1, timestamp: "2026-10-11T09:00:00Z", source: "runtime" }));
  render(<NodeTrace node={node} trace={{ ...trace, events, runState: { choose: "success" } }} />);
  expect(screen.getAllByText(/T002/)[0]).toBeInTheDocument();
  expect(screen.getByText("yes")).toBeInTheDocument();
  expect(screen.getAllByText(/input.status/)[0]).toBeInTheDocument();
  expect(screen.getAllByText("Both required conditions matched.")[0]).toBeInTheDocument();
});
test("failed attempts remain separate from a later successful retry after persisted reload", () => {
  const events = [
    {event_type:"node.observed",details:{node_id:"choose",invocation_id:"first",attempt:1,input:{value:"original"}}},
    {event_type:"node.failed",details:{node_id:"choose",invocation_id:"first",error_code:"PROVIDER_UNAVAILABLE"}},
    {event_type:"node.observed",details:{node_id:"choose",invocation_id:"second",attempt:2,input:{value:"original"}}},
    {event_type:"node.completed",details:{node_id:"choose",invocation_id:"second",output:{value:"verified"}}},
  ].map((event,i)=>({...event,event_id:`attempt_${i}`,run_id:run.run_id,workflow_id:"workflow",workflow_version:1,source:"runtime",timestamp:`2026-11-27T09:00:0${i}Z`}));
  const restored=JSON.parse(JSON.stringify(events)) as typeof events;
  const attempts=traceAttempts(restored);
  expect(attempts).toHaveLength(2);
  expect(attempts[0]?.output).toBeUndefined();
  expect(attempts[1]?.error).toBeUndefined();
  expect(attempts.map(a=>a.duration)).toEqual([1000,1000]);
  render(<NodeTrace node={node} trace={{...trace,events:restored,runState:{choose:"success"}}}/>);
  expect(screen.getByLabelText("Invocation attempt 1")).toHaveTextContent("PROVIDER_UNAVAILABLE");
  expect(screen.getByLabelText("Invocation attempt 1")).not.toHaveTextContent("verified");
  expect(screen.getByLabelText("Invocation attempt 2")).toHaveTextContent("verified");
});
test("cancelled progression, partial outcome and uncertain effects remain explicit",()=>{
  const events=[{event_id:"active",run_id:run.run_id,workflow_id:"workflow",workflow_version:1,source:"runtime",timestamp:"2026-11-27T09:00:00Z",event_type:"node.started",details:{node_id:"choose",invocation_id:"pending"}}];
  const cancelled={...run,status:"cancelled" as const,result_summary:"partial",safety:{error_code:null,cancellation:null,usage:{},uncertain_effects:[{effect_reference:"pending",outcome:"unknown"}],policy_revision:1,effective_policy:{read_only:true,require_action_approval:true,restricted_tools:[],restricted_sources:[],limits:{},model_timeout_seconds:null,tool_timeout_seconds:null,delegation_timeout_seconds:null,step_timeout_seconds:null}}};
  render(<NodeTrace node={node} trace={{...trace,run:cancelled,events,runState:{choose:"running"}}}/>);
  expect(screen.getAllByText("cancelled").length).toBeGreaterThan(0);
  expect(screen.getByText(/Partial business outcome/)).toBeInTheDocument();
  expect(screen.getByText(/reconciliation required/)).toBeInTheDocument();
});
