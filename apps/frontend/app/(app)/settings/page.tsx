"use client";

import * as React from "react";
import Link from "next/link";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Checkbox } from "@/components/ui/checkbox";
import { Textarea } from "@/components/ui/textarea";
import { PageHeader, Section } from "@/components/app/page-header";
import { QueryBoundary } from "@/components/app/states";
import { KeyValues } from "@/components/app/key-values";
import { StatusBadge } from "@/components/app/badges";
import { api, hasRole } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useOrgMutation, useOrgQuery } from "@/lib/hooks";
import { label } from "@/lib/format";

type Obj = Record<string, unknown>;

export default function SettingsPage() {
  const { me, org, scopes } = useAuth();
  const settings = useOrgQuery<Obj>(["settings"], "/settings");
  const admin = hasRole(org?.role, "admin");
  return (
    <>
      <PageHeader title="Settings" description="Account, organisation and assessment configuration. Changes to risk configuration apply to new assessments; recalculate the risk register to apply them to existing ones." />
      <Section title="Account"><KeyValues data={{ email: me?.email, display_name: me?.display_name, role: org?.role }} fields={[{ key: "display_name", label: "Name" }, { key: "email" }, { key: "role", label: "Role in this organisation", kind: "badge" }]} /></Section>
      <Section title="Organisation" actions={<Button size="xs" variant="outline" render={<Link href="/onboarding" />}>New organisation or scope</Button>}>
        <KeyValues data={{ name: org?.name, id: org?.id }} fields={[{ key: "name" }, { key: "id", label: "Organisation ID", kind: "mono" }]} />
        <h3 className="mb-1 mt-4 text-xs font-medium text-muted-foreground">Assessment scopes</h3>
        {scopes.length === 0 ? <p className="text-sm text-muted-foreground">No scopes yet.</p> : <ul className="divide-y rounded-lg border text-sm">{scopes.map((s) => <li key={s.id} className="flex items-center justify-between gap-2 p-2.5"><span><span className="font-medium">{s.name}</span>{s.description && <span className="text-muted-foreground"> — {s.description}</span>}</span>{s.includes_sogs && <StatusBadge value="SoGS" tone="info" />}</li>)}</ul>}
      </Section>
      <QueryBoundary query={settings}>
        {(d) => (
          <>
            <Section title="Risk configuration" description={`Matrix version ${String(d.risk_matrix_version ?? "—")}. Rating matrix labels, thresholds, risk appetite, escalation rules and acceptance authority.`}>
              <RiskConfig value={(d.risk ?? {}) as Obj} canEdit={admin} />
            </Section>
            <Section title="AI and data egress" description="AI features are optional. Nothing is sent to an external model provider unless an admin enables it.">
              <AiSettings value={(d.ai ?? {}) as Obj} canEdit={admin} />
            </Section>
            <Section title="Data retention"><Retention value={(d.retention ?? {}) as Obj} canEdit={admin} /></Section>
            <Section title="My notifications"><Prefs value={((d.notifications as Obj | undefined)?.mine ?? {}) as Obj} kinds={((d.notifications as Obj | undefined)?.kinds ?? {}) as Record<string, string>} /></Section>
          </>
        )}
      </QueryBoundary>
      <p className="text-xs text-muted-foreground">Colour theme: use the toggle in the header.</p>
    </>
  );
}

function RiskConfig({ value, canEdit }: { value: Obj; canEdit: boolean }) {
  const initial = JSON.stringify(Object.fromEntries(Object.entries(value).filter(([k]) => k !== "version" && k !== "version_label")), null, 2);
  const [text, setText] = React.useState(initial);
  const [err, setErr] = React.useState<string | null>(null);
  React.useEffect(() => setText(initial), [initial]);
  const m = useOrgMutation((body: unknown) => api("/settings/risk", { method: "PUT", body }), { invalidate: [["settings"], ["risk-matrix"]], success: "Risk configuration saved — recalculate risks to apply it" });
  return (
    <div className="space-y-2">
      <Textarea aria-label="Risk configuration JSON" className="font-mono text-xs" rows={14} value={text} readOnly={!canEdit} onChange={(e) => { setText(e.target.value); setErr(null); }} />
      {err && <p role="alert" className="text-xs text-destructive">{err}</p>}
      {canEdit ? <Button size="sm" disabled={m.isPending || text === initial} onClick={() => { try { const v = JSON.parse(text); if (!v || typeof v !== "object" || Array.isArray(v)) throw new Error("Configuration must be a JSON object"); m.mutate(v); } catch (e) { setErr((e as Error).message); } }}>Save configuration</Button> : <p className="text-xs text-muted-foreground">Only admins can change risk configuration.</p>}
    </div>
  );
}

function AiSettings({ value, canEdit }: { value: Obj; canEdit: boolean }) {
  const on = !!value.external_transmission_enabled;
  const m = useOrgMutation((v: boolean) => api("/settings/ai", { method: "PUT", body: { external_transmission_enabled: v } }), { invalidate: [["settings"]], success: "AI settings saved" });
  const usage = useOrgQuery<Obj>(["settings", "ai-usage"], "/settings/ai/usage", { enabled: canEdit });
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3"><Switch id="ai-egress" checked={on} disabled={!canEdit || m.isPending} onCheckedChange={(v) => m.mutate(v)} /><Label htmlFor="ai-egress" className="font-normal">Allow redacted content to be sent to the external AI provider</Label></div>
      {value.status != null && <pre className="max-h-40 overflow-auto rounded bg-muted p-2 text-xs">{JSON.stringify(value.status, null, 2)}</pre>}
      {canEdit && usage.data && <details className="text-sm"><summary className="cursor-pointer text-muted-foreground">Usage (last 30 days)</summary><pre className="mt-1 max-h-48 overflow-auto rounded bg-muted p-2 text-xs">{JSON.stringify(usage.data, null, 2)}</pre></details>}
    </div>
  );
}

function Retention({ value, canEdit }: { value: Obj; canEdit: boolean }) {
  const keys = [["notifications_read_days", "Read notifications (days)"], ["ai_usage_log_days", "AI usage logs (days)"], ["ai_cache_days", "AI cache (days)"]] as const;
  const [v, setV] = React.useState<Record<string, string>>({});
  const [preview, setPreview] = React.useState<unknown>(null);
  React.useEffect(() => setV(Object.fromEntries(keys.map(([k]) => [k, value[k] == null ? "" : String(value[k])]))), [value]); // eslint-disable-line react-hooks/exhaustive-deps
  const bad = keys.some(([k]) => v[k] && (!Number.isInteger(Number(v[k])) || Number(v[k]) < 1 || Number(v[k]) > 3650));
  const save = useOrgMutation(() => api("/settings/retention", { method: "PUT", body: Object.fromEntries(keys.map(([k]) => [k, v[k] ? Number(v[k]) : null])) }), { invalidate: [["settings"]], success: "Retention saved" });
  const dry = useOrgMutation(() => api("/settings/retention/apply", { method: "POST", query: { dry_run: true } }), { onSuccess: setPreview });
  return (
    <div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-3">{keys.map(([k, l]) => <div key={k} className="space-y-1.5"><Label htmlFor={`rt-${k}`}>{l}</Label><Input id={`rt-${k}`} type="number" min={1} max={3650} disabled={!canEdit} value={v[k] ?? ""} onChange={(e) => setV((s) => ({ ...s, [k]: e.target.value }))} /></div>)}</div>
      {bad && <p role="alert" className="text-xs text-destructive">Use whole days between 1 and 3650.</p>}
      {canEdit ? <div className="flex gap-2"><Button size="sm" disabled={bad || save.isPending} onClick={() => save.mutate()}>Save</Button><Button size="sm" variant="outline" disabled={dry.isPending} onClick={() => dry.mutate()}>Preview what would be deleted</Button></div> : <p className="text-xs text-muted-foreground">Only admins can change retention.</p>}
      {preview != null && <pre className="max-h-40 overflow-auto rounded bg-muted p-2 text-xs">{JSON.stringify(preview, null, 2)}</pre>}
    </div>
  );
}

function Prefs({ value, kinds }: { value: Obj; kinds: Record<string, string> }) {
  const [inApp, setInApp] = React.useState(value.in_app !== false);
  const [muted, setMuted] = React.useState<string[]>(Array.isArray(value.muted_kinds) ? (value.muted_kinds as string[]) : []);
  const m = useOrgMutation(() => api("/settings/notifications", { method: "PUT", body: { in_app: inApp, muted_kinds: muted } }), { invalidate: [["settings"]], success: "Notification preferences saved" });
  return (
    <div className="space-y-3">
      <div className="flex items-center gap-3"><Switch id="np-in" checked={inApp} onCheckedChange={setInApp} /><Label htmlFor="np-in" className="font-normal">Show in-app notifications</Label></div>
      {Object.keys(kinds).length > 0 && <fieldset><legend className="mb-1 text-xs text-muted-foreground">Mute these kinds</legend><div className="grid gap-1 sm:grid-cols-2">{Object.entries(kinds).map(([k, d]) => <label key={k} className="flex items-start gap-2 text-sm"><Checkbox checked={muted.includes(k)} onCheckedChange={(c) => setMuted((s) => (c ? [...s, k] : s.filter((x) => x !== k)))} /><span><span className="font-medium">{label(k)}</span> <span className="text-muted-foreground">— {d}</span></span></label>)}</div></fieldset>}
      <Button size="sm" disabled={m.isPending} onClick={() => m.mutate()}>Save preferences</Button>
    </div>
  );
}
