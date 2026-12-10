"use client";

import * as React from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import type { ColumnDef, SortingState } from "@tanstack/react-table";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Badge } from "@/components/ui/badge";
import { DataTable, type ExportColumn } from "@/components/app/data-table";
import { EmptyState } from "@/components/app/states";
import { StatusBadge } from "@/components/app/badges";
import { useOrgList } from "@/lib/hooks";
import { useAuth } from "@/lib/auth";
import { fmtDate, fmtDateTime, fmtNum, get, label, str } from "@/lib/format";
import type { Row } from "@/lib/api";

export type CellKind = "text" | "badge" | "date" | "datetime" | "num" | "mono" | "bool" | "list" | "link";

export interface ColumnSpec {
  key: string;
  header: string;
  kind?: CellKind;
  hidden?: boolean;
  sortable?: boolean;
  render?: (row: Row) => React.ReactNode;
}

export interface FilterSpec {
  /** query-string parameter AND row field used for the in-page filter */
  key: string;
  label: string;
  options: string[];
  /** row field path for the in-page filter when it differs from the query key */
  field?: string;
}

function renderCell(spec: ColumnSpec, row: Row): React.ReactNode {
  if (spec.render) return spec.render(row);
  const v = get(row, spec.key);
  switch (spec.kind) {
    case "badge":
      return v === undefined || v === null || v === "" ? <span className="text-muted-foreground">—</span> : <StatusBadge value={v} />;
    case "date":
      return fmtDate(v);
    case "datetime":
      return fmtDateTime(v);
    case "num":
      return <span className="tabular-nums">{fmtNum(v, 2)}</span>;
    case "mono":
      return <span className="font-mono text-xs">{str(v)}</span>;
    case "bool":
      return v === null || v === undefined ? <span className="text-muted-foreground">Unknown</span> : v ? "Yes" : "No";
    case "list":
      return Array.isArray(v) && v.length ? (
        <span className="flex flex-wrap gap-1">{v.slice(0, 3).map((x, i) => <Badge key={i} variant="outline">{String(x)}</Badge>)}{v.length > 3 && <span className="text-xs text-muted-foreground">+{v.length - 3}</span>}</span>
      ) : <span className="text-muted-foreground">—</span>;
    default:
      return v === null || v === undefined || v === "" ? <span className="text-muted-foreground">—</span> : <span>{typeof v === "object" ? JSON.stringify(v) : String(v)}</span>;
  }
}

export function toColumns(specs: ColumnSpec[], rowHref?: (r: Row) => string | null): ColumnDef<Row, unknown>[] {
  return specs.map((s, i) => ({
    id: s.key,
    header: s.header,
    accessorFn: (r) => get(r, s.key) as unknown,
    enableSorting: s.sortable !== false,
    cell: ({ row }) => {
      const content = renderCell(s, row.original);
      const href = i === 0 ? rowHref?.(row.original) : null;
      return href ? (
        <Link href={href} className="font-medium underline-offset-4 hover:underline" onClick={(e) => e.stopPropagation()}>
          {content}
        </Link>
      ) : (
        content
      );
    },
  }));
}

export interface ResourceTableProps {
  queryKey: string;
  endpoint: string;
  columns: ColumnSpec[];
  filters?: FilterSpec[];
  /** extra fixed query-string params */
  query?: Record<string, string | number | undefined>;
  /** in-page filter applied on top of server results (for views that share an endpoint) */
  clientFilter?: (r: Row) => boolean;
  rowHref?: (r: Row) => string | null;
  onRowOpen?: (r: Row) => void;
  emptyTitle: string;
  emptyDescription?: React.ReactNode;
  emptyAction?: { label: string; href?: string; onClick?: () => void };
  exportName?: string;
  toolbar?: React.ReactNode;
  bulk?: (selected: Row[], clear: () => void) => React.ReactNode;
  defaultHidden?: string[];
  refetchInterval?: number | false;
  pageSize?: number;
  /** column key -> API `sort` value. When set, sorting is done by the server across all pages and only these columns sort. */
  serverSort?: Record<string, string>;
  defaultSort?: { id: string; desc: boolean };
}

export function ResourceTable(p: ResourceTableProps) {
  const router = useRouter();
  const { scope } = useAuth();
  const [page, setPage] = React.useState(1);
  const [size, setSize] = React.useState(p.pageSize ?? 50);
  const [q, setQ] = React.useState("");
  const [sort, setSort] = React.useState<SortingState>(p.defaultSort ? [p.defaultSort] : []);
  const [filterVals, setFilterVals] = React.useState<Record<string, string>>({});

  const query = {
    ...p.query,
    page,
    page_size: size,
    q: q || undefined,
    ...(p.serverSort && sort[0] && p.serverSort[sort[0].id] ? { sort: p.serverSort[sort[0].id], desc: sort[0].desc } : {}),
    scope_id: scope?.id,
    ...Object.fromEntries(Object.entries(filterVals).filter(([, v]) => v)),
  };
  const list = useOrgList<Row>([p.queryKey], p.endpoint, query, { refetchInterval: p.refetchInterval });

  const rows = React.useMemo(() => {
    // Some history endpoints return rows keyed by `snapshot_id` etc.; keep a stable unique id for selection and keys.
    let r = (list.data?.items ?? []).map((x, i) => (x.id ? x : { ...x, id: String(x.snapshot_id ?? x.finding_id ?? `row-${i}`) }));
    if (p.clientFilter) r = r.filter(p.clientFilter);
    for (const [k, v] of Object.entries(filterVals)) {
      if (!v) continue;
      const field = p.filters?.find((f) => f.key === k)?.field ?? k;
      r = r.filter((x) => String(get(x, field)) === v);
    }
    if (q) {
      const needle = q.toLowerCase();
      r = r.filter((x) => JSON.stringify(x).toLowerCase().includes(needle));
    }
    return r;
  }, [list.data, p.clientFilter, p.filters, filterVals, q]);

  const columns = React.useMemo(() => toColumns(p.serverSort ? p.columns.map((c) => ({ ...c, sortable: !!p.serverSort![c.key] })) : p.columns, p.rowHref), [p.columns, p.rowHref, p.serverSort]);
  const exportColumns: ExportColumn[] = p.columns.map((c) => ({ key: c.key, header: c.header }));
  const filtering = !!q || Object.values(filterVals).some(Boolean);

  const filterUi = p.filters?.map((f) => (
    <Select
      key={f.key}
      value={filterVals[f.key] ?? ""}
      onValueChange={(v) => {
        setFilterVals((s) => ({ ...s, [f.key]: v === "__all" ? "" : (v ?? "") }));
        setPage(1);
      }}
    >
      <SelectTrigger size="sm" aria-label={`Filter by ${f.label}`} className="min-w-32">
        <SelectValue placeholder={f.label}>{(v: string) => (v && v !== "__all" ? `${f.label}: ${label(v)}` : f.label)}</SelectValue>
      </SelectTrigger>
      <SelectContent>
        <SelectItem value="__all">All {f.label.toLowerCase()}</SelectItem>
        {f.options.map((o) => (
          <SelectItem key={o} value={o}>{label(o)}</SelectItem>
        ))}
      </SelectContent>
    </Select>
  ));

  return (
    <DataTable<Row>
      columns={columns}
      data={rows}
      total={p.clientFilter ? rows.length : filtering ? Math.max(rows.length, list.data?.total ?? 0) : (list.data?.total ?? 0)}
      page={page}
      pageSize={size}
      onPageChange={setPage}
      onPageSizeChange={(s) => { setSize(s); setPage(1); }}
      loading={list.isLoading}
      error={list.error}
      onRetry={() => list.refetch()}
      search={q}
      onSearch={(v) => { setQ(v); setPage(1); }}
      toolbar={<>{filterUi}{p.toolbar}</>}
      bulk={p.bulk}
      exportName={p.exportName}
      exportColumns={exportColumns}
      defaultHidden={p.defaultHidden ?? p.columns.filter((c) => c.hidden).map((c) => c.key)}
      storageKey={p.queryKey}
      manualSort={p.serverSort ? { state: sort, onChange: (s2) => { setSort(s2); setPage(1); } } : undefined}
      onRowClick={p.onRowOpen ?? (p.rowHref ? (r) => { const h = p.rowHref!(r); if (h) router.push(h); } : undefined)}
      empty={
        filtering ? (
          <EmptyState title="No records match these filters" description="Clear the search or filters to see all records." />
        ) : (
          <EmptyState title={p.emptyTitle} description={p.emptyDescription} action={p.emptyAction} />
        )
      }
    />
  );
}
