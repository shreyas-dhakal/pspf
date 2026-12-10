"use client";

import * as React from "react";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { useOrgQuery } from "@/lib/hooks";
import { asArray } from "@/lib/format";
import type { Row } from "@/lib/api";

/** Business owners (people accountable for systems/risks), from the business-context API. */
export function useBusinessOwners() {
  return useOrgQuery<Row[]>(["bc-owners-all"], "/business-context/owners", { query: { page_size: 200 }, staleTime: 60_000, select: (r) => asArray<Row>((r as { items?: unknown })?.items ?? r) });
}

export function OwnerName({ id }: { id: string | null | undefined }) {
  const owners = useBusinessOwners();
  if (!id) return <span className="text-muted-foreground">Unassigned</span>;
  const o = owners.data?.find((x) => x.id === id);
  return <span>{o ? String(o.name) : <span className="font-mono text-xs">{id.slice(0, 8)}</span>}</span>;
}

export function OwnerSelect({ value, onChange, id, disabled }: { value: string; onChange: (v: string) => void; id?: string; disabled?: boolean }) {
  const owners = useBusinessOwners();
  return (
    <Select value={value || "__none"} onValueChange={(v) => onChange(!v || v === "__none" ? "" : v)} disabled={disabled}>
      <SelectTrigger id={id} className="w-full" aria-label="Business owner"><SelectValue>{(v: string) => (v && v !== "__none" ? String(owners.data?.find((o) => o.id === v)?.name ?? v) : "Unassigned")}</SelectValue></SelectTrigger>
      <SelectContent>
        <SelectItem value="__none">Unassigned</SelectItem>
        {owners.data?.map((o) => <SelectItem key={o.id} value={o.id}>{String(o.name)}{o.role ? ` · ${String(o.role)}` : ""}</SelectItem>)}
      </SelectContent>
    </Select>
  );
}

/** Organisation members (users), from `GET /organisations/members`. Used wherever the API wants a user id. */
export function useMembers() {
  return useOrgQuery<Row[]>(["members"], "/organisations/members", { staleTime: 60_000, select: (r) => asArray<Row>((r as { items?: unknown })?.items ?? r) });
}

export function memberLabel(m: Row | undefined, fallback: string) {
  if (!m) return fallback;
  return String(m.display_name || m.email);
}

export function MemberName({ id }: { id: string | null | undefined }) {
  const members = useMembers();
  if (!id) return <span className="text-muted-foreground">Unassigned</span>;
  const m = members.data?.find((x) => x.id === id);
  return <span>{m ? memberLabel(m, id) : <span className="font-mono text-xs">{id.slice(0, 8)}</span>}</span>;
}

export function MemberSelect({ value, onChange, id, disabled }: { value: string; onChange: (v: string) => void; id?: string; disabled?: boolean }) {
  const members = useMembers();
  return (
    <Select value={value || "__none"} onValueChange={(v) => onChange(!v || v === "__none" ? "" : v)} disabled={disabled}>
      <SelectTrigger id={id} className="w-full" aria-label="Responsible owner"><SelectValue>{(v: string) => (v && v !== "__none" ? memberLabel(members.data?.find((m) => m.id === v), v) : "Unassigned")}</SelectValue></SelectTrigger>
      <SelectContent>
        <SelectItem value="__none">Unassigned</SelectItem>
        {members.data?.map((m) => <SelectItem key={String(m.id)} value={String(m.id)}>{memberLabel(m, String(m.id))} · {String(m.role)}</SelectItem>)}
      </SelectContent>
    </Select>
  );
}
