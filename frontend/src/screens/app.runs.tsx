"use client";
import { useCallback, useState } from "react";
import { useBackend } from "@/api/state";
import { PageHeader } from "@/features/runs/RunTrace";
import { ServerRunView } from "@/features/runs/ServerRunView";
import { RunMonitoring } from "@/features/runs/RunMonitoring";
import { ReplyCases } from "@/features/runs/ReplyCases";
export default function Screen() {
  const [status, setStatus] = useState("");
  const subway = useBackend((s) => s.session?.auth.subject.workspace_id === "client-subway");
  const connected = useBackend((s) => s.status === "connected");
  const [listReady, setListReady] = useState(false);
  const scope = useBackend((s) => JSON.stringify(s.session?.auth.subject));
  const [summary, setSummary] = useState<{scope: string; counts: Record<string, number>} | null>(null);
  const onListReady = useCallback((counts?: Record<string, number>) => {
    setListReady(true);
    if (counts) setSummary({scope, counts});
  }, [scope]);
  const extrasReady = connected && (!subway || listReady);
  return (
    <div className="mx-auto max-w-7xl p-6 md:p-10">
      <PageHeader
        title="Runs"
        sub="Server run status and event history for an exact workflow revision."
      />
      <RunMonitoring onStatus={setStatus} enabled={extrasReady} onDemand={subway} summaryCounts={subway && summary?.scope === scope ? summary.counts : undefined}>
        <ServerRunView summaryStatus={status} pageSize={subway ? 20 : 50} onListReady={onListReady} />
        {extrasReady && <ReplyCases />}
      </RunMonitoring>
    </div>
  );
}
