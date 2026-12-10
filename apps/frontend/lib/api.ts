/**
 * Typed API client for the Legacy Technology Risk Intelligence Platform.
 * Contract: docs/API_CONTRACTS.md. Every org-scoped call sends `Authorization: Bearer` and `X-Organisation-Id`.
 */

export const API_BASE = (process.env.NEXT_PUBLIC_API_BASE ?? "http://localhost:8000").replace(/\/$/, "");
export const API_PREFIX = `${API_BASE}/api/v1`;

const TOKEN_KEY = "lt.token";
const ORG_KEY = "lt.org";

function safeGet(key: string): string | null {
  try {
    return typeof window === "undefined" ? null : window.localStorage.getItem(key);
  } catch {
    return null;
  }
}
function safeSet(key: string, value: string | null) {
  try {
    if (typeof window === "undefined") return;
    if (value === null) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, value);
  } catch {
    /* storage unavailable: session lives in memory only */
  }
}

let memToken: string | null = null;
let memOrg: string | null = null;

export const credentials = {
  get token() {
    return memToken ?? safeGet(TOKEN_KEY);
  },
  set token(v: string | null) {
    memToken = v;
    safeSet(TOKEN_KEY, v);
  },
  get orgId() {
    return memOrg ?? safeGet(ORG_KEY);
  },
  set orgId(v: string | null) {
    memOrg = v;
    safeSet(ORG_KEY, v);
  },
};

/** Normalised API failure. `unavailable` means the route itself is not served by this backend build. */
export class ApiError extends Error {
  status: number;
  detail: unknown;
  unavailable: boolean;
  constructor(status: number, message: string, detail?: unknown, unavailable = false) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.detail = detail;
    this.unavailable = unavailable;
  }
}

export function errorMessage(err: unknown): string {
  if (err instanceof ApiError) return err.message;
  if (err instanceof Error) return err.message;
  return "Unexpected error";
}

function detailToMessage(detail: unknown, fallback: string): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d) => {
        if (d && typeof d === "object" && "msg" in d) {
          const loc = Array.isArray((d as { loc?: unknown[] }).loc) ? (d as { loc: unknown[] }).loc.slice(1).join(".") : "";
          return loc ? `${loc}: ${(d as { msg: string }).msg}` : (d as { msg: string }).msg;
        }
        return JSON.stringify(d);
      })
      .join("; ");
  }
  if (detail && typeof detail === "object") return JSON.stringify(detail);
  return fallback;
}

type Query = Record<string, string | number | boolean | null | undefined | (string | number)[]>;

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  query?: Query;
  body?: unknown;
  form?: FormData;
  /** Skip the X-Organisation-Id header (auth + org-management endpoints). */
  noOrg?: boolean;
  signal?: AbortSignal;
}

export function buildUrl(path: string, query?: Query): string {
  const url = new URL(`${API_PREFIX}${path.startsWith("/") ? path : `/${path}`}`);
  if (query) {
    for (const [k, v] of Object.entries(query)) {
      if (v === undefined || v === null || v === "") continue;
      if (Array.isArray(v)) v.forEach((x) => url.searchParams.append(k, String(x)));
      else url.searchParams.set(k, String(v));
    }
  }
  return url.toString();
}

function headers(opts: RequestOptions, json: boolean): Headers {
  const h = new Headers();
  if (json) h.set("Content-Type", "application/json");
  h.set("Accept", "application/json");
  const t = credentials.token;
  if (t) h.set("Authorization", `Bearer ${t}`);
  const org = credentials.orgId;
  if (org && !opts.noOrg) h.set("X-Organisation-Id", org);
  return h;
}

let onJobStarted: ((jobId: string) => void) | null = null;
/** Called whenever the API accepts work as a background job (HTTP 202 with a job id). */
export function setJobStartedHandler(fn: ((jobId: string) => void) | null) {
  onJobStarted = fn;
}

let onUnauthorised: (() => void) | null = null;
export function setUnauthorisedHandler(fn: (() => void) | null) {
  onUnauthorised = fn;
}

export async function api<T = unknown>(path: string, opts: RequestOptions = {}): Promise<T> {
  const hasJson = opts.body !== undefined && !opts.form;
  let res: Response;
  try {
    res = await fetch(buildUrl(path, opts.query), {
      method: opts.method ?? (opts.body !== undefined || opts.form ? "POST" : "GET"),
      headers: headers(opts, hasJson),
      body: opts.form ?? (hasJson ? JSON.stringify(opts.body) : undefined),
      signal: opts.signal,
    });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ApiError(0, `Cannot reach the API at ${API_BASE}. Is the backend running?`);
  }

  if (res.status === 401 && !path.startsWith("/auth/login")) onUnauthorised?.();

  const text = await res.text();
  let data: unknown = undefined;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text;
    }
  }
  if (!res.ok) {
    const detail = data && typeof data === "object" && "detail" in data ? (data as { detail: unknown }).detail : data;
    // FastAPI answers a missing route with exactly {"detail":"Not Found"}; resource-level 404s carry their own message.
    const unavailable = (res.status === 404 && detail === "Not Found") || res.status === 405;
    const msg = unavailable
      ? "This endpoint is not available on the connected backend yet."
      : detailToMessage(detail, `Request failed (${res.status})`);
    throw new ApiError(res.status, msg, detail, unavailable);
  }
  if (res.status === 202 && data && typeof data === "object" && typeof (data as { job_id?: unknown }).job_id === "string") {
    onJobStarted?.((data as { job_id: string }).job_id);
  }
  return data as T;
}

/** Download a binary/text response (reports, CSV templates) with auth headers and hand it to the browser. */
export async function download(path: string, fallbackName: string, query?: Query): Promise<void> {
  const res = await fetch(buildUrl(path, query), { headers: headers({ method: "GET" }, false) });
  if (!res.ok) {
    let detail: unknown;
    try {
      detail = (await res.json())?.detail;
    } catch {
      /* ignore */
    }
    const unavailable = res.status === 404 && detail === "Not Found";
    throw new ApiError(
      res.status,
      unavailable ? "This endpoint is not available on the connected backend yet." : detailToMessage(detail, `Download failed (${res.status})`),
      detail,
      unavailable,
    );
  }
  const blob = await res.blob();
  const cd = res.headers.get("content-disposition") ?? "";
  const m = /filename\*?=(?:UTF-8'')?"?([^";]+)"?/i.exec(cd);
  const name = m ? decodeURIComponent(m[1]) : fallbackName;
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

/* ---------- shared response shapes (see docs/API_CONTRACTS.md) ---------- */

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

/** Accept either the paginated envelope or a bare array (some list routes return arrays). */
export function toPage<T>(raw: unknown, page = 1, pageSize = 50): Page<T> {
  if (Array.isArray(raw)) return { items: raw as T[], total: raw.length, page, page_size: pageSize };
  if (raw && typeof raw === "object" && Array.isArray((raw as { items?: unknown }).items)) {
    const r = raw as Partial<Page<T>> & { items: T[] };
    return { items: r.items, total: r.total ?? r.items.length, page: r.page ?? page, page_size: r.page_size ?? pageSize };
  }
  return { items: [], total: 0, page, page_size: pageSize };
}

export type Row = Record<string, unknown> & { id: string };

export interface Membership {
  organisation_id: string;
  role: string;
}
export interface Me {
  id: string;
  email: string;
  display_name: string;
  memberships: Membership[];
}
export interface Organisation {
  id: string;
  name: string;
  role: string;
}
export interface Scope {
  id: string;
  name: string;
  description: string | null;
  includes_sogs: boolean;
}
export type JobStatus = "queued" | "running" | "succeeded" | "failed" | "cancelled" | string;
export interface Job {
  id: string;
  kind: string;
  status: JobStatus;
  progress: number | null;
  message: string | null;
  error: string | null;
  result: Record<string, unknown> | null;
  attempts: number;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}
export const JOB_TERMINAL = ["succeeded", "failed", "cancelled", "completed", "done", "error"];

export const ROLE_RANK: Record<string, number> = { viewer: 0, analyst: 1, approver: 2, admin: 3, owner: 4 };
export function hasRole(role: string | undefined, min: keyof typeof ROLE_RANK): boolean {
  return (ROLE_RANK[role ?? ""] ?? -1) >= ROLE_RANK[min];
}
