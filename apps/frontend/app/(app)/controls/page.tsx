"use client";

import * as React from "react";
import { Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PageHeader } from "@/components/app/page-header";
import { ResourceTable, type ColumnSpec } from "@/components/app/resource-table";
import { ApiFormDialog, type FieldSpec } from "@/components/app/api-form-dialog";
import { hasRole } from "@/lib/api";
import { useAuth } from "@/lib/auth";

const CONTROL_COLS: ColumnSpec[] = [{ key: "name", header: "Control" }, { key: "catalogue", header: "Catalogue" }, { key: "control_ref", header: "Reference", kind: "mono" }, { key: "description", header: "Description", hidden: true }];
const ASSESS_COLS: ColumnSpec[] = [
  { key: "control.name|control_name|control_id", header: "Control" }, { key: "asset.name|asset_name|asset_id", header: "Asset" },
  { key: "claimed", header: "Claimed", kind: "bool" }, { key: "effectiveness", header: "Effectiveness", kind: "badge" },
  { key: "effectiveness_evidenced", header: "Evidenced", kind: "bool" }, { key: "assessed_at", header: "Assessed", kind: "datetime" },
];
const FIELDS: FieldSpec[] = [{ name: "name", label: "Control name", required: true }, { name: "catalogue", label: "Catalogue", hint: "e.g. ISM, Essential Eight" }, { name: "control_ref", label: "Reference" }, { name: "description", label: "Description", type: "textarea" }];

export default function ControlsPage() {
  const { org } = useAuth();
  const [add, setAdd] = React.useState(false);
  const canEdit = hasRole(org?.role, "analyst");
  return (
    <>
      <PageHeader title="Security controls" description="Controls claimed and assessed against assets. Only controls with evidenced effectiveness reduce residual risk — a claimed control with no evidence does not." />
      <Tabs defaultValue="controls">
        <TabsList className="mb-3"><TabsTrigger value="controls">Control catalogue</TabsTrigger><TabsTrigger value="assessments">Control assessments</TabsTrigger></TabsList>
        <TabsContent value="controls"><ResourceTable queryKey="controls" endpoint="/controls" columns={CONTROL_COLS} exportName="controls" toolbar={canEdit ? <Button size="sm" variant="outline" onClick={() => setAdd(true)}><Plus /> Add control</Button> : null} emptyTitle="No controls recorded" emptyDescription="Add the controls protecting your systems, then assess their effectiveness with evidence." emptyAction={canEdit ? { label: "Add control", onClick: () => setAdd(true) } : undefined} /></TabsContent>
        <TabsContent value="assessments"><ResourceTable queryKey="control-assessments" endpoint="/controls/assessments" columns={ASSESS_COLS} exportName="control-assessments" filters={[{ key: "effectiveness", label: "Effectiveness", options: ["effective", "partial", "ineffective", "unknown"] }]} emptyTitle="No control assessments" emptyDescription="Assess a control against an asset and attach evidence to have it count toward residual risk." /></TabsContent>
      </Tabs>
      <ApiFormDialog open={add} onOpenChange={setAdd} title="Add control" fields={FIELDS} endpoint="/controls" invalidate={[["controls"]]} success="Control added" />
    </>
  );
}
