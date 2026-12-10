"use client";

import * as React from "react";
import Link from "next/link";
import { Suspense } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import { Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { PageHeader } from "@/components/app/page-header";
import { ResourceTable, type ColumnSpec } from "@/components/app/resource-table";
import { QueryBoundary } from "@/components/app/states";
import { StatusBadge } from "@/components/app/badges";
import { KeyValues } from "@/components/app/key-values";
import { api, hasRole, type Row } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useOrgMutation, useOrgQuery } from "@/lib/hooks";
import { asArray, label } from "@/lib/format";

const COLUMNS: ColumnSpec[] = [
  { key: "kind", header: "Kind", kind: "badge" },
  { key: "source_type", header: "Source type" },
  { key: "source_identifier", header: "Source" },
  { key: "collector", header: "Collector" },
  { key: "quality", header: "Quality", kind: "badge" },
  { key: "verification_status", header: "Verification", kind: "badge" },
  { key: "collected_at", header: "Collected", kind: "datetime" },
  { key: "text_excerpt", header: "Excerpt", hidden: true },
  { key: "content_hash", header: "Hash", kind: "mono", hidden: true },
];

const TARGET_ROUTE: Record<string, (id: string) => string> = {
  asset: (id) => `/assets/${id}`, finding: () => "/vulnerabilities", classification: () => "/legacy", risk: () => "/risks", risk_scenario: () => "/risks",
  treatment: () => "/treatments", requirement: () => "/regulatory", report: () => "/reports",
};

export default function EvidencePage() {
  return <Suspense><Inner /></Suspense>;
}

function Inner() {
  const { org } = useAuth();
  const router = useRouter();
  const sp = useSearchParams();
  const openId = sp.get("id");
  const targetType = sp.get("target_type");
  const targetId = sp.get("target_id");
  const [upload, setUpload] = React.useState(false);
  return (
    <>
      <PageHeader
        title="Compliance evidence"
        description="Every observation, document and assertion with its provenance. Observed facts are kept separate from inferences; evidence links to the assets, risks, recommendations and requirements it supports."
        actions={hasRole(org?.role, "analyst") && <Button size="sm" onClick={() => setUpload(true)}><Upload /> Upload evidence</Button>}
      />
      {targetType && targetId && <p className="mb-3 text-sm text-muted-foreground">Filtered to evidence linked to {label(targetType)} <span className="font-mono text-xs">{targetId.slice(0, 8)}</span>. <Link className="underline" href="/evidence">Clear</Link></p>}
      <ResourceTable
        queryKey="evidence" endpoint="/evidence" query={{ target_type: targetType ?? undefined, target_id: targetId ?? undefined }}
        columns={COLUMNS} onRowOpen={(r) => router.push(`/evidence?id=${r.id}`)} exportName="evidence"
        filters={[
          { key: "kind", label: "Kind", options: ["observation", "inference", "document", "assertion"] },
          { key: "source_type", label: "Source", options: ["scanner", "advisory", "lifecycle", "document", "manual", "osquery", "sbom", "policy"] },
          { key: "verification_status", label: "Verification", options: ["unverified", "verified", "rejected", "stale"] },
          { key: "quality", label: "Quality", options: ["high", "medium", "low", "unknown"] },
        ]}
        emptyTitle="No evidence recorded"
        emptyDescription="Evidence is recorded automatically when imports, scanners and lifecycle lookups run. You can also upload supporting documents."
        emptyAction={{ label: "Import inventory", href: "/inventory/import" }}
      />
      <EvidenceSheet id={openId} onClose={() => router.replace("/evidence")} />
      <UploadDialog open={upload} onOpenChange={setUpload} />
    </>
  );
}

function EvidenceSheet({ id, onClose }: { id: string | null; onClose: () => void }) {
  const q = useOrgQuery<Row>(["evidence", id], id ? `/evidence/${id}` : null);
  return (
    <Sheet open={!!id} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-xl">
        <SheetHeader><SheetTitle>Evidence record</SheetTitle><SheetDescription className="font-mono text-xs break-all">{id}</SheetDescription></SheetHeader>
        <div className="space-y-5 px-4 pb-6">
          <QueryBoundary query={q}>
            {(e) => (<>
              <div className="flex flex-wrap gap-2"><StatusBadge value={e.kind} tone="info" /><StatusBadge value={e.verification_status} /><StatusBadge value={e.quality} /></div>
              <KeyValues data={e} fields={[{ key: "source_type", label: "Source type" }, { key: "source_identifier", label: "Source identifier", kind: "mono" }, { key: "source_location", label: "Location" }, { key: "source_version", label: "Source version" }, { key: "collector" }, { key: "collected_at", label: "Collected", kind: "date" }, { key: "content_hash", label: "Content hash", kind: "mono" }, { key: "reference_ids", label: "References", kind: "json" }]} />
              {typeof e.text_excerpt === "string" && e.text_excerpt && <section><h3 className="mb-1 text-sm font-medium">Excerpt</h3><p className="whitespace-pre-wrap rounded bg-muted p-2 text-sm">{e.text_excerpt}</p></section>}
              {e.content != null && <section><h3 className="mb-1 text-sm font-medium">Structured content</h3><pre className="max-h-72 overflow-auto rounded bg-muted p-2 text-xs">{JSON.stringify(e.content, null, 2)}</pre></section>}
              <section><h3 className="mb-1 text-sm font-medium">Linked to</h3>
                {asArray<Row>(e.links).length ? <ul className="space-y-1 text-sm">{asArray<Row>(e.links).map((l, i) => { const href = TARGET_ROUTE[String(l.target_type)]?.(String(l.target_id)); return <li key={i} className="flex items-center gap-2"><StatusBadge value={l.relation} tone="neutral" />{href ? <Link className="underline" href={href}>{label(l.target_type)} {String(l.target_id).slice(0, 8)}</Link> : <span>{label(l.target_type)} {String(l.target_id).slice(0, 8)}</span>}</li>; })}</ul> : <p className="text-sm text-muted-foreground">Not linked to any entity yet.</p>}
              </section>
            </>)}
          </QueryBoundary>
        </div>
      </SheetContent>
    </Sheet>
  );
}

function UploadDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (o: boolean) => void }) {
  const [file, setFile] = React.useState<File | null>(null);
  const [note, setNote] = React.useState("");
  const [title, setTitle] = React.useState("");
  const m = useOrgMutation(
    () => { const f = new FormData(); if (file) f.append("file", file); f.append("title", title); f.append("note", note); return api("/evidence", { form: f }); },
    { invalidate: [["evidence"]], success: "Evidence uploaded", onSuccess: () => { onOpenChange(false); setFile(null); setNote(""); setTitle(""); } },
  );
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader><DialogTitle>Upload evidence</DialogTitle><DialogDescription>Stored as a document-kind evidence record with you as the source. It is unverified until reviewed.</DialogDescription></DialogHeader>
        <div className="space-y-3">
          <div className="space-y-1.5"><Label htmlFor="ev-file">File</Label><Input id="ev-file" type="file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></div>
          <div className="space-y-1.5"><Label htmlFor="ev-title">Title</Label><Input id="ev-title" value={title} onChange={(e) => setTitle(e.target.value)} /></div>
          <div className="space-y-1.5"><Label htmlFor="ev-note">Note</Label><Textarea id="ev-note" rows={3} value={note} onChange={(e) => setNote(e.target.value)} /></div>
        </div>
        <DialogFooter><Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button><Button disabled={!file || !title.trim() || m.isPending} onClick={() => m.mutate()}>Upload</Button></DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
