import { MARKETPLACE } from "./catalog";
import type { MarketplaceAsset } from "./types";

// Links to the owner's existing, immutable compositions. Opening one never installs a draft.
const SUBWAY_TEMPLATES: MarketplaceAsset[] = [
  {
    id: "mk_subway_approval_trail", kind: "workflow", name: "Purchase Approval Trail Review",
    domain: "Purchasing", publisher: "Subway", orgOwned: true,
    description: "Review pending decisions, rejections and missing approval stages, with references and separate public recordkeeping guidance. No purchases are approved.",
    dependencies: ["Google Sheets", "Gmail", "Google Calendar"],
    savedWorkflow: { compositionId: "composition_cd94b492fea5637aed0409f2", workflowId: "cw_cd94b492fea5637aed0409f2", version: 1, steps: 15, outputs: ["Spreadsheet", "Email findings", "30-minute review"] },
  },
  {
    id: "mk_subway_purchasing_exceptions", kind: "workflow", name: "Purchasing Exceptions Briefing",
    domain: "Purchasing", publisher: "Subway", orgOwned: true,
    description: "Brief management on invoice differences, incomplete deliveries, allocation, approval gaps and outstanding payments, with currency and reporting-date notes. No purchases or payments are authorized.",
    dependencies: ["Google Sheets", "Gmail", "Google Calendar"],
    savedWorkflow: { compositionId: "composition_0cb9d882d7b2730a3f401dc8", workflowId: "cw_0cb9d882d7b2730a3f401dc8", version: 1, steps: 15, outputs: ["Spreadsheet", "Email findings", "30-minute review"] },
  },
  {
    id: "mk_subway_invoice_po", kind: "workflow", name: "Invoice vs Purchase Order Check",
    domain: "Purchasing", publisher: "Subway", orgOwned: true,
    description: "Find the recorded invoice above its purchase order, compare the amounts in the same currency and explain the difference using the available checks.",
    dependencies: ["Google Sheets", "Gmail"],
    savedWorkflow: { compositionId: "composition_d0c770e31e76714b5d324131", workflowId: "cw_d0c770e31e76714b5d324131", version: 1, steps: 10, outputs: ["Spreadsheet", "Email findings"] },
  },
  {
    id: "mk_subway_purchase_process", kind: "workflow", name: "Purchase Request to Purchase Order Process",
    domain: "Purchasing", publisher: "Subway", orgOwned: true,
    description: "Find the stored process notes explaining how a purchase request becomes a purchase order and email the findings.",
    dependencies: ["Gmail"],
    savedWorkflow: { compositionId: "composition_3e09afbc71fbbaf2ba2310e5", workflowId: "cw_3e09afbc71fbbaf2ba2310e5", version: 1, steps: 7, outputs: ["Email findings"] },
  },
];

export function marketplaceFor(workspaceId?: string, ownerId?: string): MarketplaceAsset[] {
  if (workspaceId !== "client-subway") return MARKETPLACE;
  const assets = MARKETPLACE.filter(asset => asset.kind !== "agent");
  return ownerId === "subway-client"
    ? [...SUBWAY_TEMPLATES, ...assets.filter(asset => asset.kind !== "workflow")]
    : assets;
}
