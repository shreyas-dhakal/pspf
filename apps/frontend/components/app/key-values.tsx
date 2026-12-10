import * as React from "react";
import { fmtDateTime, label } from "@/lib/format";
import { StatusBadge, toneFor } from "@/components/app/badges";

export function KeyValues({ data, fields }: { data: Record<string, unknown>; fields: { key: string; label?: string; kind?: "badge" | "date" | "mono" | "json" }[] }) {
  return (
    <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-2 lg:grid-cols-3">
      {fields.map((f) => {
        const v = data[f.key];
        const empty = v === null || v === undefined || v === "";
        return (
          <div key={f.key} className="min-w-0">
            <dt className="text-xs text-muted-foreground">{f.label ?? label(f.key)}</dt>
            <dd className="mt-0.5 break-words text-sm">
              {empty ? <span className="text-muted-foreground">Unknown</span>
                : f.kind === "badge" ? <StatusBadge value={v} tone={toneFor(v)} />
                : f.kind === "date" ? fmtDateTime(v)
                : f.kind === "mono" ? <span className="font-mono text-xs">{String(v)}</span>
                : typeof v === "object" ? <pre className="max-h-40 overflow-auto rounded bg-muted p-2 text-xs">{JSON.stringify(v, null, 2)}</pre>
                : String(v)}
            </dd>
          </div>
        );
      })}
    </dl>
  );
}
