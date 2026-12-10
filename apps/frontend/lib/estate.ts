"use client";

import { useQuery } from "@tanstack/react-query";
import { api, ApiError, toPage, type Row } from "@/lib/api";
import { useAuth } from "@/lib/auth";

const PAGE = 200;

/** Fetch every page of a list endpoint, capped so a huge estate cannot freeze the browser. */
export async function fetchAll(path: string, query: Record<string, string | number | undefined>, maxPages = 5, signal?: AbortSignal) {
  const items: Row[] = [];
  let total = 0;
  for (let page = 1; page <= maxPages; page++) {
    const res = toPage<Row>(await api(path, { query: { ...query, page, page_size: PAGE }, signal }), page, PAGE);
    items.push(...res.items);
    total = res.total;
    if (items.length >= total || res.items.length === 0) break;
  }
  return { items, total, truncated: items.length < total };
}

export interface Estate {
  assets: Row[];
  assetTotal: number;
  legacy: Map<string, Row>;
  lifecycle: Map<string, Row>;
  truncated: boolean;
}

/** Assets joined to their current legacy classification and lifecycle record (both keyed by asset_id). */
export function useEstate(opts: { enabled?: boolean } = {}) {
  const { org, scope } = useAuth();
  return useQuery<Estate, ApiError>({
    queryKey: ["org", org?.id, "estate", scope?.id ?? null],
    enabled: !!org && (opts.enabled ?? true),
    staleTime: 30_000,
    retry: false,
    queryFn: async ({ signal }) => {
      const q = { scope_id: scope?.id };
      const [assets, legacy, lifecycle] = await Promise.all([
        fetchAll("/assets", q, 5, signal),
        fetchAll("/legacy", q, 5, signal).catch(() => ({ items: [] as Row[], total: 0, truncated: false })),
        fetchAll("/lifecycle", q, 5, signal).catch(() => ({ items: [] as Row[], total: 0, truncated: false })),
      ]);
      return {
        assets: assets.items,
        assetTotal: assets.total,
        legacy: new Map(legacy.items.map((r) => [String(r.asset_id), r])),
        lifecycle: new Map(lifecycle.items.map((r) => [String(r.asset_id), r])),
        truncated: assets.truncated || legacy.truncated || lifecycle.truncated,
      };
    },
  });
}

export interface TrendPoint { at: string; label: string; [rating: string]: number | string }

/**
 * Residual-risk trend rebuilt from the append-only assessment history of each risk scenario
 * (`GET /assessments/history`). At each assessment time every scenario carries forward its latest rating.
 */
export function useRiskTrend() {
  const { org, scope } = useAuth();
  return useQuery<{ points: TrendPoint[]; scenarios: number; truncated: boolean }, ApiError>({
    queryKey: ["org", org?.id, "risk-trend", scope?.id ?? null],
    enabled: !!org,
    staleTime: 30_000,
    retry: false,
    queryFn: async ({ signal }) => {
      const risks = await fetchAll("/risks", { scope_id: scope?.id }, 1, signal);
      const subset = risks.items.slice(0, 40);
      const histories = await Promise.all(subset.map(async (r) => ({ id: String(r.id), rows: toPage<Row>(await api("/assessments/history", { query: { target_type: "risk", target_id: String(r.id), page_size: 200 }, signal }), 1, 200).items })));
      const events: { t: number; id: string; rating: string }[] = [];
      for (const h of histories) for (const a of h.rows) events.push({ t: Date.parse(String(a.created_at)), id: h.id, rating: String(a.residual_rating ?? "undetermined") });
      events.sort((a, b) => a.t - b.t);
      const current = new Map<string, string>();
      const points: TrendPoint[] = [];
      for (const e of events) {
        current.set(e.id, e.rating);
        const counts: Record<string, number> = {};
        for (const v of current.values()) counts[v] = (counts[v] ?? 0) + 1;
        const at = new Date(e.t).toISOString();
        const label = new Date(e.t).toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
        const last = points[points.length - 1];
        const pt = { at, label, ...counts } as TrendPoint;
        if (last && last.label === label) points[points.length - 1] = pt; else points.push(pt);
      }
      return { points, scenarios: subset.length, truncated: risks.truncated || risks.items.length > subset.length };
    },
  });
}
