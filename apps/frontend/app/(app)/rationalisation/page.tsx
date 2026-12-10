"use client";

import * as React from "react";
import Link from "next/link";
import { Wand2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Checkbox } from "@/components/ui/checkbox";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { PageHeader } from "@/components/app/page-header";
import { ResourceTable, type ColumnSpec } from "@/components/app/resource-table";
import { Field } from "@/components/app/field";
import { JobProgress } from "@/components/app/job-progress";
import { StatusBadge } from "@/components/app/badges";
import { api, hasRole, type Row } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useOrgMutation } from "@/lib/hooks";
import { RATIONALISATION_STATUS } from "@/lib/enums";
import { parseIds } from "@/lib/ids";
import { asArray, label } from "@/lib/format";

const COLUMNS: ColumnSpec[] = [
  { key: "application_asset_ids", header: "Applications", render: (r) => `${asArray(r.application_asset_ids).length} applications` },
  { key: "signals.capability_match", header: "Capability match", kind: "badge" },
  { key: "signals.similarity_score", header: "Similarity (candidate only)", kind: "num" },
  { key: "signals.stack_overlap", header: "Stack overlap", kind: "num", hidden: true },
  { key: "unique_capabilities", header: "Unique capabilities", kind: "list" },
  { key: "review_status", header: "Review", kind: "badge" },
];

export default function RationalisationPage() {
  const { org, scope } = useAuth();
  const [open, setOpen] = React.useState<Row | null>(null);
  const [job, setJob] = React.useState<string | null>(null);
  const run = useOrgMutation(() => api<{ job_id: string }>("/rationalisation/generate", { body: { scope_id: scope?.id ?? null } }), { invalidate: [["rationalisation"]], onSuccess: (r) => setJob(r.job_id) });
  const canEdit = hasRole(org?.role, "analyst");
  return (
    <>
      <PageHeader title="Rationalisation" description="Candidate applications that may overlap or be consolidated. Similarity is a signal for a person to verify with evidence — never a decision."
        actions={canEdit && <Button size="sm" onClick={() => run.mutate()} disabled={run.isPending}><Wand2 /> Identify candidates</Button>} />
      {job && <div className="mb-4"><JobProgress jobId={job} title="Rationalisation analysis" /></div>}
      <ResourceTable queryKey="rationalisation" endpoint="/rationalisation" columns={COLUMNS} onRowOpen={setOpen} exportName="rationalisation-candidates"
        filters={[{ key: "review_status", label: "Review", options: RATIONALISATION_STATUS }]}
        emptyTitle="No rationalisation candidates" emptyDescription={<>Candidates are identified from the application inventory and confirmed business capabilities. <Link className="underline" href="/business-context">Confirm capabilities</Link> to improve matching, then identify candidates.</>}
        emptyAction={{ label: "Open applications", href: "/applications" }} />
      <CandidateSheet row={open} onClose={() => setOpen(null)} canEdit={canEdit} />
    </>
  );
}

function CandidateSheet({ row, onClose, canEdit }: { row: Row | null; onClose: () => void; canEdit: boolean }) {
  const [decision, setDecision] = React.useState("");
  const [just, setJust] = React.useState("");
  const [ev, setEv] = React.useState("");
  const [redundant, setRedundant] = React.useState<string[]>([]);
  React.useEffect(() => { setDecision(""); setJust(""); setEv(""); setRedundant([]); }, [row?.id]);
  const parsed = parseIds(ev);
  const needsEvidence = decision === "verified" || decision === "actioned";
  const m = useOrgMutation(() => api(`/rationalisation/${row!.id}/review`, { body: { decision, justification: just, evidence_ids: parsed.ids, verified_redundant_asset_ids: decision === "verified" ? redundant : [] } }), { invalidate: [["rationalisation"]], success: "Review recorded", onSuccess: onClose });
  const apps = asArray<string>(row?.application_asset_ids);
  return (
    <Sheet open={!!row} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-xl">
        <SheetHeader><SheetTitle>Rationalisation candidate</SheetTitle><SheetDescription><StatusBadge value={row?.review_status} /></SheetDescription></SheetHeader>
        {row && <div className="space-y-5 px-4 pb-6 text-sm">
          <section><h3 className="mb-1 font-medium">Applications</h3><div className="flex flex-wrap gap-2">{apps.map((a) => <Link key={a} className="font-mono text-xs underline" href={`/assets/${a}`}>{a.slice(0, 8)}</Link>)}</div></section>
          <section><h3 className="mb-1 font-medium">Signals</h3><dl className="grid grid-cols-2 gap-2">{Object.entries((row.signals ?? {}) as Record<string, unknown>).filter(([k]) => !/evidence_ids|justification/.test(k)).map(([k, v]) => <div key={k} className="rounded border p-2"><dt className="text-xs text-muted-foreground">{label(k)}</dt><dd className="break-words">{typeof v === "object" ? JSON.stringify(v) : String(v)}</dd></div>)}</dl></section>
          {([["unique_capabilities", "Unique capabilities to preserve"], ["options", "Options"], ["required_information", "Information still required"], ["next_steps", "Suggested next steps"]] as const).map(([k, t]) => asArray<unknown>(row[k]).length > 0 && <section key={k}><h3 className="mb-1 font-medium">{t}</h3><ul className="list-disc pl-5">{asArray<unknown>(row[k]).map((x, i) => <li key={i}>{typeof x === "string" ? x : JSON.stringify(x)}</li>)}</ul></section>)}
          <p className="text-xs text-muted-foreground">Advisory only. Verify capability overlap with the business owners before acting.</p>
          {canEdit && <form className="space-y-3 rounded-lg border p-3" onSubmit={(e) => { e.preventDefault(); m.mutate(); }}>
            <h3 className="font-medium">Record review</h3>
            <Field id="rc-d" label="Decision"><Select value={decision} onValueChange={(v) => setDecision(v ?? "")}><SelectTrigger id="rc-d" className="w-full"><SelectValue placeholder="Select decision">{(v: string) => (v ? label(v) : "Select decision")}</SelectValue></SelectTrigger><SelectContent>{RATIONALISATION_STATUS.map((s) => <SelectItem key={s} value={s} disabled={s === "actioned" && row.review_status !== "verified"}>{label(s)}</SelectItem>)}</SelectContent></Select></Field>
            <Field id="rc-j" label="Justification *"><Textarea id="rc-j" rows={2} value={just} onChange={(e) => setJust(e.target.value)} /></Field>
            {needsEvidence && <Field id="rc-e" label="Evidence IDs *" hint="Verification or action evidence, comma-separated." error={parsed.invalid.length ? `Not valid IDs: ${parsed.invalid.join(", ")}` : undefined}><Input id="rc-e" value={ev} onChange={(e) => setEv(e.target.value)} /></Field>}
            {decision === "verified" && <fieldset><legend className="mb-1 text-xs text-muted-foreground">Applications verified as redundant (optional)</legend>{apps.map((a) => <label key={a} className="flex items-center gap-2 py-0.5"><Checkbox checked={redundant.includes(a)} onCheckedChange={(c) => setRedundant((s) => (c ? [...s, a] : s.filter((x) => x !== a)))} /> <span className="font-mono text-xs">{a.slice(0, 8)}</span></label>)}</fieldset>}
            <Button size="sm" type="submit" disabled={!decision || !just.trim() || (needsEvidence && parsed.ids.length === 0) || parsed.invalid.length > 0 || m.isPending}>Record review</Button>
          </form>}
        </div>}
      </SheetContent>
    </Sheet>
  );
}
