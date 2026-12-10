"use client";

import * as React from "react";
import Link from "next/link";
import { Download, RefreshCw, Paperclip } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { OwnerName, OwnerSelect } from "@/components/app/owner";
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
import { RISK_RATINGS, RISK_REVIEW_STATUS, RISK_STATUS } from "@/lib/enums";
import { asArray, fmtDate, fmtDateTime, label } from "@/lib/format";

const COLUMNS: ColumnSpec[] = [
  { key: "title", header: "Risk scenario" },
  { key: "assessment.inherent_rating", header: "Inherent rating", kind: "badge" },
  { key: "assessment.residual_rating", header: "Residual rating", kind: "badge" },
  { key: "assessment.likelihood", header: "Likelihood", kind: "num", hidden: true },
  { key: "assessment.impact", header: "Impact", kind: "num", hidden: true },
  { key: "owner_id", header: "Owner", render: (r) => <OwnerName id={r.owner_id as string | null} /> },
  { key: "review_status", header: "Review", kind: "badge" },
  { key: "status", header: "Status", kind: "badge", hidden: true },
  { key: "assessment.evidence_quality", header: "Evidence quality", kind: "badge" },
  { key: "assessment.escalated", header: "Escalated", kind: "bool", hidden: true },
  { key: "assessment.exceeds_appetite", header: "Exceeds appetite", kind: "bool", hidden: true },
  { key: "assessment.mandatory_treatment", header: "Mandatory treatment", kind: "bool", hidden: true },
  { key: "assessment.uncertainty_count", header: "Uncertainties", kind: "num", hidden: true },
  { key: "evidence_count", header: "Evidence", render: (r) => <span className="inline-flex items-center gap-1 tabular-nums"><Paperclip className="size-3 text-muted-foreground" aria-hidden />{Number(r.evidence_count ?? 0)}</span> },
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

  const recalc = useOrgMutation(() => api<{ job_id: string }>("/risks/recalculate", { body: {} }), { onSuccess: (r) => setRecalcJob(r.job_id) });

  return (
    <>
      <PageHeader
        title="Risk register"
        description="Contextual risk scenarios with inherent and residual ratings. Dimensions stay separate, uncertainty is shown, and only evidenced controls reduce residual risk."
        actions={
          <>
            <Button variant="outline" size="sm" disabled={exporting} onClick={async () => { setExporting(true); try { await download("/risks/export.csv", "risk-register.csv"); } catch (e) { toast.error(errorMessage(e)); } finally { setExporting(false); } }}><Download /> Export register</Button>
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
        serverSort={{ title: "title", "assessment.inherent_rating": "inherent_score", "assessment.residual_rating": "residual_score", review_status: "review_status", status: "status", "updated_at|created_at": "updated_at" }}
        defaultSort={{ id: "assessment.residual_rating", desc: true }}
        exportName="risk-register"
        filters={[
          { key: "rating", label: "Inherent rating", options: RISK_RATINGS, field: "assessment.inherent_rating" },
          { key: "residual_rating", label: "Residual rating", options: RISK_RATINGS, field: "assessment.residual_rating" },
          { key: "review_status", label: "Review", options: RISK_REVIEW_STATUS },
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
          statuses={RISK_REVIEW_STATUS.filter((x) => x !== "unreviewed")}
          requireJustification={false}
          justificationLabel="Note"
          actionLabel="Review decision"
          submitAll={(rows, review_status, note) => api("/risks/bulk-review", { body: { ids: rows.map((r) => r.id), review_status, note: note || null } })}
          invalidate={[["risks"], ["ov"]]}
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
  const canEdit = hasRole(org?.role, "analyst");
  const [genJob, setGenJob] = React.useState<string | null>(null);
  const [owner, setOwner] = React.useState("");
  const [review, setReview] = React.useState("");
  const [accept, setAccept] = React.useState(false);
  const q = useOrgQuery<Row>(["risk", row?.id], row ? `/risks/${row.id}` : null);
  React.useEffect(() => { setGenJob(null); }, [row?.id]);
  React.useEffect(() => { setOwner(String(q.data?.owner_id ?? row?.owner_id ?? "")); setReview(String(q.data?.review_status ?? row?.review_status ?? "")); }, [row, q.data]);
  const gen = useOrgMutation(() => api<{ job_id: string }>("/treatments/generate", { body: { scenario_id: row!.id } }), { invalidate: [["treatments"]], onSuccess: (r) => setGenJob(r.job_id) });
  const patch = useOrgMutation((body: Record<string, unknown>) => api(`/risks/${row!.id}`, { method: "PATCH", body }), { invalidate: [["risks"], ["risk"], ["ov"]], success: "Risk updated" });
  const recalc = useOrgMutation(() => api(`/risks/${row!.id}/recalculate`, { method: "POST" }), { invalidate: [["risks"], ["risk"]], success: "Reassessed (a new assessment is appended only if something changed)" });
  const d = (q.data ?? row ?? {}) as Row;
  const cur = (d.current_assessment ?? null) as Record<string, unknown> | null;
  const dims = (cur?.dimensions ?? {}) as Record<string, unknown>;
  const explanation = cur?.explanation as Record<string, unknown> | string | null | undefined;
  const assets = asArray<Row>(d.assets);
  const evidence = asArray<Row>(d.evidence);
  const treatments = asArray<Row>(d.recommended_treatments);
  const history = asArray<Row>(d.history);
  const acceptance = asArray<Row>(d.acceptance_history);
  return (
    <Sheet open={!!row} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-2xl">
        <SheetHeader>
          <SheetTitle>{String(d.title ?? "Risk scenario")}</SheetTitle>
          <SheetDescription>{String(d.threat_event ?? "")}</SheetDescription>
        </SheetHeader>
        <div className="space-y-5 px-4 pb-6">
          <QueryBoundary query={{ ...q, data: q.data ?? (row ? ({} as Row) : undefined) }}>
            {() => (
              <>
                <div className="flex flex-wrap items-center gap-2 text-sm">
                  <StatusBadge value={cur?.inherent_rating} /> <span className="text-xs text-muted-foreground">inherent (L{String(cur?.likelihood ?? "?")} × I{String(cur?.impact ?? "?")})</span>
                  <StatusBadge value={cur?.residual_rating} /> <span className="text-xs text-muted-foreground">residual</span>
                  <StatusBadge value={d.review_status} /> <StatusBadge value={d.status} />
                </div>
                {cur == null && <p className="rounded-md bg-muted p-2 text-sm text-muted-foreground">This scenario has no assessment yet. Recalculate to assess it.</p>}
                <KeyValues data={d} fields={[{ key: "weakness" }, { key: "consequences" }, { key: "matrix_config_version", label: "Matrix version" }, { key: "evidence_quality", label: "Evidence quality", kind: "badge" }]} />
                {canEdit && (
                  <section className="grid gap-3 rounded-lg border p-3 sm:grid-cols-2">
                    <div className="space-y-1.5"><Label htmlFor="rk-owner">Risk owner</Label><OwnerSelect id="rk-owner" value={owner} onChange={setOwner} />
                      <p className="text-xs text-muted-foreground">Owners come from <Link className="underline" href="/business-context">business context</Link>.</p></div>
                    <div className="space-y-1.5"><Label htmlFor="rk-rev">Review status</Label>
                      <Select value={review} onValueChange={(v) => setReview(v ?? "")}><SelectTrigger id="rk-rev" className="w-full"><SelectValue>{(v: string) => label(v)}</SelectValue></SelectTrigger><SelectContent>{RISK_REVIEW_STATUS.map((x) => <SelectItem key={x} value={x}>{label(x)}</SelectItem>)}</SelectContent></Select></div>
                    <div className="flex flex-wrap gap-2 sm:col-span-2">
                      <Button size="sm" disabled={patch.isPending || (owner === String(d.owner_id ?? "") && review === String(d.review_status ?? ""))} onClick={() => patch.mutate({ ...(owner !== String(d.owner_id ?? "") ? { owner_id: owner || null } : {}), ...(review !== String(d.review_status ?? "") ? { review_status: review } : {}) })}>Save</Button>
                      <Button size="sm" variant="outline" disabled={recalc.isPending} onClick={() => recalc.mutate()}>Reassess now</Button>
                      <Button size="sm" variant="outline" onClick={() => setAccept(true)}>Risk acceptance…</Button>
                    </div>
                  </section>)}
                {Object.keys(dims).length > 0 && (
                  <section><h3 className="mb-1 text-sm font-medium">Risk dimensions</h3>
                    <dl className="grid grid-cols-2 gap-2 text-sm">{Object.entries(dims).map(([k, v]) => { const dv = (v ?? {}) as { basis?: string; known?: boolean; score?: number | null }; return (<div key={k} className="rounded border p-2"><dt className="flex items-center justify-between text-xs text-muted-foreground"><span>{label(k)}</span><span>{dv.known === false ? "unknown" : dv.score != null ? `score ${dv.score}` : ""}</span></dt><dd className="break-words">{dv.basis ?? (typeof v === "object" ? JSON.stringify(v) : String(v))}</dd></div>); })}</dl></section>)}
                {asArray<unknown>(cur?.uncertainties).length > 0 && (
                  <section><h3 className="mb-1 text-sm font-medium">Uncertainties</h3><ul className="list-disc pl-5 text-sm">{asArray<unknown>(cur?.uncertainties).map((u, i) => <li key={i}>{typeof u === "string" ? u : JSON.stringify(u)}</li>)}</ul></section>)}
                {asArray<unknown>(cur?.escalation_rules_applied).length > 0 && (
                  <section><h3 className="mb-1 text-sm font-medium">Escalation rules applied</h3><ul className="list-disc pl-5 text-sm">{asArray<unknown>(cur?.escalation_rules_applied).map((u, i) => <li key={i}>{typeof u === "string" ? u : JSON.stringify(u)}</li>)}</ul></section>)}
                {explanation != null && (
                  <section><h3 className="mb-1 text-sm font-medium">Explanation</h3><pre className="max-h-64 overflow-auto whitespace-pre-wrap rounded bg-muted p-2 text-xs">{typeof explanation === "string" ? explanation : JSON.stringify(explanation, null, 2)}</pre></section>)}
                <section><h3 className="mb-1 text-sm font-medium">Affected assets</h3>
                  {assets.length ? <ul className="flex flex-wrap gap-2">{assets.map((a) => <li key={a.id}><Link href={`/assets/${a.id}`} className="rounded border px-2 py-0.5 text-sm hover:bg-muted">{String(a.name)} <span className="text-xs text-muted-foreground">{label(a.asset_type)}{a.version ? ` ${String(a.version)}` : ""}</span></Link></li>)}</ul> : <p className="text-sm text-muted-foreground">No assets linked.</p>}</section>
                <section><h3 className="mb-1 text-sm font-medium">Evidence ({evidence.length})</h3>
                  {evidence.length ? <ul className="divide-y rounded-lg border text-sm">{evidence.map((e) => <li key={e.id} className="flex items-center justify-between gap-2 p-2"><Link className="truncate underline" href={`/evidence?id=${e.id}`}>{String(e.source_identifier ?? e.id)}</Link><span className="flex gap-1"><StatusBadge value={e.kind} tone="info" /><StatusBadge value={e.verification_status} /></span></li>)}</ul> : <p className="text-sm text-muted-foreground">No evidence linked — the rating shows this as an uncertainty.</p>}</section>
                <section><h3 className="mb-1 text-sm font-medium">Recommended treatments (advisory)</h3>
                  {treatments.length ? <ul className="divide-y rounded-lg border text-sm">{treatments.map((t) => <li key={t.id} className="flex items-center justify-between gap-2 p-2"><span><StatusBadge value={t.kind} tone="info" /> {String(t.description)}</span><StatusBadge value={t.status} /></li>)}</ul> : <p className="text-sm text-muted-foreground">No treatment options yet.</p>}
                  {canEdit && <Button className="mt-2" size="sm" onClick={() => gen.mutate()} disabled={gen.isPending}>Generate treatment options</Button>}
                  {genJob && <div className="mt-2 space-y-2"><JobProgress jobId={genJob} title="Treatment generation" /><Link href="/treatments" className="text-sm underline">Open treatment plans</Link></div>}</section>
                {history.length > 0 && <section><h3 className="mb-1 text-sm font-medium">Assessment history</h3><ol className="space-y-1 border-l pl-3 text-sm">{history.map((h) => <li key={String(h.id)}><span className="text-xs text-muted-foreground">{fmtDateTime(h.created_at)}</span> · {label(h.inherent_rating)} → {label(h.residual_rating)}{h.is_current ? " (current)" : ""}{h.reason ? ` — ${String(h.reason)}` : ""}</li>)}</ol></section>}
                {acceptance.length > 0 && <section><h3 className="mb-1 text-sm font-medium">Acceptance history</h3><ol className="space-y-1 border-l pl-3 text-sm">{acceptance.map((a) => <li key={String(a.id)}><StatusBadge value={a.decision} /> <span className="text-xs text-muted-foreground">{fmtDateTime(a.created_at)}{a.expires_at ? ` · expires ${fmtDate(a.expires_at)}` : ""}</span>{a.comment ? <span className="text-muted-foreground"> — {String(a.comment)}</span> : null}</li>)}</ol></section>}
                <p className="text-xs text-muted-foreground">{String(d.disclaimer ?? "Ratings come from a deterministic matrix. Treatments are advisory only.")}</p>
              </>
            )}
          </QueryBoundary>
        </div>
        {row && <AcceptanceDialog open={accept} onOpenChange={setAccept} riskId={row.id} />}
      </SheetContent>
    </Sheet>
  );
}

function AcceptanceDialog({ open, onOpenChange, riskId }: { open: boolean; onOpenChange: (o: boolean) => void; riskId: string }) {
  const [decision, setDecision] = React.useState("requested");
  const [comment, setComment] = React.useState("");
  const [expires, setExpires] = React.useState("");
  const m = useOrgMutation(() => api(`/risks/${riskId}/acceptance`, { body: { decision, comment: comment || null, expires_at: expires ? new Date(`${expires}T23:59:59`).toISOString() : null } }), { invalidate: [["risks"], ["risk"]], success: "Acceptance decision recorded", onSuccess: () => onOpenChange(false) });
  const needsExpiry = decision === "approved";
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent><DialogHeader><DialogTitle>Risk acceptance</DialogTitle><DialogDescription>Accepting a risk always lapses at an expiry date and is re-reviewed. Approval authority depends on the residual rating and is enforced by the server.</DialogDescription></DialogHeader>
        <div className="space-y-3">
          <div className="space-y-1.5"><Label htmlFor="ra-d">Decision</Label>
            <Select value={decision} onValueChange={(v) => setDecision(v ?? "requested")}><SelectTrigger id="ra-d" className="w-full"><SelectValue>{(v: string) => label(v)}</SelectValue></SelectTrigger><SelectContent>{["requested", "approved", "rejected"].map((x) => <SelectItem key={x} value={x}>{label(x)}</SelectItem>)}</SelectContent></Select></div>
          <div className="space-y-1.5"><Label htmlFor="ra-c">Justification{decision !== "requested" ? " *" : ""}</Label><Textarea id="ra-c" rows={3} value={comment} onChange={(e) => setComment(e.target.value)} /></div>
          {needsExpiry && <div className="space-y-1.5"><Label htmlFor="ra-e">Expires on *</Label><Input id="ra-e" type="date" value={expires} onChange={(e) => setExpires(e.target.value)} /></div>}
        </div>
        <DialogFooter><Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button><Button disabled={m.isPending || (decision !== "requested" && !comment.trim()) || (needsExpiry && !expires)} onClick={() => m.mutate()}>Record</Button></DialogFooter></DialogContent>
    </Dialog>
  );
}
