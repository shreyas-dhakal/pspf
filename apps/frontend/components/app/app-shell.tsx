"use client";

import * as React from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { LogOut, ShieldHalf } from "lucide-react";
import {
  Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarGroupContent, SidebarGroupLabel, SidebarHeader, SidebarInset, SidebarMenu,
  SidebarMenuButton, SidebarMenuItem, SidebarProvider, SidebarTrigger,
} from "@/components/ui/sidebar";
import { Button } from "@/components/ui/button";
import { Separator } from "@/components/ui/separator";
import { OrgSwitcher } from "@/components/app/org-switcher";
import { ThemeToggle } from "@/components/app/theme-toggle";
import { NAV, ALL_NAV } from "@/components/app/nav";
import { LoadingBlock } from "@/components/app/states";
import { useAuth } from "@/lib/auth";

export function AppShell({ children }: { children: React.ReactNode }) {
  const { ready, token, me, org, orgsLoading, orgs, logout } = useAuth();
  const router = useRouter();
  const pathname = usePathname();

  React.useEffect(() => {
    if (ready && !token) router.replace("/login");
  }, [ready, token, router]);

  // First-run: a signed-in user without any organisation is guided to onboarding.
  React.useEffect(() => {
    if (ready && token && !orgsLoading && orgs.length === 0) router.replace("/onboarding");
  }, [ready, token, orgsLoading, orgs.length, router]);

  if (!ready || !token || orgsLoading || !org) {
    return (
      <div className="mx-auto max-w-3xl space-y-3 p-8">
        <LoadingBlock className="h-10" />
        <LoadingBlock />
      </div>
    );
  }

  const current = ALL_NAV.find((n) => pathname === n.href || pathname.startsWith(`${n.href}/`));

  return (
    <SidebarProvider>
      <Sidebar>
        <SidebarHeader className="gap-3 p-3">
          <Link href="/overview" className="flex items-center gap-2 px-1 text-sm font-semibold">
            <ShieldHalf className="size-4" aria-hidden /> Legacy Tech Risk
          </Link>
          <OrgSwitcher />
        </SidebarHeader>
        <SidebarContent>
          {NAV.map((g) => (
            <SidebarGroup key={g.label}>
              <SidebarGroupLabel>{g.label}</SidebarGroupLabel>
              <SidebarGroupContent>
                <SidebarMenu>
                  {g.items.map((n) => (
                    <SidebarMenuItem key={n.href}>
                      <SidebarMenuButton isActive={pathname === n.href || pathname.startsWith(`${n.href}/`)} render={<Link href={n.href} />}>
                        <n.icon />
                        <span>{n.title}</span>
                      </SidebarMenuButton>
                    </SidebarMenuItem>
                  ))}
                </SidebarMenu>
              </SidebarGroupContent>
            </SidebarGroup>
          ))}
        </SidebarContent>
        <SidebarFooter className="p-3">
          <div className="flex items-center justify-between gap-2">
            <div className="min-w-0 text-xs">
              <div className="truncate font-medium">{me?.display_name || me?.email || "Signed in"}</div>
              <div className="truncate text-muted-foreground">{org.role}</div>
            </div>
            <Button variant="ghost" size="icon" aria-label="Sign out" onClick={() => { logout(); router.replace("/login"); }}>
              <LogOut />
            </Button>
          </div>
        </SidebarFooter>
      </Sidebar>
      <SidebarInset>
        <header className="sticky top-0 z-10 flex h-12 items-center gap-2 border-b bg-background/95 px-3 backdrop-blur">
          <SidebarTrigger aria-label="Toggle navigation" />
          <Separator orientation="vertical" className="h-5" />
          <span className="truncate text-sm text-muted-foreground">{current?.title ?? "Legacy Technology Risk Intelligence"}</span>
          <div className="ml-auto"><ThemeToggle /></div>
        </header>
        <main className="mx-auto w-full max-w-[1600px] flex-1 p-4 md:p-6">{children}</main>
      </SidebarInset>
    </SidebarProvider>
  );
}
