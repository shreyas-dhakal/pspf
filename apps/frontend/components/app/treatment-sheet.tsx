"use client";

import * as React from "react";
import { z } from "zod";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { Paperclip, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Field } from "@/components/app/field";
import { EmptyState, QueryBoundary } from "@/components/app/states";
import { StatusBadge } from "@/components/app/badges";
import { KeyValues } from "@/components/app/key-values";
import { api, hasRole, type Row } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useOrgMutation, useOrgQuery } from "@/lib/hooks";
import { fmtDate, label, asArray } from "@/lib/format";

const num = z.preprocess((v) => (v === "" || v === null || v === undefined || Number.isNaN(v) ? undefined : Number(v)), z.number().min(0, "Must be 0 or more").optional());
const estimateSchema = z.object({ effort_low: num, effort_expected: num, effort_high: num, cost_low: num, cost_high: num, owner: z.string().optional(), due_date: z.string().optional() })
  .refine((v) => v.effort_low === undefined || v.effort_expected === undefined || v.effort_low <= v.effort_expected, { path: ["effort_expected"], message: "Expected effort must be ≥ low" })
  .refine((v) => v.effort_expected === undefined || v.effort_high === undefined || v.effort_expected <= v.effort_high, { path: ["effort_high"], message: "High effort must be ≥ expected" })
  .refine((v) => v.cost_low === undefined || v.cost_high === undefined || v.cost_low <= v.cost_high, { path: ["cost_high"], message: "High cost must be ≥ low" });
type EstimateValues = z.input<typeof estimateSchema>;

export function TreatmentSheet({ row, onClose }: { row: Row | null; onClose: () => void }) {
  const { org } = useAuth();
  const canEdit = hasRole(org?.role, "analyst");
  const canApprove = hasRole(org?.role, "approver");
  const detail = useOrgQuery<Row>(["treatment", row?.id], row ? `/treatments/${row.id}` : null);
  const d = (detail.data ?? row ?? {}) as Row;
  const [justification, setJustification] = React.useState("");

  const decide = useOrgMutation(
    (status: "approved" | "rejected") => api(`/treatments/${row!.id}`, { method: "PATCH", body: { status, justification } }),
    { invalidate: [["treatments"], ["treatment"]], success: "Decision recorded", onSuccess: () => setJustification("") },
  );
  const progress = useOrgMutation(
    (status: string) => api(`/treatments/${row!.id}`, { method: "PATCH", body: { status } }),
    { invalidate: [["treatments"], ["treatment"]], success: "Status updated" },
  );

  const form = useForm<EstimateValues>({ resolver: zodResolver(estimateSchema) as never });
  React.useEffect(() => {
    form.reset({
      effort_low: (d.effort_low as number) ?? undefined, effort_expected: (d.effort_expected as number) ?? undefined, effort_high: (d.effort_high as number) ?? undefined,
      cost_low: (d.cost_low as number) ?? undefined, cost_high: (d.cost_high as number) ?? undefined,
      owner: String((d.owner_name as string) ?? d.owner_id ?? ""), due_date: (d.due_date as string) ?? "",
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [row?.id, detail.data]);
  const save = useOrgMutation(
    (v: z.output<typeof estimateSchema>) => api(`/treatments/${row!.id}`, { method: "PATCH", body: { ...v, owner: v.owner || null, due_date: v.due_date || null } }),
    { invalidate: [["treatments"], ["treatment"]], success: "Estimates saved" },
  );
  const errs = form.formState.errors;
  const reg = (n: keyof EstimateValues) => form.register(n as never);
  const actions = useOrgQuery<Row[]>(["treatment", row?.id, "actions"], row ? `/treatments/${row.id}/actions` : null, { select: (r) => asArray<Row>((r as { items?: unknown })?.items ?? r) });

  return (
    <Sheet open={!!row} onOpenChange={(o) => !o && onClose()}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-2xl">
        <SheetHeader>
          <SheetTitle className="flex items-center gap-2">{label(d.kind)} <StatusBadge value={d.status} /></SheetTitle>
          <SheetDescription>{String(d.description ?? "")}</SheetDescription>
        </SheetHeader>
        <div className="px-4 pb-6">
          <Tabs defaultValue="review">
            <TabsList className="mb-3"><TabsTrigger value="review">Review</TabsTrigger><TabsTrigger value="estimates">Estimates &amp; owner</TabsTrigger><TabsTrigger value="track">Implementation</TabsTrigger></TabsList>
            <TabsContent value="review" className="space-y-4">
              <KeyValues data={d} fields={[{ key: "justification" }, { key: "generated_by", label: "Generated by", kind: "badge" }, { key: "eliminates_legacy", label: "Eliminates legacy" }, { key: "expected_risk_reduction", label: "Expected risk reduction" }, { key: "details", kind: "json" }]} />
              <p className="text-xs text-muted-foreground">Recommendations are advisory. Unavailable estimates are shown as unknown rather than guessed.</p>
              {canApprove ? (
                <div className="space-y-2 rounded-lg border p-3">
                  <Label htmlFor="tr-just">Decision justification</Label>
                  <Textarea id="tr-just" rows={2} value={justification} onChange={(e) => setJustification(e.target.value)} />
                  <div className="flex gap-2">
                    <Button size="sm" disabled={!justification.trim() || decide.isPending} onClick={() => decide.mutate("approved")}>Approve</Button>
                    <Button size="sm" variant="outline" disabled={!justification.trim() || decide.isPending} onClick={() => decide.mutate("rejected")}>Reject</Button>
                  </div>
                </div>
              ) : <p className="text-xs text-muted-foreground">Approving or rejecting requires the approver role.</p>}
            </TabsContent>
            <TabsContent value="estimates">
              <form className="grid gap-3 sm:grid-cols-2" noValidate onSubmit={form.handleSubmit((v) => save.mutate(estimateSchema.parse(v)))}>
                {([["effort_low", "Effort low (person-days)"], ["effort_expected", "Effort expected"], ["effort_high", "Effort high"], ["cost_low", "Cost low"], ["cost_high", "Cost high"]] as const).map(([n, l]) => (
                  <Field key={n} id={`e-${n}`} label={l} error={errs[n]?.message as string | undefined}><Input id={`e-${n}`} type="number" step="any" disabled={!canEdit} {...reg(n)} /></Field>))}
                <Field id="e-owner" label="Responsible owner" hint="User email or id" error={errs.owner?.message}><Input id="e-owner" disabled={!canEdit} {...reg("owner")} /></Field>
                <Field id="e-due" label="Due date"><Input id="e-due" type="date" disabled={!canEdit} {...reg("due_date")} /></Field>
                {canEdit && <div className="sm:col-span-2"><Button type="submit" size="sm" disabled={save.isPending}>Save changes</Button></div>}
              </form>
            </TabsContent>
            <TabsContent value="track" className="space-y-3">
              {canEdit && (
                <div className="flex items-center gap-2 text-sm"><span className="text-muted-foreground">Overall status</span>
                  <Select value={String(d.status ?? "")} onValueChange={(v) => v && progress.mutate(v)}>
                    <SelectTrigger size="sm" className="w-44" aria-label="Treatment status"><SelectValue>{(v: string) => label(v)}</SelectValue></SelectTrigger>
                    <SelectContent>{["proposed", "approved", "rejected", "in_progress", "implemented", "verified"].map((s) => <SelectItem key={s} value={s}>{label(s)}</SelectItem>)}</SelectContent>
                  </Select></div>)}
              <QueryBoundary query={actions} isEmpty={(a) => a.length === 0} empty={<EmptyState title="No implementation actions" description="Actions are created when a treatment is approved and broken into steps." />}>
                {(rows) => <ul className="space-y-2">{rows.map((a) => <ActionRow key={a.id} action={a} treatmentId={row!.id} canEdit={canEdit} />)}</ul>}
              </QueryBoundary>
            </TabsContent>
          </Tabs>
        </div>
      </SheetContent>
    </Sheet>
  );
}

function ActionRow({ action, treatmentId, canEdit }: { action: Row; treatmentId: string; canEdit: boolean }) {
  const upd = useOrgMutation((status: string) => api(`/treatments/${treatmentId}/actions/${action.id}`, { method: "PATCH", body: { status } }), { invalidate: [["treatment"]], success: "Action updated" });
  const up = useOrgMutation((file: File) => { const form = new FormData(); form.append("file", file); return api(`/treatments/${treatmentId}/actions/${action.id}/evidence`, { form }); }, { invalidate: [["treatment"], ["evidence"]], success: "Verification evidence attached" });
  return (
    <li className="space-y-2 rounded-lg border p-3 text-sm">
      <div className="flex items-start justify-between gap-2"><span>{String(action.description)}</span><StatusBadge value={action.status} /></div>
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground"><span>Due {fmtDate(action.due_date)}</span>{action.verification_evidence_id ? <span className="flex items-center gap-1"><Paperclip className="size-3" /> verification attached</span> : <span>No verification evidence</span>}</div>
      {canEdit && (
        <div className="flex flex-wrap items-center gap-2">
          <Select value={String(action.status ?? "")} onValueChange={(v) => v && upd.mutate(v)}>
            <SelectTrigger size="sm" className="w-36" aria-label="Action status"><SelectValue>{(v: string) => label(v)}</SelectValue></SelectTrigger>
            <SelectContent>{["todo", "in_progress", "blocked", "done"].map((s) => <SelectItem key={s} value={s}>{label(s)}</SelectItem>)}</SelectContent>
          </Select>
          <label className="inline-flex cursor-pointer items-center gap-1 rounded-md border px-2 py-1 text-xs hover:bg-muted"><Upload className="size-3" /> Attach evidence
            <input type="file" className="sr-only" onChange={(e) => { const f = e.target.files?.[0]; if (f) up.mutate(f); e.target.value = ""; }} /></label>
        </div>)}
    </li>
  );
}
