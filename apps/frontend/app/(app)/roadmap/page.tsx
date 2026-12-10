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
import { PageHeader, Section } from "@/components/app/page-header";
import { Field } from "@/components/app/field";
import { JobProgress } from "@/components/app/job-progress";
import { EmptyState, QueryBoundary, ErrorState, LoadingBlock } from "@/components/app/states";
import { StatusBadge } from "@/components/app/badges";
import { Gantt, type GanttItem } from "@/components/app/gantt";
import Link from "next/link";
import { api, hasRole, type Row } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useOrgMutation, useOrgQuery } from "@/lib/hooks";
import { asArray, fmtDate, fmtMoney, fmtNum, label } from "@/lib/format";

const schema = z.object({
  name: z.string().trim().min(1, "Name this roadmap"),
  budget: z.number({ error: "Enter a budget" }).min(0, "Budget cannot be negative"),
  capacity: z.number({ error: "Enter engineering capacity" }).min(0, "Capacity cannot be negative"),
  horizon_weeks: z.number({ error: "Enter a planning horizon" }).int("Whole weeks only").min(1, "At least 1 week").max(520, "At most 520 weeks"),
  max_concurrent: z.number({ error: "Enter a limit" }).int("Whole number").min(1, "At least 1"),
  risk_weight: z.number().int().min(0).max(1000),
  legacy_weight: z.number().int().min(0).max(1000),
  start_date: z.string().optional(),
});
type Values = z.infer<typeof schema>;
const list = (raw: unknown) => asArray<Row>((raw as { items?: unknown })?.items ?? raw);

export default function RoadmapPage() {
  const { org, scope } = useAuth();
  const canPlan = hasRole(org?.role, "analyst");
  const [job, setJob] = React.useState<string | null>(null);
  const [active, setActive] = React.useState<string | null>(null);
  const [targetIds, setTargetIds] = React.useState<string[]>([]);
  const roadmaps = useOrgQuery<Row[]>(["roadmaps"], "/roadmaps", { query: { scope_id: scope?.id }, select: list });
  const targets = useOrgQuery<Row[]>(["targets", "for-roadmap"], "/targets", { query: { scope_id: scope?.id, page_size: 100 }, select: (r) => list(r).filter((t) => t.target_value != null) });
  const form = useForm<Values>({ resolver: zodResolver(schema) as never, defaultValues: { name: "Remediation roadmap", max_concurrent: 3, risk_weight: 1, legacy_weight: 1, horizon_weeks: 52 } });
  const errs = form.formState.errors;
  const optimise = useOrgMutation(
    (v: Values) => api<{ job_id: string }>("/roadmaps/optimise", { body: { name: v.name, scope_id: scope?.id ?? null, target_ids: targetIds, constraints: { budget: v.budget, capacity: v.capacity, horizon_weeks: v.horizon_weeks, max_concurrent: v.max_concurrent, risk_weight: v.risk_weight, legacy_weight: v.legacy_weight, ...(v.start_date ? { start_date: v.start_date } : {}) } } }),
    { invalidate: [["roadmaps"]], onSuccess: (r) => setJob(r.job_id) },
  );
  const selected = active ?? roadmaps.data?.[0]?.id ?? null;
  const num = (k: keyof Values) => form.register(k, { valueAsNumber: true });

  return (
    <>
      <PageHeader title="Modernisation roadmap" description="Optimised, advisory remediation schedules under your budget, engineering capacity and planning horizon. Each run produces optimistic, expected and conservative scenarios to compare before you commit." />
      {canPlan && (
        <Section title="Planning constraints" description="Runs as a background job. Earlier roadmaps are never overwritten.">
          <form onSubmit={form.handleSubmit((v) => optimise.mutate(v))} className="space-y-3 rounded-lg border p-4" noValidate>
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <Field id="rm-name" label="Roadmap name" error={errs.name?.message} className="lg:col-span-2"><Input id="rm-name" {...form.register("name")} /></Field>
              <Field id="rm-budget" label="Budget" error={errs.budget?.message}><Input id="rm-budget" type="number" step="any" {...num("budget")} /></Field>
              <Field id="rm-cap" label="Capacity (total person-days for horizon)" error={errs.capacity?.message}><Input id="rm-cap" type="number" step="any" {...num("capacity")} /></Field>
              <Field id="rm-h" label="Planning horizon (weeks)" error={errs.horizon_weeks?.message}><Input id="rm-h" type="number" {...num("horizon_weeks")} /></Field>
              <Field id="rm-mc" label="Max concurrent projects" error={errs.max_concurrent?.message}><Input id="rm-mc" type="number" {...num("max_concurrent")} /></Field>
              <Field id="rm-rw" label="Risk reduction weight" error={errs.risk_weight?.message}><Input id="rm-rw" type="number" {...num("risk_weight")} /></Field>
              <Field id="rm-lw" label="Legacy reduction weight" error={errs.legacy_weight?.message}><Input id="rm-lw" type="number" {...num("legacy_weight")} /></Field>
              <Field id="rm-sd" label="Start date (optional)"><Input id="rm-sd" type="date" {...form.register("start_date")} /></Field>
            </div>
            <fieldset>
              <legend className="mb-1 text-sm font-medium">Reduction targets to satisfy (optional)</legend>
              {targets.isLoading ? <LoadingBlock className="h-10" /> : (targets.data?.length ?? 0) === 0 ? <p className="text-sm text-muted-foreground">No targets with a value set. Define targets under Reduction targets to constrain the plan.</p> : (
                <div className="grid gap-1 sm:grid-cols-2">{targets.data!.map((t) => <label key={t.id} className="flex items-center gap-2 text-sm"><Checkbox checked={targetIds.includes(t.id)} onCheckedChange={(c) => setTargetIds((s) => (c ? [...s, t.id] : s.filter((x) => x !== t.id)))} /> {String(t.description)} <span className="text-muted-foreground">({String(t.target_value)})</span></label>)}</div>)}
            </fieldset>
            <Button type="submit" disabled={optimise.isPending}>Generate roadmap scenarios</Button>
          </form>
          {job && <div className="mt-3"><JobProgress jobId={job} title="Roadmap optimisation" /></div>}
        </Section>
      )}

      <Section title="Roadmaps">
        <QueryBoundary query={roadmaps} isEmpty={(d) => d.length === 0} empty={<EmptyState title="No roadmaps yet" description="Set your budget, capacity and horizon above and generate a roadmap. It optimises over proposed or approved treatment options." action={{ label: "Review treatment plans", href: "/treatments" }} />}>
          {(rows) => (
            <div className="space-y-4">
              <div className="overflow-x-auto rounded-lg border"><table className="w-full text-sm"><thead><tr className="border-b text-left text-xs text-muted-foreground"><th className="p-2 font-normal">Name</th><th className="font-normal">Scenario</th><th className="font-normal">Status</th><th className="font-normal">Horizon</th><th className="font-normal">Budget</th><th className="font-normal">Created</th></tr></thead>
                <tbody>{rows.map((r) => { const c = (r.constraints ?? {}) as Record<string, unknown>; return (
                  <tr key={r.id} tabIndex={0} aria-selected={selected === r.id} className={`cursor-pointer border-b last:border-0 hover:bg-muted/50 ${selected === r.id ? "bg-muted/60" : ""}`} onClick={() => setActive(r.id)} onKeyDown={(e) => e.key === "Enter" && setActive(r.id)}>
                    <td className="p-2 font-medium">{String(r.name)}</td><td>{label(r.scenario)}</td><td><StatusBadge value={r.status} /></td><td>{c.horizon_weeks ? `${c.horizon_weeks} wk` : "—"}</td><td>{fmtMoney(c.budget)}</td><td>{fmtDate(r.created_at)}</td></tr>); })}</tbody></table></div>
              {selected && (
                <Tabs defaultValue="schedule">
                  <TabsList className="mb-3"><TabsTrigger value="schedule">Schedule &amp; forecast</TabsTrigger><TabsTrigger value="compare">Scenario comparison</TabsTrigger><TabsTrigger value="projects">Projects</TabsTrigger></TabsList>
                  <TabsContent value="schedule"><RoadmapDetail id={selected} /></TabsContent>
                  <TabsContent value="compare"><Comparison id={selected} /></TabsContent>
                  <TabsContent value="projects"><Projects /></TabsContent>
                </Tabs>)}
            </div>
          )}
        </QueryBoundary>
      </Section>
    </>
  );
}

function RoadmapDetail({ id }: { id: string }) {
  const rm = useOrgQuery<Row>(["roadmap", id], `/roadmaps/${id}`);
  const projects = useOrgQuery<Row[]>(["roadmap-projects"], "/roadmaps/projects", { query: { page_size: 200 }, select: list });
  if (rm.isLoading) return <LoadingBlock className="h-40" />;
  if (rm.error) return <ErrorState error={rm.error} onRetry={() => rm.refetch()} />;
  const sr = (rm.data?.solver_result ?? {}) as Record<string, unknown>;
  const forecast = asArray<Record<string, unknown>>(sr.forecast ?? sr.forecasts ?? sr.timeline);
  const byId = new Map((projects.data ?? []).map((p) => [p.id, p]));
  const items: GanttItem[] = asArray<Row>(rm.data?.milestones).map((m) => ({ id: String(m.project_id ?? m.id), name: String(m.name), start: (m.start_date as string) ?? null, end: (m.end_date as string) ?? null, status: m.status as string, dependsOn: asArray<string>(byId.get(String(m.project_id))?.depends_on) }));
  const nums = Object.entries(sr).filter(([, v]) => typeof v === "number");
  return (
    <div className="space-y-6">
      {sr.status != null && <div className="flex items-center gap-2 text-sm">Solver status <StatusBadge value={sr.status} /></div>}
      {nums.length > 0 ? <dl className="grid grid-cols-2 gap-3 md:grid-cols-4">{nums.map(([k, v]) => <div key={k} className="rounded-lg border p-3"><dt className="text-xs text-muted-foreground">{label(k)}</dt><dd className="text-lg font-semibold tabular-nums">{fmtNum(v as number, 2)}</dd></div>)}</dl> : <p className="text-sm text-muted-foreground">No numeric solver metrics were recorded for this roadmap.</p>}
      <section><h3 className="mb-2 text-sm font-medium">Timeline</h3>
        {items.length === 0 ? <EmptyState title="No scheduled projects — estimates unavailable" description="Only treatment options with evidence-backed estimates (effort, cost and duration) can be scheduled. Add them in Treatment Plans, approve the options, then generate the roadmap again, or relax the budget and capacity." action={{ label: "Open treatment plans", href: "/treatments" }} /> : <Gantt items={items} />}
      </section>
      <section><h3 className="mb-2 text-sm font-medium">Risk and legacy reduction forecast</h3>
        {forecast.length === 0 ? <p className="text-sm text-muted-foreground">This roadmap carries no forecast series, so none is drawn.</p> : (
          <div className="h-64 rounded-lg border p-2" role="img" aria-label="Risk and legacy reduction forecast">
            <ResponsiveContainer width="100%" height="100%"><LineChart data={forecast}><CartesianGrid strokeDasharray="3 3" stroke="var(--border)" /><XAxis dataKey={Object.keys(forecast[0]).find((k) => /period|month|date|week/i.test(k)) ?? Object.keys(forecast[0])[0]} tick={{ fontSize: 11 }} /><YAxis tick={{ fontSize: 11 }} /><Tooltip /><Legend />
              {Object.keys(forecast[0]).filter((k) => typeof forecast[0][k] === "number").map((k, i) => <Line key={k} type="monotone" dataKey={k} name={label(k)} stroke={`var(--chart-${(i % 5) + 1})`} dot={false} strokeWidth={2} />)}</LineChart></ResponsiveContainer>
          </div>)}
      </section>
    </div>
  );
}

function Comparison({ id }: { id: string }) {
  const q = useOrgQuery<Row[]>(["roadmap", id, "scenarios"], `/roadmaps/${id}/scenarios`, { select: list });
  return (
    <QueryBoundary query={q} isEmpty={(d) => d.length < 2} empty={<EmptyState title="No scenarios to compare" description="Only this roadmap exists for the run. Scenarios are produced together when a roadmap is generated." />}>
      {(data) => {
        const keys = [...new Set(data.flatMap((r) => Object.entries((r.solver_result ?? {}) as Record<string, unknown>).filter(([, v]) => typeof v === "number").map(([k]) => k)))];
        return (
          <div className="overflow-x-auto rounded-lg border"><table className="w-full text-sm"><thead><tr className="border-b text-left"><th className="p-2 font-normal text-muted-foreground">Metric</th>{data.map((r) => <th key={r.id} className="p-2">{label(r.scenario)}</th>)}</tr></thead>
            <tbody>
              <tr className="border-b"><th className="p-2 text-left font-normal text-muted-foreground">Status</th>{data.map((r) => <td key={r.id} className="p-2"><StatusBadge value={r.status} /></td>)}</tr>
              <tr className="border-b"><th className="p-2 text-left font-normal text-muted-foreground">Solver status</th>{data.map((r) => <td key={r.id} className="p-2">{label(((r.solver_result ?? {}) as Record<string, unknown>).status)}</td>)}</tr>
              {keys.map((k) => <tr key={k} className="border-b last:border-0"><th className="p-2 text-left font-normal text-muted-foreground">{label(k)}</th>{data.map((r) => <td key={r.id} className="p-2 tabular-nums">{fmtNum(((r.solver_result ?? {}) as Record<string, unknown>)[k], 2)}</td>)}</tr>)}
            </tbody></table></div>);
      }}
    </QueryBoundary>
  );
}

const NEXT: Record<string, string[]> = { candidate: ["selected", "approved"], selected: ["candidate", "approved"], approved: ["in_progress"], in_progress: ["done"], done: [] };

function Projects() {
  const { org } = useAuth();
  const canApprove = hasRole(org?.role, "approver");
  const q = useOrgQuery<Row[]>(["roadmap-projects"], "/roadmaps/projects", { query: { page_size: 200 }, select: list });
  const [comment, setComment] = React.useState("");
  const move = useOrgMutation(({ id, status }: { id: string; status: string }) => api(`/roadmaps/projects/${id}`, { method: "PATCH", body: { status, comment: comment || null } }), { invalidate: [["roadmap-projects"], ["roadmap"]], success: "Project updated", onSuccess: () => setComment("") });
  const na = <span className="text-muted-foreground" title="Add evidence-backed estimates in Treatment Plans">Unavailable</span>;
  return (
    <QueryBoundary query={q} isEmpty={(d) => d.length === 0} empty={<EmptyState title="No remediation projects" description="Projects are created from proposed or approved treatment options when a roadmap is optimised." action={{ label: "Open treatment plans", href: "/treatments" }} />}>
      {(rows) => (
        <div className="space-y-3">
          {rows.some((p) => p.cost == null || p.duration_weeks == null || p.effort_expected == null) && <p className="rounded-md bg-muted p-2 text-sm text-muted-foreground">Some projects have estimates unavailable. Add evidence-backed estimates in <Link className="underline" href="/treatments">Treatment Plans</Link>; projects without estimates are not scheduled.</p>}
          {canApprove && <div className="flex items-center gap-2"><Input aria-label="Comment for the next status change" className="max-w-sm" placeholder="Optional comment for the next change" value={comment} onChange={(e) => setComment(e.target.value)} /></div>}
          <div className="overflow-x-auto rounded-lg border"><table className="w-full text-sm"><thead><tr className="border-b text-left text-xs text-muted-foreground"><th className="p-2 font-normal">Project</th><th className="font-normal">Cost</th><th className="font-normal">Weeks</th><th className="font-normal">Effort (expected)</th><th className="font-normal">Risk reduction</th><th className="font-normal">Legacy reduction</th><th className="font-normal">Depends on</th><th className="font-normal">Status</th>{canApprove && <th className="font-normal">Move to</th>}</tr></thead>
            <tbody>{rows.map((p) => <tr key={p.id} className="border-b last:border-0"><td className="p-2 font-medium">{String(p.name)}</td><td>{p.cost == null ? na : fmtMoney(p.cost)}</td><td>{p.duration_weeks == null ? na : fmtNum(p.duration_weeks)}</td><td>{p.effort_expected == null ? na : fmtNum(p.effort_expected, 1)}</td><td>{p.risk_reduction == null ? na : fmtNum(p.risk_reduction, 2)}</td><td>{fmtNum(p.legacy_reduction)}</td><td>{asArray(p.depends_on).length || "—"}</td><td><StatusBadge value={p.status} /></td>
              {canApprove && <td>{(NEXT[String(p.status)] ?? []).length === 0 ? <span className="text-muted-foreground">—</span> : <span className="flex flex-wrap gap-1">{NEXT[String(p.status)].map((n) => <Button key={n} size="xs" variant="outline" disabled={move.isPending} onClick={() => move.mutate({ id: p.id, status: n })}>{label(n)}</Button>)}</span>}</td>}</tr>)}</tbody></table></div>
          <p className="text-xs text-muted-foreground">Approving a project requires its treatment options to be approved first; the server enforces valid transitions.</p>
        </div>)}
    </QueryBoundary>
  );
}
