"use client";

import * as React from "react";
import Link from "next/link";
import { ChevronDown, ChevronRight, ExternalLink, RefreshCw } from "lucide-react";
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
import { asArray, fmtDate, fmtDateTime, label } from "@/lib/format";
import { isUuid } from "@/lib/ids";
import { cn } from "@/lib/utils";

interface Req extends Row { requirement_key?: string; text?: string; obligation_type?: string; status?: string; children?: Req[]; evidence_summary?: { required: number; satisfied: number; missing_or_partial: string[] } }
type Obj = Record<string, unknown>;

function filterTree(nodes: Req[], needle: string, status: string): Req[] {
  const out: Req[] = [];
  for (const n of nodes) {
    const kids = filterTree(n.children ?? [], needle, status);
    const self = (!needle || `${n.requirement_key} ${n.text}`.toLowerCase().includes(needle)) && (!status || (n.status ?? "not_assessed") === status);
    if (self || kids.length) out.push({ ...n, children: kids });
  }
  return out;
}

export default function RegulatoryPage() {
  const { org } = useAuth();
  const frameworks = useOrgQuery<Row[]>(["policy-frameworks"], "/policies/frameworks", { select: (r) => asArray<Row>((r as { items?: unknown })?.items ?? r) });
  const [fw, setFw] = React.useState<string | null>(null);
  const [ver, setVer] = React.useState<string | null>(null);
  const framework = frameworks.data?.find((f) => f.id === fw) ?? frameworks.data?.[0];
  const versions = asArray<Row>(framework?.versions);
  const version = versions.find((v) => v.id === ver) ?? versions.find((v) => v.is_current) ?? versions[0];
  const tree = useOrgQuery<{ version: Row; requirements: Req[]; disclaimer?: string }>(["policy-tree", version?.id], version ? `/policies/versions/${version.id}/requirements` : null);
  const coverage = useOrgQuery<Obj>(["policy-coverage", version?.id], "/policies/coverage", { query: { version_id: version?.id } , enabled: !!version });
  const [sel, setSel] = React.useState<string | null>(null);
  const [q, setQ] = React.useState("");
  const [statusFilter, setStatusFilter] = React.useState("");
  const shown = React.useMemo(() => filterTree(tree.data?.requirements ?? [], q.toLowerCase(), statusFilter), [tree.data, q, statusFilter]);
  const byStatus = (coverage.data?.by_status ?? {}) as Record<string, number>;
  const refresh = useOrgMutation(() => api(`/policies/assessments/refresh`, { method: "POST", query: undefined }), { invalidate: [["policy-tree"], ["policy-coverage"], ["policy-requirement"], ["ov"]], success: "Evidence-collection statuses refreshed from platform activity" });

  return (
    <>
      <PageHeader title="Regulatory frameworks" description="The requirement hierarchy as loaded from the published source, with required and existing evidence. The platform maps evidence and tracks your review; only a person can confirm a requirement, and conformity is never declared automatically."
        actions={hasRole(org?.role, "analyst") && <Button size="sm" variant="outline" onClick={() => refresh.mutate()} disabled={refresh.isPending}><RefreshCw /> Refresh evidence status</Button>} />
      <QueryBoundary query={frameworks} isEmpty={(d) => d.length === 0} empty={<EmptyState title="No policy framework loaded" description="Policy packs are loaded from the backend knowledge directory. None is available on this deployment yet." />}>
        {(fws) => (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-3">
              <Select value={framework?.id ?? ""} onValueChange={(v) => { setFw(v); setVer(null); setSel(null); }}>
                <SelectTrigger size="sm" className="min-w-64" aria-label="Framework"><SelectValue>{(v: string) => String(fws.find((f) => f.id === v)?.name ?? "Framework")}</SelectValue></SelectTrigger>
                <SelectContent>{fws.map((f) => <SelectItem key={f.id} value={f.id}>{String(f.name)}</SelectItem>)}</SelectContent>
              </Select>
              {versions.length > 1 && (
                <Select value={version?.id ?? ""} onValueChange={(v) => { setVer(v); setSel(null); }}>
                  <SelectTrigger size="sm" className="w-44" aria-label="Version"><SelectValue>{(v: string) => `Version ${String(versions.find((x) => x.id === v)?.version ?? "")}`}</SelectValue></SelectTrigger>
                  <SelectContent>{versions.map((v) => <SelectItem key={v.id} value={v.id}>Version {String(v.version)}{v.is_current ? " (current)" : ""}</SelectItem>)}</SelectContent>
                </Select>)}
              <span className="text-xs text-muted-foreground">{[framework?.authority, version?.issued_on ? `issued ${fmtDate(version.issued_on)}` : null].filter(Boolean).join(" · ")}</span>
            </div>
            {coverage.data && <div className="flex flex-wrap items-center gap-3 text-xs"><span className="text-muted-foreground">{String(coverage.data.total_requirements ?? "")} requirements</span>{REQUIREMENT_STATUS.filter((s) => (byStatus[s] ?? 0) > 0).map((s) => <span key={s} className="flex items-center gap-1"><StatusBadge value={s} />{byStatus[s]}</span>)}</div>}
            {tree.data?.disclaimer && <p className="text-xs text-muted-foreground">{tree.data.disclaimer}</p>}
            <div className="grid gap-4 lg:grid-cols-[minmax(0,26rem)_1fr]">
              <div className="space-y-2">
                <Input aria-label="Search requirements" placeholder="Search requirements…" value={q} onChange={(e) => setQ(e.target.value)} />
                <Select value={statusFilter || "__all"} onValueChange={(v) => setStatusFilter(!v || v === "__all" ? "" : v)}>
                  <SelectTrigger size="sm" className="w-full" aria-label="Filter by status"><SelectValue>{(v: string) => (v && v !== "__all" ? label(v) : "All statuses")}</SelectValue></SelectTrigger>
                  <SelectContent><SelectItem value="__all">All statuses</SelectItem>{REQUIREMENT_STATUS.map((s) => <SelectItem key={s} value={s}>{label(s)}</SelectItem>)}</SelectContent>
                </Select>
                <div className="max-h-[70vh] overflow-y-auto rounded-lg border p-1" role="tree" aria-label="Requirement hierarchy">
                  {tree.isLoading ? <LoadingRows /> : tree.error ? <ErrorState error={tree.error} onRetry={() => tree.refetch()} /> : shown.length === 0 ? <EmptyState className="border-0" title="No requirements" description={q || statusFilter ? "No requirement matches the filter." : "This version has no requirements loaded."} /> : shown.map((n) => <TreeItem key={n.id} node={n} depth={0} selected={sel} onSelect={setSel} forceOpen={!!q || !!statusFilter} />)}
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

function TreeItem({ node, depth, selected, onSelect, forceOpen }: { node: Req; depth: number; selected: string | null; onSelect: (id: string) => void; forceOpen: boolean }) {
  const [open, setOpen] = React.useState(depth < 1);
  const kids = node.children ?? [];
  const isOpen = open || forceOpen;
  const ev = node.evidence_summary;
  return (
    <div role="treeitem" aria-expanded={kids.length ? isOpen : undefined} aria-selected={selected === node.id}>
      <div className={cn("flex items-start gap-1 rounded-md px-1 py-1 text-sm hover:bg-muted", selected === node.id && "bg-muted")} style={{ paddingLeft: depth * 14 + 4 }}>
        {kids.length ? <button aria-label={isOpen ? "Collapse" : "Expand"} className="mt-0.5 text-muted-foreground" onClick={() => setOpen(!open)}>{isOpen ? <ChevronDown className="size-4" /> : <ChevronRight className="size-4" />}</button> : <span className="w-4" />}
        <button className="min-w-0 flex-1 text-left" onClick={() => onSelect(node.id)}>
          <span className="font-mono text-xs text-muted-foreground">{node.requirement_key}{ev && ev.required > 0 ? ` · evidence ${ev.satisfied}/${ev.required}` : ""}</span>
          <span className="block truncate">{node.text}</span>
        </button>
        <StatusBadge value={node.status ?? "not_assessed"} className="mt-0.5 shrink-0" />
      </div>
      {isOpen && kids.map((c) => <TreeItem key={c.id} node={c} depth={depth + 1} selected={selected} onSelect={onSelect} forceOpen={forceOpen} />)}
    </div>
  );
}

function RequirementPanel({ id }: { id: string | null }) {
  const { org, me } = useAuth();
  const q = useOrgQuery<Row>(["policy-requirement", id], id ? `/policies/requirements/${id}` : null);
  const [status, setStatus] = React.useState("");
  const [just, setJust] = React.useState("");
  const [owner, setOwner] = React.useState("");
  const [evId, setEvId] = React.useState("");
  const [itemKey, setItemKey] = React.useState("");
  const inv = [["policy-requirement"], ["policy-tree"], ["policy-coverage"], ["ov"]];
  const save = useOrgMutation(
    () => api(`/policies/requirements/${id}/assessments`, { body: { status, justification: just || null, owner_id: owner || null } }),
    { invalidate: inv, success: "Assessment recorded", onSuccess: () => { setJust(""); setStatus(""); } },
  );
  const link = useOrgMutation(() => api(`/policies/requirements/${id}/evidence`, { body: { evidence_id: evId, item_key: itemKey || null } }), { invalidate: inv, success: "Evidence linked", onSuccess: () => { setEvId(""); setItemKey(""); } });
  if (!id) return <EmptyState title="Select a requirement" description="Choose a requirement from the hierarchy to see its source, evidence and review history." />;
  return (
    <QueryBoundary query={q}>
      {(r) => {
        const items = asArray<Row>(r.required_evidence_status);
        const existing = asArray<Row>(r.existing_evidence);
        const missing = asArray<Row>(r.missing_evidence);
        const history = asArray<Row>(r.review_history);
        const next = asArray<string>(r.allowed_next_statuses);
        const url = String(r.authoritative_source ?? "");
        return (
          <div className="space-y-5 rounded-lg border p-4">
            <div>
              <div className="flex flex-wrap items-center gap-2"><span className="font-mono text-xs">{String(r.requirement_key)}</span><StatusBadge value={r.obligation_type} tone="info" /><StatusBadge value={r.status} /></div>
              <p className="mt-2 text-sm">{String(r.text ?? "")}</p>
              {/^https?:\/\//.test(url) ? <a href={url} target="_blank" rel="noreferrer noopener" className="mt-1 inline-flex items-center gap-1 break-all text-xs underline"><ExternalLink className="size-3" /> Authoritative source: {url}</a> : url && <p className="mt-1 text-xs text-muted-foreground">Authoritative source: {url}</p>}
            </div>
            <KeyValues data={r} fields={[{ key: "applicability", kind: "json" }, { key: "assessment_method", label: "Assessment method" }, { key: "responsible_role", label: "Responsible role" }, { key: "deadline", label: "Deadline" }, { key: "review_requirement", label: "Review requirement" }, { key: "associated_controls", label: "Associated controls", kind: "json" }]} />
            <section><h3 className="mb-1 text-sm font-medium">Required evidence</h3>
              {items.length ? <ul className="divide-y rounded-lg border text-sm">{items.map((i) => <li key={String(i.key)} className="space-y-1 p-2"><div className="flex items-start justify-between gap-2"><span>{String(i.description)}</span><StatusBadge value={i.state} tone={i.state === "satisfied" ? "ok" : i.state === "partial" ? "medium" : "high"} /></div><div className="font-mono text-xs text-muted-foreground">{String(i.key)}{i.source ? ` · ${String(i.source)}` : ""}</div>
                {Object.keys((i.platform_facts ?? {}) as Obj).length > 0 && <pre className="overflow-auto rounded bg-muted p-1.5 text-xs">{JSON.stringify(i.platform_facts, null, 2)}</pre>}</li>)}</ul> : <p className="text-sm text-muted-foreground">No required evidence is specified for this requirement.</p>}</section>
            <section><h3 className="mb-1 text-sm font-medium">Existing evidence</h3>{existing.length ? <ul className="space-y-1 text-sm">{existing.map((e) => <li key={String(e.id)} className="flex flex-wrap items-center gap-2"><Link className="underline" href={`/evidence?id=${e.id}`}>{String(e.source_identifier ?? e.id)}</Link><StatusBadge value={e.verification_status} /><span className="text-xs text-muted-foreground">{String(e.relation)}</span></li>)}</ul> : <p className="text-sm text-muted-foreground">No evidence is linked to this requirement yet.</p>}</section>
            {missing.length > 0 && <section><h3 className="mb-1 text-sm font-medium">Missing evidence</h3><ul className="list-disc pl-5 text-sm">{missing.map((m) => <li key={String(m.key)}>{String(m.description ?? m.key)} <span className="text-xs text-muted-foreground">({label(m.state)})</span></li>)}</ul></section>}
            <section><h3 className="mb-1 text-sm font-medium">Review history</h3>
              {history.length ? <ol className="space-y-2 border-l pl-3">{history.map((h) => <li key={String(h.id)} className="text-sm"><div className="flex items-center gap-2"><StatusBadge value={h.status} />{h.is_current ? <span className="text-xs text-muted-foreground">current</span> : null}<span className="text-xs text-muted-foreground">{fmtDateTime(h.created_at)}</span></div>{h.justification ? <p className="mt-0.5 text-muted-foreground">{String(h.justification)}</p> : null}</li>)}</ol> : <p className="text-sm text-muted-foreground">No assessments recorded. Status is “not assessed”.</p>}
            </section>
            {hasRole(org?.role, "analyst") && (
              <>
                <form className="space-y-2 rounded-lg bg-muted/40 p-3" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
                  <h3 className="text-sm font-medium">Record assessment</h3>
                  <p className="text-xs text-muted-foreground">Appends a status; history is kept. Organisation-confirmed and not-applicable need the approver role and a justification.</p>
                  <Select value={status} onValueChange={(v) => setStatus(v ?? "")}>
                    <SelectTrigger size="sm" className="w-full" aria-label="New status"><SelectValue placeholder="Select status">{(v: string) => (v ? label(v) : "Select status")}</SelectValue></SelectTrigger>
                    <SelectContent>{(next.length ? next : REQUIREMENT_STATUS).map((s) => <SelectItem key={s} value={s}>{label(s)}</SelectItem>)}</SelectContent>
                  </Select>
                  <Label htmlFor="rq-owner" className="text-xs">Responsible owner (user ID, optional)</Label>
                  <div className="flex gap-2"><Input id="rq-owner" value={owner} onChange={(e) => setOwner(e.target.value)} aria-invalid={!!owner && !isUuid(owner)} />{me && <Button type="button" size="sm" variant="outline" onClick={() => setOwner(me.id)}>Me</Button>}</div>
                  <Label htmlFor="rq-just" className="text-xs">Justification</Label><Textarea id="rq-just" rows={2} value={just} onChange={(e) => setJust(e.target.value)} />
                  <Button size="sm" type="submit" disabled={!status || (!!owner && !isUuid(owner)) || save.isPending}>Record</Button>
                </form>
                <form className="space-y-2 rounded-lg bg-muted/40 p-3" onSubmit={(e) => { e.preventDefault(); link.mutate(); }}>
                  <h3 className="text-sm font-medium">Link existing evidence</h3>
                  <Label htmlFor="rq-ev" className="text-xs">Evidence ID</Label><Input id="rq-ev" value={evId} onChange={(e) => setEvId(e.target.value)} placeholder="Copy from the evidence explorer" aria-invalid={!!evId && !isUuid(evId)} />
                  {items.length > 0 && <><Label htmlFor="rq-key" className="text-xs">Satisfies required item (optional)</Label>
                    <Select value={itemKey || "__none"} onValueChange={(v) => setItemKey(!v || v === "__none" ? "" : v)}><SelectTrigger id="rq-key" size="sm" className="w-full"><SelectValue>{(v: string) => (v && v !== "__none" ? v : "General support")}</SelectValue></SelectTrigger><SelectContent><SelectItem value="__none">General support</SelectItem>{items.map((i) => <SelectItem key={String(i.key)} value={String(i.key)}>{String(i.key)}</SelectItem>)}</SelectContent></Select></>}
                  <div className="flex gap-2"><Button size="sm" type="submit" disabled={!isUuid(evId) || link.isPending}>Link evidence</Button><Button size="sm" type="button" variant="ghost" render={<Link href="/evidence" />}>Open evidence explorer</Button></div>
                </form>
              </>
            )}
            {r.disclaimer ? <p className="text-xs text-muted-foreground">{String(r.disclaimer)}</p> : null}
          </div>
        );
      }}
    </QueryBoundary>
  );
}
