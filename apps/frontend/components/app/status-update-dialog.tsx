"use client";

import * as React from "react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { api, type Row } from "@/lib/api";
import { useOrgMutation } from "@/lib/hooks";
import { label } from "@/lib/format";

/** Bulk PATCH of `{status, justification}` onto `${basePath}/${id}` for each selected row. */
export function StatusUpdateDialog({
  open, onOpenChange, rows, basePath, statuses, invalidate, noun, onDone, statusField = "status", method = "PATCH", requireJustification = true, submitOne, submitAll, justificationLabel = "Justification", actionLabel = "New status",
}: {
  open: boolean; onOpenChange: (o: boolean) => void; rows: Row[]; basePath: string; statuses: string[]; invalidate: string[][]; noun: string; onDone?: () => void;
  statusField?: string; method?: "PATCH" | "POST" | "PUT"; requireJustification?: boolean;
  /** per-row request when the API is not `PATCH base/{id}` */
  submitOne?: (row: Row, status: string, justification: string) => Promise<unknown>;
  /** one request for all rows (e.g. a bulk endpoint) */
  submitAll?: (rows: Row[], status: string, justification: string) => Promise<unknown>;
  justificationLabel?: string; actionLabel?: string;
}) {
  const [status, setStatus] = React.useState("");
  const [justification, setJustification] = React.useState("");
  const m = useOrgMutation(
    async () => {
      if (submitAll) { await submitAll(rows, status, justification); return rows.length; }
      const results = await Promise.allSettled(
        rows.map((r) => (submitOne ? submitOne(r, status, justification) : api(`${basePath}/${r.id}`, { method, body: { [statusField]: status, justification } }))),
      );
      const failed = results.filter((x) => x.status === "rejected") as PromiseRejectedResult[];
      if (failed.length) throw failed[0].reason instanceof Error ? new Error(`${failed.length} of ${rows.length} failed: ${failed[0].reason.message}`) : new Error("Update failed");
      return results.length;
    },
    { invalidate, success: (n) => `Updated ${n} ${noun}${n === 1 ? "" : "s"}`, onSuccess: () => { onOpenChange(false); onDone?.(); } },
  );
  const valid = !!status && (!requireJustification || justification.trim().length > 0);
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Update {rows.length} {noun}{rows.length === 1 ? "" : "s"}</DialogTitle>
          <DialogDescription>The change and your justification are stored in the audit history.</DialogDescription>
        </DialogHeader>
        <div className="space-y-3">
          <div className="space-y-1.5">
            <Label htmlFor="su-status">{actionLabel}</Label>
            <Select value={status} onValueChange={(v) => setStatus(v ?? "")}>
              <SelectTrigger id="su-status" className="w-full"><SelectValue placeholder="Select status">{(v: string) => (v ? label(v) : "Select status")}</SelectValue></SelectTrigger>
              <SelectContent>{statuses.map((s) => <SelectItem key={s} value={s}>{label(s)}</SelectItem>)}</SelectContent>
            </Select>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="su-just">{justificationLabel}{requireJustification ? " *" : ""}</Label>
            <Textarea id="su-just" rows={3} value={justification} onChange={(e) => setJustification(e.target.value)} />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button disabled={!valid || m.isPending} onClick={() => m.mutate()}>{m.isPending ? "Saving…" : "Apply"}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
