"use client";

import * as React from "react";
import Link from "next/link";
import { ChevronDown, ChevronRight, ExternalLink } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { PageHeader } from "@/components/app/page-header";
import { EmptyState, ErrorState, LoadingRows, QueryBoundary } from "@/components/app/states";
import { StatusBadge } from "@/components/app/badges";
import { KeyValues } from "@/components/app/key-values";
import { api, hasRole, type Row } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useOrgMutation, useOrgQuery } from "@/lib/hooks";
import { REQUIREMENT_STATUS } from "@/lib/enums";
import { asArray, fmtDate, fmtDateTime, label, str } from "@/lib/format";
import { cn } from "@/lib/utils";

interface Req extends Row { parent_id?: string | null; requirement_key?: string; text?: string; obligation_type?: string; status?: string; current_assessment?: { status?: string } }
interface TreeNode { req: Req; children: TreeNode[] }

function buildTree(rows: Req[]): TreeNode[] {
  const map = new Map<string, TreeNode>(rows.map((r) => [r.id, { req: r, children: [] }]));
  const roots: TreeNode[] = [];
  for (const n of map.values()) {
    const parent = n.req.parent_id ? map.get(n.req.parent_id) : undefined;
    (parent ? parent.children : roots).push(n);
  }
  const sort = (l: TreeNode[]) => { l.sort((a, b) => String(a.req.requirement_key).localeCompare(String(b.req.requirement_key), undefined, { numeric: true })); l.forEach((c) => sort(c.children)); };
  sort(roots);
  return roots;
}
const statusOf = (r: Req) => String(r.status ?? r.current_assessment?.status ?? "not_assessed");

export default function RegulatoryPage() {
  const frameworks = useOrgQuery<Row[]>(["policy-frameworks"], "/policies/frameworks", { select: (r) => asArray<Row>((r as { items?: unknown })?.items ?? r) });
  const [fw, setFw] = React.useState<string | null>(null);
  const framework = fw ?? frameworks.data?.[0]?.id ?? null;
  const reqs = useOrgQuery<Req[]>(["policy-requirements", framework], framework ? "/policies/requirements" : null, { query: { framework_id: framework ?? undefined, page_size: 500 }, select: (r) => asArray<Req>((r as { items?: unknown })?.items ?? r) });
  const coverage = useOrgQuery<Record<string, unknown>>(["policy-coverage", framework], "/policies/coverage", { query: { framework_id: framework ?? undefined } });
  const [sel, setSel] = React.useState<string | null>(null);
  const [q, setQ] = React.useState("");
  const [statusFilter, setStatusFilter] = React.useState("");

  const tree = React.useMemo(() => {
    let rows = reqs.data ?? [];
    if (q || statusFilter) {
      const needle = q.toLowerCase();
      const keep = new Set<string>();
      const byId = new Map(rows.map((r) => [r.id, r]));
      for (const r of rows) {
        if ((!needle || `${r.requirement_key} ${r.text}`.toLowerCase().includes(needle)) && (!statusFilter || statusOf(r) === statusFilter)) {
          let cur: Req | undefined = r;
          while (cur && !keep.has(cur.id)) { keep.add(cur.id); cur = cur.parent_id ? byId.get(cur.parent_id) : undefined; }
        }
      }
      rows = rows.filter((r) => keep.has(r.id));
    }
    return buildTree(rows);
  }, [reqs.data, q, statusFilter]);

  const counts = (coverage.data?.by_status ?? coverage.data) as Record<string, unknown> | undefined;

  return (
    <>
      <PageHeader title="Regulatory frameworks" description="The requirement hierarchy as published, with required and existing evidence. Only a person can confirm a requirement; the platform maps evidence but does not declare compliance." />
      <QueryBoundary query={frameworks} isEmpty={(d) => d.length === 0} empty={<EmptyState title="No policy framework loaded" description="Policy packs are loaded from the knowledge directory by the backend. No framework is available on this deployment yet." />}>
        {(fws) => (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-3">
              <Select value={framework ?? ""} onValueChange={(v) => { setFw(v); setSel(null); }}>
                <SelectTrigger size="sm" className="min-w-64" aria-label="Framework"><SelectValue>{(v: string) => String(fws.find((f) => f.id === v)?.name ?? "Framework")}</SelectValue></SelectTrigger>
                <SelectContent>{fws.map((f) => <SelectItem key={f.id} value={f.id}>{String(f.name)}</SelectItem>)}</SelectContent>
              </Select>
              {counts && <div className="flex flex-wrap gap-2 text-xs">{REQUIREMENT_STATUS.filter((s) => typeof counts[s] === "number").map((s) => <span key={s} className="flex items-center gap-1"><StatusBadge value={s} />{String(counts[s])}</span>)}</div>}
            </div>
            <div className="grid gap-4 lg:grid-cols-[minmax(0,26rem)_1fr]">
              <div className="space-y-2">
                <Input aria-label="Search requirements" placeholder="Search requirements…" value={q} onChange={(e) => setQ(e.target.value)} />
                <Select value={statusFilter} onValueChange={(v) => setStatusFilter(!v || v === "__all" ? "" : v)}>
                  <SelectTrigger size="sm" className="w-full" aria-label="Filter by status"><SelectValue placeholder="All statuses">{(v: string) => (v && v !== "__all" ? label(v) : "All statuses")}</SelectValue></SelectTrigger>
                  <SelectContent><SelectItem value="__all">All statuses</SelectItem>{REQUIREMENT_STATUS.map((s) => <SelectItem key={s} value={s}>{label(s)}</SelectItem>)}</SelectContent>
                </Select>
                <div className="max-h-[70vh] overflow-y-auto rounded-lg border p-1" role="tree" aria-label="Requirement hierarchy">
                  {reqs.isLoading ? <LoadingRows /> : reqs.error ? <ErrorState error={reqs.error} onRetry={() => reqs.refetch()} /> : tree.length === 0 ? <EmptyState className="border-0" title="No requirements" description={q || statusFilter ? "No requirement matches the filter." : "This framework has no requirements loaded."} /> : tree.map((n) => <TreeItem key={n.req.id} node={n} depth={0} selected={sel} onSelect={setSel} forceOpen={!!q || !!statusFilter} />)}
                </div>
              </div>
              <RequirementPanel id={sel} />
            </div>
          </div>
        )}
      </QueryBoundary>
    </>
  );
}

function TreeItem({ node, depth, selected, onSelect, forceOpen }: { node: TreeNode; depth: number; selected: string | null; onSelect: (id: string) => void; forceOpen: boolean }) {
  const [open, setOpen] = React.useState(depth < 1);
  const isOpen = open || forceOpen;
  const r = node.req;
  return (
    <div role="treeitem" aria-expanded={node.children.length ? isOpen : undefined} aria-selected={selected === r.id}>
      <div className={cn("flex items-start gap-1 rounded-md px-1 py-1 text-sm hover:bg-muted", selected === r.id && "bg-muted")} style={{ paddingLeft: depth * 14 + 4 }}>
        {node.children.length ? <button aria-label={isOpen ? "Collapse" : "Expand"} className="mt-0.5 text-muted-foreground" onClick={() => setOpen(!open)}>{isOpen ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}</button> : <span className="w-4" />}
        <button className="min-w-0 flex-1 text-left" onClick={() => onSelect(r.id)}>
          <span className="font-mono text-xs text-muted-foreground">{r.requirement_key}</span>
          <span className="block truncate">{r.text}</span>
        </button>
        <StatusBadge value={statusOf(r)} className="mt-0.5 shrink-0" />
      </div>
      {isOpen && node.children.map((c) => <TreeItem key={c.req.id} node={c} depth={depth + 1} selected={selected} onSelect={onSelect} forceOpen={forceOpen} />)}
    </div>
  );
}

function RequirementPanel({ id }: { id: string | null }) {
  const { org } = useAuth();
  const q = useOrgQuery<Req>(["policy-requirement", id], id ? `/policies/requirements/${id}` : null);
  const [status, setStatus] = React.useState("");
  const [just, setJust] = React.useState("");
  const [owner, setOwner] = React.useState("");
  const save = useOrgMutation(
    () => api(`/policies/requirements/${id}/assessments`, { body: { status, justification: just, owner: owner || null } }),
    { invalidate: [["policy-requirement"], ["policy-requirements"], ["policy-coverage"]], success: "Assessment recorded", onSuccess: () => { setJust(""); setStatus(""); } },
  );
  if (!id) return <EmptyState title="Select a requirement" description="Choose a requirement from the hierarchy to see its source, evidence and review history." />;
  return (
    <QueryBoundary query={q}>
      {(r) => {
        const required = asArray<unknown>(r.required_evidence).map((e) => (typeof e === "string" ? e : JSON.stringify(e)));
        const existing = asArray<Row>(r.existing_evidence ?? r.evidence);
        const missing = asArray<unknown>(r.missing_evidence).map(String);
        const history = asArray<Row>(r.history ?? r.assessments);
        const url = String(r.authoritative_source ?? "");
        return (
          <div className="space-y-5 rounded-lg border p-4">
            <div>
              <div className="flex flex-wrap items-center gap-2"><span className="font-mono text-xs">{r.requirement_key}</span><StatusBadge value={r.obligation_type} tone="info" /><StatusBadge value={statusOf(r)} /></div>
              <p className="mt-2 text-sm">{r.text}</p>
              {/^https?:\/\//.test(url) ? <a href={url} target="_blank" rel="noreferrer noopener" className="mt-1 inline-flex items-center gap-1 break-all text-xs underline"><ExternalLink className="size-3" /> {url}</a> : url && <p className="mt-1 text-xs text-muted-foreground">Source: {url}</p>}
            </div>
            <KeyValues data={r} fields={[{ key: "applicability", kind: "json" }, { key: "assessment_method", label: "Assessment method" }, { key: "responsible_role", label: "Responsible role" }, { key: "deadline", label: "Deadline" }, { key: "review_requirement", label: "Review requirement" }, { key: "associated_controls", label: "Associated controls", kind: "json" }]} />
            <section><h3 className="mb-1 text-sm font-medium">Required evidence</h3>{required.length ? <ul className="list-disc pl-5 text-sm">{required.map((e, i) => <li key={i}>{e}</li>)}</ul> : <p className="text-sm text-muted-foreground">None specified.</p>}</section>
            <section><h3 className="mb-1 text-sm font-medium">Existing evidence</h3>{existing.length ? <ul className="space-y-1 text-sm">{existing.map((e) => <li key={e.id}><Link className="underline" href={`/evidence?id=${e.id}`}>{str(e.title ?? e.kind ?? e.id)}</Link> <span className="text-xs text-muted-foreground">{str(e.source_type)}</span></li>)}</ul> : <p className="text-sm text-muted-foreground">No evidence is linked to this requirement. <Link href="/evidence" className="underline">Upload or link evidence</Link>.</p>}</section>
            {missing.length > 0 && <section><h3 className="mb-1 text-sm font-medium">Missing evidence</h3><ul className="list-disc pl-5 text-sm">{missing.map((e, i) => <li key={i}>{e}</li>)}</ul></section>}
            <section><h3 className="mb-1 text-sm font-medium">Review history</h3>
              {history.length ? <ol className="space-y-2 border-l pl-3">{history.map((h) => <li key={h.id} className="text-sm"><div className="flex items-center gap-2"><StatusBadge value={h.status} /><span className="text-xs text-muted-foreground">{fmtDateTime(h.created_at)}</span></div>{h.justification ? <p className="mt-0.5 text-muted-foreground">{String(h.justification)}</p> : null}</li>)}</ol> : <p className="text-sm text-muted-foreground">No assessments recorded. Status is “not assessed”.</p>}
            </section>
            {hasRole(org?.role, "analyst") && (
              <form className="space-y-2 rounded-lg bg-muted/40 p-3" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
                <h3 className="text-sm font-medium">Record assessment</h3>
                <p className="text-xs text-muted-foreground">Appends a new status; earlier history is kept. Confirming organisational compliance needs the approver role.</p>
                <Select value={status} onValueChange={(v) => setStatus(v ?? "")}>
                  <SelectTrigger size="sm" className="w-full" aria-label="New status"><SelectValue placeholder="Select status">{(v: string) => (v ? label(v) : "Select status")}</SelectValue></SelectTrigger>
                  <SelectContent>{REQUIREMENT_STATUS.filter((s) => s !== "org_confirmed" || hasRole(org?.role, "approver")).map((s) => <SelectItem key={s} value={s}>{label(s)}</SelectItem>)}</SelectContent>
                </Select>
                <Label htmlFor="rq-owner" className="text-xs">Responsible owner (email or id)</Label><Input id="rq-owner" value={owner} onChange={(e) => setOwner(e.target.value)} />
                <Label htmlFor="rq-just" className="text-xs">Justification *</Label><Textarea id="rq-just" rows={2} value={just} onChange={(e) => setJust(e.target.value)} />
                <Button size="sm" type="submit" disabled={!status || !just.trim() || save.isPending}>Record</Button>
              </form>
            )}
            {r.deadline ? <p className="text-xs text-muted-foreground">Deadline {fmtDate(r.deadline)}</p> : null}
          </div>
        );
      }}
    </QueryBoundary>
  );
}
