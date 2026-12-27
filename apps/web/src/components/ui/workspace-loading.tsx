import * as React from "react";
import { NavikaMark } from "@/components/navika-brand";
import { cn } from "@/lib/utils";

export function WorkspaceLoading({
  label,
  className,
}: {
  label: string;
  className?: string;
}) {
  return (
    <div
      role="status"
      data-workspace-loading
      className={cn(
        "flex min-h-[calc(100dvh-var(--navika-header-height))] flex-col items-center justify-center gap-4 p-6",
        className,
      )}
    >
      <NavikaMark className="navika-loader-mark size-12" />
      <p className="text-sm font-medium text-muted-foreground">{label}</p>
      <div
        aria-hidden="true"
        className="navika-loader-track h-1.5 w-24 rounded-full bg-secondary"
      />
    </div>
  );
}
