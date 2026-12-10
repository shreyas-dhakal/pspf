"use client";

import Link from "next/link";
import { Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/app/page-header";
import { ResourceTable, type ColumnSpec } from "@/components/app/resource-table";
import { EXPOSURE } from "@/lib/enums";

const COLUMNS: ColumnSpec[] = [
  { key: "name", header: "Application" },
  { key: "description", header: "Description", hidden: true },
  { key: "languages", header: "Languages", kind: "list" },
  { key: "frameworks", header: "Frameworks", kind: "list" },
  { key: "is_custom", header: "Custom-built", kind: "bool" },
  { key: "external_exposure", header: "Exposure", kind: "badge" },
  { key: "lifecycle.state", header: "Lifecycle", kind: "badge" },
  { key: "legacy.state", header: "Legacy status", kind: "badge" },
  { key: "managed_on_behalf_of", header: "Managed on behalf of", hidden: true },
];

export default function ApplicationsPage() {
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
        columns={COLUMNS}
        rowHref={(r) => `/assets/${(r.asset_id as string) ?? r.id}`}
        exportName="applications"
        filters={[{ key: "external_exposure", label: "Exposure", options: EXPOSURE }]}
        emptyTitle="No applications discovered"
        emptyDescription="Import a repository archive, SBOM or a CSV inventory with application rows to populate this view."
        emptyAction={{ label: "Import inventory", href: "/inventory/import" }}
      />
    </>
  );
}
