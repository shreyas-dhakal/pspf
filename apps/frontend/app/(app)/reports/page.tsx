"use client";

import * as React from "react";
import { Download, FilePlus2 } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { PageHeader } from "@/components/app/page-header";
import { ResourceTable, type ColumnSpec } from "@/components/app/resource-table";
import { JobProgress } from "@/components/app/job-progress";
import { QueryBoundary } from "@/components/app/states";
import { StatusBadge } from "@/components/app/badges";
import { KeyValues } from "@/components/app/key-values";
import { api, download, errorMessage, hasRole, type Row } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useOrgMutation, useOrgQuery } from "@/lib/hooks";
import { REPORT_STATUS } from "@/lib/enums";
import { asArray, fmtDateTime, label } from "@/lib/format";

const COLUMNS: ColumnSpec[] = [
  { key: "title", header: "Report" }, { key: "report_type", header: "Type", kind: "badge" }, { key: "version", header: "Version", render: (r) => `v${r.version ?? 1}` },
  { key: "status", header: "Status", kind: "badge" }, { key: "generated_at", header: "Generated", kind: "datetime" },
  { key: "data_freshness", header: "Data freshness", hidden: true },
];

export default function ReportsPage() {
  const { org } = useAuth();
  const [gen, setGen] = React.useState(false);
  const [job, setJob] = React.useState<string | null>(null);
  const [open, setOpen] = React.useState<Row | null>(null);
  return (
    <>
      <PageHeader title="Reports" description="Versioned risk management plans and regulatory assessment documents. Generating a report snapshots the data it used; approval is recorded and exports are downloaded from the stored version."
        actions={hasRole(org?.role, "analyst") && <Button size="sm" onClick={() => setGen(true)}><FilePlus2 /> Generate report</Button>} />
      {job && <div className="mb-4"><JobProgress jobId={job} title="Report generation" /></div>}
      <ResourceTable queryKey="reports" endpoint="/reports" columns={COLUMNS} onRowOpen={setOpen} exportName="reports"
        filters={[{ key: "status", label: "Status", options: REPORT_STATUS }]}
        emptyTitle="No reports generated" emptyDescription="Generate a report once risks, treatments and a roadmap exist. Each generation creates a new version." emptyAction={hasRole(org?.role, "analyst") ? { label: "Generate report", onClick: () => setGen(true) } : undefined} />
      <GenerateDialog open={gen} onOpenChange={setGen} onJob={setJob} />
      <ReportSheet row={open} onClose={() => setOpen(null)} />
    </>
  );
}

function GenerateDialog({ open, onOpenChange, onJob }: { open: boolean; onOpenChange: (o: boolean) => void; onJob: (id: string) => void }) {
  const { scope } = useAuth();
  const types = useOrgQuery<string[]>(["report-types"], "/reports/types", { enabled: open, select: (r) => asArray<unknown>((r as { items?: unknown })?.items ?? r).map((t) => (typeof t === "string" ? t : String((t as Row).key ?? (t as Row).report_type ?? (t as Row).id))) });
  const [type, setType] = React.useState("");
  const [title, setTitle] = React.useState("");
  const m = useOrgMutation(() => api<{ job_id: string }>("/reports/generate", { body: { report_type: type, title: title || null, scope_id: scope?.id ?? null } }), { invalidate: [["reports"]], success: "Report generation started", onSuccess: (r) => { onJob(r.job_id); onOpenChange(false); } });
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader><DialogTitle>Generate report</DialogTitle><DialogDescription>Runs as a background job. A new version is created each time.</DialogDescription></DialogHeader>
        <div className="space-y-3">
          <div className="space-y-1.5"><Label htmlFor="rp-type">Report type</Label>
            {types.data?.length ? (
              <Select value={type} onValueChange={(v) => setType(v ?? "")}><SelectTrigger id="rp-type" className="w-full"><SelectValue placeholder="Select type">{(v: string) => (v ? label(v) : "Select type")}</SelectValue></SelectTrigger><SelectContent>{types.data.map((t) => <SelectItem key={t} value={t}>{label(t)}</SelectItem>)}</SelectContent></Select>
            ) : (<>
              <Input id="rp-type" value={type} onChange={(e) => setType(e.target.value)} placeholder="report type key" />
              {types.error && <p className="text-xs text-muted-foreground">The list of report types is not available from the backend; enter the type key.</p>}</>)}
          </div>
          <div className="space-y-1.5"><Label htmlFor="rp-title">Title (optional)</Label><Input id="rp-title" value={title} onChange={(e) => setTitle(e.target.value)} /></div>
        </div>
        <DialogFooter><Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button><Button disabled={!type || m.isPending} onClick={() => m.mutate()}>Generate</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function ReportSheet({ row, onClose }: { row: Row | null; onClose: () => void }) {
  const { org } = useAuth();
  const detail = useOrgQuery<Row>(["report", row?.id], row ? `/reports/${row.id}` : null);
  const versions = useOrgQuery<Row[]>(["report", row?.id, "versions"], row ? `/reports/${row.id}/versions` : null, { select: (r) => asArray<Row>((r as { items?: unknown })?.items ?? r) });
  const [comment, setComment] = React.useState("");
  const [exportJob, setExportJob] = React.useState<string | null>(null);
  const [revise, setRevise] = React.useState(false);
  React.useEffect(() => { setExportJob(null); setComment(""); }, [row?.id]);
  const act = useOrgMutation((a: "submit" | "approve" | "reject") => api(`/reports/${row!.id}/${a}`, { body: { comment } }), { invalidate: [["reports"], ["report"]], success: "Recorded", onSuccess: () => setComment("") });
  const exp = useOrgMutation(() => api<{ job_id: string }>(`/reports/${row!.id}/export`, { method: "POST" }), { invalidate: [["reports"], ["report"]], onSuccess: (r) => setExportJob(r.job_id) });
  const dl = async (fmt: string) => { try { await download(`/reports/${row!.id}/download/${fmt}`, `${row!.title}.${fmt}`); } catch (e) { toast.error(errorMessage(e)); } };
  const d = (detail.data ?? row ?? {}) as Row;
  const approvals = asArray<Row>(d.approvals);
  const sections = asArray<Row>((d.content as Row | undefined)?.sections);
  const latest = (versions.data ?? []).reduce((m, v) => Math.max(m, Number(v.version ?? 0)), 0);
  const exported = d.status === "exported";
  return (
    <Sheet open={!!row} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-xl">
        <SheetHeader><SheetTitle>{String(d.title ?? "Report")}</SheetTitle><SheetDescription>Version {String(d.version ?? 1)} · <StatusBadge value={d.status} /></SheetDescription></SheetHeader>
        <div className="space-y-5 px-4 pb-6">
          <div className="flex flex-wrap gap-2">
            {exported ? (
              <DropdownMenu><DropdownMenuTrigger render={<Button size="sm" />}><Download /> Download</DropdownMenuTrigger>
                <DropdownMenuContent align="start">{["pdf", "csv", "json"].map((f) => <DropdownMenuItem key={f} onClick={() => dl(f)}>{f.toUpperCase()}</DropdownMenuItem>)}</DropdownMenuContent></DropdownMenu>
            ) : d.status === "approved" && hasRole(org?.role, "analyst") ? (
              <Button size="sm" onClick={() => exp.mutate()} disabled={exp.isPending}>Export documents (PDF, CSV, JSON)</Button>
            ) : <p className="text-xs text-muted-foreground">Downloads are available after this version is approved and exported.</p>}
            {hasRole(org?.role, "analyst") && Number(d.version) === latest && d.status !== "approved" && d.status !== "exported" && <Button size="sm" variant="outline" onClick={() => setRevise(true)}>Revise</Button>}
          </div>
          {exportJob && <JobProgress jobId={exportJob} title="Report export" />}
          <KeyValues data={d} fields={[{ key: "report_type", label: "Type", kind: "badge" }, { key: "generated_at", label: "Generated", kind: "date" }, { key: "data_freshness", label: "Data freshness", kind: "json" }, { key: "policy_version_id", label: "Policy version", kind: "mono" }]} />
          {hasRole(org?.role, "analyst") && (d.status === "draft" || d.status === "in_review") && (
            <section className="space-y-2 rounded-lg border p-3">
              <h3 className="text-sm font-medium">Review and approval</h3>
              <Textarea aria-label="Comment" rows={2} placeholder="Comment (required)" value={comment} onChange={(e) => setComment(e.target.value)} />
              <div className="flex flex-wrap gap-2">
                {d.status === "draft" && <Button size="sm" variant="outline" onClick={() => act.mutate("submit")} disabled={act.isPending || !comment.trim()}>Submit for review</Button>}
                {d.status === "in_review" && hasRole(org?.role, "approver") && <><Button size="sm" onClick={() => act.mutate("approve")} disabled={act.isPending || !comment.trim()}>Approve</Button><Button size="sm" variant="outline" onClick={() => act.mutate("reject")} disabled={act.isPending || !comment.trim()}>Reject</Button></>}
              </div>
              {d.status === "in_review" && !hasRole(org?.role, "approver") && <p className="text-xs text-muted-foreground">Approving needs the approver role.</p>}
            </section>)}
          {approvals.length > 0 && <section><h3 className="mb-1 text-sm font-medium">Approval history</h3><ol className="space-y-2 border-l pl-3">{approvals.map((a) => <li key={String(a.id)} className="text-sm"><div className="flex items-center gap-2"><StatusBadge value={a.decision} /><span className="text-xs text-muted-foreground">{fmtDateTime(a.created_at)}</span></div>{a.comment ? <p className="text-muted-foreground">{String(a.comment)}</p> : null}</li>)}</ol></section>}
          <section><h3 className="mb-1 text-sm font-medium">Versions</h3>
            <QueryBoundary query={versions} isEmpty={(v) => v.length === 0} empty={<p className="text-sm text-muted-foreground">No other versions.</p>}>
              {(v) => <ul className="divide-y rounded-lg border text-sm">{v.map((x) => <li key={String(x.id)} className="flex items-center justify-between p-2"><span>v{String(x.version)} · {fmtDateTime(x.generated_at ?? x.created_at)}</span><StatusBadge value={x.status} /></li>)}</ul>}
            </QueryBoundary></section>
          {sections.length > 0 && <section><h3 className="mb-1 text-sm font-medium">Sections</h3><ul className="divide-y rounded-lg border text-sm">{sections.map((sec, i) => <li key={i} className="p-2"><div className="font-medium">{String(sec.title)}</div>{sec.narrative ? <p className="mt-0.5 line-clamp-3 text-muted-foreground">{String(sec.narrative)}</p> : null}<div className="text-xs text-muted-foreground">{asArray(sec.rows).length} rows</div></li>)}</ul></section>}
        </div>
        {row && <ReviseDialog open={revise} onOpenChange={setRevise} report={d} />}
      </SheetContent>
    </Sheet>
  );
}

/** Revising creates a new draft version (the previous version is retained). */
function ReviseDialog({ open, onOpenChange, report }: { open: boolean; onOpenChange: (o: boolean) => void; report: Row }) {
  const sections = asArray<Row>((report.content as Row | undefined)?.sections);
  const [title, setTitle] = React.useState("");
  const [summary, setSummary] = React.useState("");
  const [narr, setNarr] = React.useState<string[]>([]);
  const reportTitle = String(report.title ?? "");
  const initial = JSON.stringify(sections.map((s) => String(s.narrative ?? "")));
  React.useEffect(() => { if (open) { setTitle(reportTitle); setSummary(""); setNarr(JSON.parse(initial)); } }, [open, report.id, reportTitle, initial]);
  const m = useOrgMutation(
    () => api(`/reports/${report.id}`, { method: "PATCH", body: { title, change_summary: summary, sections: sections.map((s, i) => ({ title: s.title, narrative: narr[i] || null, rows: asArray(s.rows) })) } }),
    { invalidate: [["reports"], ["report"]], success: "New draft version created", onSuccess: () => onOpenChange(false) },
  );
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader><DialogTitle>Revise report</DialogTitle><DialogDescription>Saving creates version {Number(report.version ?? 1) + 1} as a draft and requires a new review. Table rows are kept as generated.</DialogDescription></DialogHeader>
        <div className="space-y-3">
          <div className="space-y-1.5"><Label htmlFor="rv-t">Title</Label><Input id="rv-t" value={title} onChange={(e) => setTitle(e.target.value)} /></div>
          {sections.map((s, i) => <div key={i} className="space-y-1.5"><Label htmlFor={`rv-n${i}`}>{String(s.title)} — narrative</Label><Textarea id={`rv-n${i}`} rows={3} value={narr[i] ?? ""} onChange={(e) => setNarr((n) => n.map((x, j) => (j === i ? e.target.value : x)))} /></div>)}
          <div className="space-y-1.5"><Label htmlFor="rv-s">Summary of changes *</Label><Input id="rv-s" value={summary} onChange={(e) => setSummary(e.target.value)} /></div>
        </div>
        <DialogFooter><Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button><Button disabled={!summary.trim() || !title.trim() || m.isPending} onClick={() => m.mutate()}>Save new version</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
