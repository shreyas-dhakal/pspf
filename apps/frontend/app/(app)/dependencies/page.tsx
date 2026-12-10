"use client";

import * as React from "react";
import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { PageHeader } from "@/components/app/page-header";
import { DependencyExplorer } from "@/components/app/dependency-explorer";
import { LoadingBlock } from "@/components/app/states";

export default function DependenciesPage() {
  return (
    <>
      <PageHeader
        title="Dependency explorer"
        description="Technology, vulnerability and business dependencies. Edges point from a consumer to what it depends on. Inferred relationships are marked and can be confirmed or rejected with a justification."
      />
      <Suspense fallback={<LoadingBlock className="h-96" />}>
        <Inner />
      </Suspense>
    </>
  );
}

function Inner() {
  const sp = useSearchParams();
  return <DependencyExplorer initialNode={sp.get("node")} />;
}
