"use client";

import * as React from "react";
import { Plus, Wand2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Progress } from "@/components/ui/progress";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { PageHeader, Section } from "@/components/app/page-header";
import { ResourceTable, type ColumnSpec } from "@/components/app/resource-table";
import { ApiFormDialog, type FieldSpec } from "@/components/app/api-form-dialog";
import { JobProgress } from "@/components/app/job-progress";
import { QueryBoundary } from "@/components/app/states";
import { StatusBadge } from "@/components/app/badges";
import { KeyValues } from "@/components/app/key-values";
import { StatusUpdateDialog } from "@/components/app/status-update-dialog";
import { api, hasRole, type Row } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useOrgMutation, useOrgQuery } from "@/lib/hooks";
import { fmtNum, label } from "@/lib/format";

const COLUMNS: ColumnSpec[] = [
  { key: "description", header: "Target" }, { key: "kind", header: "Kind", kind: "badge" }, { key: "origin", header: "Origin", kind: "badge" },
  { key: "target_value", header: "Target value", kind: "num" }, { key: "current_value|progress.current", header: "Current", kind: "num" },
  { key: "progress.percent", header: "Progress", render: (r) => { const p = (r.progress as { percent?: number } | undefined)?.percent; return typeof p === "number" ? <span className="flex items-center gap-2"><Progress value={Math.max(0, Math.min(100, p))} className="w-24" aria-label="Progress toward target" /><span className="tabular-nums text-xs">{fmtNum(p, 0)}%</span></span> : <span className="text-muted-foreground">—</span>; } },
  { key: "due_date", header: "Due", kind: "date" }, { key: "status", header: "Status", kind: "badge" },
];
const FIELDS: FieldSpec[] = [
  { name: "kind", label: "Target kind", required: true, hint: "What is counted, e.g. confirmed_legacy_assets" },
  { name: "description", label: "Description", type: "textarea", required: true },
  { name: "target_value", label: "Target value", type: "number", required: true, min: 0 },
  { name: "due_date", label: "Due date", type: "date" },
];

export default function TargetsPage() {
  const { org, scope } = useAuth();
  const canEdit = hasRole(org?.role, "analyst");
  const [add, setAdd] = React.useState(false);
  const [open, setOpen] = React.useState<Row | null>(null);
  const [job, setJob] = React.useState<string | null>(null);
  const [dlg, setDlg] = React.useState<{ rows: Row[]; clear: () => void } | null>(null);
  const propose = useOrgMutation(() => api<{ job_id: string }>("/targets/propose", { body: { scope_id: scope?.id ?? null } }), { invalidate: [["targets"]], onSuccess: (r) => setJob(r.job_id) });
  const baseline = useOrgQuery<Row>(["targets", "baseline"], "/targets/baseline", { query: { scope_id: scope?.id } });
  return (
    <>
      <PageHeader title="Reduction targets" description="Legacy reduction targets measured against a frozen baseline and counting method. Proposed targets are optimiser suggestions; you decide which to adopt."
        actions={canEdit && <>
          <Button variant="outline" size="sm" onClick={() => setAdd(true)}><Plus /> Define target</Button>
          <Button size="sm" onClick={() => propose.mutate()} disabled={propose.isPending}><Wand2 /> Propose targets</Button></>} />
      {job && <div className="mb-4"><JobProgress jobId={job} title="Target proposal" /></div>}
      <Section title="Current baseline" description="The counts targets are measured against.">
        <QueryBoundary query={baseline} isEmpty={(d) => Object.keys(d).length === 0} empty={<p className="text-sm text-muted-foreground">No baseline recorded yet. It is captured when targets are proposed or defined.</p>}>
          {(d) => <KeyValues data={flatten(d)} fields={Object.keys(flatten(d)).slice(0, 12).map((k) => ({ key: k }))} />}
        </QueryBoundary>
      </Section>
      <ResourceTable queryKey="targets" endpoint="/targets" columns={COLUMNS} onRowOpen={setOpen} exportName="reduction-targets"
        filters={[{ key: "origin", label: "Origin", options: ["user", "proposed"] }, { key: "status", label: "Status", options: ["draft", "adopted", "rejected", "achieved"] }]}
        bulk={canEdit ? (rows, clear) => <Button size="xs" variant="outline" onClick={() => setDlg({ rows, clear })}>Adopt / reject…</Button> : undefined}
        emptyTitle="No reduction targets" emptyDescription="Define your own target or ask the optimiser to propose achievable ones based on your treatment options, budget and capacity." emptyAction={canEdit ? { label: "Define target", onClick: () => setAdd(true) } : undefined} />
      <ApiFormDialog open={add} onOpenChange={setAdd} title="Define reduction target" description="Recorded as a user-defined target with the current baseline frozen." fields={FIELDS} endpoint="/targets" invalidate={[["targets"]]} success="Target created" mapBody={(v) => ({ ...v, scope_id: scope?.id ?? null })} />
      {dlg && <StatusUpdateDialog open onOpenChange={(o) => !o && setDlg(null)} rows={dlg.rows} basePath="/targets" statuses={["adopted", "rejected", "draft"]} invalidate={[["targets"]]} noun="target" onDone={dlg.clear} />}
      <TargetSheet row={open} onClose={() => setOpen(null)} />
    </>
  );
}

function flatten(o: Record<string, unknown>, prefix = ""): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(o)) {
    if (v && typeof v === "object" && !Array.isArray(v)) Object.assign(out, flatten(v as Record<string, unknown>, `${prefix}${k}.`));
    else out[`${prefix}${k}`] = v;
  }
  return out;
}

function TargetSheet({ row, onClose }: { row: Row | null; onClose: () => void }) {
  const feas = useOrgQuery<Row>(["target", row?.id, "feasibility"], row ? `/targets/${row.id}/feasibility` : null);
  return (
    <Sheet open={!!row} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-xl">
        <SheetHeader><SheetTitle>{String(row?.description ?? "Target")}</SheetTitle><SheetDescription>{label(row?.kind)} · <StatusBadge value={row?.status} /></SheetDescription></SheetHeader>
        {row && <div className="space-y-5 px-4 pb-6">
          <section><h3 className="mb-1 text-sm font-medium">Frozen baseline</h3><KeyValues data={flatten((row.baseline_snapshot ?? {}) as Record<string, unknown>)} fields={Object.keys(flatten((row.baseline_snapshot ?? {}) as Record<string, unknown>)).map((k) => ({ key: k }))} /></section>
          <section><h3 className="mb-1 text-sm font-medium">Feasibility</h3>
            <QueryBoundary query={feas}>{(f) => <KeyValues data={flatten(f)} fields={Object.keys(flatten(f)).map((k) => ({ key: k }))} />}</QueryBoundary></section>
        </div>}
      </SheetContent>
    </Sheet>
  );
}
