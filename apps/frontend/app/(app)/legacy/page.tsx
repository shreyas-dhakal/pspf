"use client";

import * as React from "react";
import Link from "next/link";
import { RefreshCw, Plus, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PageHeader } from "@/components/app/page-header";
import { ResourceTable, type ColumnSpec } from "@/components/app/resource-table";
import { ErrorState, LoadingBlock } from "@/components/app/states";
import { StatusBadge } from "@/components/app/badges";
import { AssetName } from "@/components/app/asset-columns";
import { ApiFormDialog, type FieldSpec } from "@/components/app/api-form-dialog";
import { JobProgress } from "@/components/app/job-progress";
import { Card, CardContent } from "@/components/ui/card";
import { api, hasRole } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useOrgMutation, useOrgQuery } from "@/lib/hooks";
import { LEGACY_STATES, LIFECYCLE_STATES } from "@/lib/enums";
import { fmtNum } from "@/lib/format";

const COLUMNS: ColumnSpec[] = [
  { key: "asset_id", header: "Asset", render: (r) => <AssetName id={r.asset_id as string} /> },
  { key: "state", header: "Classification", kind: "badge" },
  { key: "explanation", header: "Explanation" },
  { key: "missing_information", header: "Missing information", kind: "list" },
  { key: "definition_version", header: "Rule version", kind: "mono", hidden: true },
  { key: "created_at", header: "Classified", kind: "datetime", hidden: true },
];
const LIFE_COLUMNS: ColumnSpec[] = [
  { key: "asset_name", header: "Asset" }, { key: "state", header: "Lifecycle state", kind: "badge" }, { key: "installed_version", header: "Installed", kind: "mono" },
  { key: "latest_known_release", header: "Latest known release", kind: "mono" }, { key: "standard_support_end", header: "Standard support ends", kind: "date" },
  { key: "extended_support_end", header: "Extended support ends", kind: "date" }, { key: "source", header: "Source" },
];
const SUPPORT_COLUMNS: ColumnSpec[] = [
  { key: "provider", header: "Provider" }, { key: "entitlement", header: "Entitlement", kind: "badge" }, { key: "asset_id", header: "Asset", render: (r) => (r.asset_id ? <AssetName id={r.asset_id as string} /> : "—") },
  { key: "start_date", header: "From", kind: "date" }, { key: "end_date", header: "Until", kind: "date" }, { key: "evidence_id", header: "Evidence", kind: "mono" },
];
const SUPPORT_FIELDS: FieldSpec[] = [
  { name: "provider", label: "Support provider", required: true },
  { name: "entitlement", label: "Entitlement", type: "select", options: ["standard", "extended", "custom", "none_verified"], required: true },
  { name: "asset_id", label: "Asset ID", hint: "Open an asset to copy its ID" },
  { name: "start_date", label: "Start date", type: "date" },
  { name: "end_date", label: "End date", type: "date" },
  { name: "documentation", label: "Supporting documentation (stored as evidence)", type: "textarea", hint: "Describe the contract or entitlement; a record without evidence does not count toward support." },
];

export default function LegacyPage() {
  const { org, scope } = useAuth();
  const canEdit = hasRole(org?.role, "analyst");
  const summary = useOrgQuery<Record<string, unknown>>(["legacy", "summary"], "/legacy/summary", { query: { scope_id: scope?.id } });
  const counts = (summary.data?.counts ?? {}) as Record<string, number>;
  const [job, setJob] = React.useState<string | null>(null);
  const [addSupport, setAddSupport] = React.useState(false);
  const recompute = useOrgMutation(() => api<{ job_id: string }>("/legacy/recompute", { body: { scope_id: scope?.id ?? null } }), { invalidate: [["legacy"], ["estate"]], onSuccess: (r) => setJob(r.job_id) });
  const del = useOrgMutation((id: string) => api(`/lifecycle/support-records/${id}`, { method: "DELETE" }), { invalidate: [["support-records"], ["lifecycle"]], success: "Support record deleted" });
  return (
    <>
      <PageHeader title="Legacy technology" description="Rule-based classification from lifecycle and support evidence. Each state lists the criteria and the evidence still missing — it is never inferred by AI. “Not assessed” means no classification exists yet, not that an asset is fine."
        actions={canEdit && <Button size="sm" onClick={() => recompute.mutate()} disabled={recompute.isPending}><RefreshCw /> Recompute classifications</Button>} />
      {job && <div className="mb-4"><JobProgress jobId={job} title="Legacy classification" /></div>}
      {summary.isLoading ? <LoadingBlock className="mb-5 h-20" /> : summary.error ? <div className="mb-5"><ErrorState error={summary.error} onRetry={() => summary.refetch()} /></div> : (
        <div className="mb-5 grid grid-cols-2 gap-3 md:grid-cols-6">
          {LEGACY_STATES.map((s) => (<Card key={s} size="sm"><CardContent><StatusBadge value={s} /><div className="mt-2 text-2xl font-semibold tabular-nums">{fmtNum(counts[s] ?? 0)}</div></CardContent></Card>))}
          <Card size="sm"><CardContent><StatusBadge value="not assessed" tone="neutral" /><div className="mt-2 text-2xl font-semibold tabular-nums">{fmtNum(summary.data?.unassessed)}</div></CardContent></Card>
        </div>)}
      <Tabs defaultValue="classifications">
        <TabsList className="mb-3"><TabsTrigger value="classifications">Classifications</TabsTrigger><TabsTrigger value="lifecycle">Lifecycle</TabsTrigger><TabsTrigger value="support">Vendor support records</TabsTrigger></TabsList>
        <TabsContent value="classifications">
          <ResourceTable queryKey="legacy" endpoint="/legacy" columns={COLUMNS} rowHref={(r) => `/assets/${r.asset_id as string}`} exportName="legacy-classifications"
            filters={[{ key: "state", label: "Classification", options: LEGACY_STATES }]}
            emptyTitle="No legacy classifications yet" emptyDescription={<>Classifications are generated after assets are discovered and lifecycle data is resolved. <Link className="underline" href="/inventory/import">Import an inventory</Link> to begin.</>} emptyAction={{ label: "Import inventory", href: "/inventory/import" }} />
        </TabsContent>
        <TabsContent value="lifecycle">
          <ResourceTable queryKey="lifecycle" endpoint="/lifecycle" columns={LIFE_COLUMNS} rowHref={(r) => `/assets/${r.asset_id as string}`} exportName="lifecycle"
            filters={[{ key: "state", label: "State", options: LIFECYCLE_STATES }]}
            emptyTitle="No lifecycle records" emptyDescription="Lifecycle data is resolved from vendor sources after discovery. Unresolved assets are not listed." emptyAction={{ label: "Open integrations", href: "/integrations" }} />
        </TabsContent>
        <TabsContent value="support">
          <ResourceTable queryKey="support-records" endpoint="/lifecycle/support-records" columns={SUPPORT_COLUMNS} exportName="support-records"
            toolbar={canEdit ? <Button size="sm" variant="outline" onClick={() => setAddSupport(true)}><Plus /> Add support record</Button> : null}
            bulk={hasRole(org?.role, "admin") ? (rows, clear) => <Button size="xs" variant="outline" onClick={async () => { for (const r of rows) await del.mutateAsync(r.id); clear(); }}><Trash2 /> Delete</Button> : undefined}
            emptyTitle="No vendor support records" emptyDescription="Record paid or extended support entitlements here. A support record only counts when it is backed by evidence." emptyAction={canEdit ? { label: "Add support record", onClick: () => setAddSupport(true) } : undefined} />
        </TabsContent>
      </Tabs>
      <ApiFormDialog open={addSupport} onOpenChange={setAddSupport} title="Add vendor support record" fields={SUPPORT_FIELDS} endpoint="/lifecycle/support-records" invalidate={[["support-records"], ["lifecycle"]]} success="Support record added" />
    </>
  );
}
