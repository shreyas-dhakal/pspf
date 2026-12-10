"use client";

import * as React from "react";
import Link from "next/link";
import { RefreshCw, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { PageHeader, Section } from "@/components/app/page-header";
import { ResourceTable, type ColumnSpec } from "@/components/app/resource-table";
import { JobProgress } from "@/components/app/job-progress";
import { api, hasRole } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useOrgMutation } from "@/lib/hooks";

const SOURCE_COLS: ColumnSpec[] = [
  { key: "name", header: "Source" }, { key: "kind", header: "Kind", kind: "badge" }, { key: "status", header: "Status", kind: "badge" },
  { key: "content_hash", header: "Content hash", kind: "mono", hidden: true }, { key: "created_at", header: "Added", kind: "datetime" },
];
const SYNCS = [
  { path: "/lifecycle/sync", title: "Lifecycle data", blurb: "Refresh vendor support and end-of-life dates from the configured lifecycle sources." },
  { path: "/vulnerabilities/sync", title: "Vulnerability intelligence", blurb: "Refresh advisories, known-exploited and exploit-prediction data, then re-match findings." },
];

export default function IntegrationsPage() {
  const { org } = useAuth();
  const canSync = hasRole(org?.role, "analyst");
  return (
    <>
      <PageHeader title="Integrations" description="Data sources feeding the assessment and the external intelligence it synchronises. The platform only reads; it never changes assessed systems."
        actions={canSync && <Button size="sm" render={<Link href="/inventory/import" />}><Upload /> New import</Button>} />
      <Section title="Intelligence synchronisation" description="Runs as background jobs; results are timestamped and attributed to their source.">
        <div className="grid gap-3 md:grid-cols-2">{SYNCS.map((s) => <SyncCard key={s.path} {...s} canSync={canSync} />)}</div>
      </Section>
      <Section title="Imported data sources">
        <ResourceTable queryKey="imports" endpoint="/imports" columns={SOURCE_COLS} exportName="data-sources"
          emptyTitle="No data sources connected" emptyDescription="Import a CSV, SBOM, repository archive, osquery export, Git repository or container image to register a data source." emptyAction={{ label: "Import data", href: "/inventory/import" }} />
      </Section>
    </>
  );
}

function SyncCard({ path, title, blurb, canSync }: { path: string; title: string; blurb: string; canSync: boolean }) {
  const [job, setJob] = React.useState<string | null>(null);
  const m = useOrgMutation(() => api<{ job_id: string }>(path, { method: "POST" }), { onSuccess: (r) => setJob(r.job_id) });
  return (
    <div className="space-y-3 rounded-lg border p-4">
      <div className="flex items-start justify-between gap-3">
        <div><h3 className="text-sm font-medium">{title}</h3><p className="mt-0.5 text-sm text-muted-foreground">{blurb}</p></div>
        {canSync && <Button size="sm" variant="outline" disabled={m.isPending} onClick={() => m.mutate()}><RefreshCw /> Sync now</Button>}
      </div>
      {job && <JobProgress jobId={job} title={`${title} sync`} />}
    </div>
  );
}
