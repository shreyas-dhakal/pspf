"use client";

import Link from "next/link";
import { Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/app/page-header";
import { ResourceTable, type ColumnSpec } from "@/components/app/resource-table";
import { useEstate } from "@/lib/estate";
import { StatusBadge } from "@/components/app/badges";
import * as React from "react";

function useColumns(): ColumnSpec[] {
  const estate = useEstate();
  return React.useMemo<ColumnSpec[]>(() => {
    const cell = (v: unknown) => (estate.isLoading ? "…" : v ? <StatusBadge value={v} /> : <span className="text-muted-foreground" title="Not yet resolved">Not assessed</span>);
    return [
      { key: "name", header: "Application" },
      { key: "version", header: "Version", kind: "mono" },
      { key: "description", header: "Description", hidden: true },
      { key: "languages", header: "Languages", kind: "list" },
      { key: "frameworks", header: "Frameworks", kind: "list" },
      { key: "is_custom", header: "Custom-built", kind: "bool" },
      { key: "asset.external_exposure", header: "Exposure", kind: "badge" },
      { key: "_lifecycle", header: "Lifecycle", sortable: false, render: (r) => cell(estate.data?.lifecycle.get(String(r.asset_id))?.state) },
      { key: "_legacy", header: "Legacy status", sortable: false, render: (r) => cell(estate.data?.legacy.get(String(r.asset_id))?.state) },
      { key: "managed_on_behalf_of", header: "Managed on behalf of", hidden: true },
    ];
  }, [estate.data, estate.isLoading]);
}

export default function ApplicationsPage() {
  const columns = useColumns();
  return (
    <>
      <PageHeader
        title="Applications"
        description="Applications and the languages, frameworks and components they are built on."
        actions={<Button size="sm" render={<Link href="/inventory/import" />}><Upload /> Import repository or SBOM</Button>}
      />
      <ResourceTable
        queryKey="applications"
        endpoint="/applications"
        columns={columns}
        rowHref={(r) => `/assets/${(r.asset_id as string) ?? r.id}`}
        exportName="applications"
        emptyTitle="No applications discovered"
        emptyDescription="Import a repository archive, SBOM or a CSV inventory with application rows to populate this view."
        emptyAction={{ label: "Import inventory", href: "/inventory/import" }}
      />
    </>
  );
}
