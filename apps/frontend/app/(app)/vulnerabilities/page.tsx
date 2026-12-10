"use client";

import * as React from "react";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/app/page-header";
import { ResourceTable, type ColumnSpec } from "@/components/app/resource-table";
import { StatusUpdateDialog } from "@/components/app/status-update-dialog";
import { StatusBadge } from "@/components/app/badges";
import { useAuth } from "@/lib/auth";
import { hasRole, type Row } from "@/lib/api";
import { SEVERITIES, VULN_STATUS } from "@/lib/enums";

const COLUMNS: ColumnSpec[] = [
  { key: "vulnerability.primary_id", header: "Vulnerability", render: (r) => <span className="font-mono text-xs font-medium">{String((r.vulnerability as { primary_id?: string } | undefined)?.primary_id ?? r.primary_id ?? r.vulnerability_id ?? "—")}</span> },
  { key: "vulnerability.severity", header: "Severity", render: (r) => <StatusBadge value={(r.vulnerability as { severity?: string } | undefined)?.severity ?? r.severity} /> },
  { key: "vulnerability.cvss_score", header: "CVSS", kind: "num" },
  { key: "vulnerability.epss_score", header: "EPSS", kind: "num" },
  { key: "vulnerability.kev_listed", header: "Known exploited (KEV)", kind: "bool" },
  { key: "asset.name", header: "Asset", render: (r) => String((r.asset as { name?: string } | undefined)?.name ?? r.asset_name ?? r.asset_id ?? "—") },
  { key: "installed_version", header: "Installed", kind: "mono" },
  { key: "fixed_versions", header: "Fixed in", kind: "list" },
  { key: "match_confidence", header: "Match confidence", kind: "badge" },
  { key: "matched_by", header: "Sources", kind: "list", hidden: true },
  { key: "status", header: "Status", kind: "badge" },
  { key: "change_state", header: "Change", kind: "badge", hidden: true },
  { key: "status_justification", header: "Justification", hidden: true },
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
          invalidate={[["vulnerabilities"], ["legacy"]]}
          noun="finding"
          onDone={dlg.clear}
        />
      )}
    </>
  );
}
