import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useBackend } from "@/api/state";
import { useMesh } from "@/domain/store";
import Marketplace from "./app.marketplace";

const { navigate } = vi.hoisted(() => ({ navigate: vi.fn() }));
vi.mock("@/lib/navigation", () => ({
  useNavigate: () => navigate,
  useRouteSearch: () => ({}),
  Link: ({ children }: { children: React.ReactNode }) => <span>{children}</span>,
}));
function workspace(workspace_id = "client-subway", subject_id = "subway-client") {
  useBackend.setState({ status: "connected", session: { auth: { subject: { workspace_id, subject_id } } } as never });
}
beforeEach(() => { workspace(); navigate.mockClear(); });
afterEach(() => { cleanup(); vi.restoreAllMocks(); });

it("opens exactly four owned Subway workflows without installing, generating or executing", () => {
  const install = vi.spyOn(useMesh.getState(), "installAsset");
  const workflows = useMesh.getState().workflows;
  render(<Marketplace />);
  fireEvent.click(screen.getByRole("tab", { name: "Workflow templates" }));
  const templates = [
    ["Purchase Approval Trail Review", "composition_cd94b492fea5637aed0409f2"],
    ["Purchasing Exceptions Briefing", "composition_0cb9d882d7b2730a3f401dc8"],
    ["Invoice vs Purchase Order Check", "composition_d0c770e31e76714b5d324131"],
    ["Purchase Request to Purchase Order Process", "composition_3e09afbc71fbbaf2ba2310e5"],
  ];
  for (const [title, composition] of templates) {
    fireEvent.click(screen.getByRole("button", { name: new RegExp(title!) }));
    expect(navigate).toHaveBeenLastCalledWith({ to: "/app/workflows/investigate", search: { connected: "1", composition } });
  }
  expect(screen.getAllByText("Workflow template · Purchasing")).toHaveLength(4);
  fireEvent.click(screen.getByRole("button", { name: "Open workflow" }));
  expect(install).not.toHaveBeenCalled();
  expect(useMesh.getState().workflows).toBe(workflows);
  expect(screen.queryByRole("button", { name: "Use template" })).not.toBeInTheDocument();
});

it.each([["client-simpsons", "simpsons-client"], ["client-subway", "another-owner"]])(
  "does not show Subway workflow links to %s / %s", (workspace_id, subject_id) => {
    workspace(workspace_id, subject_id);
    render(<Marketplace />);
    fireEvent.click(screen.getByRole("tab", { name: "Workflow templates" }));
    expect(screen.queryByText("Purchase Approval Trail Review")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Customer complaint resolution/ })).toBeVisible();
  },
);

it("preserves unrelated marketplace tools and guardrail categories", () => {
  render(<Marketplace />);
  fireEvent.click(screen.getByRole("tab", { name: "Tools & integrations" }));
  expect(screen.getByRole("button", { name: /Google/ })).toBeVisible();
  fireEvent.click(screen.getByRole("tab", { name: "Guardrail packs" }));
  expect(screen.getByRole("button", { name: /PII protection pack/ })).toBeVisible();
});

it("hides Marketplace agents from tabs, All, search and stale selection", () => {
  render(<Marketplace />);
  expect(screen.queryByRole("tab", { name: "Agents" })).not.toBeInTheDocument();
  expect(screen.queryByText("Contract clause reviewer")).not.toBeInTheDocument();
  expect(screen.queryByText("Market research analyst")).not.toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("Search marketplace"), { target: { value: "Contract clause reviewer" } });
  expect(screen.getByText(/No assets match/)).toBeVisible();
  expect(screen.queryByRole("button", { name: "Add to drafts" })).not.toBeInTheDocument();
});

it("keeps Simpsons Marketplace agents unchanged", () => {
  workspace("client-simpsons", "simpsons-client");
  render(<Marketplace />);
  fireEvent.click(screen.getByRole("tab", { name: "Agents" }));
  expect(screen.getByRole("button", { name: /Contract clause reviewer/ })).toBeVisible();
});
