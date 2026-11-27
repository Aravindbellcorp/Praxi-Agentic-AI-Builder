import type { RunEvent } from "@/api/contracts.generated";

export function traceAttempts(events: RunEvent[]) {
  const groups = new Map<string, RunEvent[]>();
  for (const event of events) {
    const id = event.details?.["invocation_id"];
    // Routing/approval events without an invocation never supply another
    // attempt's inputs or outputs.
    const key = typeof id === "string" ? id : "legacy-unattributed";
    groups.set(key, [...(groups.get(key) ?? []), event]);
  }
  return [...groups].map(([id, items], index) => {
    const latest = [...items].reverse();
    const started = items.find(e => ["node.observed", "node.started", "execution.started"].includes(e.event_type));
    const ended = latest.find(e => ["node.completed", "node.failed", "execution.result"].includes(e.event_type));
    const observed = latest.find(e => e.event_type === "node.observed")?.details;
    const completed = latest.find(e => e.event_type === "node.completed")?.details;
    const duration = started && ended ? Date.parse(ended.timestamp) - Date.parse(started.timestamp) : undefined;
    const failed = items.some(e => e.event_type === "node.failed" || (e.event_type === "execution.result" && e.details?.["status"] === "failed"));
    return { id, events: items, number: started?.details?.["attempt"] ?? index + 1,
      started: started?.timestamp, ended: ended?.timestamp,
      duration: duration !== undefined && Number.isFinite(duration) && duration >= 0 ? duration : undefined,
      status: failed ? "failed" : completed ? "completed" : ended?.details?.["status"] ?? "running",
      input: observed?.["input"] ?? observed?.["inputs"], output: completed?.["output"],
      error: latest.find(e => e.details?.["error_code"])?.details?.["error_code"] };
  });
}
