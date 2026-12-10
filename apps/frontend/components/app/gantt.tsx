"use client";

import { StatusBadge } from "@/components/app/badges";
import { fmtDate } from "@/lib/format";
import { cn } from "@/lib/utils";

export interface GanttItem { id: string; name: string; start: string | null; end: string | null; status?: string; dependsOn?: string[] }

const DAY = 86_400_000;

/** Timeline of real milestone dates. Items without both dates are listed as unscheduled, never placed arbitrarily. */
export function Gantt({ items }: { items: GanttItem[] }) {
  const dated = items.filter((i) => i.start && i.end && !Number.isNaN(Date.parse(i.start)) && !Number.isNaN(Date.parse(i.end)));
  const unscheduled = items.filter((i) => !dated.includes(i));
  if (dated.length === 0) return <p className="text-sm text-muted-foreground">No scheduled work with start and end dates.</p>;
  const min = Math.min(...dated.map((i) => Date.parse(i.start!)));
  const max = Math.max(...dated.map((i) => Date.parse(i.end!)));
  const span = Math.max(max - min, DAY);
  const months: { label: string; left: number }[] = [];
  const cur = new Date(min); cur.setDate(1);
  for (let guard = 0; cur.getTime() <= max && guard < 120; guard++) {
    months.push({ label: cur.toLocaleDateString(undefined, { month: "short", year: "2-digit" }), left: Math.max(0, ((cur.getTime() - min) / span) * 100) });
    cur.setMonth(cur.getMonth() + 1);
  }
  const step = Math.ceil(months.length / 12);
  const nameOf = (id: string) => items.find((i) => i.id === id)?.name ?? id.slice(0, 8);
  return (
    <div className="space-y-2" role="figure" aria-label="Project timeline">
      <div className="grid grid-cols-[minmax(8rem,14rem)_1fr] gap-x-3 text-xs">
        <div />
        <div className="relative h-5 border-b text-muted-foreground">{months.filter((_, i) => i % step === 0).map((m) => <span key={m.label + m.left} className="absolute -translate-x-0" style={{ left: `${m.left}%` }}>{m.label}</span>)}</div>
        {dated.map((i) => {
          const left = ((Date.parse(i.start!) - min) / span) * 100;
          const width = Math.max(((Date.parse(i.end!) - Date.parse(i.start!)) / span) * 100, 1.5);
          return (
            <div key={i.id} className="contents">
              <div className="truncate py-1.5 pr-2 text-sm" title={i.name}>{i.name}</div>
              <div className="relative h-8 border-b border-dashed">
                <div
                  className={cn("absolute top-1.5 h-5 rounded-sm bg-primary/80", i.status === "done" && "bg-risk-ok", i.status === "in_progress" && "bg-risk-info")}
                  style={{ left: `${left}%`, width: `${width}%` }}
                  title={`${i.name}: ${fmtDate(i.start)} → ${fmtDate(i.end)}${i.dependsOn?.length ? `\nDepends on: ${i.dependsOn.map(nameOf).join(", ")}` : ""}`}
                />
              </div>
            </div>
          );
        })}
      </div>
      {unscheduled.length > 0 && (
        <div className="text-xs text-muted-foreground">Unscheduled: {unscheduled.map((u) => u.name).join(", ")}</div>
      )}
      <ul className="grid gap-1 text-xs text-muted-foreground sm:grid-cols-2">
        {dated.filter((i) => i.dependsOn?.length).map((i) => <li key={i.id}>{i.name} <span className="text-foreground">depends on</span> {i.dependsOn!.map(nameOf).join(", ")} {i.status && <StatusBadge value={i.status} />}</li>)}
      </ul>
    </div>
  );
}
