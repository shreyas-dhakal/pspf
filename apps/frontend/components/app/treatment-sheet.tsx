"use client";

import * as React from "react";
import { Paperclip, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Field } from "@/components/app/field";
import { EmptyState } from "@/components/app/states";
import { StatusBadge } from "@/components/app/badges";
import { KeyValues } from "@/components/app/key-values";
import { api, hasRole, type Row } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useOrgMutation, useOrgQuery } from "@/lib/hooks";
import { fmtDate, fmtDateTime, label, asArray } from "@/lib/format";
import { isUuid, parseIds } from "@/lib/ids";

type Obj = Record<string, unknown>;

/** Owner selection: the API requires a user id that is a member of the organisation. */
function OwnerInput({ id, value, onChange, disabled }: { id: string; value: string; onChange: (v: string) => void; disabled?: boolean }) {
  const { me } = useAuth();
  return (
    <div className="space-y-1">
      <div className="flex gap-2">
        <Input id={id} value={value} disabled={disabled} onChange={(e) => onChange(e.target.value)} placeholder="User ID (UUID)" aria-invalid={!!value && !isUuid(value)} />
        {me && <Button type="button" size="sm" variant="outline" disabled={disabled} onClick={() => onChange(me.id)}>Me</Button>}
      </div>
      {value && !isUuid(value) && <p role="alert" className="text-xs text-destructive">Enter a valid user ID.</p>}
    </div>
  );
}

export function TreatmentSheet({ row, onClose }: { row: Row | null; onClose: () => void }) {
  const { org } = useAuth();
  const canEdit = hasRole(org?.role, "analyst");
  const canApprove = hasRole(org?.role, "approver");
  const detail = useOrgQuery<Row>(["treatment", row?.id], row ? `/treatments/${row.id}` : null);
  const d = (detail.data ?? row ?? {}) as Row;
  const details = (d.details ?? {}) as Obj;
  const actions = asArray<Row>(d.actions);
  const approvals = asArray<Row>(d.approvals);
  const editable = d.status === "proposed" || d.status === "rejected";

  /* ---- decision ---- */
  const [comment, setComment] = React.useState("");
  const [expires, setExpires] = React.useState("");
  const decide = useOrgMutation(
    (decision: "approved" | "rejected" | "requested") => api(`/treatments/${row!.id}/review`, { body: { decision, comment, expires_on: expires || null } }),
    { invalidate: [["treatments"], ["treatment"]], success: "Decision recorded", onSuccess: () => { setComment(""); setExpires(""); } },
  );

  /* ---- estimates / owner ---- */
  const [f, setF] = React.useState<Record<string, string>>({});
  React.useEffect(() => {
    setF({
      effort_low: str(d.effort_low), effort_expected: str(d.effort_expected), effort_high: str(d.effort_high),
      cost_low: str(d.cost_low), cost_expected: str(details.cost_expected), cost_high: str(d.cost_high),
      duration_weeks: str(details.duration_weeks), expected_risk_reduction: str(d.expected_risk_reduction),
      expected_remaining_risk: str(details.expected_remaining_risk),
      owner_id: str(d.owner_id), due_date: str(d.due_date), evidence: asArray<string>(details.estimate_evidence_ids).join(", "),
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [row?.id, detail.data]);
  const set = (k: string) => (v: string) => setF((s) => ({ ...s, [k]: v }));
  const parsed = parseIds(f.evidence ?? "");
  const estimateKeys = ["effort_low", "effort_expected", "effort_high", "cost_low", "cost_expected", "cost_high", "duration_weeks", "expected_risk_reduction"] as const;
  const bad = estimateKeys.filter((k) => f[k] && (!Number.isFinite(Number(f[k])) || Number(f[k]) < 0));
  const ordered = (a: string, b: string, c: string) => { const v = [f[a], f[b], f[c]].filter((x) => x !== "" && x !== undefined).map(Number); return v.every((x, i) => i === 0 || x >= v[i - 1]); };
  const orderErr = !ordered("effort_low", "effort_expected", "effort_high") ? "Effort must be ordered low ≤ expected ≤ high." : !ordered("cost_low", "cost_expected", "cost_high") ? "Cost must be ordered low ≤ expected ≤ high." : null;
  const estimatesChanged = estimateKeys.some((k) => (f[k] ?? "") !== str(k in d ? d[k] : details[k])) || (f.expected_remaining_risk ?? "") !== str(details.expected_remaining_risk);
  const needsEvidence = estimatesChanged && parsed.ids.length === 0;
  const save = useOrgMutation(
    () => {
      const body: Obj = {};
      const numKeys = estimateKeys.filter((k) => f[k] !== "" && f[k] !== undefined);
      if (estimatesChanged) {
        for (const k of numKeys) body[k] = Number(f[k]);
        if (f.expected_remaining_risk) body.expected_remaining_risk = f.expected_remaining_risk;
        body.estimate_evidence_ids = parsed.ids;
      }
      if ((f.owner_id ?? "") !== str(d.owner_id)) body.owner_id = f.owner_id || null;
      if ((f.due_date ?? "") !== str(d.due_date)) body.due_date = f.due_date || null;
      return api(`/treatments/${row!.id}`, { method: "PATCH", body });
    },
    { invalidate: [["treatments"], ["treatment"]], success: "Saved" },
  );
  const [newAction, setNewAction] = React.useState(false);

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
              <KeyValues data={{ ...d, ...details }} fields={[{ key: "justification" }, { key: "generated_by", label: "Generated by", kind: "badge" }, { key: "eliminates_legacy", label: "Eliminates legacy status" }, { key: "expected_risk_reduction", label: "Expected risk reduction" }, { key: "expected_remaining_risk", label: "Expected remaining risk" }, { key: "prerequisites", kind: "json" }, { key: "verification", kind: "json" }, { key: "rollback", kind: "json" }]} />
              <p className="text-xs text-muted-foreground">Recommendations are advisory. Unavailable estimates are shown as unknown rather than guessed.</p>
              {approvals.length > 0 && <section><h3 className="mb-1 text-sm font-medium">Decision history</h3><ol className="space-y-2 border-l pl-3">{approvals.map((a) => <li key={String(a.id)} className="text-sm"><div className="flex items-center gap-2"><StatusBadge value={a.decision} /><span className="text-xs text-muted-foreground">{fmtDateTime(a.created_at)}</span></div>{a.comment ? <p className="text-muted-foreground">{String(a.comment)}</p> : null}</li>)}</ol></section>}
              {canApprove ? (
                <div className="space-y-2 rounded-lg border p-3">
                  <Label htmlFor="tr-just">Decision comment *</Label>
                  <Textarea id="tr-just" rows={2} value={comment} onChange={(e) => setComment(e.target.value)} />
                  {d.kind === "accept" && <Field id="tr-exp" label="Risk acceptance expiry (required to approve)"><Input id="tr-exp" type="date" value={expires} onChange={(e) => setExpires(e.target.value)} /></Field>}
                  <div className="flex flex-wrap gap-2">
                    <Button size="sm" disabled={!comment.trim() || decide.isPending || (d.kind === "accept" && !expires)} onClick={() => decide.mutate("approved")}>Approve</Button>
                    <Button size="sm" variant="outline" disabled={!comment.trim() || decide.isPending} onClick={() => decide.mutate("rejected")}>Reject</Button>
                    {d.status === "rejected" && <Button size="sm" variant="ghost" disabled={!comment.trim() || decide.isPending} onClick={() => decide.mutate("requested")}>Re-open for review</Button>}
                  </div>
                </div>
              ) : <p className="text-xs text-muted-foreground">Approving or rejecting requires the approver role.</p>}
            </TabsContent>

            <TabsContent value="estimates">
              {!editable && <p className="mb-3 rounded-md bg-muted p-2 text-xs text-muted-foreground">Estimates are locked once a decision is made. Owner and due date can still change.</p>}
              <form className="grid gap-3 sm:grid-cols-3" noValidate onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
                {([["effort_low", "Effort low (person-days)"], ["effort_expected", "Effort expected"], ["effort_high", "Effort high"], ["cost_low", "Cost low"], ["cost_expected", "Cost expected"], ["cost_high", "Cost high"], ["duration_weeks", "Duration (weeks)"], ["expected_risk_reduction", "Expected risk reduction"]] as const).map(([k, l]) => (
                  <Field key={k} id={`e-${k}`} label={l} error={bad.includes(k) ? "Must be a number ≥ 0" : undefined}><Input id={`e-${k}`} type="number" step="any" min={0} disabled={!canEdit || !editable} value={f[k] ?? ""} onChange={(e) => set(k)(e.target.value)} /></Field>))}
                <Field id="e-rem" label="Expected remaining risk" className="sm:col-span-3"><Input id="e-rem" disabled={!canEdit || !editable} value={f.expected_remaining_risk ?? ""} onChange={(e) => set("expected_remaining_risk")(e.target.value)} /></Field>
                <Field id="e-ev" label="Estimate evidence IDs" hint="Required when estimates change. Comma-separated evidence IDs from the evidence explorer." error={parsed.invalid.length ? `Not valid IDs: ${parsed.invalid.join(", ")}` : needsEvidence ? "Evidence is required to change estimates." : undefined} className="sm:col-span-3"><Input id="e-ev" disabled={!canEdit || !editable} value={f.evidence ?? ""} onChange={(e) => set("evidence")(e.target.value)} /></Field>
                <Field id="e-owner" label="Responsible owner" className="sm:col-span-2"><OwnerInput id="e-owner" value={f.owner_id ?? ""} onChange={set("owner_id")} disabled={!canEdit} /></Field>
                <Field id="e-due" label="Due date"><Input id="e-due" type="date" disabled={!canEdit} value={f.due_date ?? ""} onChange={(e) => set("due_date")(e.target.value)} /></Field>
                {orderErr && <p role="alert" className="text-xs text-destructive sm:col-span-3">{orderErr}</p>}
                {canEdit && <div className="sm:col-span-3"><Button type="submit" size="sm" disabled={save.isPending || bad.length > 0 || !!orderErr || parsed.invalid.length > 0 || needsEvidence || (!!f.owner_id && !isUuid(f.owner_id))}>Save changes</Button></div>}
              </form>
            </TabsContent>

            <TabsContent value="track" className="space-y-3">
              {canEdit && (d.status === "approved" || d.status === "in_progress") && d.kind !== "accept" && <Button size="sm" variant="outline" onClick={() => setNewAction(true)}><Plus /> Add action</Button>}
              {(d.status === "proposed" || d.status === "rejected") && <p className="text-sm text-muted-foreground">Implementation tracking starts once the option is approved.</p>}
              {actions.length === 0 ? <EmptyState title="No implementation actions" description="Add actions after approval, assign owners and due dates, then verify each with evidence." /> : (
                <ul className="space-y-2">{actions.map((a) => <ActionRow key={String(a.id)} action={a} treatmentId={row!.id} canEdit={canEdit} />)}</ul>)}
            </TabsContent>
          </Tabs>
        </div>
        {row && <NewActionDialog open={newAction} onOpenChange={setNewAction} treatmentId={row.id} />}
      </SheetContent>
    </Sheet>
  );
}

const str = (v: unknown) => (v === null || v === undefined ? "" : String(v));

function NewActionDialog({ open, onOpenChange, treatmentId }: { open: boolean; onOpenChange: (o: boolean) => void; treatmentId: string }) {
  const [description, setDescription] = React.useState("");
  const [owner, setOwner] = React.useState("");
  const [due, setDue] = React.useState("");
  const m = useOrgMutation(() => api(`/treatments/${treatmentId}/actions`, { body: { description, owner_id: owner || null, due_date: due || null } }), { invalidate: [["treatment"], ["treatments"]], success: "Action added", onSuccess: () => { onOpenChange(false); setDescription(""); setOwner(""); setDue(""); } });
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent><DialogHeader><DialogTitle>Add implementation action</DialogTitle><DialogDescription>Owners must be members of this organisation.</DialogDescription></DialogHeader>
        <div className="space-y-3">
          <Field id="na-d" label="Description *"><Textarea id="na-d" rows={2} value={description} onChange={(e) => setDescription(e.target.value)} /></Field>
          <Field id="na-o" label="Responsible owner"><OwnerInput id="na-o" value={owner} onChange={setOwner} /></Field>
          <Field id="na-due" label="Due date"><Input id="na-due" type="date" value={due} onChange={(e) => setDue(e.target.value)} /></Field>
        </div>
        <DialogFooter><Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button><Button disabled={!description.trim() || (!!owner && !isUuid(owner)) || m.isPending} onClick={() => m.mutate()}>Add</Button></DialogFooter></DialogContent>
    </Dialog>
  );
}

function ActionRow({ action, treatmentId, canEdit }: { action: Row; treatmentId: string; canEdit: boolean }) {
  const [verify, setVerify] = React.useState(false);
  const upd = useOrgMutation((status: string) => api(`/treatments/${treatmentId}/actions/${action.id}`, { method: "PATCH", body: { status } }), { invalidate: [["treatment"], ["treatments"]], success: "Action updated" });
  return (
    <li className="space-y-2 rounded-lg border p-3 text-sm">
      <div className="flex items-start justify-between gap-2"><span>{String(action.description)}</span><StatusBadge value={action.status} /></div>
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground"><span>Due {fmtDate(action.due_date)}</span><span>Owner {action.owner_id ? String(action.owner_id).slice(0, 8) : "unassigned"}</span>{action.verification_evidence_id ? <span className="flex items-center gap-1"><Paperclip className="size-3" /> verified with evidence {String(action.verification_evidence_id).slice(0, 8)}</span> : <span>No verification evidence</span>}</div>
      {canEdit && (
        <div className="flex flex-wrap items-center gap-2">
          <Select value={String(action.status ?? "")} onValueChange={(v) => { if (!v) return; if (v === "verified") setVerify(true); else upd.mutate(v); }}>
            <SelectTrigger size="sm" className="w-36" aria-label="Action status"><SelectValue>{(v: string) => label(v)}</SelectValue></SelectTrigger>
            <SelectContent>{["todo", "in_progress", "implemented", "verified"].map((s) => <SelectItem key={s} value={s}>{label(s)}</SelectItem>)}</SelectContent>
          </Select>
        </div>)}
      <VerifyDialog open={verify} onOpenChange={setVerify} treatmentId={treatmentId} actionId={String(action.id)} />
    </li>
  );
}

/** Verification needs evidence: upload a new file (creates an evidence record) or reference an existing record. */
function VerifyDialog({ open, onOpenChange, treatmentId, actionId }: { open: boolean; onOpenChange: (o: boolean) => void; treatmentId: string; actionId: string }) {
  const [file, setFile] = React.useState<File | null>(null);
  const [evId, setEvId] = React.useState("");
  const m = useOrgMutation(
    async () => {
      let id = evId.trim();
      if (!id && file) { const f = new FormData(); f.append("file", file); f.append("title", `Verification: ${file.name}`); f.append("target_type", "treatment"); f.append("target_id", treatmentId); const ev = await api<{ id: string }>("/evidence/manual", { form: f }); id = ev.id; }
      return api(`/treatments/${treatmentId}/actions/${actionId}`, { method: "PATCH", body: { status: "verified", verification_evidence_id: id } });
    },
    { invalidate: [["treatment"], ["treatments"], ["evidence"]], success: "Action verified", onSuccess: () => onOpenChange(false) },
  );
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent><DialogHeader><DialogTitle>Verify with evidence</DialogTitle><DialogDescription>An action cannot be marked verified without evidence.</DialogDescription></DialogHeader>
        <div className="space-y-3">
          <Field id="vf-file" label="Upload verification evidence"><Input id="vf-file" type="file" onChange={(e) => setFile(e.target.files?.[0] ?? null)} /></Field>
          <p className="text-center text-xs text-muted-foreground">or</p>
          <Field id="vf-id" label="Existing evidence ID" error={evId && !isUuid(evId) ? "Enter a valid evidence ID" : undefined}><Input id="vf-id" value={evId} onChange={(e) => setEvId(e.target.value)} /></Field>
        </div>
        <DialogFooter><Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button><Button disabled={m.isPending || (!file && !isUuid(evId)) || (!!evId && !isUuid(evId))} onClick={() => m.mutate()}>Mark verified</Button></DialogFooter></DialogContent>
    </Dialog>
  );
}
