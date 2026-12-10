"use client";

import Link from "next/link";
import { Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/app/page-header";
import { ResourceTable } from "@/components/app/resource-table";
import { ASSET_COLUMNS, assetHref } from "@/components/app/asset-columns";
import { EXPOSURE, INFRA_ASSET_TYPES } from "@/lib/enums";

export default function InfrastructurePage() {
  return (
    <>
      <PageHeader
        title="Infrastructure"
        description="Hosts, operating systems, runtimes, databases, containers, network equipment and cloud services."
        actions={<Button size="sm" render={<Link href="/inventory/import" />}><Upload /> Import osquery / infrastructure data</Button>}
      />
      <ResourceTable
        queryKey="assets-infra"
        endpoint="/assets"
        query={{ asset_types: INFRA_ASSET_TYPES.join(",") }}
        clientFilter={(r) => INFRA_ASSET_TYPES.includes(String(r.asset_type))}
        columns={ASSET_COLUMNS}
        rowHref={assetHref}
        exportName="infrastructure"
        filters={[
          { key: "asset_type", label: "Type", options: INFRA_ASSET_TYPES },
          { key: "external_exposure", label: "Exposure", options: EXPOSURE },
        ]}
        emptyTitle="No infrastructure assets discovered"
        emptyDescription="Import an osquery export, an infrastructure inventory CSV/JSON or a container image to discover hosts and runtimes."
        emptyAction={{ label: "Import inventory", href: "/inventory/import" }}
      />
    </>
  );
}
