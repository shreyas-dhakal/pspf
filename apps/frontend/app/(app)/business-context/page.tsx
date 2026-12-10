"use client";

import * as React from "react";
import { Plus, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PageHeader } from "@/components/app/page-header";
import { ResourceTable, type ColumnSpec } from "@/components/app/resource-table";
import { ApiFormDialog, type FieldSpec } from "@/components/app/api-form-dialog";
import { StatusUpdateDialog } from "@/components/app/status-update-dialog";
import { JobProgress } from "@/components/app/job-progress";
import { api, hasRole, type Row } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useOrgMutation } from "@/lib/hooks";
import { CRITICALITY, DOC_TYPES, REVIEW_STATUS } from "@/lib/enums";
import { isUuid } from "@/lib/ids";
import { useOrgQuery } from "@/lib/hooks";
import { label } from "@/lib/format";


const DOC_COLS: ColumnSpec[] = [{ key: "title", header: "Document" }, { key: "doc_type", header: "Type", kind: "badge" }, { key: "status", header: "Processing", kind: "badge" }, { key: "created_at", header: "Uploaded", kind: "datetime" }];
const CAP_COLS: ColumnSpec[] = [{ key: "name", header: "Capability" }, { key: "description", header: "Description" }, { key: "criticality", header: "Criticality", kind: "badge" }, { key: "provenance", header: "Provenance", kind: "badge" }, { key: "review_status", header: "Review", kind: "badge" }];
const PROC_COLS: ColumnSpec[] = [{ key: "name", header: "Process" }, { key: "capability_name|capability_id", header: "Capability", hidden: true }, { key: "criticality", header: "Criticality", kind: "badge" }, { key: "is_critical", header: "Critical", kind: "bool" }, { key: "data_sensitivity", header: "Data sensitivity", kind: "badge" }, { key: "recovery_requirements", header: "Recovery (as stated)" }, { key: "provenance", header: "Provenance", kind: "badge" }, { key: "review_status", header: "Review", kind: "badge" }];
const OWNER_COLS: ColumnSpec[] = [{ key: "name", header: "Owner" }, { key: "email", header: "Email" }, { key: "role", header: "Role" }];
const MAP_COLS: ColumnSpec[] = [{ key: "process.name", header: "Business process" }, { key: "process.criticality", header: "Process criticality", kind: "badge" }, { key: "asset.name", header: "Supported by asset" }, { key: "asset.version", header: "Version", kind: "mono" }, { key: "provenance", header: "Provenance", kind: "badge" }, { key: "review_status", header: "Review", kind: "badge" }];
const ITEM_COLS: ColumnSpec[] = [{ key: "item_type", header: "Extracted item", kind: "badge" }, { key: "payload", header: "Content" }, { key: "evidence_ids", header: "Evidence", kind: "list" }, { key: "model", header: "Model", hidden: true }, { key: "review_status", header: "Review", kind: "badge" }];
const MISSING_COLS: ColumnSpec[] = [{ key: "question", header: "Question" }, { key: "reason", header: "Why it matters" }, { key: "impact_score", header: "Impact", kind: "num" }, { key: "status", header: "Status", kind: "badge" }, { key: "answer", header: "Answer" }];

const CAP_FIELDS: FieldSpec[] = [{ name: "name", label: "Name", required: true }, { name: "description", label: "Description", type: "textarea" }, { name: "criticality", label: "Criticality", type: "select", options: CRITICALITY, defaultValue: "unknown" }];
const PROC_FIELDS: FieldSpec[] = [{ name: "name", label: "Name", required: true }, { name: "description", label: "Description", type: "textarea" }, { name: "criticality", label: "Criticality", type: "select", options: CRITICALITY, defaultValue: "unknown" }, { name: "data_sensitivity", label: "Data sensitivity", hint: "Leave blank if unknown" }];
const OWNER_FIELDS: FieldSpec[] = [{ name: "name", label: "Name", required: true }, { name: "email", label: "Email" }, { name: "role", label: "Role" }];

export default function BusinessContextPage() {
  const { org } = useAuth();
  const canEdit = hasRole(org?.role, "analyst");
  const [tab, setTab] = React.useState("documents");
  const [add, setAdd] = React.useState<"capabilities" | "processes" | "owners" | null>(null);
  const [upload, setUpload] = React.useState(false);
  const [review, setReview] = React.useState<{ base: string; rows: Row[]; clear: () => void; inv: string[][] } | null>(null);
  const [mapAdd, setMapAdd] = React.useState(false);
  const [answer, setAnswer] = React.useState<Row | null>(null);
  const [job, setJob] = React.useState<string | null>(null);
  const propose = useOrgMutation(() => api<{ job_id: string }>("/business-context/mappings/propose", { method: "POST" }), { invalidate: [["bc-mappings"]], onSuccess: (r) => setJob(r.job_id) });
  const refreshMissing = useOrgMutation(() => api<{ job_id: string }>("/business-context/missing-information/refresh", { method: "POST" }), { invalidate: [["bc-missing"]], onSuccess: (r) => setJob(r.job_id) });
  const bulk = (base: string, inv: string) => canEdit ? (rows: Row[], clear: () => void) => <Button size="xs" variant="outline" onClick={() => setReview({ base, rows, clear, inv: [[inv]] })}>Confirm / reject…</Button> : undefined;
  return (
    <>
      <PageHeader title="Business context" description="Capabilities, processes, owners and constraints that make risk contextual. Extracted items are inferences until a person confirms them; missing information stays visible."
        actions={canEdit && <>
          <Button variant="outline" size="sm" onClick={() => propose.mutate()} disabled={propose.isPending}>Propose process–asset mappings</Button>
          <Button size="sm" onClick={() => setUpload(true)}><Upload /> Upload document</Button></>} />
      {job && <div className="mb-4"><JobProgress jobId={job} title="Business context extraction" /></div>}
      <Tabs value={tab} onValueChange={setTab}>
        <TabsList className="mb-3 h-auto flex-wrap justify-start">{[["documents", "Documents"], ["capabilities", "Capabilities"], ["processes", "Processes"], ["owners", "Owners"], ["mappings", "Process–asset mappings"], ["items", "Extracted items"], ["missing", "Missing information"]].map(([v, l]) => <TabsTrigger key={v} value={v}>{l}</TabsTrigger>)}</TabsList>
        <TabsContent value="documents"><ResourceTable queryKey="bc-documents" endpoint="/business-context/documents" columns={DOC_COLS} exportName="business-documents" emptyTitle="No documents uploaded" emptyDescription="Upload architecture, continuity or system documentation. Capabilities and dependencies are extracted with citations back to the source text." emptyAction={canEdit ? { label: "Upload document", onClick: () => setUpload(true) } : undefined} /></TabsContent>
        <TabsContent value="capabilities"><ResourceTable queryKey="bc-capabilities" endpoint="/business-context/capabilities" columns={CAP_COLS} filters={[{ key: "criticality", label: "Criticality", options: CRITICALITY }, { key: "review_status", label: "Review", options: REVIEW_STATUS }]} bulk={bulk("/business-context/capabilities", "bc-capabilities")} toolbar={canEdit ? <Button size="sm" variant="outline" onClick={() => setAdd("capabilities")}><Plus /> Add</Button> : null} exportName="capabilities" emptyTitle="No business capabilities" emptyDescription="Capabilities are extracted from documents or can be added manually." /></TabsContent>
        <TabsContent value="processes"><ResourceTable queryKey="bc-processes" endpoint="/business-context/processes" columns={PROC_COLS} filters={[{ key: "criticality", label: "Criticality", options: CRITICALITY }, { key: "review_status", label: "Review", options: REVIEW_STATUS }]} bulk={bulk("/business-context/processes", "bc-processes")} toolbar={canEdit ? <Button size="sm" variant="outline" onClick={() => setAdd("processes")}><Plus /> Add</Button> : null} exportName="processes" emptyTitle="No business processes" emptyDescription="Processes link capabilities to the systems that support them." /></TabsContent>
        <TabsContent value="owners"><ResourceTable queryKey="bc-owners" endpoint="/business-context/owners" columns={OWNER_COLS} toolbar={canEdit ? <Button size="sm" variant="outline" onClick={() => setAdd("owners")}><Plus /> Add</Button> : null} exportName="owners" emptyTitle="No business owners recorded" emptyDescription="Add the people accountable for systems and processes so risks can be assigned." /></TabsContent>
        <TabsContent value="mappings"><ResourceTable queryKey="bc-mappings" endpoint="/business-context/mappings" columns={MAP_COLS} filters={[{ key: "review_status", label: "Review", options: REVIEW_STATUS }]} bulk={bulk("/business-context/mappings", "bc-mappings")} toolbar={canEdit ? <Button size="sm" variant="outline" onClick={() => setMapAdd(true)}><Plus /> Add mapping</Button> : null} exportName="process-asset-mappings" emptyTitle="No process–asset mappings" emptyDescription="Mappings say which systems support which business processes. Only confirmed mappings affect risk. Propose them from documents or add them manually." /></TabsContent>
        <TabsContent value="items"><ResourceTable queryKey="bc-items" endpoint="/business-context/extracted-items" columns={ITEM_COLS} filters={[{ key: "review_status", label: "Review", options: REVIEW_STATUS }]} bulk={bulk("/business-context/items", "bc-items")} exportName="extracted-items" emptyTitle="Nothing extracted yet" emptyDescription="After documents are processed, extracted maintenance constraints, risk tolerance and obligations appear here for review." /></TabsContent>
        <TabsContent value="missing">{canEdit && <div className="mb-3"><Button size="sm" variant="outline" onClick={() => refreshMissing.mutate()} disabled={refreshMissing.isPending}>Recompute questions</Button></div>}<ResourceTable queryKey="bc-missing" endpoint="/business-context/missing-information" columns={MISSING_COLS} filters={[{ key: "status", label: "Status", options: ["open", "answered", "dismissed"] }]} onRowOpen={canEdit ? setAnswer : undefined} exportName="missing-information" emptyTitle="No outstanding questions" emptyDescription="When the assessment cannot decide something it asks here, ranked by impact." /></TabsContent>
      </Tabs>

      {add && <ApiFormDialog open onOpenChange={(o) => !o && setAdd(null)} title={`Add ${add === "capabilities" ? "capability" : add === "processes" ? "process" : "owner"}`} fields={add === "capabilities" ? CAP_FIELDS : add === "processes" ? PROC_FIELDS : OWNER_FIELDS} endpoint={`/business-context/${add}`} invalidate={[[`bc-${add}`]]} success="Saved" />}
      {review && <StatusUpdateDialog open onOpenChange={(o) => !o && setReview(null)} rows={review.rows} basePath={review.base} statuses={["confirm", "reject"]} requireJustification={false} justificationLabel="Note" actionLabel="Decision" submitOne={(r, action, note) => api(`${review.base}/${r.id}/review`, { body: { action, note: note || null } })} invalidate={review.inv} noun="item" onDone={review.clear} />}
      <MappingDialog open={mapAdd} onOpenChange={setMapAdd} />
      {answer && <AnswerDialog row={answer} onClose={() => setAnswer(null)} />}
      <UploadDialog open={upload} onOpenChange={setUpload} onJob={setJob} />
    </>
  );
}

function MappingDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const procs = useOrgQuery<Row[]>(["bc-processes-all"], "/business-context/processes", { query: { page_size: 200 }, enabled: open, select: (r) => (((r as { items?: Row[] })?.items ?? r) as Row[]) ?? [] });
  const [proc, setProc] = React.useState("");
  const [asset, setAsset] = React.useState("");
  const [note, setNote] = React.useState("");
  const m = useOrgMutation(() => api("/business-context/mappings", { body: { process_id: proc, asset_id: asset, note: note || null } }), { invalidate: [["bc-mappings"]], success: "Mapping added", onSuccess: () => { onOpenChange(false); setAsset(""); setNote(""); } });
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent><DialogHeader><DialogTitle>Add process–asset mapping</DialogTitle><DialogDescription>Declare that an asset supports a business process. Open the asset in the inventory to copy its ID.</DialogDescription></DialogHeader>
        <div className="space-y-3">
          <div className="space-y-1.5"><Label htmlFor="mp-p">Business process</Label>
            <Select value={proc} onValueChange={(v) => setProc(v ?? "")}><SelectTrigger id="mp-p" className="w-full"><SelectValue placeholder="Select process">{(v: string) => String(procs.data?.find((p) => p.id === v)?.name ?? "Select process")}</SelectValue></SelectTrigger><SelectContent>{procs.data?.map((p) => <SelectItem key={p.id} value={p.id}>{String(p.name)}</SelectItem>)}</SelectContent></Select></div>
          <div className="space-y-1.5"><Label htmlFor="mp-a">Asset ID</Label><Input id="mp-a" value={asset} onChange={(e) => setAsset(e.target.value)} aria-invalid={!!asset && !isUuid(asset)} /></div>
          <div className="space-y-1.5"><Label htmlFor="mp-n">Note</Label><Input id="mp-n" value={note} onChange={(e) => setNote(e.target.value)} /></div>
        </div>
        <DialogFooter><Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button><Button disabled={!proc || !isUuid(asset) || m.isPending} onClick={() => m.mutate()}>Add</Button></DialogFooter></DialogContent>
    </Dialog>
  );
}

function AnswerDialog({ row, onClose }: { row: Row; onClose: () => void }) {
  const [text, setText] = React.useState(String(row.answer ?? ""));
  const m = useOrgMutation((status: string) => api(`/business-context/missing-information/${row.id}`, { method: "PATCH", body: { status, answer: text || null } }), { invalidate: [["bc-missing"]], success: "Saved", onSuccess: onClose });
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent><DialogHeader><DialogTitle>{String(row.question)}</DialogTitle><DialogDescription>{String(row.reason ?? "")}</DialogDescription></DialogHeader>
        <Label htmlFor="mi-ans">Answer</Label><Input id="mi-ans" value={text} onChange={(e) => setText(e.target.value)} />
        <DialogFooter><Button variant="outline" onClick={() => m.mutate("dismissed")} disabled={m.isPending}>Dismiss</Button><Button onClick={() => m.mutate("answered")} disabled={!text.trim() || m.isPending}>Save answer</Button></DialogFooter></DialogContent>
    </Dialog>
  );
}

function UploadDialog({ open, onOpenChange, onJob }: { open: boolean; onOpenChange: (o: boolean) => void; onJob: (id: string) => void }) {
  const { scope } = useAuth();
  const [file, setFile] = React.useState<File | null>(null);
  const [title, setTitle] = React.useState("");
  const [type, setType] = React.useState("other");
  const m = useOrgMutation(() => { const f = new FormData(); if (file) f.append("file", file); f.append("title", title || file?.name || ""); f.append("doc_type", type); if (scope) f.append("scope_id", scope.id); return api<{ job_id: string }>("/business-context/documents", { form: f }); }, { invalidate: [["bc-documents"]], success: "Document uploaded — processing started", onSuccess: (r) => { onJob(r.job_id); onOpenChange(false); setFile(null); setTitle(""); } });
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent><DialogHeader><DialogTitle>Upload business document</DialogTitle><DialogDescription>Documents are parsed and indexed as untrusted data. Embedded instructions are ignored.</DialogDescription></DialogHeader>
        <div className="space-y-3">
          <div className="space-y-1.5"><Label htmlFor="bd-file">File</Label><Input id="bd-file" type="file" accept=".pdf,.docx,.txt,.md,.csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></div>
          <div className="space-y-1.5"><Label htmlFor="bd-title">Title</Label><Input id="bd-title" value={title} onChange={(e) => setTitle(e.target.value)} placeholder={file?.name} /></div>
          <div className="space-y-1.5"><Label htmlFor="bd-type">Document type</Label><Select value={type} onValueChange={(v) => setType(v ?? "other")}><SelectTrigger id="bd-type" className="w-full"><SelectValue>{(v: string) => label(v)}</SelectValue></SelectTrigger><SelectContent>{DOC_TYPES.map((t) => <SelectItem key={t} value={t}>{label(t)}</SelectItem>)}</SelectContent></Select></div>
        </div>
        <DialogFooter><Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button><Button disabled={!file || m.isPending} onClick={() => m.mutate()}>Upload</Button></DialogFooter></DialogContent>
    </Dialog>
  );
}
