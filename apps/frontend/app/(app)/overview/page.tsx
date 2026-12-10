"use client";

import * as React from "react";
import Link from "next/link";
import { Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { PageHeader } from "@/components/app/page-header";
import { EmptyState, ErrorState, LoadingBlock } from "@/components/app/states";
import { StatusBadge } from "@/components/app/badges";
import { useOrgQuery } from "@/lib/hooks";
import { useEstate, useRiskTrend } from "@/lib/estate";
import { useAuth } from "@/lib/auth";
import { ApiError, type Row } from "@/lib/api";
import { asArray, daysUntil, fmtDate, fmtNum, get, label } from "@/lib/format";
import { LEGACY_STATES, REQUIREMENT_STATUS } from "@/lib/enums";

type Obj = Record<string, unknown>;
const num = (o: unknown, ...paths: string[]): number | undefined => {
  for (const p of paths) { const v = get(o, p); if (typeof v === "number" && Number.isFinite(v)) return v; }
  return undefined;
};
const asList = (raw: unknown): Row[] => asArray<Row>((raw as { items?: unknown })?.items ?? raw);

function Tile({ title, value, hint, href, loading, error }: { title: string; value: number | undefined; hint?: string; href: string; loading: boolean; error: unknown }) {
  const unavailable = error instanceof ApiError && error.unavailable;
  return (
    <Link href={href} className="group block rounded-lg outline-none focus-visible:ring-3 focus-visible:ring-ring/50">
      <Card size="sm" className="h-full transition-colors group-hover:bg-muted/40">
        <CardContent>
          <div className="text-xs text-muted-foreground">{title}</div>
          {loading ? <div className="mt-1 h-8 w-16 animate-pulse rounded bg-muted" /> : <div className="mt-1 text-2xl font-semibold tabular-nums">{fmtNum(value)}</div>}
          <div className="mt-0.5 text-xs text-muted-foreground">{error ? (unavailable ? "Endpoint not available yet" : "Could not load") : value === undefined && !loading ? "Not reported yet" : hint}</div>
        </CardContent>
      </Card>
    </Link>
  );
}

function Panel({ title, children, className }: { title: string; children: React.ReactNode; className?: string }) {
  return <Card size="sm" className={className}><CardHeader><CardTitle className="text-sm">{title}</CardTitle></CardHeader><CardContent>{children}</CardContent></Card>;
}

function ScanRow({ scan, withDiff }: { scan: Row; withDiff: boolean }) {
  const diff = useOrgQuery<Obj>(["ov", "scan-diff", scan.id], `/scans/${scan.id}/diff`, { enabled: withDiff });
  const inv = diff.data?.inventory_changes as Obj | null | undefined;
  const summary = inv && typeof inv === "object" ? Object.entries(inv).map(([k, v]) => [k, Array.isArray(v) ? v.length : typeof v === "number" ? v : v && typeof v === "object" ? Object.keys(v as object).length : null] as const).filter(([, n]) => n !== null) : [];
  return (
    <li className="py-1.5"><div className="flex justify-between gap-2"><span>{fmtDate(scan.taken_at ?? scan.created_at)}</span><span className="text-xs text-muted-foreground">{fmtNum(scan.asset_count)} assets · {fmtNum(scan.finding_count)} findings</span></div>
      {summary.length > 0 && <p className="text-xs text-muted-foreground">Since previous: {summary.map(([k, n]) => `${label(k)} ${n}`).join(" · ")}</p>}</li>
  );
}

export default function OverviewPage() {
  const { scope } = useAuth();
  const q = { scope_id: scope?.id };
  const estate = useEstate();
  const trend = useRiskTrend();
  const legacy = useOrgQuery<Obj>(["ov", "legacy"], "/legacy/summary", { query: q });
  const es = estate.data;
  const unsupported = es ? [...es.lifecycle.values()].filter((l) => l.state === "eol" || l.state === "end_all_verified_support").length : undefined;
  const publicLegacy = es ? es.assets.filter((a) => a.external_exposure === "public" && ["confirmed_legacy", "potential_legacy"].includes(String(es.legacy.get(String(a.id))?.state))).length : undefined;
  const capHint = es?.truncated ? "first 1,000 records" : undefined;
  const risks = useOrgQuery<Obj>(["ov", "risks"], "/assessments/overview");
  const deadlines = useOrgQuery<Row[]>(["ov", "deadlines"], "/lifecycle/upcoming", { query: { ...q, page_size: 8 }, select: asList });
  const targets = useOrgQuery<Row[]>(["ov", "targets"], "/targets", { query: { ...q, page_size: 6 }, select: asList });
  const policy = useOrgQuery<Obj>(["ov", "policy"], "/policies/coverage", { query: q });
  const scans = useOrgQuery<Row[]>(["ov", "scans"], "/scans", { query: { ...q, page_size: 5 }, select: asList });
  const actions = useOrgQuery<Row[]>(["ov", "actions"], "/treatments", { query: { ...q, status: "proposed", page_size: 50 }, select: (r) => asList(r).filter((x) => x.status === "proposed").sort((a, b) => Number(b.expected_risk_reduction ?? 0) - Number(a.expected_risk_reduction ?? 0)).slice(0, 5) });

  const L = legacy.data;
  const byState = (L?.counts ?? {}) as Obj;
  const legacyBars = LEGACY_STATES.filter((s) => typeof byState?.[s] === "number").map((s) => ({ name: label(s), value: byState![s] as number, state: s }));
  const R = risks.data;
  const ratingSrc = (R?.current_residual_ratings ?? {}) as Record<string, number>;
  const ratingBars = Object.entries(ratingSrc).filter(([, v]) => typeof v === "number").map(([key, value]) => ({ key, name: label(key), value }));
  const polSrc = (policy.data?.by_status ?? policy.data) as Obj | undefined;
  const policyBars = REQUIREMENT_STATUS.filter((s) => typeof polSrc?.[s] === "number").map((s) => ({ name: label(s), value: polSrc![s] as number }));
  const classified = L ? Object.values(byState).reduce<number>((n, v) => n + (typeof v === "number" ? v : 0), 0) : undefined;
  const total = classified !== undefined && typeof L?.unassessed === "number" ? classified + (L.unassessed as number) : es?.assetTotal;

  return (
    <>
      <PageHeader title="Overview" description={scope ? `Assessment scope: ${scope.name}. Every figure below is read from persisted data; items the backend does not report show as not reported.` : "Every figure is read from persisted data."} />
      <div className="mb-5 grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-5">
        <Tile title="Discovered technology assets" value={es?.assetTotal} href="/inventory" loading={estate.isLoading} error={estate.error} />
        <Tile title="Assessment coverage" value={classified} hint={total !== undefined ? `of ${fmtNum(total)} assets classified` : undefined} href="/legacy" loading={legacy.isLoading} error={legacy.error} />
        <Tile title="Confirmed legacy" value={L ? (num(byState, "confirmed_legacy") ?? 0) : undefined} href="/legacy" loading={legacy.isLoading} error={legacy.error} />
        <Tile title="Potential legacy" value={L ? (num(byState, "potential_legacy") ?? 0) : undefined} href="/legacy" loading={legacy.isLoading} error={legacy.error} />
        <Tile title="Unsupported technology" value={unsupported} hint={capHint ?? "end-of-life or no verified support"} href="/legacy" loading={estate.isLoading} error={estate.error} />
        <Tile title="Public-facing legacy" value={publicLegacy} hint={capHint ?? "confirmed or potential, publicly exposed"} href="/legacy" loading={estate.isLoading} error={estate.error} />
        <Tile title="Critical risks (residual)" value={R ? (num(R, "current_residual_ratings.critical") ?? 0) : undefined} href="/risks" loading={risks.isLoading} error={risks.error} />
      </div>

      <div className="mb-5 grid gap-4 lg:grid-cols-2">
        <Panel title="Residual risk distribution">
          {risks.isLoading ? <LoadingBlock className="h-56" /> : risks.error ? <ErrorState error={risks.error} onRetry={() => risks.refetch()} /> : ratingBars.length === 0 ? <EmptyState title="No assessed risks" description="Risk scenarios are generated from findings, lifecycle state and confirmed business context." action={{ label: "Open risk register", href: "/risks" }} /> : (
            <>
              <div className="h-48" role="img" aria-label="Current residual risk ratings"><ResponsiveContainer width="100%" height="100%"><BarChart data={ratingBars}><CartesianGrid strokeDasharray="3 3" stroke="var(--border)" vertical={false} /><XAxis dataKey="name" tick={{ fontSize: 11 }} /><YAxis allowDecimals={false} tick={{ fontSize: 11 }} /><Tooltip /><Bar dataKey="value" name="Risks" radius={2}>{ratingBars.map((b) => <Cell key={b.key} fill={b.key === "critical" ? "var(--risk-critical)" : b.key === "high" ? "var(--risk-high)" : b.key === "medium" ? "var(--risk-medium)" : b.key === "low" ? "var(--risk-low)" : "var(--chart-3)"} />)}</Bar></BarChart></ResponsiveContainer></div>
              <p className="mt-2 text-xs text-muted-foreground">{fmtNum(num(R, "risk_scenarios"))} scenarios · {fmtNum(num(R, "unreviewed_scenarios"))} unreviewed · {fmtNum(num(R, "escalated"))} escalated · {fmtNum(num(R, "open_missing_information"))} open information gaps. </p>
            </>)}
        </Panel>
        <Panel title="Residual risk trend">
          {trend.isLoading ? <LoadingBlock className="h-56" /> : trend.error ? <ErrorState error={trend.error} onRetry={() => trend.refetch()} /> : (trend.data?.points.length ?? 0) < 2 ? <EmptyState title="Not enough history for a trend" description="A trend needs at least two assessments over time. Recalculate the risk register after new scans or evidence." action={{ label: "Open risk register", href: "/risks" }} /> : (
            <>
              <div className="h-56" role="img" aria-label="Residual risk counts over time"><ResponsiveContainer width="100%" height="100%"><LineChart data={trend.data!.points}><CartesianGrid strokeDasharray="3 3" stroke="var(--border)" /><XAxis dataKey="label" tick={{ fontSize: 11 }} /><YAxis allowDecimals={false} tick={{ fontSize: 11 }} /><Tooltip /><Legend />
                {["critical", "high", "medium", "low", "undetermined"].filter((k) => trend.data!.points.some((p) => typeof p[k] === "number")).map((k) => <Line key={k} type="stepAfter" dataKey={k} name={label(k)} dot connectNulls strokeWidth={2} stroke={k === "critical" ? "var(--risk-critical)" : k === "high" ? "var(--risk-high)" : k === "medium" ? "var(--risk-medium)" : k === "low" ? "var(--risk-low)" : "var(--chart-3)"} />)}</LineChart></ResponsiveContainer></div>
              <p className="mt-2 text-xs text-muted-foreground">Built from each scenario’s append-only assessment history{trend.data!.truncated ? " (first 40 scenarios)" : ""}.</p>
            </>)}
        </Panel>
        <Panel title="Legacy classification">
          {legacy.isLoading ? <LoadingBlock className="h-56" /> : legacy.error ? <ErrorState error={legacy.error} onRetry={() => legacy.refetch()} /> : legacyBars.length === 0 || legacyBars.every((b) => b.value === 0) ? <EmptyState title="No classified assets" description="Import an inventory to discover assets; classification follows lifecycle resolution." action={{ label: "Import inventory", href: "/inventory/import" }} /> : (
            <div className="h-56" role="img" aria-label="Assets by legacy classification"><ResponsiveContainer width="100%" height="100%"><BarChart data={legacyBars} layout="vertical" margin={{ left: 24 }}><CartesianGrid strokeDasharray="3 3" stroke="var(--border)" horizontal={false} /><XAxis type="number" allowDecimals={false} tick={{ fontSize: 11 }} /><YAxis type="category" dataKey="name" width={150} tick={{ fontSize: 11 }} /><Tooltip /><Bar dataKey="value" name="Assets" radius={2}>{legacyBars.map((b) => <Cell key={b.state} fill={b.state === "confirmed_legacy" ? "var(--risk-critical)" : b.state === "potential_legacy" ? "var(--risk-high)" : b.state === "not_legacy" ? "var(--risk-ok)" : "var(--chart-3)"} />)}</Bar></BarChart></ResponsiveContainer></div>)}
        </Panel>
        <Panel title="Regulatory requirement assessment status">
          {policy.isLoading ? <LoadingBlock className="h-56" /> : policy.error ? <ErrorState error={policy.error} onRetry={() => policy.refetch()} /> : policyBars.length === 0 ? <EmptyState title="No requirement assessments" description="Open the regulatory workspace to review requirements and attach evidence." action={{ label: "Open regulatory frameworks", href: "/regulatory" }} /> : (
            <div className="h-56" role="img" aria-label="Requirements by assessment status"><ResponsiveContainer width="100%" height="100%"><BarChart data={policyBars} layout="vertical" margin={{ left: 24 }}><CartesianGrid strokeDasharray="3 3" stroke="var(--border)" horizontal={false} /><XAxis type="number" allowDecimals={false} tick={{ fontSize: 11 }} /><YAxis type="category" dataKey="name" width={150} tick={{ fontSize: 11 }} /><Tooltip /><Bar dataKey="value" name="Requirements" fill="var(--chart-1)" radius={2} /></BarChart></ResponsiveContainer></div>)}
        </Panel>
        <Panel title="Reduction target progress">
          {targets.isLoading ? <LoadingBlock className="h-40" /> : targets.error ? <ErrorState error={targets.error} onRetry={() => targets.refetch()} /> : (targets.data?.length ?? 0) === 0 ? <EmptyState title="No reduction targets" description="Define a target or have the optimiser propose achievable ones." action={{ label: "Open reduction targets", href: "/targets" }} /> : (
            <ul className="space-y-3">{targets.data!.map((t) => { const p = num(t, "progress.percent", "percent"); return (
              <li key={t.id} className="text-sm"><div className="mb-1 flex items-center justify-between gap-2"><span className="truncate">{String(t.description)}</span><StatusBadge value={t.status} /></div>
                {p !== undefined ? <Progress value={Math.max(0, Math.min(100, p))} aria-label={`Progress ${p}%`} /> : <p className="text-xs text-muted-foreground">Progress not measured yet · target {fmtNum(t.target_value)} by {fmtDate(t.due_date)}</p>}</li>); })}</ul>)}
        </Panel>
      </div>

      <div className="grid gap-4 lg:grid-cols-3">
        <Panel title="Upcoming support deadlines">
          {deadlines.isLoading ? <LoadingBlock className="h-40" /> : deadlines.error ? <ErrorState error={deadlines.error} onRetry={() => deadlines.refetch()} /> : (deadlines.data?.length ?? 0) === 0 ? <EmptyState title="No upcoming deadlines" description="Deadlines come from resolved lifecycle records. Unknown dates are not listed." /> : (
            <ul className="divide-y text-sm">{deadlines.data!.map((d) => { const date = (d.standard_support_end ?? d.extended_support_end) as string | undefined; const n = daysUntil(date); return (
              <li key={d.id} className="flex items-center justify-between gap-2 py-1.5"><Link className="truncate underline-offset-4 hover:underline" href={`/assets/${(d.asset_id as string) ?? d.id}`}>{String(get(d, "asset_name") ?? "Asset")}</Link><span className="whitespace-nowrap text-xs text-muted-foreground">{fmtDate(date)}{n !== null && ` · ${n < 0 ? `${-n}d ago` : `${n}d`}`}</span></li>); })}</ul>)}
        </Panel>
        <Panel title="Recent inventory changes">
          {scans.isLoading ? <LoadingBlock className="h-40" /> : scans.error ? <ErrorState error={scans.error} onRetry={() => scans.refetch()} /> : (scans.data?.length ?? 0) === 0 ? <EmptyState title="No scans recorded" description="Each import or scan records a snapshot so changes can be diffed." action={{ label: "Import inventory", href: "/inventory/import" }} /> : (
            <ul className="divide-y text-sm">{scans.data!.map((s, i) => <ScanRow key={s.id} scan={s} withDiff={i < 3} />)}</ul>)}
        </Panel>
        <Panel title="Highest-priority recommended actions">
          {actions.isLoading ? <LoadingBlock className="h-40" /> : actions.error ? <ErrorState error={actions.error} onRetry={() => actions.refetch()} /> : (actions.data?.length ?? 0) === 0 ? <EmptyState title="No proposed actions" description="Treatment options are proposed once risks are assessed." action={{ label: "Open treatment plans", href: "/treatments" }} /> : (
            <ul className="divide-y text-sm">{actions.data!.map((a) => <li key={a.id} className="py-1.5"><div className="flex items-center gap-2"><StatusBadge value={a.kind} tone="info" /><span className="truncate">{String(a.description)}</span></div><div className="text-xs text-muted-foreground">Expected risk reduction {fmtNum(a.expected_risk_reduction, 2)} · advisory</div></li>)}</ul>)}
        </Panel>
      </div>
    </>
  );
}
