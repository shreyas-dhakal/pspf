"use client";

import * as React from "react";
import { StatusBadge } from "@/components/app/badges";
import type { ColumnSpec } from "@/components/app/resource-table";
import { useEstate } from "@/lib/estate";
import { useOrgQuery } from "@/lib/hooks";
import type { Row } from "@/lib/api";
import { get } from "@/lib/format";

export const assetHref = (r: { id: string }): string => `/assets/${r.id}`;

/** Asset table columns. Lifecycle and legacy state come from their own endpoints, joined by asset id. */
export function useAssetColumns(assetIdKey = "id"): ColumnSpec[] {
  const estate = useEstate();
  return React.useMemo<ColumnSpec[]>(() => {
    const idOf = (r: Row) => String(get(r, assetIdKey) ?? r.id);
    const pending = estate.isLoading;
    const cell = (value: unknown) => (pending ? <span className="text-muted-foreground">…</span> : value ? <StatusBadge value={value} /> : <span className="text-muted-foreground" title="Not yet resolved">Not assessed</span>);
    return [
      { key: "name", header: "Name" },
      { key: "asset_type", header: "Type", kind: "badge" },
      { key: "version", header: "Version", kind: "mono" },
      { key: "_lifecycle", header: "Lifecycle", sortable: false, render: (r) => cell(estate.data?.lifecycle.get(idOf(r))?.state) },
      { key: "_legacy", header: "Legacy status", sortable: false, render: (r) => cell(estate.data?.legacy.get(idOf(r))?.state) },
      { key: "external_exposure", header: "Exposure", kind: "badge" },
      { key: "environment", header: "Environment" },
      { key: "deployment_state", header: "Deployment", kind: "badge", hidden: true },
      { key: "status", header: "Status", kind: "badge", hidden: true },
      { key: "purl", header: "purl", kind: "mono", hidden: true },
      { key: "last_seen_at", header: "Last seen", kind: "datetime", hidden: true },
    ];
  }, [estate.data, estate.isLoading, assetIdKey]);
}

/** Resolve an asset id to its name (cached per id). */
export function AssetName({ id }: { id: string | null | undefined }) {
  const q = useOrgQuery<Row>(["asset-name", id], id ? `/assets/${id}` : null, { staleTime: 5 * 60_000 });
  if (!id) return <span className="text-muted-foreground">—</span>;
  return <span className="font-medium">{q.data ? String(q.data.name) : <span className="font-mono text-xs text-muted-foreground">{id.slice(0, 8)}</span>}</span>;
}
