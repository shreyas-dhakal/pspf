"use client";

import * as React from "react";
import {
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  useReactTable,
  type ColumnDef,
  type SortingState,
  type VisibilityState,
  type RowSelectionState,
} from "@tanstack/react-table";
import { ArrowDown, ArrowUp, ArrowUpDown, ChevronLeft, ChevronRight, Columns3, Download, Search } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { DropdownMenu, DropdownMenuCheckboxItem, DropdownMenuContent, DropdownMenuGroup, DropdownMenuLabel, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { ErrorState, LoadingRows } from "@/components/app/states";
import { saveText, toCsv } from "@/lib/format";
import { cn } from "@/lib/utils";

export interface ExportColumn {
  key: string;
  header: string;
}

export interface DataTableProps<T extends { id: string }> {
  columns: ColumnDef<T, unknown>[];
  data: T[];
  total: number;
  page: number;
  pageSize: number;
  onPageChange: (p: number) => void;
  onPageSizeChange?: (s: number) => void;
  loading?: boolean;
  error?: unknown;
  onRetry?: () => void;
  empty?: React.ReactNode;
  search?: string;
  onSearch?: (q: string) => void;
  searchPlaceholder?: string;
  toolbar?: React.ReactNode;
  /** Enables a row-selection column; `bulk` renders actions for the selected rows. */
  bulk?: (selected: T[], clear: () => void) => React.ReactNode;
  exportName?: string;
  exportColumns?: ExportColumn[];
  onRowClick?: (row: T) => void;
  defaultHidden?: string[];
  storageKey?: string;
  /** Server-side sorting: sort state is owned by the caller and applied by the API, not within the loaded page. */
  manualSort?: { state: SortingState; onChange: (s: SortingState) => void };
}

export function DataTable<T extends { id: string }>({
  columns,
  data,
  total,
  page,
  pageSize,
  onPageChange,
  onPageSizeChange,
  loading,
  error,
  onRetry,
  empty,
  search,
  onSearch,
  searchPlaceholder = "Search…",
  toolbar,
  bulk,
  exportName,
  exportColumns,
  onRowClick,
  defaultHidden,
  storageKey,
  manualSort,
}: DataTableProps<T>) {
  const [localSorting, setLocalSorting] = React.useState<SortingState>([]);
  const sorting = manualSort ? manualSort.state : localSorting;
  const setSorting = React.useCallback((u: SortingState | ((p: SortingState) => SortingState)) => {
    if (manualSort) manualSort.onChange(typeof u === "function" ? u(manualSort.state) : u);
    else setLocalSorting(u);
  }, [manualSort]);
  const [visibility, setVisibility] = React.useState<VisibilityState>(() => {
    const base = Object.fromEntries((defaultHidden ?? []).map((k) => [k, false]));
    if (!storageKey) return base;
    try {
      const s = window.localStorage.getItem(`lt.cols.${storageKey}`);
      return s ? { ...base, ...JSON.parse(s) } : base;
    } catch {
      return base;
    }
  });
  const [selection, setSelection] = React.useState<RowSelectionState>({});

  const allColumns = React.useMemo<ColumnDef<T, unknown>[]>(() => {
    if (!bulk) return columns;
    return [
      {
        id: "_select",
        enableSorting: false,
        enableHiding: false,
        header: ({ table }) => (
          <Checkbox
            aria-label="Select all rows on this page"
            checked={table.getIsAllPageRowsSelected()}
            indeterminate={table.getIsSomePageRowsSelected()}
            onCheckedChange={(v) => table.toggleAllPageRowsSelected(!!v)}
          />
        ),
        cell: ({ row }) => (
          <Checkbox
            aria-label="Select row"
            checked={row.getIsSelected()}
            onClick={(e) => e.stopPropagation()}
            onCheckedChange={(v) => row.toggleSelected(!!v)}
          />
        ),
      },
      ...columns,
    ];
  }, [columns, bulk]);

  const table = useReactTable({
    data,
    columns: allColumns,
    state: { sorting, columnVisibility: visibility, rowSelection: selection },
    onSortingChange: setSorting,
    onColumnVisibilityChange: (u) => {
      setVisibility((prev) => {
        const next = typeof u === "function" ? u(prev) : u;
        if (storageKey) {
          try {
            window.localStorage.setItem(`lt.cols.${storageKey}`, JSON.stringify(next));
          } catch {
            /* ignore */
          }
        }
        return next;
      });
    },
    onRowSelectionChange: setSelection,
    getRowId: (r) => r.id,
    getCoreRowModel: getCoreRowModel(),
    ...(manualSort ? { manualSorting: true, enableSortingRemoval: true } : { getSortedRowModel: getSortedRowModel() }),
    enableRowSelection: !!bulk,
  });

  const selected = table.getSelectedRowModel().rows.map((r) => r.original);
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const [searchDraft, setSearchDraft] = React.useState(search ?? "");
  React.useEffect(() => {
    if (!onSearch) return;
    const t = setTimeout(() => {
      if (searchDraft !== (search ?? "")) onSearch(searchDraft);
    }, 350);
    return () => clearTimeout(t);
  }, [searchDraft, onSearch, search]);

  const exportCsv = () => {
    const cols =
      exportColumns ??
      table
        .getVisibleLeafColumns()
        .filter((c) => c.id !== "_select")
        .map((c) => ({ key: c.id, header: typeof c.columnDef.header === "string" ? c.columnDef.header : c.id }));
    const rows = (selected.length ? selected : data) as unknown as Record<string, unknown>[];
    saveText(`${exportName ?? "export"}.csv`, toCsv(rows, cols));
  };

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        {onSearch && (
          <div className="relative w-full max-w-xs">
            <Search className="pointer-events-none absolute left-2.5 top-2 size-4 text-muted-foreground" aria-hidden />
            <Input
              aria-label="Search"
              className="pl-8"
              placeholder={searchPlaceholder}
              value={searchDraft}
              onChange={(e) => setSearchDraft(e.target.value)}
            />
          </div>
        )}
        {toolbar}
        <div className="ml-auto flex items-center gap-2">
          {bulk && selected.length > 0 && (
            <div className="flex items-center gap-2 rounded-md border bg-muted/40 px-2 py-1 text-xs">
              <span className="text-muted-foreground">{selected.length} selected</span>
              {bulk(selected, () => setSelection({}))}
            </div>
          )}
          {exportName && (
            <Button variant="outline" size="sm" onClick={exportCsv} disabled={!data.length}>
              <Download /> Export CSV{selected.length ? " (selected)" : ""}
            </Button>
          )}
          <DropdownMenu>
            <DropdownMenuTrigger render={<Button variant="outline" size="sm" />}>
              <Columns3 /> Columns
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuGroup>
                <DropdownMenuLabel>Toggle columns</DropdownMenuLabel>
                {table
                  .getAllLeafColumns()
                  .filter((c) => c.getCanHide())
                  .map((c) => (
                    <DropdownMenuCheckboxItem key={c.id} checked={c.getIsVisible()} onCheckedChange={(v) => c.toggleVisibility(!!v)}>
                      {typeof c.columnDef.header === "string" ? c.columnDef.header : c.id}
                    </DropdownMenuCheckboxItem>
                  ))}
              </DropdownMenuGroup>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>

      {error ? (
        <ErrorState error={error} onRetry={onRetry} />
      ) : loading ? (
        <LoadingRows />
      ) : data.length === 0 ? (
        <>{empty}</>
      ) : (
        <div className="rounded-lg border">
          <Table>
            <TableHeader>
              {table.getHeaderGroups().map((hg) => (
                <TableRow key={hg.id}>
                  {hg.headers.map((h) => {
                    const sorted = h.column.getIsSorted();
                    return (
                      <TableHead key={h.id} aria-sort={sorted === "asc" ? "ascending" : sorted === "desc" ? "descending" : "none"}>
                        {h.isPlaceholder ? null : h.column.getCanSort() ? (
                          <button
                            type="button"
                            className="-ml-1 inline-flex items-center gap-1 rounded px-1 py-0.5 hover:bg-muted"
                            onClick={h.column.getToggleSortingHandler()}
                          >
                            {flexRender(h.column.columnDef.header, h.getContext())}
                            {sorted === "asc" ? <ArrowUp className="size-3" /> : sorted === "desc" ? <ArrowDown className="size-3" /> : <ArrowUpDown className="size-3 opacity-40" />}
                          </button>
                        ) : (
                          flexRender(h.column.columnDef.header, h.getContext())
                        )}
                      </TableHead>
                    );
                  })}
                </TableRow>
              ))}
            </TableHeader>
            <TableBody>
              {table.getRowModel().rows.map((row) => (
                <TableRow
                  key={row.id}
                  data-state={row.getIsSelected() ? "selected" : undefined}
                  className={cn(onRowClick && "cursor-pointer")}
                  onClick={onRowClick ? () => onRowClick(row.original) : undefined}
                >
                  {row.getVisibleCells().map((cell) => (
                    <TableCell key={cell.id} className="max-w-[28rem] truncate">
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </TableCell>
                  ))}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}

      {!error && (total > 0 || loading) && (
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
          <span>
            {total.toLocaleString()} {total === 1 ? "record" : "records"}
            {sorting.length > 0 && !manualSort && " · sorted within this page"}
          </span>
          <div className="flex items-center gap-2">
            {onPageSizeChange && (
              <Select value={String(pageSize)} onValueChange={(v) => v && onPageSizeChange(Number(v))}>
                <SelectTrigger size="sm" aria-label="Rows per page" className="w-[5.5rem]">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {[25, 50, 100, 200].map((n) => (
                    <SelectItem key={n} value={String(n)}>
                      {n} / page
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            )}
            <span>
              Page {page} of {pages}
            </span>
            <Button variant="outline" size="icon-sm" aria-label="Previous page" disabled={page <= 1} onClick={() => onPageChange(page - 1)}>
              <ChevronLeft />
            </Button>
            <Button variant="outline" size="icon-sm" aria-label="Next page" disabled={page >= pages} onClick={() => onPageChange(page + 1)}>
              <ChevronRight />
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
