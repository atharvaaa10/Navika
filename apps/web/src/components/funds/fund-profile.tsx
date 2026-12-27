"use client";

import * as React from "react";
import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CheckCircle2, History, Loader2 } from "lucide-react";

import { fundsApi } from "@/lib/funds-api";
import { pollNavHistory } from "@/lib/nav-polling";
import {
  formatDateString,
  formatNav,
  getAssetClassBadge,
  getOptionBadge,
  getPlanBadge,
} from "@/lib/format";
import { NavChart } from "@/components/funds/nav-chart";
import { Button } from "@/components/ui/button";
import type { FundDetailResponse, FundNavHistoryResponse } from "@/types/funds";

export function FundProfile({
  schemeCode,
  compact = false,
}: {
  schemeCode: number;
  compact?: boolean;
}) {
  const queryClient = useQueryClient();

  const [isPolling, setIsPolling] = useState(false);
  const [pollAttempts, setPollAttempts] = useState(0);
  const [pollError, setPollError] = useState<string | null>(null);
  const pollController = useRef<AbortController | null>(null);

  // 1. Query Fund Details
  const {
    data: fund,
    isLoading: isFundLoading,
    error: fundError,
  } = useQuery<FundDetailResponse>({
    queryKey: ["fund-detail", schemeCode],
    queryFn: async () => fundsApi.getDetail(schemeCode),
    enabled: !Number.isNaN(schemeCode),
  });

  // 2. Query NAV History
  const {
    data: navHistory,
    isLoading: isNavLoading,
    refetch: refetchNav,
  } = useQuery<FundNavHistoryResponse>({
    queryKey: ["fund-nav", schemeCode],
    queryFn: async () => fundsApi.getNavHistory(schemeCode),
    enabled: !Number.isNaN(schemeCode),
  });

  useEffect(() => () => pollController.current?.abort(), []);

  const handleStartTracking = async () => {
    if (pollController.current) return;
    const controller = new AbortController();
    pollController.current = controller;
    setPollError(null);
    setIsPolling(true);
    setPollAttempts(0);
    try {
      await fundsApi.trackFund(schemeCode);
      const found = await pollNavHistory({
        signal: controller.signal,
        onAttempt: setPollAttempts,
        checkFn: async () => Boolean((await refetchNav()).data?.history_available),
      });
      if (found) {
        void queryClient.invalidateQueries({ queryKey: ["fund-detail", schemeCode] });
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        setPollError(error instanceof Error ? error.message : "Could not load historical NAV.");
      }
    } finally {
      if (pollController.current === controller) {
        pollController.current = null;
        if (!controller.signal.aborted) setIsPolling(false);
      }
    }
  };

  if (Number.isNaN(schemeCode)) {
    return (
      <div className="rounded-lg border border-destructive/20 bg-destructive/10 p-6 text-center text-sm text-destructive">
        Invalid scheme code provided.
      </div>
    );
  }

  if (isFundLoading) {
    return (
      <div className="space-y-4">
        <div className="h-8 w-48 animate-pulse rounded bg-muted" />
        <div className="h-64 w-full animate-pulse rounded-lg border border-border bg-muted/30" />
      </div>
    );
  }

  if (fundError || !fund) {
    return (
      <div className="space-y-4">
        <Link
          href="/funds"
          className="inline-flex items-center text-xs text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="mr-1 h-3.5 w-3.5" />
          Back to all funds
        </Link>
        <div className="rounded-lg border border-destructive/20 bg-destructive/10 p-6 text-center text-sm text-destructive">
          Fund not found or failed to load.
        </div>
      </div>
    );
  }

  const Heading = compact ? "h2" : "h1";
  const assetBadge = getAssetClassBadge(fund.asset_class);
  const planBadge = getPlanBadge(fund.plan_type);
  const optionBadge = getOptionBadge(fund.option_type);

  return (
    <div className="space-y-6">
      {/* Navigation and Top Bar */}
      {!compact && (
        <div>
          <Link
            href="/funds"
            className="inline-flex items-center text-xs text-muted-foreground hover:text-foreground transition-colors"
          >
            <ArrowLeft className="mr-1 h-3.5 w-3.5" />
            Back to all funds
          </Link>
        </div>
      )}

      {/* Fund Overview Card */}
      <div className="workspace-panel space-y-3 p-4 sm:p-5">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-start sm:justify-between">
          <div className="space-y-1">
            <Heading className="text-xl font-semibold tracking-tight sm:text-2xl">
              {fund.name}
            </Heading>
            <p className="text-sm font-medium text-muted-foreground">
              {fund.amc}
            </p>
            <div className="flex flex-wrap items-center gap-1.5 pt-1">
              <span
                className={`inline-flex items-center rounded border px-2 py-0.5 text-xs font-semibold ${assetBadge.className}`}
              >
                {assetBadge.label}
              </span>
              <span
                className={`inline-flex items-center rounded border px-2 py-0.5 text-xs font-medium ${planBadge.className}`}
              >
                {planBadge.label}
              </span>
              <span
                className={`inline-flex items-center rounded border px-2 py-0.5 text-xs font-medium ${optionBadge.className}`}
              >
                {optionBadge.label}
              </span>
              {fund.is_tracked && (
                <span className="inline-flex items-center rounded border border-primary/20 bg-primary/10 px-2 py-0.5 text-xs font-medium text-primary">
                  <CheckCircle2 className="mr-1 h-3 w-3" />
                  Tracked
                </span>
              )}
            </div>
          </div>

          <div className="text-left sm:text-right">
            <div className="text-xs text-muted-foreground">Latest NAV</div>
            <div className="text-2xl font-bold font-mono text-foreground">
              {formatNav(fund.latest_nav)}
            </div>
            <div className="text-xs text-muted-foreground">
              as of {formatDateString(fund.latest_nav_date)}
            </div>
          </div>
        </div>
      </div>

      {/* Historical NAV Chart / Backfill Section */}
      <div className="space-y-4">
        {isNavLoading ? (
          <div className="h-72 w-full animate-pulse rounded-lg border border-border bg-muted/30" />
        ) : navHistory?.history_available ? (
          <NavChart points={navHistory.points} schemeName={fund.name} />
        ) : (
          <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-border bg-card p-8 text-center space-y-3">
            <History className="h-10 w-10 text-muted-foreground opacity-50" />
            <div className="space-y-1">
              <h3 className="text-sm font-semibold text-foreground">
                Historical NAV data is not loaded yet
              </h3>
              <p className="text-xs text-muted-foreground max-w-sm">
                Track this scheme to automatically backfill historical NAV time
                series from mfapi.in.
              </p>
            </div>

            {pollError && (
              <div className="rounded border border-destructive/20 bg-destructive/10 px-3 py-1.5 text-xs text-destructive max-w-md">
                {pollError}
              </div>
            )}

            <Button
              onClick={handleStartTracking}
              disabled={isPolling}
              size="sm"
              className="mt-2"
            >
              {isPolling ? (
                <>
                  <Loader2 className="mr-2 h-3.5 w-3.5 animate-spin" />
                  Fetching history…{pollAttempts > 0 && " (check " + pollAttempts + ")"}
                </>
              ) : (
                "Load NAV history"
              )}
            </Button>
          </div>
        )}
      </div>

      {compact && (
        <Link
          href={"/funds/" + schemeCode}
          className="inline-flex items-center rounded-md border bg-card px-3 py-2 text-sm font-medium text-primary hover:bg-accent"
        >
          Open fund details
        </Link>
      )}

      {/* Metadata & Classification Grid */}
      <div className="workspace-panel p-4 sm:p-5">
        <h3 className="text-sm font-semibold text-foreground border-b border-border pb-3 mb-4">
          Scheme Classification & Identifiers
        </h3>
        <dl className="grid grid-cols-1 gap-x-6 gap-y-4 sm:grid-cols-2 md:grid-cols-3 text-sm">
          <div>
            <dt className="text-xs text-muted-foreground">AMFI Scheme Code</dt>
            <dd className="font-mono text-sm font-medium text-foreground mt-0.5">
              {fund.scheme_code}
            </dd>
          </div>

          <div>
            <dt className="text-xs text-muted-foreground">
              ISIN (Growth / Payout)
            </dt>
            <dd className="font-mono text-sm font-medium text-foreground mt-0.5">
              {fund.isin_growth || "—"}
            </dd>
          </div>

          <div>
            <dt className="text-xs text-muted-foreground">
              ISIN (Reinvestment)
            </dt>
            <dd className="font-mono text-sm font-medium text-foreground mt-0.5">
              {fund.isin_reinvest || "—"}
            </dd>
          </div>

          <div>
            <dt className="text-xs text-muted-foreground">SEBI Category</dt>
            <dd className="text-sm font-medium text-foreground mt-0.5">
              {fund.category_raw}
            </dd>
          </div>

          <div>
            <dt className="text-xs text-muted-foreground">Subcategory</dt>
            <dd className="text-sm font-medium text-foreground capitalize mt-0.5">
              {fund.sub_category ? fund.sub_category.replace(/-/g, " ") : "—"}
            </dd>
          </div>

          <div>
            <dt className="text-xs text-muted-foreground">
              Classification Source
            </dt>
            <dd className="text-sm font-medium text-foreground capitalize mt-0.5">
              {fund.classification_source.replace(/_/g, " ")}
            </dd>
          </div>

          <div>
            <dt className="text-xs text-muted-foreground">Active Status</dt>
            <dd className="text-sm font-medium text-foreground mt-0.5">
              {fund.is_active ? "Active" : "Inactive"}
            </dd>
          </div>

          <div>
            <dt className="text-xs text-muted-foreground">Fund House</dt>
            <dd className="text-sm font-medium text-foreground mt-0.5">
              {fund.amc}
            </dd>
          </div>
        </dl>
      </div>
    </div>
  );
}
