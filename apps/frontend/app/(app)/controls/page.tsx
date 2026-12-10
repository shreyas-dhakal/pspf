"use client";

import * as React from "react";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PageHeader } from "@/components/app/page-header";
import { ResourceTable, type ColumnSpec } from "@/components/app/resource-table";
import { ApiFormDialog, type FieldSpec } from "@/components/app/api-form-dialog";
import { Field } from "@/components/app/field";
import { api, hasRole, type Row } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useOrgMutation } from "@/lib/hooks";
import { isUuid, parseIds } from "@/lib/ids";
import { label } from "@/lib/format";

const CONTROL_COLS: ColumnSpec[] = [{ key: "name", header: "Control" }, { key: "catalogue", header: "Catalogue" }, { key: "control_ref", header: "Reference", kind: "mono" }, { key: "description", header: "Description", hidden: true }];
const ASSESS_COLS: ColumnSpec[] = [
  { key: "control_id", header: "Control", kind: "mono" }, { key: "asset_id", header: "Asset", kind: "mono" },
  { key: "claimed", header: "Claimed", kind: "bool" }, { key: "effectiveness", header: "Effectiveness", kind: "badge" },
  { key: "effectiveness_evidenced", header: "Evidenced", kind: "bool" }, { key: "assessed_at|created_at", header: "Assessed", kind: "datetime" },
];
const FIELDS: FieldSpec[] = [{ name: "name", label: "Control name", required: true }, { name: "catalogue", label: "Catalogue", hint: "e.g. ISM, Essential Eight" }, { name: "control_ref", label: "Reference" }, { name: "description", label: "Description", type: "textarea" }];

export default function ControlsPage() {
  const { org } = useAuth();
  const [add, setAdd] = React.useState(false);
  const [assess, setAssess] = React.useState<Row | null>(null);
  const canEdit = hasRole(org?.role, "analyst");
  return (
    <>
      <PageHeader title="Security controls" description="Controls claimed and assessed against assets. Only controls with evidenced effectiveness reduce residual risk — a claimed control with no evidence does not. Select a control to record an assessment." />
      <Tabs defaultValue="controls">
        <TabsList className="mb-3"><TabsTrigger value="controls">Control catalogue</TabsTrigger><TabsTrigger value="assessments">Control assessments</TabsTrigger></TabsList>
        <TabsContent value="controls"><ResourceTable queryKey="controls" endpoint="/controls" columns={CONTROL_COLS} onRowOpen={canEdit ? setAssess : undefined} exportName="controls" toolbar={canEdit ? <Button size="sm" variant="outline" onClick={() => setAdd(true)}><Plus /> Add control</Button> : null} emptyTitle="No controls recorded" emptyDescription="Add the controls protecting your systems, then assess their effectiveness with evidence." emptyAction={canEdit ? { label: "Add control", onClick: () => setAdd(true) } : undefined} /></TabsContent>
        <TabsContent value="assessments"><ResourceTable queryKey="control-assessments" endpoint="/controls/assessments" columns={ASSESS_COLS} exportName="control-assessments" filters={[{ key: "effectiveness", label: "Effectiveness", options: ["effective", "partial", "ineffective", "unknown"] }]} emptyTitle="No control assessments" emptyDescription="Select a control in the catalogue and record an assessment, attaching evidence for effectiveness claims." /></TabsContent>
      </Tabs>
      <ApiFormDialog open={add} onOpenChange={setAdd} title="Add control" fields={FIELDS} endpoint="/controls" invalidate={[["controls"]]} success="Control added" />
      {assess && <AssessDialog control={assess} onClose={() => setAssess(null)} />}
    </>
  );
}

function AssessDialog({ control, onClose }: { control: Row; onClose: () => void }) {
  const [asset, setAsset] = React.useState("");
  const [claimed, setClaimed] = React.useState(true);
  const [eff, setEff] = React.useState("unknown");
  const [evidenced, setEvidenced] = React.useState(false);
  const [ev, setEv] = React.useState("");
  const parsed = parseIds(ev);
  const m = useOrgMutation(() => api(`/controls/${control.id}/assessments`, { body: { asset_id: asset || null, claimed, effectiveness: eff, effectiveness_evidenced: evidenced, evidence_ids: parsed.ids } }), { invalidate: [["control-assessments"], ["risks"]], success: "Assessment recorded", onSuccess: onClose });
  const invalid = (!!asset && !isUuid(asset)) || parsed.invalid.length > 0 || (evidenced && parsed.ids.length === 0);
  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent><DialogHeader><DialogTitle>Assess “{String(control.name)}”</DialogTitle><DialogDescription>Assessments are appended; earlier ones are kept. Marking effectiveness as evidenced requires evidence IDs.</DialogDescription></DialogHeader>
        <div className="space-y-3">
          <Field id="ca-asset" label="Asset ID (optional)" hint="Leave blank for an organisation-wide control" error={asset && !isUuid(asset) ? "Enter a valid asset ID" : undefined}><Input id="ca-asset" value={asset} onChange={(e) => setAsset(e.target.value)} /></Field>
          <div className="flex items-center gap-2"><Checkbox id="ca-cl" checked={claimed} onCheckedChange={(c) => setClaimed(!!c)} /><Label htmlFor="ca-cl" className="font-normal">Control is claimed to be in place</Label></div>
          <Field id="ca-eff" label="Effectiveness"><Select value={eff} onValueChange={(v) => setEff(v ?? "unknown")}><SelectTrigger id="ca-eff" className="w-full"><SelectValue>{(v: string) => label(v)}</SelectValue></SelectTrigger><SelectContent>{["effective", "partial", "ineffective", "unknown"].map((x) => <SelectItem key={x} value={x}>{label(x)}</SelectItem>)}</SelectContent></Select></Field>
          <div className="flex items-center gap-2"><Checkbox id="ca-evd" checked={evidenced} onCheckedChange={(c) => setEvidenced(!!c)} /><Label htmlFor="ca-evd" className="font-normal">Effectiveness is supported by evidence</Label></div>
          <Field id="ca-ev" label={`Evidence IDs${evidenced ? " *" : ""}`} hint="Comma-separated, from the evidence explorer" error={parsed.invalid.length ? `Not valid IDs: ${parsed.invalid.join(", ")}` : undefined}><Input id="ca-ev" value={ev} onChange={(e) => setEv(e.target.value)} /></Field>
        </div>
        <DialogFooter><Button variant="outline" onClick={onClose}>Cancel</Button><Button disabled={invalid || m.isPending} onClick={() => m.mutate()}>Record assessment</Button></DialogFooter></DialogContent>
    </Dialog>
  );
}
