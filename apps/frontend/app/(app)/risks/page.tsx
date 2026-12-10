"use client";

import * as React from "react";
import Link from "next/link";
import { Download, RefreshCw, Paperclip } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { PageHeader } from "@/components/app/page-header";
import { ResourceTable, type ColumnSpec } from "@/components/app/resource-table";
import { StatusUpdateDialog } from "@/components/app/status-update-dialog";
import { JobProgress } from "@/components/app/job-progress";
import { QueryBoundary } from "@/components/app/states";
import { StatusBadge } from "@/components/app/badges";
import { KeyValues } from "@/components/app/key-values";
import { api, download, errorMessage, hasRole, type Row } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useOrgMutation, useOrgQuery } from "@/lib/hooks";
import { REVIEW_STATUS, RISK_RATINGS, RISK_STATUS } from "@/lib/enums";
import { asArray, get, label } from "@/lib/format";

const COLUMNS: ColumnSpec[] = [
  { key: "title|scenario.title", header: "Risk scenario" },
  { key: "inherent_rating|current_assessment.inherent_rating|assessment.inherent_rating", header: "Inherent rating", kind: "badge" },
  { key: "residual_rating|current_assessment.residual_rating|assessment.residual_rating", header: "Residual rating", kind: "badge" },
  { key: "likelihood|current_assessment.likelihood|assessment.likelihood", header: "Likelihood", kind: "num", hidden: true },
  { key: "impact|current_assessment.impact|assessment.impact", header: "Impact", kind: "num", hidden: true },
  { key: "owner.name|owner_name|owner_id", header: "Owner" },
  { key: "review_status", header: "Review", kind: "badge" },
  { key: "status", header: "Status", kind: "badge", hidden: true },
  { key: "evidence_quality|current_assessment.evidence_quality|assessment.evidence_quality", header: "Evidence quality", kind: "badge" },
  { key: "evidence_count", header: "Evidence", render: (r) => {
      const n = Number(get(r, "evidence_count|current_assessment.evidence_count") ?? asArray(get(r, "evidence_ids")).length);
      return <span className="inline-flex items-center gap-1 tabular-nums"><Paperclip className="size-3 text-muted-foreground" aria-hidden />{Number.isFinite(n) ? n : 0}</span>;
    } },
  { key: "affected_asset_ids", header: "Assets", render: (r) => asArray(r.affected_asset_ids).length || "—", hidden: true },
  { key: "updated_at|created_at", header: "Updated", kind: "datetime", hidden: true },
];

export default function RiskRegisterPage() {
  const { org } = useAuth();
  const canReview = hasRole(org?.role, "analyst");
  const [dlg, setDlg] = React.useState<{ rows: Row[]; clear: () => void } | null>(null);
  const [open, setOpen] = React.useState<Row | null>(null);
  const [recalcJob, setRecalcJob] = React.useState<string | null>(null);
  const [exporting, setExporting] = React.useState(false);

  const recalc = useOrgMutation(() => api<{ job_id: string }>("/risks/recalculate", { method: "POST" }), { onSuccess: (r) => setRecalcJob(r.job_id) });

  return (
    <>
      <PageHeader
        title="Risk register"
        description="Contextual risk scenarios with inherent and residual ratings. Dimensions stay separate, uncertainty is shown, and only evidenced controls reduce residual risk."
        actions={
          <>
            <Button variant="outline" size="sm" disabled={exporting} onClick={async () => { setExporting(true); try { await download("/risks/export", "risk-register.csv", { format: "csv" }); } catch (e) { toast.error(errorMessage(e)); } finally { setExporting(false); } }}><Download /> Export register</Button>
            {hasRole(org?.role, "analyst") && <Button size="sm" onClick={() => recalc.mutate()} disabled={recalc.isPending}><RefreshCw /> Recalculate</Button>}
          </>
        }
      />
      {recalcJob && <div className="mb-4"><JobProgress jobId={recalcJob} title="Risk recalculation" /></div>}
      <ResourceTable
        queryKey="risks"
        endpoint="/risks"
        columns={COLUMNS}
        onRowOpen={setOpen}
        exportName="risk-register"
        filters={[
          { key: "inherent_rating", label: "Inherent rating", options: RISK_RATINGS, field: "inherent_rating|current_assessment.inherent_rating|assessment.inherent_rating" },
          { key: "residual_rating", label: "Residual rating", options: RISK_RATINGS, field: "residual_rating|current_assessment.residual_rating|assessment.residual_rating" },
          { key: "review_status", label: "Review", options: REVIEW_STATUS },
          { key: "status", label: "Status", options: RISK_STATUS },
        ]}
        bulk={canReview ? (rows, clear) => <Button size="xs" variant="outline" onClick={() => setDlg({ rows, clear })}>Review…</Button> : undefined}
        emptyTitle="No risk scenarios yet"
        emptyDescription={<>Risks are generated from vulnerability findings, legacy classifications and confirmed business context. <Link className="underline" href="/business-context">Review business context</Link> or <Link className="underline" href="/inventory/import">import inventory</Link> first.</>}
        emptyAction={{ label: "Import inventory", href: "/inventory/import" }}
      />
      {dlg && (
        <StatusUpdateDialog
          open
          onOpenChange={(o) => !o && setDlg(null)}
          rows={dlg.rows}
          basePath="/risks"
          statuses={REVIEW_STATUS}
          statusField="review_status"
          invalidate={[["risks"]]}
          noun="risk"
          onDone={dlg.clear}
        />
      )}
      <RiskSheet row={open} onClose={() => setOpen(null)} />
    </>
  );
}

function RiskSheet({ row, onClose }: { row: Row | null; onClose: () => void }) {
  const { org } = useAuth();
  const [genJob, setGenJob] = React.useState<string | null>(null);
  React.useEffect(() => setGenJob(null), [row?.id]);
  const gen = useOrgMutation(() => api<{ job_id: string }>("/treatments/generate", { body: { scenario_id: row!.id } }), { invalidate: [["treatments"]], onSuccess: (r) => setGenJob(r.job_id) });
  const q = useOrgQuery<Row>(["risk", row?.id], row ? `/risks/${row.id}` : null);
  const d = (q.data ?? row ?? {}) as Row;
  const assessment = (d.current_assessment ?? d.assessment ?? d) as Record<string, unknown>;
  const dims = (assessment.dimensions ?? {}) as Record<string, unknown>;
  return (
    <Sheet open={!!row} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-xl">
        <SheetHeader>
          <SheetTitle>{String(get(d, "title|scenario.title") ?? "Risk scenario")}</SheetTitle>
          <SheetDescription>{String(d.threat_event ?? "")}</SheetDescription>
        </SheetHeader>
        <div className="space-y-5 px-4 pb-6">
          <QueryBoundary query={{ ...q, data: q.data ?? (row ? ({} as Row) : undefined) }}>
            {() => (
              <>
                <div className="flex flex-wrap gap-2">
                  <StatusBadge value={assessment.inherent_rating} /> <span className="text-xs text-muted-foreground">inherent</span>
                  <StatusBadge value={assessment.residual_rating} /> <span className="text-xs text-muted-foreground">residual</span>
                  <StatusBadge value={d.review_status} />
                </div>
                <KeyValues data={d} fields={[{ key: "weakness" }, { key: "consequences" }, { key: "status", kind: "badge" }]} />
                {Object.keys(dims).length > 0 && (
                  <section><h3 className="mb-1 text-sm font-medium">Risk dimensions</h3>
                    <dl className="grid grid-cols-2 gap-2 text-sm">{Object.entries(dims).map(([k, v]) => (<div key={k} className="rounded border p-2"><dt className="text-xs text-muted-foreground">{label(k)}</dt><dd>{typeof v === "object" ? JSON.stringify(v) : String(v)}</dd></div>))}</dl></section>)}
                {asArray<string>(assessment.uncertainties).length > 0 && (
                  <section><h3 className="mb-1 text-sm font-medium">Uncertainties</h3><ul className="list-disc pl-5 text-sm">{asArray<unknown>(assessment.uncertainties).map((u, i) => <li key={i}>{typeof u === "string" ? u : JSON.stringify(u)}</li>)}</ul></section>)}
                {asArray<unknown>(assessment.escalation_rules_applied).length > 0 && (
                  <section><h3 className="mb-1 text-sm font-medium">Escalation rules applied</h3><ul className="list-disc pl-5 text-sm">{asArray<unknown>(assessment.escalation_rules_applied).map((u, i) => <li key={i}>{typeof u === "string" ? u : JSON.stringify(u)}</li>)}</ul></section>)}
                {assessment.explanation != null && (
                  <section><h3 className="mb-1 text-sm font-medium">Explanation</h3><pre className="whitespace-pre-wrap rounded bg-muted p-2 text-xs">{typeof assessment.explanation === "string" ? assessment.explanation : JSON.stringify(assessment.explanation, null, 2)}</pre></section>)}
                {asArray<string>(d.affected_asset_ids).length > 0 && (
                  <section><h3 className="mb-1 text-sm font-medium">Affected assets</h3><div className="flex flex-wrap gap-2">{asArray<string>(d.affected_asset_ids).map((a) => <Link key={a} href={`/assets/${a}`} className="font-mono text-xs underline">{a.slice(0, 8)}</Link>)}</div></section>)}
                <div className="flex flex-wrap gap-2">
                  <Button variant="outline" size="sm" render={<Link href={`/evidence?target_type=risk_scenario&target_id=${d.id}`} />}>View linked evidence</Button>
                  {hasRole(org?.role, "analyst") && <Button size="sm" onClick={() => gen.mutate()} disabled={gen.isPending}>Generate treatment options</Button>}
                </div>
                {genJob && <JobProgress jobId={genJob} title="Treatment generation" />}
                {genJob && <Link href="/treatments" className="text-sm underline">Open treatment plans</Link>}
              </>
            )}
          </QueryBoundary>
        </div>
      </SheetContent>
    </Sheet>
  );
}
