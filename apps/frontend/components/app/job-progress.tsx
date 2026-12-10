"use client";

import { CheckCircle2, Loader2, XCircle } from "lucide-react";
import { Progress } from "@/components/ui/progress";
import { Button } from "@/components/ui/button";
import { ErrorState } from "@/components/app/states";
import { StatusBadge } from "@/components/app/badges";
import { api, JOB_TERMINAL, type Job } from "@/lib/api";
import { useJob, useOrgMutation } from "@/lib/hooks";
import { label } from "@/lib/format";

export function JobProgress({ jobId, onDone, title }: { jobId: string; onDone?: (j: Job) => void; title?: string }) {
  const q = useJob(jobId, onDone);
  const cancel = useOrgMutation(() => api(`/jobs/${jobId}/cancel`, { method: "POST" }), { invalidate: [["job", jobId]], success: "Job cancelled" });
  if (q.isLoading) return <div role="status" className="text-sm text-muted-foreground">Checking job status…</div>;
  if (q.error) return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const j = q.data;
  if (!j) return null;
  const terminal = JOB_TERMINAL.includes(j.status);
  const pct = j.status === "succeeded" ? 100 : Math.round(((j.progress ?? 0) <= 1 ? (j.progress ?? 0) * 100 : j.progress ?? 0));
  return (
    <div className="space-y-2 rounded-lg border p-3 text-sm" aria-live="polite">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 font-medium">
          {j.status === "succeeded" ? <CheckCircle2 className="size-4 text-risk-ok" /> : j.status === "failed" ? <XCircle className="size-4 text-risk-critical" /> : terminal ? null : <Loader2 className="size-4 animate-spin" />}
          {title ?? label(j.kind)}
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge value={j.status} />
          {!terminal && <Button size="xs" variant="outline" onClick={() => cancel.mutate()} disabled={cancel.isPending}>Cancel</Button>}
        </div>
      </div>
      {!terminal && <Progress value={pct} aria-label="Job progress" />}
      {j.message && <p className="text-muted-foreground">{j.message}</p>}
      {j.error && <p className="text-destructive">{j.error}</p>}
      {j.status === "succeeded" && j.result && Object.keys(j.result).length > 0 && (
        <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs sm:grid-cols-3">
          {Object.entries(j.result).filter(([, v]) => typeof v !== "object").map(([k, v]) => (
            <div key={k}><dt className="text-muted-foreground">{label(k)}</dt><dd className="font-medium">{String(v)}</dd></div>
          ))}
        </dl>
      )}
    </div>
  );
}
