import * as React from "react";
import { ShieldHalf } from "lucide-react";

export function AuthCard({ title, description, children, footer }: { title: string; description: string; children: React.ReactNode; footer?: React.ReactNode }) {
  return (
    <div className="flex min-h-screen items-center justify-center p-4">
      <div className="w-full max-w-sm">
        <div className="mb-6 flex items-center gap-2 text-sm font-semibold">
          <ShieldHalf className="size-4" aria-hidden /> Legacy Technology Risk Intelligence
        </div>
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        <p className="mb-5 mt-1 text-sm text-muted-foreground">{description}</p>
        {children}
        {footer && <div className="mt-4 text-sm text-muted-foreground">{footer}</div>}
      </div>
    </div>
  );
}
