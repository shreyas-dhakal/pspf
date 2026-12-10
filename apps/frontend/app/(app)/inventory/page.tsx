"use client";

import * as React from "react";
import Link from "next/link";
import { Plus, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/app/page-header";
import { ResourceTable } from "@/components/app/resource-table";
import { ASSET_COLUMNS, assetHref } from "@/components/app/asset-columns";
import { ApiFormDialog, type FieldSpec } from "@/components/app/api-form-dialog";
import { ASSET_TYPES, ASSET_STATUS, EXPOSURE, LEGACY_STATES } from "@/lib/enums";
import { useAuth } from "@/lib/auth";
import { hasRole } from "@/lib/api";

const NEW_ASSET: FieldSpec[] = [
  { name: "name", label: "Name", required: true },
  { name: "asset_type", label: "Type", type: "select", options: ASSET_TYPES, required: true },
  { name: "version", label: "Version" },
  { name: "environment", label: "Environment", hint: "e.g. production, staging" },
  { name: "external_exposure", label: "External exposure", type: "select", options: EXPOSURE, defaultValue: "unknown" },
];

export default function InventoryPage() {
  const { org } = useAuth();
  const [open, setOpen] = React.useState(false);
  const canEdit = hasRole(org?.role, "analyst");
  return (
    <>
      <PageHeader
        title="Technology inventory"
        description="Every discovered or declared technology asset in the selected scope. Unknown values stay unknown until evidence resolves them."
        actions={
          <>
            {canEdit && <Button variant="outline" size="sm" onClick={() => setOpen(true)}><Plus /> Add asset</Button>}
            {canEdit && <Button size="sm" render={<Link href="/inventory/import" />}><Upload /> Import inventory</Button>}
          </>
        }
      />
      <ResourceTable
        queryKey="assets"
        endpoint="/assets"
        columns={ASSET_COLUMNS}
        rowHref={assetHref}
        exportName="technology-inventory"
        filters={[
          { key: "asset_type", label: "Type", options: ASSET_TYPES },
          { key: "external_exposure", label: "Exposure", options: EXPOSURE },
          { key: "status", label: "Status", options: ASSET_STATUS },
          { key: "legacy_state", label: "Legacy", options: LEGACY_STATES },
        ]}
        emptyTitle="No technology assets yet"
        emptyDescription="Import a CSV/JSON inventory, repository archive, SBOM, osquery export, Git repository or container image — discovery runs as a background job and the assets appear here."
        emptyAction={{ label: "Import inventory", href: "/inventory/import" }}
      />
      <ApiFormDialog
        open={open}
        onOpenChange={setOpen}
        title="Add asset manually"
        description="Manually declared assets are recorded as declared, not observed."
        fields={NEW_ASSET}
        endpoint="/assets"
        invalidate={[["assets"]]}
        success="Asset added"
      />
    </>
  );
}
