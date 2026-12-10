"use client";

import * as React from "react";
import Link from "next/link";
import {
  Background, Controls, ReactFlow, ReactFlowProvider, MarkerType, Position, type Edge, type Node,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { ChevronsDownUp, ChevronsUpDown, Filter, Link2, Network, Plus, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { Switch } from "@/components/ui/switch";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { EmptyState, ErrorState, LoadingBlock } from "@/components/app/states";
import { StatusBadge } from "@/components/app/badges";
import { api, hasRole } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useOrgMutation, useOrgQuery } from "@/lib/hooks";
import { REL_TYPES } from "@/lib/enums";
import { asArray, label } from "@/lib/format";
import { cn } from "@/lib/utils";

interface GNode { id: string; type?: string; label?: string; data?: Record<string, unknown> }
interface GEdge { id: string; source: string; target: string; rel_type?: string; provenance?: string; review_status?: string; evidence_ids?: string[]; data?: Record<string, unknown> }
interface GraphPayload { nodes?: GNode[]; edges?: GEdge[]; affected_systems?: string[]; affected_business_processes?: string[]; affected_capabilities?: string[] }

type View = "full" | "neighbours" | "upstream" | "downstream" | "impact";
const VIEW_LABEL: Record<View, string> = {
  full: "Whole estate",
  neighbours: "Direct neighbours",
  upstream: "Dependencies (relies on)",
  downstream: "Dependents (blast radius)",
  impact: "Impact (systems, processes, capabilities)",
};

const TYPE_STYLE: Record<string, string> = {
  vulnerability: "border-risk-critical/60 bg-risk-critical/10",
  business_process: "border-risk-info/60 bg-risk-info/10",
  business_capability: "border-risk-info/60 bg-risk-info/10",
  security_control: "border-risk-ok/60 bg-risk-ok/10",
  remediation_project: "border-risk-medium/60 bg-risk-medium/10",
  owner: "border-border bg-muted",
};

/** Longest-path layering (cycle-safe) so dependencies flow left→right. */
function layout(nodes: GNode[], edges: GEdge[]): Map<string, { x: number; y: number }> {
  const ids = new Set(nodes.map((n) => n.id));
  const level = new Map<string, number>(nodes.map((n) => [n.id, 0]));
  for (let i = 0; i < Math.min(nodes.length, 40); i++) {
    let changed = false;
    for (const e of edges) {
      if (!ids.has(e.source) || !ids.has(e.target)) continue;
      const l = (level.get(e.source) ?? 0) + 1;
      if (l > (level.get(e.target) ?? 0) && l <= nodes.length) { level.set(e.target, l); changed = true; }
    }
    if (!changed) break;
  }
  const byLevel = new Map<number, string[]>();
  for (const n of [...nodes].sort((a, b) => String(a.label).localeCompare(String(b.label)))) {
    const l = level.get(n.id) ?? 0;
    byLevel.set(l, [...(byLevel.get(l) ?? []), n.id]);
  }
  const pos = new Map<string, { x: number; y: number }>();
  for (const [l, list] of byLevel) list.forEach((id, i) => pos.set(id, { x: l * 280, y: i * 84 }));
  return pos;
}

function Explorer({ initialNode }: { initialNode: string | null }) {
  const { org } = useAuth();
  const [focus, setFocus] = React.useState<string | null>(initialNode);
  const [view, setView] = React.useState<View>(initialNode ? "neighbours" : "full");
  const [selected, setSelected] = React.useState<string | null>(initialNode);
  const [selectedEdge, setSelectedEdge] = React.useState<string | null>(null);
  const [relFilter, setRelFilter] = React.useState<Set<string>>(new Set());
  const [includeInferred, setIncludeInferred] = React.useState(true);
  const [collapsed, setCollapsed] = React.useState<Set<string>>(new Set());
  const [extra, setExtra] = React.useState<GraphPayload[]>([]);
  const [search, setSearch] = React.useState("");
  const [relOpen, setRelOpen] = React.useState(false);

  const path = focus && view !== "full" ? `/graph/nodes/${focus}/${view}` : "/graph";
  const q = useOrgQuery<GraphPayload>(["graph", path, includeInferred], path, { query: focus && view !== "full" ? { include_inferred: includeInferred } : undefined });
  const impact = useOrgQuery<GraphPayload>(["graph", "impact", selected], selected ? `/graph/nodes/${selected}/blast-radius` : null);

  // Merge expansions onto the base payload (union by id).
  const merged = React.useMemo(() => {
    const nodes = new Map<string, GNode>();
    const edges = new Map<string, GEdge>();
    for (const p of [q.data, ...extra]) {
      for (const n of p?.nodes ?? []) nodes.set(n.id, n);
      for (const e of p?.edges ?? []) edges.set(e.id, e);
    }
    return { nodes: [...nodes.values()], edges: [...edges.values()] };
  }, [q.data, extra]);

  const relTypesPresent = React.useMemo(() => [...new Set(merged.edges.map((e) => e.rel_type ?? "").filter(Boolean))].sort(), [merged.edges]);

  const visible = React.useMemo(() => {
    const edges = merged.edges.filter((e) => (relFilter.size === 0 || relFilter.has(String(e.rel_type))) && (includeInferred || e.provenance !== "inferred") && e.review_status !== "rejected");
    // Reachability from roots, not crossing collapsed nodes.
    const out = new Map<string, string[]>();
    const hasIn = new Set<string>();
    for (const e of edges) { out.set(e.source, [...(out.get(e.source) ?? []), e.target]); hasIn.add(e.target); }
    const roots = merged.nodes.filter((n) => !hasIn.has(n.id)).map((n) => n.id);
    const seeds = new Set<string>([...roots, ...(focus ? [focus] : [])]);
    const reached = new Set<string>();
    const stack = [...seeds];
    while (stack.length) {
      const id = stack.pop()!;
      if (reached.has(id)) continue;
      reached.add(id);
      if (collapsed.has(id)) continue;
      for (const t of out.get(id) ?? []) stack.push(t);
    }
    const nodes = merged.nodes.filter((n) => reached.has(n.id) || roots.length === 0);
    const set = new Set(nodes.map((n) => n.id));
    return { nodes, edges: edges.filter((e) => set.has(e.source) && set.has(e.target)), out };
  }, [merged, relFilter, includeInferred, collapsed, focus]);

  const highlight = React.useMemo(() => new Set(asArray<GNode>(impact.data?.nodes).map((n) => n.id)), [impact.data]);

  const flow = React.useMemo(() => {
    const pos = layout(visible.nodes, visible.edges);
    const nodes: Node[] = visible.nodes.map((n) => ({
      id: n.id,
      sourcePosition: Position.Right,
      targetPosition: Position.Left,
      position: pos.get(n.id) ?? { x: 0, y: 0 },
      data: { label: (<div className="px-1 text-left"><div className="truncate text-[11px] uppercase tracking-wide text-muted-foreground">{label(n.type)}{collapsed.has(n.id) ? " · collapsed" : ""}</div><div className="truncate text-xs font-medium">{n.label ?? n.id.slice(0, 8)}</div></div>) },
      className: cn("!w-[210px] !rounded-md !border !text-foreground !bg-card", TYPE_STYLE[n.type ?? ""], n.id === selected && "!ring-2 !ring-ring", selected && highlight.size > 0 && !highlight.has(n.id) && "!opacity-40"),
      selected: n.id === selected,
    }));
    const edges: Edge[] = visible.edges.map((e) => ({
      id: e.id, source: e.source, target: e.target, type: "smoothstep",
      label: label(e.rel_type),
      animated: e.provenance === "inferred",
      style: { strokeDasharray: e.provenance === "inferred" ? "5 4" : undefined, strokeWidth: e.id === selectedEdge ? 2.5 : 1.25, opacity: selected && highlight.size > 0 && !(highlight.has(e.source) && highlight.has(e.target)) ? 0.25 : 1 },
      labelStyle: { fontSize: 10 },
      markerEnd: { type: MarkerType.ArrowClosed },
    }));
    return { nodes, edges };
  }, [visible, collapsed, selected, selectedEdge, highlight]);

  const node = merged.nodes.find((n) => n.id === selected);
  const edge = merged.edges.find((e) => e.id === selectedEdge);
  const nameOf = (id: string) => merged.nodes.find((n) => n.id === id)?.label ?? id.slice(0, 8);
  const matches = search.length > 1 ? merged.nodes.filter((n) => String(n.label).toLowerCase().includes(search.toLowerCase())).slice(0, 8) : [];

  const expand = useOrgMutation(
    (id: string) => api<GraphPayload>(`/graph/nodes/${id}/neighbours`, { query: { include_inferred: includeInferred } }),
    { onSuccess: (p) => setExtra((x) => [...x, p]) },
  );

  const focusOn = (id: string, v: View = "neighbours") => { setExtra([]); setCollapsed(new Set()); setFocus(id); setView(v); setSelected(id); setSelectedEdge(null); };
  const resetAll = () => { setExtra([]); setCollapsed(new Set()); setFocus(null); setView("full"); };

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_20rem]">
      <div className="min-w-0 space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <Select value={view} onValueChange={(v) => { if (!v) return; const nv = v as View; if (nv === "full") resetAll(); else if (selected || focus) { setExtra([]); setFocus(focus ?? selected); setView(nv); } }}>
            <SelectTrigger size="sm" aria-label="Graph view" className="min-w-52"><SelectValue>{(v: View) => VIEW_LABEL[v] ?? v}</SelectValue></SelectTrigger>
            <SelectContent>{(Object.keys(VIEW_LABEL) as View[]).map((v) => <SelectItem key={v} value={v} disabled={v !== "full" && !focus && !selected}>{VIEW_LABEL[v]}</SelectItem>)}</SelectContent>
          </Select>
          <Popover>
            <PopoverTrigger render={<Button variant="outline" size="sm" />}><Filter /> Relationships{relFilter.size ? ` (${relFilter.size})` : ""}</PopoverTrigger>
            <PopoverContent className="w-64 space-y-1">
              {(relTypesPresent.length ? relTypesPresent : REL_TYPES).map((t) => (
                <label key={t} className="flex items-center gap-2 text-sm"><Checkbox checked={relFilter.has(t)} onCheckedChange={(c) => setRelFilter((s) => { const n = new Set(s); if (c) n.add(t); else n.delete(t); return n; })} /> {label(t)}</label>
              ))}
              <Button size="xs" variant="ghost" onClick={() => setRelFilter(new Set())}>Show all types</Button>
            </PopoverContent>
          </Popover>
          <label className="flex items-center gap-2 text-sm"><Switch checked={includeInferred} onCheckedChange={setIncludeInferred} /> Inferred</label>
          {hasRole(org?.role, "analyst") && <Button variant="outline" size="sm" onClick={() => setRelOpen(true)}><Plus /> Relationship</Button>}
          <div className="relative ml-auto w-48">
            <Search className="pointer-events-none absolute left-2.5 top-2 size-4 text-muted-foreground" aria-hidden />
            <Input aria-label="Find node" className="pl-8" placeholder="Find node…" value={search} onChange={(e) => setSearch(e.target.value)} />
            {matches.length > 0 && (
              <ul className="absolute z-20 mt-1 w-full rounded-md border bg-popover p-1 shadow-md">
                {matches.map((m) => <li key={m.id}><button className="w-full truncate rounded px-2 py-1 text-left text-sm hover:bg-muted" onClick={() => { focusOn(m.id); setSearch(""); }}>{m.label} <span className="text-xs text-muted-foreground">{label(m.type)}</span></button></li>)}
              </ul>
            )}
          </div>
        </div>

        <div className="h-[34rem] overflow-hidden rounded-lg border" aria-label="Dependency graph canvas">
          {q.isLoading ? <LoadingBlock className="h-full" /> : q.error ? <div className="p-4"><ErrorState error={q.error} onRetry={() => q.refetch()} /></div> : flow.nodes.length === 0 ? (
            <EmptyState className="h-full border-0" icon={Network} title="No dependency graph yet" description="The graph is built from discovered assets, components, findings and relationships. Import an inventory or SBOM, or add relationships manually." action={{ label: "Import inventory", href: "/inventory/import" }} />
          ) : (
            <ReactFlow
              nodes={flow.nodes} edges={flow.edges} fitView minZoom={0.1}
              onNodeClick={(_, n) => { setSelected(n.id); setSelectedEdge(null); }}
              onEdgeClick={(_, e) => { setSelectedEdge(e.id); }}
              onPaneClick={() => { setSelected(null); setSelectedEdge(null); }}
              nodesDraggable nodesConnectable={false} proOptions={{ hideAttribution: true }}
            >
              <Background gap={20} /><Controls showInteractive={false} />
            </ReactFlow>
          )}
        </div>
        <p className="text-xs text-muted-foreground">{visible.nodes.length} nodes · {visible.edges.length} relationships shown. Dashed animated edges are inferred, not confirmed. Solid vulnerability and business nodes are tinted.</p>
      </div>

      <aside className="space-y-3 text-sm" aria-label="Selection details">
        {!node && !edge && <EmptyState title="Select a node or relationship" description="Click a node to see its impact, or an edge to inspect the evidence behind the relationship." />}
        {node && (
          <div className="space-y-3 rounded-lg border p-3">
            <div><div className="text-xs text-muted-foreground">{label(node.type)}</div><div className="font-medium break-words">{node.label}</div></div>
            {node.data?.criticality != null && <div className="flex items-center gap-2 text-xs">Criticality <StatusBadge value={node.data.criticality} /></div>}
            {node.data?.exposure != null && <div className="flex items-center gap-2 text-xs">Exposure <StatusBadge value={node.data.exposure} /></div>}
            <div className="flex flex-wrap gap-2">
              <Button size="xs" variant="outline" onClick={() => focusOn(node.id, "neighbours")}><Link2 /> Focus</Button>
              <Button size="xs" variant="outline" onClick={() => expand.mutate(node.id)} disabled={expand.isPending}><ChevronsUpDown /> Expand</Button>
              <Button size="xs" variant="outline" onClick={() => setCollapsed((s) => { const n = new Set(s); if (n.has(node.id)) n.delete(node.id); else n.add(node.id); return n; })}><ChevronsDownUp /> {collapsed.has(node.id) ? "Uncollapse" : "Collapse"}</Button>
              {node.data?.asset_type != null && <Button size="xs" variant="outline" render={<Link href={`/assets/${node.id}`} />}>Open asset</Button>}
            </div>
            <div className="flex flex-wrap gap-1">
              {(["upstream", "downstream", "impact"] as View[]).map((v) => <Button key={v} size="xs" variant={view === v && focus === node.id ? "default" : "ghost"} onClick={() => focusOn(node.id, v)}>{VIEW_LABEL[v].split(" (")[0]}</Button>)}
            </div>
            <div>
              <h3 className="mb-1 text-xs font-medium text-muted-foreground">{node.type === "vulnerability" ? "Systems affected by this vulnerability" : "Blast radius if this fails or is compromised"}</h3>
              {impact.isLoading ? <LoadingBlock className="h-10" /> : impact.error ? <ErrorState error={impact.error} /> : (
                <div className="space-y-2">
                  <ImpactList title="Systems" ids={asArray<string>(impact.data?.affected_systems)} nameOf={(id) => impact.data?.nodes?.find((n) => n.id === id)?.label ?? id.slice(0, 8)} />
                  <ImpactList title="Business processes" ids={asArray<string>(impact.data?.affected_business_processes)} nameOf={(id) => impact.data?.nodes?.find((n) => n.id === id)?.label ?? id.slice(0, 8)} />
                  <ImpactList title="Business capabilities" ids={asArray<string>(impact.data?.affected_capabilities)} nameOf={(id) => impact.data?.nodes?.find((n) => n.id === id)?.label ?? id.slice(0, 8)} />
                  {asArray(impact.data?.nodes).length <= 1 && <p className="text-xs text-muted-foreground">No dependents recorded. Unknown dependencies are not shown — add relationships to improve coverage.</p>}
                </div>
              )}
            </div>
            <EvidenceIds ids={asArray<string>(node.data?.evidence_ids)} />
          </div>
        )}
        {edge && <EdgePanel edge={edge} nameOf={nameOf} canReview={hasRole(org?.role, "analyst")} />}
      </aside>

      <RelationshipDialog open={relOpen} onOpenChange={setRelOpen} nodes={merged.nodes} defaultSource={selected} />
    </div>
  );
}

function ImpactList({ title, ids, nameOf }: { title: string; ids: string[]; nameOf: (id: string) => string }) {
  if (!ids.length) return null;
  return <div><div className="text-xs text-muted-foreground">{title} ({ids.length})</div><ul className="list-disc pl-5 text-sm">{ids.slice(0, 12).map((i) => <li key={i} className="break-words">{nameOf(i)}</li>)}{ids.length > 12 && <li className="text-muted-foreground">+{ids.length - 12} more</li>}</ul></div>;
}

function EvidenceIds({ ids }: { ids: string[] }) {
  return (
    <div>
      <h3 className="mb-1 text-xs font-medium text-muted-foreground">Evidence ({ids.length})</h3>
      {ids.length === 0 ? <p className="text-xs text-muted-foreground">No evidence attached.</p> : (
        <div className="flex flex-wrap gap-1">{ids.map((e) => <Link key={e} href={`/evidence?id=${e}`} className="rounded border px-1.5 py-0.5 font-mono text-xs hover:bg-muted">{e.slice(0, 8)}</Link>)}</div>
      )}
    </div>
  );
}

function EdgePanel({ edge, nameOf, canReview }: { edge: GEdge; nameOf: (id: string) => string; canReview: boolean }) {
  const [decision, setDecision] = React.useState<"confirmed" | "rejected" | null>(null);
  const [justification, setJustification] = React.useState("");
  const explicit = !edge.id.includes(":"); // derived edges use `REL:src:tgt` keys and are not reviewable rows
  const m = useOrgMutation(
    () => api(`/relationships/${edge.id}/review`, { method: "POST", body: { decision, justification } }),
    { invalidate: [["graph"], ["relationships"]], success: "Relationship review recorded", onSuccess: () => { setDecision(null); setJustification(""); } },
  );
  return (
    <div className="space-y-3 rounded-lg border p-3">
      <div><div className="text-xs text-muted-foreground">Relationship</div><div className="font-medium">{nameOf(edge.source)} <span className="text-muted-foreground">{label(edge.rel_type)}</span> {nameOf(edge.target)}</div></div>
      <div className="flex gap-2"><StatusBadge value={edge.provenance} /><StatusBadge value={edge.review_status ?? "unreviewed"} /></div>
      <EvidenceIds ids={asArray<string>(edge.evidence_ids)} />
      {edge.provenance === "inferred" && <p className="text-xs text-muted-foreground">Inferred from available data and not yet confirmed by a person.</p>}
      {canReview && explicit && (
        <div className="space-y-2">
          <div className="flex gap-2">
            <Button size="xs" variant={decision === "confirmed" ? "default" : "outline"} onClick={() => setDecision("confirmed")}>Confirm</Button>
            <Button size="xs" variant={decision === "rejected" ? "default" : "outline"} onClick={() => setDecision("rejected")}>Reject</Button>
          </div>
          {decision && (<>
            <Label htmlFor="rel-just" className="text-xs">Justification (required)</Label>
            <Textarea id="rel-just" rows={2} value={justification} onChange={(e) => setJustification(e.target.value)} />
            <Button size="xs" disabled={!justification.trim() || m.isPending} onClick={() => m.mutate()}>Record {decision === "confirmed" ? "confirmation" : "rejection"}</Button>
          </>)}
        </div>
      )}
      {canReview && !explicit && <p className="text-xs text-muted-foreground">Derived from asset, component or finding data — change the source record to alter it.</p>}
    </div>
  );
}

function RelationshipDialog({ open, onOpenChange, nodes, defaultSource }: { open: boolean; onOpenChange: (o: boolean) => void; nodes: GNode[]; defaultSource: string | null }) {
  const [source, setSource] = React.useState("");
  const [target, setTarget] = React.useState("");
  const [rel, setRel] = React.useState("DEPENDS_ON");
  const [just, setJust] = React.useState("");
  React.useEffect(() => { if (open) setSource(defaultSource ?? ""); }, [open, defaultSource]);
  const m = useOrgMutation(
    () => api("/relationships", { body: { source_node_id: source, target_node_id: target, rel_type: rel, justification: just, evidence_ids: [] } }),
    { invalidate: [["graph"], ["relationships"]], success: "Relationship added", onSuccess: () => { onOpenChange(false); setTarget(""); setJust(""); } },
  );
  const pick = (value: string, set: (v: string) => void, id: string, labelText: string) => (
    <div className="space-y-1.5"><Label htmlFor={id}>{labelText}</Label>
      <Select value={value} onValueChange={(v) => set(v ?? "")}>
        <SelectTrigger id={id} className="w-full"><SelectValue placeholder="Select node">{(v: string) => nodes.find((n) => n.id === v)?.label ?? "Select node"}</SelectValue></SelectTrigger>
        <SelectContent>{nodes.map((n) => <SelectItem key={n.id} value={n.id}>{n.label} · {label(n.type)}</SelectItem>)}</SelectContent>
      </Select></div>
  );
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader><DialogTitle>Add relationship</DialogTitle><DialogDescription>Manually asserted relationships are recorded as confirmed with your justification as evidence. Direction runs from consumer to dependency.</DialogDescription></DialogHeader>
        <div className="space-y-3">
          {pick(source, setSource, "rel-src", "Source (consumer)")}
          <div className="space-y-1.5"><Label htmlFor="rel-type">Relationship</Label>
            <Select value={rel} onValueChange={(v) => setRel(v ?? "DEPENDS_ON")}><SelectTrigger id="rel-type" className="w-full"><SelectValue>{(v: string) => label(v)}</SelectValue></SelectTrigger><SelectContent>{REL_TYPES.map((t) => <SelectItem key={t} value={t}>{label(t)}</SelectItem>)}</SelectContent></Select></div>
          {pick(target, setTarget, "rel-tgt", "Target (dependency)")}
          <div className="space-y-1.5"><Label htmlFor="rel-j">Justification *</Label><Textarea id="rel-j" rows={2} value={just} onChange={(e) => setJust(e.target.value)} /></div>
        </div>
        <DialogFooter><Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button><Button disabled={!source || !target || source === target || !just.trim() || m.isPending} onClick={() => m.mutate()}>Add relationship</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function DependencyExplorer({ initialNode }: { initialNode: string | null }) {
  return <ReactFlowProvider><Explorer initialNode={initialNode} /></ReactFlowProvider>;
}
