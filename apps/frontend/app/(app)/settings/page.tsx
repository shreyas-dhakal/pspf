"use client";

import * as React from "react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { PageHeader, Section } from "@/components/app/page-header";
import { QueryBoundary } from "@/components/app/states";
import { KeyValues } from "@/components/app/key-values";
import { StatusBadge } from "@/components/app/badges";
import { api, hasRole } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useOrgMutation, useOrgQuery } from "@/lib/hooks";
import { label } from "@/lib/format";

export default function SettingsPage() {
  const { me, org, scopes } = useAuth();
  const settings = useOrgQuery<Record<string, unknown>>(["settings"], "/settings");
  const matrix = useOrgQuery<Record<string, unknown>>(["risk-matrix"], "/risks/matrix");
  const canAdmin = hasRole(org?.role, "admin");
  return (
    <>
      <PageHeader title="Settings" description="Account, organisation and assessment configuration." />
      <Section title="Account"><KeyValues data={{ email: me?.email, display_name: me?.display_name, role: org?.role }} fields={[{ key: "display_name", label: "Name" }, { key: "email" }, { key: "role", label: "Role in this organisation", kind: "badge" }]} /></Section>
      <Section title="Organisation" actions={<Button size="xs" variant="outline" render={<Link href="/onboarding" />}>New organisation or scope</Button>}>
        <KeyValues data={{ name: org?.name, id: org?.id }} fields={[{ key: "name" }, { key: "id", label: "Organisation ID", kind: "mono" }]} />
        <h3 className="mb-1 mt-4 text-xs font-medium text-muted-foreground">Assessment scopes</h3>
        {scopes.length === 0 ? <p className="text-sm text-muted-foreground">No scopes yet.</p> : <ul className="divide-y rounded-lg border text-sm">{scopes.map((s) => <li key={s.id} className="flex items-center justify-between gap-2 p-2.5"><span><span className="font-medium">{s.name}</span>{s.description && <span className="text-muted-foreground"> — {s.description}</span>}</span>{s.includes_sogs && <StatusBadge value="SoGS" tone="info" />}</li>)}</ul>}
      </Section>
      <Section title="Risk matrix configuration" description="The rating matrix version applied to new assessments.">
        <QueryBoundary query={matrix} isEmpty={(d) => Object.keys(d).length === 0} empty={<p className="text-sm text-muted-foreground">No matrix configuration returned.</p>}>
          {(d) => <pre className="max-h-72 overflow-auto rounded bg-muted p-3 text-xs">{JSON.stringify(d, null, 2)}</pre>}
        </QueryBoundary>
      </Section>
      <Section title="Organisation settings" description="Stored settings (JSON). Only admins can change them.">
        <QueryBoundary query={settings}>{(d) => <SettingsEditor value={d} canEdit={canAdmin} />}</QueryBoundary>
      </Section>
      <p className="text-xs text-muted-foreground">Theme: use the toggle in the header. Permitted roles: {["viewer", "analyst", "approver", "admin", "owner"].map(label).join(" < ")}.</p>
    </>
  );
}

function SettingsEditor({ value, canEdit }: { value: Record<string, unknown>; canEdit: boolean }) {
  const [text, setText] = React.useState(JSON.stringify(value, null, 2));
  const [err, setErr] = React.useState<string | null>(null);
  const m = useOrgMutation((body: unknown) => api("/settings", { method: "PATCH", body }), { invalidate: [["settings"]], success: "Settings saved" });
  return (
    <div className="space-y-2">
      <Textarea aria-label="Organisation settings JSON" className="font-mono text-xs" rows={10} value={text} readOnly={!canEdit} onChange={(e) => { setText(e.target.value); setErr(null); }} />
      {err && <p role="alert" className="text-xs text-destructive">{err}</p>}
      {canEdit && <Button size="sm" disabled={m.isPending} onClick={() => { try { const v = JSON.parse(text); if (!v || typeof v !== "object" || Array.isArray(v)) throw new Error("Settings must be a JSON object"); m.mutate(v); } catch (e) { setErr((e as Error).message); } }}>Save settings</Button>}
    </div>
  );
}
