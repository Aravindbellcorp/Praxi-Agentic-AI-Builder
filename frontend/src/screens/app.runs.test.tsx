import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { api } from "@/api/client";
import { useBackend } from "@/api/state";
import Runs from "./app.runs";

const run = { run_id: "run_recent", workflow_id: "cw_recent", workflow_version: 1, workflow_name: "Recent purchasing review", status: "completed", approvals: [] };
const page = { items: [run], total: 21, has_more: true, next_cursor: "older", status_breakdown: {queued:2,running:1,paused_for_approval:1,completed:10,failed:3,blocked:2,rejected:1,cancelled:1} };
beforeEach(() => {
  useBackend.setState({ status: "connected", session: {
    runtime_available: true, reply_monitor_available: false,
    auth: { decision: "allow", subject: { workspace_id: "client-subway", subject_id: "subway-client" }, permissions: ["runs.view"] },
  } as never });
  window.history.replaceState({}, "", "/app/runs");
  vi.spyOn(api, "monitoring").mockReturnValue(new Promise(() => {}));
});
afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.useRealTimers(); });

it("requests 20 runs before monitoring, and details only after selection", async () => {
  let resolve!: (value: never) => void;
  const list = vi.spyOn(api, "runs").mockReturnValue(new Promise(r => { resolve = r; }));
  const detail = vi.spyOn(api, "request").mockReturnValue(new Promise(() => {}));
  render(<Runs />);
  expect(list).toHaveBeenCalledTimes(1);
  expect(list).toHaveBeenCalledWith(expect.objectContaining({ limit: 20, cursor: undefined }));
  expect(api.monitoring).not.toHaveBeenCalled();
  expect(detail).not.toHaveBeenCalled();
  await act(async () => resolve(page as never));
  const row = await screen.findByRole("button", { name: /Recent purchasing review/ });
  expect(api.monitoring).not.toHaveBeenCalled();
  for (const name of ['Total runs 21','Active 4','Completed 10','Failed 3','Blocked 2','Needs attention 6']) {
    expect(screen.getByRole('button',{name})).toBeVisible();
  }
  expect(screen.queryByRole("button", { name: "Load run totals" })).not.toBeInTheDocument();
  expect(detail).not.toHaveBeenCalled();
  fireEvent.click(row);
  await waitFor(() => expect(detail).toHaveBeenCalledWith("get_run", { run_id: "run_recent" }));
});

it("fetches older pages only on request and preserves server-side filters", async () => {
  const list = vi.spyOn(api, "runs").mockResolvedValue(page as never);
  render(<Runs />);
  await screen.findByRole("button", { name: /Recent purchasing review/ });
  expect(list).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByRole("button", { name: "Older runs" }));
  await waitFor(() => expect(list).toHaveBeenLastCalledWith(expect.objectContaining({ limit: 20, cursor: "older" })));
  fireEvent.change(screen.getByLabelText("Filter status"), { target: { value: "failed" } });
  await waitFor(() => expect(list).toHaveBeenLastCalledWith(expect.objectContaining({ limit: 20, cursor: undefined, status: "failed", sort: "newest" })));
  expect(screen.getByRole('button',{name:'Total runs 21'})).toBeVisible();
});

it("keeps confirmed records visible while refreshing and does not overlap slow requests", async () => {
  vi.useFakeTimers();
  const list = vi.spyOn(api, "runs").mockResolvedValueOnce(page as never).mockReturnValue(new Promise(() => {}));
  render(<Runs />);
  await act(async () => {});
  expect(screen.getByRole("button", { name: /Recent purchasing review/ })).toBeVisible();
  await act(async () => { await vi.advanceTimersByTimeAsync(15000); });
  expect(list).toHaveBeenCalledTimes(2);
  expect(screen.getByRole("button", { name: /Recent purchasing review/ })).toBeVisible();
  expect(screen.queryByText("Loading runs…")).not.toBeInTheDocument();
  await act(async () => { await vi.advanceTimersByTimeAsync(45000); });
  expect(list).toHaveBeenCalledTimes(2);
});
