"use client";

import * as React from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft, ExternalLink } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PageHeader } from "@/components/app/page-header";
import { QueryBoundary, EmptyState, ErrorState, LoadingRows } from "@/components/app/states";
import { StatusBadge } from "@/components/app/badges";
import { KeyValues } from "@/components/app/key-values";
import { ResourceTable, type ColumnSpec } from "@/components/app/resource-table";
import { useOrgQuery } from "@/lib/hooks";
import { asArray, fmtDate, get, label } from "@/lib/format";

type Obj = Record<string, unknown>;
interface GraphView { nodes?: { id: string; type?: string; label?: string; data?: Obj }[]; edges?: { id: string; source: string; target: string; rel_type?: string; provenance?: string; review_status?: string; evidence_ids?: string[] }[] }

const COMPONENT_COLS: ColumnSpec[] = [
  { key: "name", header: "Component" }, { key: "version", header: "Version", kind: "mono" }, { key: "ecosystem", header: "Ecosystem", kind: "badge" },
  { key: "purl", header: "purl", kind: "mono", hidden: true }, { key: "declared_only", header: "Declared only", kind: "bool" },
  { key: "licenses", header: "Licences", kind: "list" }, { key: "locations", header: "Locations", kind: "list", hidden: true },
];
const VULN_COLS: ColumnSpec[] = [
  { key: "primary_id", header: "Vulnerability", kind: "mono" },
  { key: "severity", header: "Severity", kind: "badge" },
  { key: "cvss_score", header: "CVSS", kind: "num" }, { key: "installed_version", header: "Installed", kind: "mono" },
  { key: "fixed_versions", header: "Fixed in", kind: "list" }, { key: "status", header: "Status", kind: "badge" }, { key: "match_confidence", header: "Confidence", kind: "badge" },
];
const RISK_COLS: ColumnSpec[] = [
  { key: "title", header: "Risk scenario" }, { key: "assessment.inherent_rating", header: "Inherent", kind: "badge" }, { key: "assessment.residual_rating", header: "Residual", kind: "badge" },
  { key: "review_status", header: "Review", kind: "badge" }, { key: "assessment.evidence_quality", header: "Evidence", kind: "badge" },
];
const TREAT_COLS: ColumnSpec[] = [
  { key: "kind", header: "Option", kind: "badge" }, { key: "description", header: "Description" }, { key: "status", header: "Status", kind: "badge" },
  { key: "expected_risk_reduction", header: "Risk reduction", kind: "num" }, { key: "due_date", header: "Due", kind: "date" },
];
const EVIDENCE_COLS: ColumnSpec[] = [
  { key: "kind", header: "Kind", kind: "badge" }, { key: "source_type", header: "Source" }, { key: "collector", header: "Collector" },
  { key: "verification_status", header: "Verification", kind: "badge" }, { key: "collected_at", header: "Collected", kind: "datetime" },
];
const HISTORY_COLS: ColumnSpec[] = [
  { key: "taken_at", header: "Snapshot taken", kind: "datetime" }, { key: "asset.name", header: "Name" }, { key: "asset.type", header: "Type", kind: "badge" }, { key: "asset.version", header: "Version", kind: "mono" }, { key: "asset.deployment_state", header: "Deployment", kind: "badge" }, { key: "asset.attributes.manifests", header: "Manifests", kind: "list" },
];

export default function AssetDetailPage() {
  const { id } = useParams<{ id: string }>();
  const asset = useOrgQuery<Obj>(["asset", id], `/assets/${id}`);
  const legacy = useOrgQuery<Obj>(["asset", id, "legacy"], "/legacy", { query: { asset_id: id, page_size: 1 }, select: (raw) => asArray<Obj>((raw as Obj)?.items ?? raw)[0] ?? {} });
  const lifecycle = useOrgQuery<Obj[]>(["asset", id, "lifecycle"], `/assets/${id}/lifecycle`, { select: (raw) => asArray<Obj>((raw as Obj)?.items ?? raw) });
  const graph = useOrgQuery<GraphView>(["asset", id, "neighbours"], `/graph/nodes/${id}/neighbours`);
  const impact = useOrgQuery<GraphView>(["asset", id, "impact"], `/graph/nodes/${id}/impact`);

  const a = asset.data;
  return (
    <>
      <PageHeader
        title={a ? String(a.name ?? "Asset") : "Asset"}
        description={a ? `${label(a.asset_type)}${a.version ? ` · version ${a.version}` : ""}` : undefined}
        actions={<Button variant="outline" size="sm" render={<Link href="/inventory" />}><ArrowLeft /> Inventory</Button>}
      />
      {asset.error ? <ErrorState error={asset.error} onRetry={() => asset.refetch()} /> : asset.isLoading ? <LoadingRows /> : (
        <Tabs defaultValue="overview">
          <TabsList className="mb-3 h-auto flex-wrap justify-start">
            {["overview", "components", "lifecycle", "vulnerabilities", "dependencies", "business-context", "risk", "treatment", "evidence", "history"].map((t) => (
              <TabsTrigger key={t} value={t}>{({ "business-context": "Business context", risk: "Risk assessments", treatment: "Treatment options" } as Record<string, string>)[t] ?? label(t)}</TabsTrigger>
            ))}
          </TabsList>

          <TabsContent value="overview" className="space-y-6">
            {a && <KeyValues data={a} fields={[
              { key: "asset_type", kind: "badge" }, { key: "version" }, { key: "environment" }, { key: "external_exposure", label: "External exposure", kind: "badge" },
              { key: "deployment_state", label: "Deployment state", kind: "badge" }, { key: "status", kind: "badge" }, { key: "purl", kind: "mono" }, { key: "cpe", kind: "mono" },
              { key: "first_seen_at", label: "First seen", kind: "date" }, { key: "last_seen_at", label: "Last seen", kind: "date" },
            ]} />}
            <section>
              <h2 className="mb-2 text-sm font-medium">Legacy classification</h2>
              <QueryBoundary query={legacy} isEmpty={(d) => !d.state} empty={<EmptyState title="Not classified yet" description="A classification is generated once lifecycle and support evidence have been resolved for this asset." />}>
                {(d) => (
                  <div className="space-y-3 rounded-lg border p-4">
                    <div className="flex items-center gap-2"><StatusBadge value={d.state} /><span className="text-xs text-muted-foreground">classified {fmtDate(d.created_at)}</span></div>
                    {typeof d.explanation === "string" && <p className="text-sm">{d.explanation}</p>}
                    {d.criteria != null && (
                      <table className="w-full text-sm"><thead><tr className="text-left text-xs text-muted-foreground"><th className="py-1 font-normal">Criterion</th><th className="font-normal">Result</th><th className="font-normal">Evidence</th></tr></thead>
                        <tbody>{Object.entries(d.criteria as Record<string, { value?: unknown; evidence_ids?: string[] }>).map(([k, v]) => (
                          <tr key={k} className="border-t"><td className="py-1.5">{label(k)}</td><td>{v?.value === true || v?.value === "true" ? "Yes" : v?.value === false || v?.value === "false" ? "No" : "Unknown"}</td>
                            <td>{asArray<string>(v?.evidence_ids).map((e) => <Link key={e} href={`/evidence?id=${e}`} className="mr-1 font-mono text-xs underline">{e.slice(0, 8)}</Link>)}{!asArray(v?.evidence_ids).length && <span className="text-muted-foreground">none</span>}</td></tr>))}
                        </tbody></table>)}
                    {asArray<string>(d.missing_information).length > 0 && (
                      <div><div className="text-xs text-muted-foreground">Missing information</div><ul className="list-disc pl-5 text-sm">{asArray<string>(d.missing_information).map((m, i) => <li key={i}>{m}</li>)}</ul></div>)}
                  </div>)}
              </QueryBoundary>
            </section>
          </TabsContent>

          <TabsContent value="components"><ResourceTable queryKey={`asset-${id}-components`} endpoint={`/assets/${id}/components`} columns={COMPONENT_COLS} exportName="components" emptyTitle="No components recorded" emptyDescription="Import an SBOM or repository archive for this application to record its components." emptyAction={{ label: "Import", href: "/inventory/import" }} /></TabsContent>

          <TabsContent value="lifecycle">
            <QueryBoundary query={lifecycle} isEmpty={(d) => d.length === 0} empty={<EmptyState title="No lifecycle records" description="Lifecycle data has not been resolved for this asset. It stays unknown until a source confirms it." />}>
              {(rows) => (
                <div className="space-y-3">{rows.map((r, i) => (
                  <div key={String(r.id ?? i)} className="rounded-lg border p-4">
                    <div className="mb-3 flex items-center gap-2"><StatusBadge value={r.state} />{r.is_current ? <span className="text-xs text-muted-foreground">current</span> : <span className="text-xs text-muted-foreground">superseded</span>}</div>
                    <KeyValues data={r} fields={[{ key: "standard_support_end", label: "Standard support ends" }, { key: "extended_support_end", label: "Extended support ends" }, { key: "latest_known_release", label: "Latest known release" }, { key: "source" }, { key: "verified_at", label: "Verified", kind: "date" }, { key: "source_conflict", label: "Source conflict", kind: "json" }]} />
                  </div>))}</div>)}
            </QueryBoundary>
          </TabsContent>

          <TabsContent value="vulnerabilities"><ResourceTable queryKey={`asset-${id}-vulns`} endpoint={`/assets/${id}/vulnerabilities`} columns={VULN_COLS} exportName="asset-vulnerabilities" emptyTitle="No vulnerability findings for this asset" emptyDescription="This does not prove absence — confirm a scan has run for this asset." /></TabsContent>

          <TabsContent value="dependencies"><DependencyTab id={id} graph={graph} /></TabsContent>

          <TabsContent value="business-context">
            <QueryBoundary query={impact} isEmpty={(d) => !d.nodes?.some((n) => n.type === "business_process" || n.type === "business_capability")} empty={<EmptyState title="No business context linked" description="Upload business documentation or confirm capabilities so this asset can be tied to the processes it supports." action={{ label: "Open business context", href: "/business-context" }} />}>
              {(d) => (
                <ul className="divide-y rounded-lg border">{d.nodes!.filter((n) => n.type === "business_process" || n.type === "business_capability").map((n) => (
                  <li key={n.id} className="flex items-center justify-between gap-3 p-3 text-sm"><span>{n.label}</span><span className="flex items-center gap-2"><StatusBadge value={n.type} tone="neutral" />{n.data?.criticality != null && <StatusBadge value={n.data.criticality} />}</span></li>))}</ul>)}
            </QueryBoundary>
          </TabsContent>

          <TabsContent value="risk"><ResourceTable queryKey={`asset-${id}-risks`} endpoint="/risks" query={{ asset_id: id }} columns={RISK_COLS} rowHref={() => "/risks"} exportName="asset-risks" emptyTitle="No risk assessments for this asset" emptyDescription="Contextual risk scenarios are generated from findings, lifecycle state and confirmed business context." emptyAction={{ label: "Open risk register", href: "/risks" }} /></TabsContent>
          <TabsContent value="treatment"><ResourceTable queryKey={`asset-${id}-treatments`} endpoint="/treatments" query={{ page_size: 200 }} clientFilter={(r) => asArray<string>(r.asset_ids).includes(id)} columns={TREAT_COLS} rowHref={() => "/treatments"} exportName="asset-treatments" emptyTitle="No treatment options" emptyDescription="Treatment options are generated for assessed risks. Recommendations are advisory only." emptyAction={{ label: "Open treatment plans", href: "/treatments" }} /></TabsContent>
          <TabsContent value="evidence"><ResourceTable queryKey={`asset-${id}-evidence`} endpoint="/evidence" query={{ target_type: "asset", target_id: id }} columns={EVIDENCE_COLS} rowHref={(r) => `/evidence?id=${r.id}`} exportName="asset-evidence" emptyTitle="No evidence linked to this asset" emptyDescription="Evidence is recorded automatically by discovery, lifecycle and scanner jobs, or can be uploaded manually." emptyAction={{ label: "Open evidence explorer", href: "/evidence" }} /></TabsContent>
          <TabsContent value="history"><ResourceTable queryKey={`asset-${id}-history`} endpoint={`/assets/${id}/history`} columns={HISTORY_COLS} emptyTitle="No recorded history" emptyDescription="Changes to this asset (new versions, lifecycle and classification changes) are listed here." /></TabsContent>
        </Tabs>
      )}
    </>
  );
}

function DependencyTab({ id, graph }: { id: string; graph: ReturnType<typeof useOrgQuery<GraphView>> }) {
  return (
    <QueryBoundary query={graph} isEmpty={(d) => !(d.edges?.length)} empty={<EmptyState title="No relationships recorded" description="Dependencies are derived from imports and can be added or confirmed in the dependency explorer." action={{ label: "Open dependency explorer", href: `/dependencies?node=${id}` }} />}>
      {(d) => {
        const name = (nid: string) => d.nodes?.find((n) => n.id === nid)?.label ?? nid.slice(0, 8);
        return (
          <div className="space-y-3">
            <Button size="sm" variant="outline" render={<Link href={`/dependencies?node=${id}`} />}><ExternalLink /> Open in dependency explorer</Button>
            <div className="rounded-lg border"><table className="w-full text-sm"><thead><tr className="border-b text-left text-xs text-muted-foreground"><th className="p-2 font-normal">Direction</th><th className="font-normal">Related node</th><th className="font-normal">Relationship</th><th className="font-normal">Provenance</th><th className="font-normal">Evidence</th></tr></thead>
              <tbody>{d.edges!.map((e) => { const out = e.source === id; return (
                <tr key={e.id} className="border-b last:border-0"><td className="p-2">{out ? "Outbound" : "Inbound"}</td><td>{name(out ? e.target : e.source)}</td><td>{label(e.rel_type)}</td><td><StatusBadge value={e.provenance} /></td><td>{asArray(get(e, "evidence_ids")).length || "—"}</td></tr>); })}</tbody></table></div>
          </div>);
      }}
    </QueryBoundary>
  );
}
