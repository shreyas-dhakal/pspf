"use client";

import * as React from "react";
import {
  useMutation,
  useQuery,
  useQueryClient,
  type QueryKey,
  type UseMutationOptions,
} from "@tanstack/react-query";
import { toast } from "sonner";
import { api, ApiError, errorMessage, JOB_TERMINAL, toPage, type Job, type Page, type RequestOptions } from "@/lib/api";
import { useAuth } from "@/lib/auth";

/** Org-scoped query. The key is namespaced by organisation so switching tenants never reuses data. */
export function useOrgQuery<T>(
  key: QueryKey,
  path: string | null,
  opts: { query?: RequestOptions["query"]; enabled?: boolean; refetchInterval?: number | false; select?: (raw: unknown) => T; staleTime?: number } = {},
) {
  const { org } = useAuth();
  return useQuery<T, ApiError>({
    queryKey: ["org", org?.id, ...key, opts.query ?? null],
    queryFn: async ({ signal }) => {
      const raw = await api<unknown>(path as string, { query: opts.query, signal });
      return (opts.select ? opts.select(raw) : raw) as T;
    },
    enabled: !!org && !!path && (opts.enabled ?? true),
    refetchInterval: opts.refetchInterval,
    staleTime: opts.staleTime ?? 15_000,
    retry: (count, err) => !(err instanceof ApiError && (err.status < 500 || err.unavailable)) && count < 1,
  });
}

/** Paginated list query that tolerates both `{items,total}` and bare-array responses. */
export function useOrgList<T = Record<string, unknown>>(
  key: QueryKey,
  path: string | null,
  query: RequestOptions["query"] = {},
  opts: { enabled?: boolean; refetchInterval?: number | false } = {},
) {
  const page = Number(query?.page ?? 1);
  const size = Number(query?.page_size ?? 50);
  return useOrgQuery<Page<T>>(key, path, { query, select: (raw) => toPage<T>(raw, page, size), ...opts });
}

export function useOrgMutation<TVars = void, TRes = unknown>(
  fn: (vars: TVars) => Promise<TRes>,
  opts: {
    invalidate?: QueryKey[];
    success?: string | ((res: TRes) => string);
  } & Pick<UseMutationOptions<TRes, ApiError, TVars>, "onSuccess"> = {},
) {
  const qc = useQueryClient();
  const { org } = useAuth();
  return useMutation<TRes, ApiError, TVars>({
    mutationFn: fn,
    onSuccess: (res, vars, ctx, meta) => {
      for (const k of opts.invalidate ?? []) qc.invalidateQueries({ queryKey: ["org", org?.id, ...k] });
      if (opts.success) toast.success(typeof opts.success === "function" ? opts.success(res) : opts.success);
      opts.onSuccess?.(res, vars, ctx, meta);
    },
    onError: (err) => toast.error(errorMessage(err)),
  });
}

/** Poll a background job until it reaches a terminal state. Pass `null` to idle. */
const toasted = new Set<string>();

export function useJob(jobId: string | null | undefined, onDone?: (job: Job) => void) {
  const { org } = useAuth();
  const qc = useQueryClient();
  const doneRef = React.useRef<string | null>(null);
  const q = useQuery<Job, ApiError>({
    queryKey: ["org", org?.id, "job", jobId],
    queryFn: () => api<Job>(`/jobs/${jobId}`),
    enabled: !!org && !!jobId,
    refetchInterval: (query) => {
      const s = query.state.data?.status;
      return s && JOB_TERMINAL.includes(s) ? false : 1500;
    },
    retry: 1,
  });
  const job = q.data;
  React.useEffect(() => {
    if (job && JOB_TERMINAL.includes(job.status) && doneRef.current !== job.id) {
      doneRef.current = job.id;
      if (!toasted.has(job.id)) {
        toasted.add(job.id);
        const name = job.kind.replace(/[._]/g, " ");
        if (job.status === "succeeded") toast.success(`Job finished: ${name}`, { description: job.message ?? undefined });
        else if (job.status === "failed") toast.error(`Job failed: ${name}`, { description: job.error ?? job.message ?? undefined });
      }
      qc.invalidateQueries({ queryKey: ["org", org?.id], predicate: (x) => x.queryKey[2] !== "job" });
      onDone?.(job);
    }
  }, [job, onDone, qc, org?.id]);
  return q;
}

export function useDebounced<T>(value: T, ms = 300): T {
  const [v, setV] = React.useState(value);
  React.useEffect(() => {
    const t = setTimeout(() => setV(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return v;
}
