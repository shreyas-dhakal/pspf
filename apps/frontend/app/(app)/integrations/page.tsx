"use client";

import * as React from "react";
import Link from "next/link";
import { RefreshCw, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { PageHeader, Section } from "@/components/app/page-header";
import { ResourceTable, type ColumnSpec } from "@/components/app/resource-table";
import { JobProgress } from "@/components/app/job-progress";
import { QueryBoundary } from "@/components/app/states";
import { StatusBadge } from "@/components/app/badges";
import { fmtDateTime } from "@/lib/format";
import { api, hasRole, type Row } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useOrgMutation, useOrgQuery } from "@/lib/hooks";

const JOB_COLS: ColumnSpec[] = [
  { key: "kind", header: "Job" }, { key: "status", header: "Status", kind: "badge" }, { key: "message", header: "Message" }, { key: "error", header: "Error" },
  { key: "created_at", header: "Started", kind: "datetime" }, { key: "finished_at", header: "Finished", kind: "datetime" },
];
const SYNCS = [
  { path: "/lifecycle/sync", title: "Lifecycle data", blurb: "Refresh vendor support and end-of-life dates for discovered assets.", role: "analyst" as const },
  { path: "/vulnerabilities/sync", title: "Vulnerability matching", blurb: "Re-match discovered components against the current advisory data.", role: "analyst" as const },
  { path: "/vulnerabilities/sync-feeds", title: "Advisory feeds", blurb: "Refresh the OSV, KEV, EPSS, NVD and scanner databases that matching relies on.", role: "admin" as const },
];

export default function IntegrationsPage() {
  const { org } = useAuth();
  const freshness = useOrgQuery<Row[]>(["freshness"], "/vulnerabilities/freshness", { select: (r) => (((r as { items?: Row[] })?.items ?? r) as Row[]) ?? [] });
  return (
    <>
      <PageHeader title="Integrations" description="Data sources feeding the assessment and the external intelligence it synchronises. The platform only reads; it never changes assessed systems."
        actions={hasRole(org?.role, "analyst") && <Button size="sm" render={<Link href="/inventory/import" />}><Upload /> New import</Button>} />
      <Section title="Intelligence synchronisation" description="Runs as background jobs; results are timestamped and attributed to their source.">
        <div className="grid gap-3 md:grid-cols-3">{SYNCS.map((s) => <SyncCard key={s.path} {...s} canSync={hasRole(org?.role, s.role)} />)}</div>
      </Section>
      <Section title="Source freshness" description="When each intelligence source last succeeded. “Never” means data from that source is not yet available.">
        <QueryBoundary query={freshness} isEmpty={(d) => d.length === 0} empty={<p className="text-sm text-muted-foreground">No freshness information reported.</p>}>
          {(rows) => <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{rows.map((r) => <div key={String(r.source)} className="rounded-lg border p-3 text-sm"><div className="flex items-center justify-between"><span className="font-medium uppercase">{String(r.source)}</span><StatusBadge value={r.status ?? "never"} tone={r.status === "ok" || r.status === "fresh" ? "ok" : r.status === "failed" ? "critical" : "neutral"} /></div><div className="mt-1 text-xs text-muted-foreground">Last success {r.last_success_at ? fmtDateTime(r.last_success_at) : "never"}{r.last_error ? ` · ${String(r.last_error)}` : ""}</div></div>)}</div>}
        </QueryBoundary>
      </Section>
      <Section title="Recent imports and scans">
        <ResourceTable queryKey="imports" endpoint="/jobs" query={{ kind: "discovery.import" }} columns={JOB_COLS} exportName="import-jobs"
          emptyTitle="No imports yet" emptyDescription="Import a CSV, SBOM, repository archive, osquery export, Git repository or container image to register a data source." emptyAction={{ label: "Import data", href: "/inventory/import" }} />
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
