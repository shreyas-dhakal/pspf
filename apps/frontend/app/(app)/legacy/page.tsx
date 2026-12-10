"use client";

import Link from "next/link";
import { PageHeader, Section } from "@/components/app/page-header";
import { ResourceTable, type ColumnSpec } from "@/components/app/resource-table";
import { ErrorState, LoadingBlock } from "@/components/app/states";
import { StatusBadge } from "@/components/app/badges";
import { Card, CardContent } from "@/components/ui/card";
import { useOrgQuery } from "@/lib/hooks";
import { LEGACY_STATES, LIFECYCLE_STATES } from "@/lib/enums";
import { fmtNum } from "@/lib/format";

const COLUMNS: ColumnSpec[] = [
  { key: "asset.name", header: "Asset", render: (r) => <span className="font-medium">{String((r.asset as { name?: string } | undefined)?.name ?? r.asset_name ?? r.asset_id ?? "—")}</span> },
  { key: "state", header: "Classification", kind: "badge" },
  { key: "explanation", header: "Explanation" },
  { key: "missing_information", header: "Missing information", kind: "list" },
  { key: "created_at", header: "Classified", kind: "datetime", hidden: true },
];

export default function LegacyPage() {
  const summary = useOrgQuery<Record<string, unknown>>(["legacy", "summary"], "/legacy/summary");
  const counts = (summary.data?.by_state ?? summary.data?.counts ?? summary.data) as Record<string, unknown> | undefined;
  return (
    <>
      <PageHeader title="Legacy technology" description="Rule-based classification from lifecycle and support evidence. Each state lists the criteria and the evidence that is still missing — it is never inferred by AI." />
      <Section title="Classification summary">
        {summary.isLoading ? <LoadingBlock className="h-20" /> : summary.error ? (
          <ErrorState error={summary.error} onRetry={() => summary.refetch()} />
        ) : (
          <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
            {LEGACY_STATES.map((s) => (
              <Card key={s} size="sm"><CardContent>
                <StatusBadge value={s} />
                <div className="mt-2 text-2xl font-semibold tabular-nums">{fmtNum(counts?.[s])}</div>
              </CardContent></Card>
            ))}
          </div>
        )}
      </Section>
      <Section title="Classifications" description="Current classification per asset. Open an asset for the criteria and evidence behind each state.">
        <ResourceTable
          queryKey="legacy"
          endpoint="/legacy"
          columns={COLUMNS}
          rowHref={(r) => `/assets/${r.asset_id as string}`}
          exportName="legacy-classifications"
          filters={[{ key: "state", label: "Classification", options: LEGACY_STATES }, { key: "lifecycle_state", label: "Lifecycle", options: LIFECYCLE_STATES }]}
          emptyTitle="No legacy classifications yet"
          emptyDescription={<>Classifications are generated after assets are discovered and lifecycle data is resolved. <Link className="underline" href="/inventory/import">Import an inventory</Link> to begin.</>}
          emptyAction={{ label: "Import inventory", href: "/inventory/import" }}
        />
      </Section>
    </>
  );
}
