"use client";

import * as React from "react";
import Link from "next/link";
import { AlertTriangle, Inbox, PlugZap, RotateCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ApiError, errorMessage } from "@/lib/api";
import { cn } from "@/lib/utils";

export function LoadingRows({ rows = 6, className }: { rows?: number; className?: string }) {
  return (
    <div className={cn("space-y-2", className)} role="status" aria-label="Loading">
      {Array.from({ length: rows }).map((_, i) => (
        <Skeleton key={i} className="h-9 w-full" />
      ))}
    </div>
  );
}

export function LoadingBlock({ className }: { className?: string }) {
  return <Skeleton className={cn("h-32 w-full", className)} role="status" aria-label="Loading" />;
}

export function EmptyState({
  title,
  description,
  action,
  icon: Icon = Inbox,
  className,
}: {
  title: string;
  description?: React.ReactNode;
  action?: { label: string; href?: string; onClick?: () => void };
  icon?: React.ComponentType<{ className?: string }>;
  className?: string;
}) {
  return (
    <div className={cn("flex flex-col items-center justify-center gap-2 rounded-lg border border-dashed px-6 py-10 text-center", className)}>
      <Icon className="size-6 text-muted-foreground" aria-hidden />
      <p className="text-sm font-medium">{title}</p>
      {description && <p className="max-w-md text-sm text-muted-foreground">{description}</p>}
      {action &&
        (action.href ? (
          <Button size="sm" className="mt-2" render={<Link href={action.href} />}>
            {action.label}
          </Button>
        ) : (
          <Button size="sm" className="mt-2" onClick={action.onClick}>
            {action.label}
          </Button>
        ))}
    </div>
  );
}

export function ErrorState({ error, onRetry, className }: { error: unknown; onRetry?: () => void; className?: string }) {
  const unavailable = error instanceof ApiError && error.unavailable;
  const Icon = unavailable ? PlugZap : AlertTriangle;
  return (
    <div
      role="alert"
      className={cn("flex flex-col items-start gap-2 rounded-lg border px-4 py-4 text-sm", unavailable ? "bg-muted/40" : "border-destructive/30 bg-destructive/5", className)}
    >
      <div className="flex items-center gap-2 font-medium">
        <Icon className={cn("size-4", unavailable ? "text-muted-foreground" : "text-destructive")} aria-hidden />
        {unavailable ? "Endpoint not available yet" : "Something went wrong"}
      </div>
      <p className="text-muted-foreground">
        {unavailable
          ? "The connected backend does not serve this route yet. It will populate automatically once the corresponding service is deployed."
          : errorMessage(error)}
      </p>
      {onRetry && (
        <Button variant="outline" size="sm" onClick={onRetry}>
          <RotateCw /> Retry
        </Button>
      )}
    </div>
  );
}

/** Render loading / error / empty / data for a query in a uniform way. */
export function QueryBoundary<T>({
  query,
  isEmpty,
  empty,
  children,
  loading,
}: {
  query: { isLoading: boolean; error: unknown; data: T | undefined; refetch: () => unknown };
  isEmpty?: (d: T) => boolean;
  empty?: React.ReactNode;
  loading?: React.ReactNode;
  children: (d: T) => React.ReactNode;
}) {
  if (query.isLoading) return <>{loading ?? <LoadingRows />}</>;
  if (query.error) return <ErrorState error={query.error} onRetry={() => query.refetch()} />;
  if (query.data === undefined) return null;
  if (isEmpty?.(query.data)) return <>{empty}</>;
  return <>{children(query.data)}</>;
}
