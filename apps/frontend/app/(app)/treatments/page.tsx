"use client";

import * as React from "react";
import Link from "next/link";
import { GitCompare } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { PageHeader } from "@/components/app/page-header";
import { ResourceTable, type ColumnSpec } from "@/components/app/resource-table";
import { TreatmentSheet } from "@/components/app/treatment-sheet";
import { MemberName } from "@/components/app/owner";
import { StatusBadge } from "@/components/app/badges";
import type { Row } from "@/lib/api";
import { TREATMENT_KINDS, TREATMENT_STATUS } from "@/lib/enums";
import { fmtDate, fmtMoney, fmtNum, label } from "@/lib/format";

const COLUMNS: ColumnSpec[] = [
  { key: "kind", header: "Option", kind: "badge" },
  { key: "description", header: "Description" },
  { key: "status", header: "Status", kind: "badge" },
  { key: "effort_expected", header: "Effort (days)", render: (r) => (r.effort_expected == null ? <span className="text-muted-foreground" title="Add evidence-backed estimates in the option detail">Estimates unavailable</span> : <span className="tabular-nums">{fmtNum(r.effort_expected, 1)}</span>) },
  { key: "cost_low", header: "Cost low", kind: "num", hidden: true },
  { key: "cost_high", header: "Cost high", kind: "num", hidden: true },
  { key: "expected_risk_reduction", header: "Risk reduction", render: (r) => (r.expected_risk_reduction == null ? <span className="text-muted-foreground">Unavailable</span> : <span className="tabular-nums">{fmtNum(r.expected_risk_reduction, 2)}</span>) },
  { key: "eliminates_legacy", header: "Eliminates legacy", kind: "bool" },
  { key: "owner_id", header: "Owner", render: (r) => <MemberName id={r.owner_id as string | null} /> },
  { key: "due_date", header: "Due", kind: "date" },
  { key: "generated_by", header: "Source", kind: "badge", hidden: true },
];

export default function TreatmentsPage() {
  const [open, setOpen] = React.useState<Row | null>(null);
  const [cmp, setCmp] = React.useState<Row[] | null>(null);
  return (
    <>
      <PageHeader
        title="Treatment plans"
        description="Proposed options for assessed risks. Review, compare alternatives, adjust estimates, approve or reject, assign owners and track verification. Recommendations are advisory; the platform never changes your systems."
      />
      <ResourceTable
        queryKey="treatments" endpoint="/treatments" columns={COLUMNS} onRowOpen={setOpen} exportName="treatment-plans"
        filters={[{ key: "kind", label: "Option", options: TREATMENT_KINDS }, { key: "status", label: "Status", options: TREATMENT_STATUS }]}
        bulk={(rows) => <Button size="xs" variant="outline" disabled={rows.length < 2} onClick={() => setCmp(rows)}><GitCompare /> Compare{rows.length < 2 ? " (select 2+)" : ""}</Button>}
        emptyTitle="No treatment options yet"
        emptyDescription={<>Options are generated for reviewed risks. <Link className="underline" href="/risks">Open a risk in the register</Link> and generate its treatment options.</>}
        emptyAction={{ label: "Open risk register", href: "/risks" }}
      />
      <TreatmentSheet row={open} onClose={() => setOpen(null)} />
      <Dialog open={!!cmp} onOpenChange={(o) => !o && setCmp(null)}>
        <DialogContent className="sm:max-w-4xl">
          <DialogHeader><DialogTitle>Compare alternatives</DialogTitle><DialogDescription>Unknown estimates are shown as “—”, never filled in.</DialogDescription></DialogHeader>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead><tr className="border-b text-left"><th className="p-2 font-normal text-muted-foreground">Attribute</th>{cmp?.map((r) => <th key={r.id} className="p-2 font-medium">{label(r.kind)}</th>)}</tr></thead>
              <tbody>
                {([
                  ["Description", (r: Row) => String(r.description ?? "—")],
                  ["Status", (r: Row) => <StatusBadge value={r.status} />],
                  ["Effort low / expected / high", (r: Row) => [r.effort_low, r.effort_expected, r.effort_high].map((x) => fmtNum(x, 1)).join(" / ")],
                  ["Cost range", (r: Row) => `${fmtMoney(r.cost_low)} – ${fmtMoney(r.cost_high)}`],
                  ["Expected risk reduction", (r: Row) => fmtNum(r.expected_risk_reduction, 2)],
                  ["Eliminates legacy status", (r: Row) => (r.eliminates_legacy ? "Yes" : "No")],
                  ["Due", (r: Row) => fmtDate(r.due_date)],
                ] as [string, (r: Row) => React.ReactNode][]).map(([name, fn]) => (
                  <tr key={name} className="border-b last:border-0 align-top"><th className="p-2 text-left font-normal text-muted-foreground">{name}</th>{cmp?.map((r) => <td key={r.id} className="p-2">{fn(r)}</td>)}</tr>))}
              </tbody>
            </table>
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}
