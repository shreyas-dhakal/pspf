"use client";

import * as React from "react";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Button } from "@/components/ui/button";
import { PageHeader } from "@/components/app/page-header";
import { ResourceTable, type ColumnSpec } from "@/components/app/resource-table";
import { JobProgress } from "@/components/app/job-progress";
import { api, hasRole, type Row } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { useOrgMutation } from "@/lib/hooks";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";

const JOB_COLUMNS: ColumnSpec[] = [
  { key: "kind", header: "Job" }, { key: "status", header: "Status", kind: "badge" },
  { key: "progress", header: "Progress", render: (r) => (typeof r.progress === "number" ? `${Math.round(r.progress <= 1 ? r.progress * 100 : r.progress)}%` : "—") },
  { key: "message", header: "Message" }, { key: "error", header: "Error", hidden: false },
  { key: "created_at", header: "Created", kind: "datetime" }, { key: "finished_at", header: "Finished", kind: "datetime" }, { key: "attempts", header: "Attempts", kind: "num", hidden: true },
];
const NOTIF_COLUMNS: ColumnSpec[] = [
  { key: "title", header: "Notification" }, { key: "body", header: "Detail" }, { key: "kind", header: "Kind", kind: "badge" },
  { key: "created_at", header: "When", kind: "datetime" }, { key: "read_at", header: "Read", kind: "datetime", hidden: true },
];

export default function ActivityPage() {
  const { org } = useAuth();
  const [open, setOpen] = React.useState<Row | null>(null);
  const markRead = useOrgMutation(() => api("/notifications/read-all", { method: "POST" }), { invalidate: [["notifications"]], success: "Marked as read" });
  return (
    <>
      <PageHeader title="Activity" description="Background jobs (imports, scans, syncs, optimisation, reports) and system notifications." />
      <Tabs defaultValue="jobs">
        <TabsList className="mb-3"><TabsTrigger value="jobs">Jobs</TabsTrigger><TabsTrigger value="notifications">Notifications</TabsTrigger></TabsList>
        <TabsContent value="jobs">
          <ResourceTable queryKey="jobs" endpoint="/jobs" columns={JOB_COLUMNS} onRowOpen={setOpen} exportName="jobs" refetchInterval={5000}
            emptyTitle="No jobs have run" emptyDescription="Jobs appear here as soon as you import data, run a scan or generate a report." emptyAction={{ label: "Import inventory", href: "/inventory/import" }} />
        </TabsContent>
        <TabsContent value="notifications">
          <ResourceTable queryKey="notifications" endpoint="/notifications" columns={NOTIF_COLUMNS} exportName="notifications"
            toolbar={hasRole(org?.role, "viewer") ? <Button size="sm" variant="outline" onClick={() => markRead.mutate()}>Mark all read</Button> : null}
            emptyTitle="No notifications" emptyDescription="You will be notified about lifecycle changes, new critical findings and approvals needed." />
        </TabsContent>
      </Tabs>
      <Dialog open={!!open} onOpenChange={(o) => !o && setOpen(null)}>
        <DialogContent><DialogHeader><DialogTitle>Job details</DialogTitle></DialogHeader>{open && <JobProgress jobId={open.id} />}</DialogContent>
      </Dialog>
    </>
  );
}
