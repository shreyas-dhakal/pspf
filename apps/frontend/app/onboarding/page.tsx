"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { zodResolver } from "@hookform/resolvers/zod";
import { toast } from "sonner";
import { Check } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { Field } from "@/components/app/field";
import { LoadingBlock } from "@/components/app/states";
import { useAuth } from "@/lib/auth";
import { api, credentials, errorMessage, hasRole } from "@/lib/api";

const orgSchema = z.object({ name: z.string().trim().min(2, "Enter the organisation name") });
const scopeSchema = z.object({
  name: z.string().trim().min(2, "Name the assessment scope"),
  description: z.string().optional(),
  includes_sogs: z.boolean(),
});

export default function OnboardingPage() {
  const { ready, token, org, orgs, orgsLoading, scopes, scopesLoading, refreshOrgs, refreshScopes, switchOrg, switchScope } = useAuth();
  const router = useRouter();
  const [busy, setBusy] = React.useState(false);

  React.useEffect(() => {
    if (ready && !token) router.replace("/login");
  }, [ready, token, router]);

  const orgForm = useForm<z.infer<typeof orgSchema>>({ resolver: zodResolver(orgSchema), defaultValues: { name: "" } });
  const scopeForm = useForm<z.infer<typeof scopeSchema>>({ resolver: zodResolver(scopeSchema), defaultValues: { name: "", description: "", includes_sogs: false } });

  if (!ready || !token || orgsLoading) return <div className="mx-auto max-w-xl p-8"><LoadingBlock /></div>;

  const createOrg = orgForm.handleSubmit(async (v) => {
    setBusy(true);
    try {
      const created = await api<{ id: string; name: string }>("/organisations", { body: { name: v.name }, noOrg: true });
      credentials.orgId = created.id;
      await refreshOrgs();
      switchOrg(created.id);
      toast.success(`Organisation “${created.name}” created`);
      orgForm.reset();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  });

  const createScope = scopeForm.handleSubmit(async (v) => {
    setBusy(true);
    try {
      const created = await api<{ id: string; name: string }>("/organisations/scopes", {
        body: { name: v.name, description: v.description || null, includes_sogs: v.includes_sogs },
      });
      await refreshScopes();
      switchScope(created.id);
      toast.success(`Assessment scope “${created.name}” created`);
      router.push("/inventory/import");
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  });

  const canScope = hasRole(org?.role, "analyst");

  return (
    <div className="mx-auto max-w-xl space-y-8 p-4 py-10 md:p-8">
      <header>
        <h1 className="text-xl font-semibold tracking-tight">Set up your assessment</h1>
        <p className="mt-1 text-sm text-muted-foreground">An organisation owns all data. An assessment scope defines which technology estate the assessment covers.</p>
      </header>

      <section aria-labelledby="org-h" className="space-y-3">
        <h2 id="org-h" className="flex items-center gap-2 text-sm font-medium">
          {org ? <Check className="size-4 text-risk-ok" /> : <span className="grid size-4 place-items-center rounded-full border text-[10px]">1</span>}
          Organisation
        </h2>
        {org && (
          <p className="text-sm text-muted-foreground">
            Working in <span className="font-medium text-foreground">{org.name}</span>
            {orgs.length > 1 && " — switch organisation from the sidebar."}
          </p>
        )}
        <form onSubmit={createOrg} className="flex items-end gap-2" noValidate>
          <Field id="org-name" label={org ? "Create another organisation" : "Organisation name"} error={orgForm.formState.errors.name?.message} className="flex-1">
            <Input id="org-name" {...orgForm.register("name")} />
          </Field>
          <Button type="submit" variant={org ? "outline" : "default"} disabled={busy}>Create organisation</Button>
        </form>
      </section>

      {org && (
        <section aria-labelledby="scope-h" className="space-y-3">
          <h2 id="scope-h" className="flex items-center gap-2 text-sm font-medium">
            {scopes.length ? <Check className="size-4 text-risk-ok" /> : <span className="grid size-4 place-items-center rounded-full border text-[10px]">2</span>}
            Assessment scope
          </h2>
          {scopesLoading ? <LoadingBlock className="h-20" /> : scopes.length > 0 && (
            <ul className="text-sm text-muted-foreground">
              {scopes.map((s) => <li key={s.id}>• {s.name}</li>)}
            </ul>
          )}
          {!canScope ? (
            <p className="text-sm text-muted-foreground">Your role ({org.role}) cannot create scopes. Ask an analyst or owner.</p>
          ) : (
            <form onSubmit={createScope} className="space-y-3" noValidate>
              <Field id="scope-name" label="Scope name" error={scopeForm.formState.errors.name?.message}>
                <Input id="scope-name" {...scopeForm.register("name")} />
              </Field>
              <Field id="scope-desc" label="Description (optional)">
                <Textarea id="scope-desc" rows={2} {...scopeForm.register("description")} />
              </Field>
              <div className="flex items-start gap-2">
                <Checkbox
                  id="sogs"
                  checked={scopeForm.watch("includes_sogs")}
                  onCheckedChange={(v) => scopeForm.setValue("includes_sogs", !!v)}
                />
                <Label htmlFor="sogs" className="leading-snug font-normal">
                  Scope includes systems of government significance (SoGS)
                </Label>
              </div>
              <div className="flex gap-2">
                <Button type="submit" disabled={busy}>Create scope and import inventory</Button>
                {scopes.length > 0 && <Button type="button" variant="outline" onClick={() => router.push("/overview")}>Go to overview</Button>}
              </div>
            </form>
          )}
        </section>
      )}
    </div>
  );
}
