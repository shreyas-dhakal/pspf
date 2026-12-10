import type { ColumnSpec } from "@/components/app/resource-table";

export const ASSET_COLUMNS: ColumnSpec[] = [
  { key: "name", header: "Name" },
  { key: "asset_type", header: "Type", kind: "badge" },
  { key: "version", header: "Version", kind: "mono" },
  { key: "lifecycle.state", header: "Lifecycle", kind: "badge" },
  { key: "legacy.state", header: "Legacy status", kind: "badge" },
  { key: "external_exposure", header: "Exposure", kind: "badge" },
  { key: "environment", header: "Environment" },
  { key: "deployment_state", header: "Deployment", kind: "badge", hidden: true },
  { key: "status", header: "Status", kind: "badge", hidden: true },
  { key: "purl", header: "purl", kind: "mono", hidden: true },
  { key: "last_seen_at", header: "Last seen", kind: "datetime", hidden: true },
];

export const assetHref = (r: { id: string }): string => `/assets/${r.id}`;

