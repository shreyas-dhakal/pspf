"use client";

import Link from "next/link";
import { Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/app/page-header";
import { ResourceTable } from "@/components/app/resource-table";
import { assetHref, useAssetColumns } from "@/components/app/asset-columns";
import { INFRA_ASSET_TYPES } from "@/lib/enums";

export default function InfrastructurePage() {
  const columns = useAssetColumns();
  return (
    <>
      <PageHeader
        title="Infrastructure"
        description="Hosts, operating systems, runtimes, databases, containers, network equipment and cloud services. Pick a type to filter on the server; without one, infrastructure types are selected from each page of results."
        actions={<Button size="sm" render={<Link href="/inventory/import" />}><Upload /> Import osquery / infrastructure data</Button>}
      />
      <ResourceTable
        queryKey="assets-infra"
        endpoint="/assets"
        clientFilter={(r) => INFRA_ASSET_TYPES.includes(String(r.asset_type))}
        columns={columns}
        rowHref={assetHref}
        exportName="infrastructure"
        filters={[
          { key: "asset_type", label: "Type", options: INFRA_ASSET_TYPES },
                  ]}
        emptyTitle="No infrastructure assets discovered"
        emptyDescription="Import an osquery export, an infrastructure inventory CSV/JSON or a container image to discover hosts and runtimes."
        emptyAction={{ label: "Import inventory", href: "/inventory/import" }}
      />
    </>
  );
}
