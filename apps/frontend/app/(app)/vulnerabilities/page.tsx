"use client";

import * as React from "react";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/app/page-header";
import { ResourceTable, type ColumnSpec } from "@/components/app/resource-table";
import { StatusUpdateDialog } from "@/components/app/status-update-dialog";
import { useAuth } from "@/lib/auth";
import { api, hasRole, type Row } from "@/lib/api";
import { SEVERITIES, VULN_STATUS } from "@/lib/enums";

const COLUMNS: ColumnSpec[] = [
  { key: "primary_id", header: "Vulnerability", kind: "mono" },
  { key: "severity", header: "Severity", kind: "badge" },
  { key: "cvss_score", header: "CVSS", kind: "num" },
  { key: "epss_score", header: "EPSS", kind: "num" },
  { key: "known_exploitation", header: "Known exploitation (KEV)", kind: "badge" },
  { key: "asset_name", header: "Asset" },
  { key: "installed_version", header: "Installed", kind: "mono" },
  { key: "fixed_versions", header: "Fixed in", kind: "list" },
  { key: "match_confidence", header: "Match confidence", kind: "badge" },
  { key: "matched_by", header: "Sources", kind: "list", hidden: true },
  { key: "status", header: "Status", kind: "badge" },
  { key: "change_state", header: "Change", kind: "badge", hidden: true },
  { key: "status_justification", header: "Justification", hidden: true },
  { key: "component_purl", header: "Component purl", kind: "mono", hidden: true },
];

export default function VulnerabilitiesPage() {
  const { org } = useAuth();
  const [dlg, setDlg] = React.useState<{ rows: Row[]; clear: () => void } | null>(null);
  const canTriage = hasRole(org?.role, "analyst");
  return (
    <>
      <PageHeader title="Vulnerabilities" description="Findings matched from scanner output and advisory sources. Status changes require a justification and are recorded." />
      <ResourceTable
        queryKey="vulnerabilities"
        endpoint="/vulnerabilities"
        columns={COLUMNS}
        rowHref={(r) => (r.asset_id ? `/assets/${r.asset_id as string}` : null)}
        exportName="vulnerabilities"
        filters={[
          { key: "severity", label: "Severity", options: SEVERITIES },
          { key: "status", label: "Status", options: VULN_STATUS },
        ]}
        bulk={canTriage ? (rows, clear) => <Button size="xs" variant="outline" onClick={() => setDlg({ rows, clear })}>Update status</Button> : undefined}
        emptyTitle="No vulnerability findings"
        emptyDescription="Findings appear once an SBOM or repository has been scanned. An empty list is not proof of absence — check the scan status under Activity."
        emptyAction={{ label: "Import an SBOM or repository", href: "/inventory/import" }}
      />
      {dlg && (
        <StatusUpdateDialog
          open
          onOpenChange={(o) => !o && setDlg(null)}
          rows={dlg.rows}
          basePath="/vulnerabilities"
          statuses={VULN_STATUS}
          submitOne={(r, status, justification) => api(`/vulnerabilities/${r.id}/status`, { method: "PATCH", body: { status, justification } })}
          invalidate={[["vulnerabilities"], ["ov"]]}
          noun="finding"
          onDone={dlg.clear}
        />
      )}
    </>
  );
}
