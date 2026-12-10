"use client";

import * as React from "react";
import Link from "next/link";
import { Download, FileUp, GitBranch, Container, ArrowLeft } from "lucide-react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { PageHeader, Section } from "@/components/app/page-header";
import { JobProgress } from "@/components/app/job-progress";
import { EmptyState } from "@/components/app/states";
import { api, download, errorMessage, hasRole } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useOrgMutation } from "@/lib/hooks";
import { cn } from "@/lib/utils";

interface Source {
  id: string;
  kind: "file" | "git" | "docker";
  title: string;
  blurb: string;
  accept?: string;
  template?: string;
}

const SOURCES: Source[] = [
  { id: "csv", kind: "file", title: "CSV inventory", blurb: "Spreadsheet export of assets, owners, versions and environments.", accept: ".csv,text/csv", template: "inventory.csv" },
  { id: "json", kind: "file", title: "JSON inventory", blurb: "Structured asset list following the platform schema.", accept: ".json,application/json", template: "inventory.schema.json" },
  { id: "repo_zip", kind: "file", title: "Repository archive (ZIP)", blurb: "Source archive. Manifests and lockfiles are parsed; uploaded code is never executed.", accept: ".zip,application/zip" },
  { id: "cyclonedx", kind: "file", title: "CycloneDX SBOM", blurb: "CycloneDX JSON software bill of materials.", accept: ".json,application/json" },
  { id: "spdx", kind: "file", title: "SPDX SBOM", blurb: "SPDX JSON software bill of materials.", accept: ".json,application/json" },
  { id: "osquery", kind: "file", title: "osquery export", blurb: "JSON results from the osquery packs shipped with the platform.", accept: ".json,.jsonl,application/json" },
  { id: "infra", kind: "file", title: "Infrastructure inventory", blurb: "Host / network / cloud inventory export.", accept: ".csv,.json", template: "infra.csv" },
  { id: "git", kind: "git", title: "Git repository", blurb: "Clone from an allow-listed host. Read-only." },
  { id: "docker-image", kind: "docker", title: "Container image", blurb: "Image reference from an allow-listed registry. Scanned, never run." },
];

function Template({ name }: { name: string }) {
  const [busy, setBusy] = React.useState(false);
  return (
    <Button
      type="button"
      variant="ghost"
      size="xs"
      disabled={busy}
      onClick={async () => {
        setBusy(true);
        try {
          await download(`/imports/templates/${name}`, `${name}-template`);
        } catch (e) {
          toast.error(errorMessage(e));
        } finally {
          setBusy(false);
        }
      }}
    >
      <Download /> Template
    </Button>
  );
}

export default function ImportWizardPage() {
  const { org, scope } = useAuth();
  const canImport = hasRole(org?.role, "analyst");
  const [source, setSource] = React.useState<Source | null>(null);
  const [file, setFile] = React.useState<File | null>(null);
  const [url, setUrl] = React.useState("");
  const [authorised, setAuthorised] = React.useState(false);
  const [jobId, setJobId] = React.useState<string | null>(null);

  const start = useOrgMutation(
    async () => {
      if (!source) throw new Error("Choose a source first");
      if (source.kind === "file") {
        if (!file) throw new Error("Choose a file to upload");
        const form = new FormData();
        form.append("kind", source.id);
        if (scope) form.append("scope_id", scope.id);
        form.append("file", file);
        return api<{ job_id?: string; id?: string }>("/imports", { method: "POST", form });
      }
      if (source.kind === "git") return api<{ job_id?: string; id?: string }>("/imports/git", { body: { url, authorised, scope_id: scope?.id ?? null } });
      return api<{ job_id?: string; id?: string }>("/imports/docker-image", { body: { image: url, authorised, scope_id: scope?.id ?? null } });
    },
    { invalidate: [["assets"], ["applications"], ["jobs"], ["estate"]], onSuccess: (r) => setJobId(r.job_id ?? r.id ?? null) },
  );

  if (!canImport) return <EmptyState title="Import requires the analyst role" description="Ask an organisation admin to raise your role." />;

  return (
    <>
      <PageHeader
        title="Import technology data"
        description="Discovery runs as a background job. Assets, components and lifecycle data are persisted as it progresses."
        actions={<Button variant="outline" size="sm" render={<Link href="/inventory" />}><ArrowLeft /> Inventory</Button>}
      />
      {!scope && (
        <Alert className="mb-4">
          <AlertTitle>No assessment scope selected</AlertTitle>
          <AlertDescription>Imports are attached to the active scope. <Link className="underline" href="/onboarding">Create a scope</Link> first.</AlertDescription>
        </Alert>
      )}
      <Section title="1. Choose a source">
        <div className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3" role="radiogroup" aria-label="Import source">
          {SOURCES.map((s) => (
            <div
              key={s.id}
              role="radio"
              aria-checked={source?.id === s.id}
              tabIndex={0}
              onClick={() => { setSource(s); setFile(null); setJobId(null); setAuthorised(false); }}
              onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), setSource(s), setFile(null), setJobId(null))}
              className={cn("cursor-pointer rounded-lg border p-3 text-left transition-colors hover:bg-muted/50 focus-visible:ring-3 focus-visible:ring-ring/50 outline-none", source?.id === s.id && "border-foreground bg-muted/40")}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="flex items-center gap-2 text-sm font-medium">
                  {s.kind === "git" ? <GitBranch className="size-4" /> : s.kind === "docker" ? <Container className="size-4" /> : <FileUp className="size-4" />}
                  {s.title}
                </span>
                {s.template && <span onClick={(e) => e.stopPropagation()}><Template name={s.template} /></span>}
              </div>
              <p className="mt-1 text-xs text-muted-foreground">{s.blurb}</p>
            </div>
          ))}
        </div>
      </Section>

      {source && (
        <Section title="2. Provide the data">
          <form
            className="max-w-xl space-y-3"
            onSubmit={(e) => { e.preventDefault(); start.mutate(); }}
          >
            {source.kind === "file" ? (
              <div className="space-y-1.5">
                <Label htmlFor="imp-file">{source.title} file</Label>
                <Input id="imp-file" type="file" accept={source.accept} onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
                {file && <p className="text-xs text-muted-foreground">{file.name} · {(file.size / 1024).toFixed(1)} KiB</p>}
              </div>
            ) : (
              <>
                <div className="space-y-1.5">
                  <Label htmlFor="imp-url">{source.kind === "git" ? "Repository URL" : "Image reference"}</Label>
                  <Input id="imp-url" value={url} onChange={(e) => setUrl(e.target.value)} placeholder={source.kind === "git" ? "https://github.com/org/repo" : "registry.example/org/image:tag"} required />
                </div>
                <div className="flex items-start gap-2">
                  <Checkbox id="imp-auth" checked={authorised} onCheckedChange={(c) => setAuthorised(!!c)} />
                  <Label htmlFor="imp-auth" className="font-normal leading-snug">I am authorised to assess this {source.kind === "git" ? "repository" : "image"}. The platform only reads it; code is never executed.</Label>
                </div>
                <p className="text-xs text-muted-foreground">Only allow-listed hosts are accepted by the backend; others are rejected.</p>
              </>
            )}
            <Button type="submit" disabled={start.isPending || (source.kind === "file" ? !file : !url || !authorised)}>
              {start.isPending ? "Starting…" : "Start import"}
            </Button>
          </form>
        </Section>
      )}

      {jobId && (
        <Section title="3. Progress">
          <JobProgress jobId={jobId} title={source ? `${source.title} import` : "Import"} />
          <div className="mt-3 flex gap-2">
            <Button size="sm" variant="outline" render={<Link href="/inventory" />}>View inventory</Button>
            <Button size="sm" variant="outline" render={<Link href="/vulnerabilities" />}>View vulnerabilities</Button>
          </div>
        </Section>
      )}
    </>
  );
}
