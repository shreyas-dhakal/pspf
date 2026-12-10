"use client";

import Link from "next/link";
import { Building2, Check, ChevronsUpDown, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuGroup, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useAuth } from "@/lib/auth";
import { label } from "@/lib/format";

export function OrgSwitcher() {
  const { orgs, org, switchOrg, scopes, scope, switchScope } = useAuth();
  return (
    <DropdownMenu>
      <DropdownMenuTrigger render={<Button variant="outline" className="h-9 w-full justify-between gap-2 px-2" aria-label="Switch organisation or scope" />}>
        <span className="flex min-w-0 items-center gap-2">
          <Building2 className="size-4 shrink-0" aria-hidden />
          <span className="min-w-0 text-left leading-tight">
            <span className="block truncate text-sm font-medium">{org?.name ?? "No organisation"}</span>
            <span className="block truncate text-xs font-normal text-muted-foreground">{scope?.name ?? "No assessment scope"}</span>
          </span>
        </span>
        <ChevronsUpDown className="size-3.5 shrink-0 opacity-60" />
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="w-64">
        <DropdownMenuGroup>
          <DropdownMenuLabel>Organisations</DropdownMenuLabel>
          {orgs.map((o) => (
            <DropdownMenuItem key={o.id} onClick={() => switchOrg(o.id)}>
              <span className="flex-1 truncate">{o.name}</span>
              <span className="text-xs text-muted-foreground">{label(o.role)}</span>
              {o.id === org?.id && <Check />}
            </DropdownMenuItem>
          ))}
        </DropdownMenuGroup>
        {scopes.length > 0 && (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuGroup>
              <DropdownMenuLabel>Assessment scope</DropdownMenuLabel>
              {scopes.map((s) => (
                <DropdownMenuItem key={s.id} onClick={() => switchScope(s.id)}>
                  <span className="flex-1 truncate">{s.name}</span>
                  {s.id === scope?.id && <Check />}
                </DropdownMenuItem>
              ))}
            </DropdownMenuGroup>
          </>
        )}
        <DropdownMenuSeparator />
        <DropdownMenuItem render={<Link href="/onboarding" />}>
          <Plus /> New organisation or scope
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
