"use client";

import * as React from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Checkbox } from "@/components/ui/checkbox";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { PageHeader, Section } from "@/components/app/page-header";
import { Field } from "@/components/app/field";
import { JobProgress } from "@/components/app/job-progress";
import { EmptyState, QueryBoundary, ErrorState, LoadingBlock } from "@/components/app/states";
import { StatusBadge } from "@/components/app/badges";
import { Gantt, type GanttItem } from "@/components/app/gantt";
import { api, hasRole, type Row } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useOrgMutation, useOrgQuery } from "@/lib/hooks";
import { PROJECT_STATUS, ROADMAP_SCENARIOS } from "@/lib/enums";
import { asArray, fmtDate, fmtMoney, fmtNum, label } from "@/lib/format";

const schema = z.object({
  name: z.string().trim().min(1, "Name this roadmap"),
  scenario: z.enum(["optimistic", "expected", "conservative"]),
  budget: z.number({ error: "Enter a budget" }).min(0, "Budget cannot be negative"),
  capacity: z.number({ error: "Enter engineering capacity" }).min(0, "Capacity cannot be negative"),
  horizon_months: z.number({ error: "Enter a planning horizon" }).int().min(1, "At least 1 month").max(120, "At most 120 months"),
  risk_tolerance: z.enum(["low", "medium", "high"]),
});
type Values = z.infer<typeof schema>;

export default function RoadmapPage() {
  const { org, scope } = useAuth();
  const canPlan = hasRole(org?.role, "analyst");
  const [job, setJob] = React.useState<string | null>(null);
  const [active, setActive] = React.useState<string | null>(null);
  const [compare, setCompare] = React.useState<string[]>([]);
  const list = useOrgQuery<Row[]>(["roadmaps"], "/roadmaps", { select: (r) => asArray<Row>((r as { items?: unknown })?.items ?? r) });
  const form = useForm<Values>({ resolver: zodResolver(schema) as never, defaultValues: { name: "", scenario: "expected", risk_tolerance: "medium", horizon_months: 24 } });
  const errs = form.formState.errors;
  const optimise = useOrgMutation(
    (v: Values) => api<{ job_id: string }>("/roadmaps/optimise", { body: { name: v.name, scenario: v.scenario, scope_id: scope?.id ?? null, constraints: { budget: v.budget, capacity: v.capacity, horizon_months: v.horizon_months, risk_tolerance: v.risk_tolerance } } }),
    { invalidate: [["roadmaps"]], onSuccess: (r) => setJob(r.job_id) },
  );
  const selected = active ?? list.data?.[0]?.id ?? null;

  return (
    <>
      <PageHeader title="Modernisation roadmap" description="Optimised, advisory remediation schedules under your budget, engineering capacity and planning horizon. Compare scenarios before approving projects." />
      {canPlan && (
        <Section title="Planning constraints" description="Each run is stored as a scenario; earlier roadmaps are never overwritten.">
          <form onSubmit={form.handleSubmit((v) => optimise.mutate(v))} className="grid gap-3 rounded-lg border p-4 sm:grid-cols-2 lg:grid-cols-6" noValidate>
            <Field id="rm-name" label="Roadmap name" error={errs.name?.message} className="lg:col-span-2"><Input id="rm-name" {...form.register("name")} /></Field>
            <Field id="rm-budget" label="Budget" error={errs.budget?.message}><Input id="rm-budget" type="number" step="any" {...form.register("budget", { valueAsNumber: true })} /></Field>
            <Field id="rm-cap" label="Capacity (person-days / month)" error={errs.capacity?.message}><Input id="rm-cap" type="number" step="any" {...form.register("capacity", { valueAsNumber: true })} /></Field>
            <Field id="rm-h" label="Horizon (months)" error={errs.horizon_months?.message}><Input id="rm-h" type="number" {...form.register("horizon_months", { valueAsNumber: true })} /></Field>
            <div className="flex gap-2">
              <Field id="rm-sc" label="Scenario">
                <Select value={form.watch("scenario")} onValueChange={(v) => v && form.setValue("scenario", v as Values["scenario"])}><SelectTrigger id="rm-sc" className="w-full"><SelectValue>{(v: string) => label(v)}</SelectValue></SelectTrigger><SelectContent>{ROADMAP_SCENARIOS.map((s) => <SelectItem key={s} value={s}>{label(s)}</SelectItem>)}</SelectContent></Select>
              </Field>
              <Field id="rm-rt" label="Risk tolerance">
                <Select value={form.watch("risk_tolerance")} onValueChange={(v) => v && form.setValue("risk_tolerance", v as Values["risk_tolerance"])}><SelectTrigger id="rm-rt" className="w-full"><SelectValue>{(v: string) => label(v)}</SelectValue></SelectTrigger><SelectContent>{["low", "medium", "high"].map((s) => <SelectItem key={s} value={s}>{label(s)}</SelectItem>)}</SelectContent></Select>
              </Field>
            </div>
            <div className="sm:col-span-2 lg:col-span-6"><Button type="submit" disabled={optimise.isPending}>Generate roadmap</Button></div>
          </form>
          {job && <div className="mt-3"><JobProgress jobId={job} title="Roadmap optimisation" /></div>}
        </Section>
      )}

      <Section title="Roadmaps and scenarios">
        <QueryBoundary query={list} isEmpty={(d) => d.length === 0} empty={<EmptyState title="No roadmaps yet" description="Set your budget, capacity and horizon above and generate a roadmap. It needs treatment options and risk assessments to optimise over." action={{ label: "Review treatment plans", href: "/treatments" }} />}>
          {(rows) => (
            <Tabs defaultValue="detail">
              <TabsList className="mb-3"><TabsTrigger value="detail">Roadmap</TabsTrigger><TabsTrigger value="compare">Compare scenarios{compare.length ? ` (${compare.length})` : ""}</TabsTrigger></TabsList>
              <div className="mb-3 overflow-x-auto rounded-lg border"><table className="w-full text-sm"><thead><tr className="border-b text-left text-xs text-muted-foreground"><th className="w-8 p-2" /><th className="p-2 font-normal">Name</th><th className="font-normal">Scenario</th><th className="font-normal">Status</th><th className="font-normal">Horizon</th><th className="font-normal">Budget</th><th className="font-normal">Created</th></tr></thead>
                <tbody>{rows.map((r) => { const c = (r.constraints ?? {}) as Record<string, unknown>; return (
                  <tr key={r.id} className={`cursor-pointer border-b last:border-0 hover:bg-muted/50 ${selected === r.id ? "bg-muted/60" : ""}`} onClick={() => setActive(r.id)}>
                    <td className="p-2" onClick={(e) => e.stopPropagation()}><Checkbox aria-label={`Compare ${r.name}`} checked={compare.includes(r.id)} onCheckedChange={(v) => setCompare((s) => (v ? [...s, r.id] : s.filter((x) => x !== r.id)))} /></td>
                    <td className="p-2 font-medium">{String(r.name)}</td><td>{label(r.scenario)}</td><td><StatusBadge value={r.status} /></td><td>{c.horizon_months ? `${c.horizon_months} mo` : "—"}</td><td>{fmtMoney(c.budget)}</td><td>{fmtDate(r.created_at)}</td></tr>); })}</tbody></table></div>
              <TabsContent value="detail">{selected ? <RoadmapDetail id={selected} canApprove={hasRole(org?.role, "approver")} /> : null}</TabsContent>
              <TabsContent value="compare"><Comparison ids={compare} /></TabsContent>
            </Tabs>
          )}
        </QueryBoundary>
      </Section>
    </>
  );
}

function useRoadmap(id: string) {
  return useOrgQuery<Row>(["roadmap", id], `/roadmaps/${id}`);
}

function RoadmapDetail({ id, canApprove }: { id: string; canApprove: boolean }) {
  const rm = useRoadmap(id);
  const sched = useOrgQuery<{ milestones: Row[]; projects: Row[] }>(["roadmap", id, "schedule"], `/roadmaps/${id}/schedule`, {
    select: (raw) => Array.isArray(raw) ? { milestones: raw as Row[], projects: [] } : { milestones: asArray<Row>((raw as Row).milestones ?? (raw as Row).items), projects: asArray<Row>((raw as Row).projects) },
  });
  const sr = (rm.data?.solver_result ?? {}) as Record<string, unknown>;
  const forecast = asArray<Record<string, unknown>>(sr.forecast ?? sr.forecasts ?? sr.timeline);
  const projectsById = new Map((sched.data?.projects ?? []).map((p) => [p.id, p]));
  const items: GanttItem[] = (sched.data?.milestones ?? []).map((m) => ({ id: String(m.project_id ?? m.id), name: String(m.name), start: (m.start_date as string) ?? null, end: (m.end_date as string) ?? null, status: m.status as string, dependsOn: asArray<string>(projectsById.get(String(m.project_id))?.depends_on) }));
  const setStatus = useOrgMutation(({ pid, status }: { pid: string; status: string }) => api(`/roadmaps/projects/${pid}`, { method: "PATCH", body: { status } }), { invalidate: [["roadmap", id]], success: "Project updated" });
  if (rm.isLoading) return <LoadingBlock className="h-40" />;
  if (rm.error) return <ErrorState error={rm.error} onRetry={() => rm.refetch()} />;
  const nums = Object.entries(sr).filter(([, v]) => typeof v === "number");
  return (
    <div className="space-y-6">
      {String(sr.status ?? "") && <div className="flex items-center gap-2 text-sm">Solver status <StatusBadge value={sr.status} /></div>}
      {nums.length > 0 ? <dl className="grid grid-cols-2 gap-3 md:grid-cols-4">{nums.map(([k, v]) => <div key={k} className="rounded-lg border p-3"><dt className="text-xs text-muted-foreground">{label(k)}</dt><dd className="text-lg font-semibold tabular-nums">{fmtNum(v as number, 2)}</dd></div>)}</dl> : <p className="text-sm text-muted-foreground">No solver metrics recorded for this roadmap.</p>}
      <section><h3 className="mb-2 text-sm font-medium">Schedule</h3>
        <QueryBoundary query={sched} isEmpty={(d) => d.milestones.length === 0} empty={<EmptyState title="No scheduled projects" description="The optimiser has not scheduled any projects for this roadmap. Check that treatment options exist and constraints are feasible." />}>
          {(d) => (<>
            <Gantt items={items} />
            {d.projects.length > 0 && (
              <div className="mt-4 overflow-x-auto rounded-lg border"><table className="w-full text-sm"><thead><tr className="border-b text-left text-xs text-muted-foreground"><th className="p-2 font-normal">Project</th><th className="font-normal">Cost</th><th className="font-normal">Weeks</th><th className="font-normal">Risk reduction</th><th className="font-normal">Legacy reduction</th><th className="font-normal">Status</th>{canApprove && <th className="font-normal">Action</th>}</tr></thead>
                <tbody>{d.projects.map((p) => (<tr key={p.id} className="border-b last:border-0"><td className="p-2 font-medium">{String(p.name)}</td><td>{fmtMoney(p.cost)}</td><td>{fmtNum(p.duration_weeks)}</td><td>{fmtNum(p.risk_reduction, 2)}</td><td>{fmtNum(p.legacy_reduction)}</td><td><StatusBadge value={p.status} /></td>
                  {canApprove && <td><Select value={String(p.status)} onValueChange={(v) => v && setStatus.mutate({ pid: p.id, status: v })}><SelectTrigger size="sm" className="w-32" aria-label={`Status of ${p.name}`}><SelectValue>{(v: string) => label(v)}</SelectValue></SelectTrigger><SelectContent>{PROJECT_STATUS.map((s) => <SelectItem key={s} value={s}>{label(s)}</SelectItem>)}</SelectContent></Select></td>}</tr>))}</tbody></table></div>)}
          </>)}
        </QueryBoundary>
      </section>
      <section><h3 className="mb-2 text-sm font-medium">Forecast</h3>
        {forecast.length === 0 ? <p className="text-sm text-muted-foreground">This roadmap carries no forecast series, so none is drawn.</p> : (
          <div className="h-64 rounded-lg border p-2" role="img" aria-label="Risk and legacy reduction forecast">
            <ResponsiveContainer width="100%" height="100%"><LineChart data={forecast}><CartesianGrid strokeDasharray="3 3" stroke="var(--border)" /><XAxis dataKey={Object.keys(forecast[0]).find((k) => /period|month|date|week/i.test(k)) ?? Object.keys(forecast[0])[0]} tick={{ fontSize: 11 }} /><YAxis tick={{ fontSize: 11 }} /><Tooltip /><Legend />
              {Object.keys(forecast[0]).filter((k) => typeof forecast[0][k] === "number").map((k, i) => <Line key={k} type="monotone" dataKey={k} name={label(k)} stroke={`var(--chart-${(i % 5) + 1})`} dot={false} strokeWidth={2} />)}</LineChart></ResponsiveContainer>
          </div>)}
      </section>
    </div>
  );
}

function Comparison({ ids }: { ids: string[] }) {
  const { org } = useAuth();
  const [data, setData] = React.useState<Row[] | null>(null);
  const [err, setErr] = React.useState<unknown>(null);
  React.useEffect(() => {
    let live = true;
    if (ids.length === 0) { setData(null); return; }
    Promise.all(ids.map((i) => api<Row>(`/roadmaps/${i}`))).then((r) => live && (setData(r), setErr(null))).catch((e) => live && setErr(e));
    return () => { live = false; };
  }, [ids, org?.id]);
  if (ids.length < 2) return <EmptyState title="Select two or more roadmaps" description="Tick the checkboxes in the list above to compare scenarios side by side." />;
  if (err) return <ErrorState error={err} />;
  if (!data) return <LoadingBlock />;
  const keys = [...new Set(data.flatMap((r) => Object.entries((r.solver_result ?? {}) as Record<string, unknown>).filter(([, v]) => typeof v === "number").map(([k]) => k)))];
  const cKeys = [...new Set(data.flatMap((r) => Object.keys((r.constraints ?? {}) as object)))];
  return (
    <div className="overflow-x-auto rounded-lg border"><table className="w-full text-sm"><thead><tr className="border-b text-left"><th className="p-2 font-normal text-muted-foreground">Metric</th>{data.map((r) => <th key={r.id} className="p-2">{String(r.name)} <span className="text-xs font-normal text-muted-foreground">{label(r.scenario)}</span></th>)}</tr></thead>
      <tbody>
        {cKeys.map((k) => <tr key={`c-${k}`} className="border-b"><th className="p-2 text-left font-normal text-muted-foreground">Constraint: {label(k)}</th>{data.map((r) => <td key={r.id} className="p-2">{String(((r.constraints ?? {}) as Record<string, unknown>)[k] ?? "—")}</td>)}</tr>)}
        {keys.map((k) => <tr key={k} className="border-b last:border-0"><th className="p-2 text-left font-normal text-muted-foreground">{label(k)}</th>{data.map((r) => <td key={r.id} className="p-2 tabular-nums">{fmtNum(((r.solver_result ?? {}) as Record<string, unknown>)[k], 2)}</td>)}</tr>)}
        {keys.length === 0 && <tr><td className="p-3 text-muted-foreground" colSpan={data.length + 1}>These roadmaps carry no numeric solver metrics to compare.</td></tr>}
      </tbody></table></div>
  );
}
