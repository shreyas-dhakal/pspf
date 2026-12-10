"use client";

import * as React from "react";
import { Plus, Wand2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { PageHeader, Section } from "@/components/app/page-header";
import { ResourceTable, type ColumnSpec } from "@/components/app/resource-table";
import { ApiFormDialog, type FieldSpec } from "@/components/app/api-form-dialog";
import { Field } from "@/components/app/field";
import { JobProgress } from "@/components/app/job-progress";
import { QueryBoundary } from "@/components/app/states";
import { StatusBadge } from "@/components/app/badges";
import { api, hasRole, type Row } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useOrgMutation, useOrgQuery } from "@/lib/hooks";
import { asArray, fmtNum, label } from "@/lib/format";

/** Metrics accepted by the backend (apps/backend/app/api/v1/targets.py `Metric`). */
const METRICS = ["unsupported_public_facing", "critical_legacy", "confirmed_legacy", "unacceptable_risk", "shared_unsupported", "redundant_technology"];

const COLUMNS: ColumnSpec[] = [
  { key: "description", header: "Target" }, { key: "kind", header: "Metric", kind: "badge" }, { key: "origin", header: "Origin", kind: "badge" },
  { key: "baseline_snapshot.target_cohorts", header: "Baseline", render: (r) => { const c = ((r.baseline_snapshot as Record<string, unknown> | undefined)?.target_cohorts ?? {}) as Record<string, unknown[]>; const n = c[String(r.kind)]; return Array.isArray(n) ? <span className="tabular-nums">{n.length}</span> : "—"; } },
  { key: "target_value", header: "Reduce by", render: (r) => (r.target_value == null ? <span className="text-muted-foreground">Not set</span> : <span className="tabular-nums">{fmtNum(r.target_value)}</span>) },
  { key: "due_date", header: "Due", kind: "date" }, { key: "status", header: "Status", kind: "badge" },
];
const FIELDS: FieldSpec[] = [
  { name: "kind", label: "Metric", type: "select", options: METRICS, required: true, hint: "What the target counts. Instances are counted against a frozen baseline." },
  { name: "description", label: "Description (optional)", type: "textarea" },
  { name: "target_value", label: "Number of baseline instances to reduce", type: "number", required: true, min: 1 },
  { name: "due_date", label: "Due date", type: "date" },
];

export default function TargetsPage() {
  const { org, scope } = useAuth();
  const canEdit = hasRole(org?.role, "analyst");
  const [add, setAdd] = React.useState(false);
  const [open, setOpen] = React.useState<Row | null>(null);
  const propose = useOrgMutation(() => api("/targets/proposed", { body: { scope_id: scope?.id ?? null } }), { invalidate: [["targets"]], success: "Proposed targets recorded as drafts — set a reduction count for each to adopt it" });
  const baseline = useOrgQuery<Record<string, unknown>>(["targets", "baseline", scope?.id], "/targets/baseline", { query: { scope_id: scope?.id } });
  const cohorts = ((baseline.data?.target_cohorts ?? {}) as Record<string, unknown>);
  return (
    <>
      <PageHeader title="Reduction targets" description="Reduction targets are counted against a frozen baseline and counting method. Proposed targets are drafts: you choose the reduction count, then test feasibility before planning."
        actions={canEdit && <>
          <Button variant="outline" size="sm" onClick={() => setAdd(true)}><Plus /> Define target</Button>
          <Button size="sm" onClick={() => propose.mutate()} disabled={propose.isPending}><Wand2 /> Propose targets from baseline</Button></>} />
      <Section title="Current baseline" description="Instances currently in each target cohort (live measurement; targets freeze their own copy).">
        <QueryBoundary query={baseline} isEmpty={() => Object.keys(cohorts).length === 0} empty={<p className="text-sm text-muted-foreground">No baseline could be measured yet. Import assets and resolve lifecycle data first.</p>}>
          {() => <dl className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">{METRICS.map((m) => <div key={m} className="rounded-lg border p-3"><dt className="text-xs text-muted-foreground">{label(m)}</dt><dd className="text-lg font-semibold tabular-nums">{Array.isArray(cohorts[m]) ? (cohorts[m] as unknown[]).length : "—"}</dd></div>)}</dl>}
        </QueryBoundary>
      </Section>
      <ResourceTable queryKey="targets" endpoint="/targets" columns={COLUMNS} onRowOpen={setOpen} exportName="reduction-targets"
        filters={[{ key: "kind", label: "Metric", options: METRICS }, { key: "origin", label: "Origin", options: ["user", "proposed"] }]}
        emptyTitle="No reduction targets" emptyDescription="Define your own target, or record proposed targets from the current baseline and choose a reduction count for each." emptyAction={canEdit ? { label: "Define target", onClick: () => setAdd(true) } : undefined} />
      <ApiFormDialog open={add} onOpenChange={setAdd} title="Define reduction target" description="The current baseline is frozen into the target when it is created." fields={FIELDS} endpoint="/targets" invalidate={[["targets"]]} success="Target created" mapBody={(v) => ({ ...v, scope_id: scope?.id ?? null })} />
      <TargetSheet row={open} onClose={() => setOpen(null)} canEdit={canEdit} />
    </>
  );
}

function TargetSheet({ row, onClose, canEdit }: { row: Row | null; onClose: () => void; canEdit: boolean }) {
  const [value, setValue] = React.useState("");
  const [due, setDue] = React.useState("");
  const [c, setC] = React.useState({ budget: "", capacity: "", horizon_weeks: "52", max_concurrent: "3" });
  const [job, setJob] = React.useState<string | null>(null);
  React.useEffect(() => { setValue(row?.target_value == null ? "" : String(row.target_value)); setDue(String(row?.due_date ?? "")); setJob(null); }, [row]);
  const save = useOrgMutation(() => api(`/targets/${row!.id}`, { method: "PATCH", body: { target_value: Number(value), due_date: due || null } }), { invalidate: [["targets"]], success: "Target saved" });
  const feas = useOrgMutation(() => api<{ job_id: string }>(`/targets/${row!.id}/feasibility`, { body: { budget: Number(c.budget), capacity: Number(c.capacity), horizon_weeks: Number(c.horizon_weeks), max_concurrent: Number(c.max_concurrent) } }), { onSuccess: (r) => setJob(r.job_id) });
  const snap = (row?.baseline_snapshot ?? {}) as Record<string, unknown>;
  const valueOk = Number.isInteger(Number(value)) && Number(value) >= 1;
  const cOk = c.budget !== "" && c.capacity !== "" && Number(c.budget) >= 0 && Number(c.capacity) >= 0 && Number.isInteger(Number(c.horizon_weeks)) && Number(c.horizon_weeks) >= 1 && Number.isInteger(Number(c.max_concurrent)) && Number(c.max_concurrent) >= 1;
  const cohort = asArray((snap.target_cohorts as Record<string, unknown[]> | undefined)?.[String(row?.kind)]);
  return (
    <Sheet open={!!row} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-xl">
        <SheetHeader><SheetTitle>{String(row?.description ?? "Target")}</SheetTitle><SheetDescription>{label(row?.kind)} · <StatusBadge value={row?.origin} /></SheetDescription></SheetHeader>
        {row && <div className="space-y-6 px-4 pb-6">
          <section className="space-y-1 text-sm"><h3 className="font-medium">Frozen baseline</h3><p className="text-muted-foreground">{cohort.length} instances counted when this target was created{snap.measured_at ? ` (${String(snap.measured_at)})` : ""}.</p>
            {cohort.length > 0 && <Progress value={row.target_value ? Math.min(100, (Number(row.target_value) / cohort.length) * 100) : 0} aria-label="Share of baseline to reduce" />}
            {row.target_value != null && <p className="text-xs text-muted-foreground">Reducing {String(row.target_value)} of {cohort.length}.</p>}</section>
          {canEdit && <form className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
            <Field id="t-val" label="Reduce by (instances)" error={value && !valueOk ? "Whole number ≥ 1" : undefined}><Input id="t-val" type="number" value={value} onChange={(e) => setValue(e.target.value)} /></Field>
            <Field id="t-due" label="Due date"><Input id="t-due" type="date" value={due} onChange={(e) => setDue(e.target.value)} /></Field>
            <div className="sm:col-span-2"><Button size="sm" type="submit" disabled={!valueOk || save.isPending}>Save target</Button></div></form>}
          {canEdit && row.target_value != null && <section className="space-y-3"><h3 className="text-sm font-medium">Feasibility check</h3><p className="text-xs text-muted-foreground">Runs the optimiser with these constraints to see whether the target can be met. Runs as a job.</p>
            <div className="grid gap-3 sm:grid-cols-2">{([["budget", "Budget"], ["capacity", "Capacity (person-days)"], ["horizon_weeks", "Horizon (weeks)"], ["max_concurrent", "Max concurrent projects"]] as const).map(([k, l]) => <Field key={k} id={`f-${k}`} label={l}><Input id={`f-${k}`} type="number" step="any" value={c[k]} onChange={(e) => setC((s) => ({ ...s, [k]: e.target.value }))} /></Field>)}</div>
            <Button size="sm" variant="outline" disabled={!cOk || feas.isPending} onClick={() => feas.mutate()}>Evaluate feasibility</Button>
            {job && <JobProgress jobId={job} title="Feasibility evaluation" />}</section>}
        </div>}
      </SheetContent>
    </Sheet>
  );
}
