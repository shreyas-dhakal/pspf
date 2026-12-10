"use client";

import * as React from "react";
import { Wand2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { PageHeader } from "@/components/app/page-header";
import { ResourceTable, type ColumnSpec } from "@/components/app/resource-table";
import { StatusUpdateDialog } from "@/components/app/status-update-dialog";
import { JobProgress } from "@/components/app/job-progress";
import { StatusBadge } from "@/components/app/badges";
import { api, hasRole, type Row } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useOrgMutation } from "@/lib/hooks";
import { RATIONALISATION_STATUS } from "@/lib/enums";
import { asArray, label } from "@/lib/format";
import Link from "next/link";

const COLUMNS: ColumnSpec[] = [
  { key: "application_names|application_asset_ids", header: "Applications", render: (r) => asArray<string>(r.application_names).length ? asArray<string>(r.application_names).join(", ") : `${asArray(r.application_asset_ids).length} applications` },
  { key: "signals.capability_match", header: "Capability match", kind: "badge" },
  { key: "signals.similarity_score", header: "Similarity (candidate only)", kind: "num" },
  { key: "signals.stack_overlap", header: "Stack overlap", kind: "num", hidden: true },
  { key: "unique_capabilities", header: "Unique capabilities", kind: "list" },
  { key: "review_status", header: "Review", kind: "badge" },
];

export default function RationalisationPage() {
  const { org } = useAuth();
  const [open, setOpen] = React.useState<Row | null>(null);
  const [dlg, setDlg] = React.useState<{ rows: Row[]; clear: () => void } | null>(null);
  const [job, setJob] = React.useState<string | null>(null);
  const run = useOrgMutation(() => api<{ job_id: string }>("/rationalisation/analyse", { method: "POST" }), { onSuccess: (r) => setJob(r.job_id) });
  const canEdit = hasRole(org?.role, "analyst");
  return (
    <>
      <PageHeader title="Rationalisation" description="Candidate applications that may overlap or be consolidated. Similarity is a signal for a person to verify, never a decision."
        actions={canEdit && <Button size="sm" onClick={() => run.mutate()} disabled={run.isPending}><Wand2 /> Identify candidates</Button>} />
      {job && <div className="mb-4"><JobProgress jobId={job} title="Rationalisation analysis" /></div>}
      <ResourceTable queryKey="rationalisation" endpoint="/rationalisation" columns={COLUMNS} onRowOpen={setOpen} exportName="rationalisation-candidates"
        filters={[{ key: "review_status", label: "Review", options: RATIONALISATION_STATUS }]}
        bulk={canEdit ? (rows, clear) => <Button size="xs" variant="outline" onClick={() => setDlg({ rows, clear })}>Review…</Button> : undefined}
        emptyTitle="No rationalisation candidates" emptyDescription={<>Candidates are identified from application inventory and confirmed business capabilities. <Link className="underline" href="/business-context">Confirm capabilities</Link> to improve matching.</>}
        emptyAction={{ label: "Open applications", href: "/applications" }} />
      <Sheet open={!!open} onOpenChange={(o) => !o && setOpen(null)}>
        <SheetContent className="w-full overflow-y-auto sm:max-w-xl">
          <SheetHeader><SheetTitle>Candidate</SheetTitle><SheetDescription><StatusBadge value={open?.review_status} /></SheetDescription></SheetHeader>
          {open && <div className="space-y-5 px-4 pb-6 text-sm">
            <section><h3 className="mb-1 font-medium">Applications</h3><div className="flex flex-wrap gap-2">{asArray<string>(open.application_asset_ids).map((a) => <Link key={a} className="font-mono text-xs underline" href={`/assets/${a}`}>{a.slice(0, 8)}</Link>)}</div></section>
            <section><h3 className="mb-1 font-medium">Signals</h3><dl className="grid grid-cols-2 gap-2">{Object.entries((open.signals ?? {}) as Record<string, unknown>).map(([k, v]) => <div key={k} className="rounded border p-2"><dt className="text-xs text-muted-foreground">{label(k)}</dt><dd>{typeof v === "object" ? JSON.stringify(v) : String(v)}</dd></div>)}</dl></section>
            {([["unique_capabilities", "Unique capabilities to preserve"], ["options", "Options"], ["required_information", "Information still required"], ["next_steps", "Suggested next steps"]] as const).map(([k, t]) => asArray<unknown>(open[k]).length > 0 && <section key={k}><h3 className="mb-1 font-medium">{t}</h3><ul className="list-disc pl-5">{asArray<unknown>(open[k]).map((x, i) => <li key={i}>{typeof x === "string" ? x : JSON.stringify(x)}</li>)}</ul></section>)}
            <p className="text-xs text-muted-foreground">Advisory only. Verify capability overlap with the business owners before acting.</p>
          </div>}
        </SheetContent>
      </Sheet>
      {dlg && <StatusUpdateDialog open onOpenChange={(o) => !o && setDlg(null)} rows={dlg.rows} basePath="/rationalisation" statuses={RATIONALISATION_STATUS} statusField="review_status" invalidate={[["rationalisation"]]} noun="candidate" onDone={dlg.clear} />}
    </>
  );
}
