"use client";

import { useQuery } from "@tanstack/react-query";
import { AlertCircle, CheckCircle2 } from "lucide-react";
import { fundsApi } from "@/lib/funds-api";
import { cn } from "@/lib/utils";

const syncDate = new Intl.DateTimeFormat("en-IN", {
  timeZone: "Asia/Kolkata",
  day: "numeric",
  month: "short",
  year: "numeric",
});

export function NavSyncStatus() {
  const { data, isError } = useQuery({
    queryKey: ["nav-status"],
    queryFn: fundsApi.getNavStatus,
    staleTime: 60_000,
    refetchInterval: 300_000,
  });
  if (!data && !isError) return null;

  const lastSuccess = data?.last_success_time
    ? new Date(data.last_success_time)
    : null;
  const hasDate = lastSuccess !== null && !Number.isNaN(lastSuccess.getTime());
  const delayed =
    isError ||
    !data ||
    data.is_stale ||
    data.last_run_status === "failed" ||
    data.last_run_status === "aborted";
  const Icon = delayed ? AlertCircle : CheckCircle2;

  return (
    <div
      className={cn(
        "inline-flex flex-wrap items-center gap-x-1.5 gap-y-0.5 rounded-md border bg-card px-2.5 py-1.5 text-xs",
        delayed ? "text-[var(--navika-teak)]" : "text-primary",
      )}
    >
      <Icon className="size-3.5 shrink-0" aria-hidden="true" />
      <span className="font-semibold">
        {isError
          ? "AMFI sync status unavailable"
          : delayed
            ? "AMFI sync delayed"
            : "AMFI sync on schedule"}
      </span>
      {hasDate && (
        <span className="text-muted-foreground">
          Last success{" "}
          <time dateTime={data?.last_success_time ?? undefined}>
            {syncDate.format(lastSuccess)}
          </time>
        </span>
      )}
    </div>
  );
}
