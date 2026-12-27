"use client";

import * as React from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useAuth } from "@/components/providers/auth-provider";
import { WorkspaceLoading } from "@/components/ui/workspace-loading";

function AuthGateInner({ children }: { children: React.ReactNode }) {
  const { status } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();

  React.useEffect(() => {
    if (status === "signed-out") {
      router.replace("/login");
      return;
    }
    if (status === "unauthenticated") {
      const qs = searchParams?.toString();
      const fullPath = `${pathname}${qs ? `?${qs}` : ""}`;
      const nextParam = encodeURIComponent(fullPath);
      router.replace(`/login?next=${nextParam}`);
    }
  }, [status, pathname, searchParams, router]);

  if (status === "loading") {
    return <SessionLoading />;
  }

  if (status !== "authenticated") {
    return null;
  }

  return <>{children}</>;
}

function SessionLoading() {
  return <WorkspaceLoading label="Opening your workspace…" />;
}

export function AuthGate({ children }: { children: React.ReactNode }) {
  return (
    <React.Suspense fallback={<SessionLoading />}>
      <AuthGateInner>{children}</AuthGateInner>
    </React.Suspense>
  );
}
