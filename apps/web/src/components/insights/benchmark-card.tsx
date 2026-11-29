"use client";

import * as React from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { AlertCircle, AlertTriangle, BarChart3, Loader2, RefreshCw, Search } from "lucide-react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ApiError } from "@/lib/api";
import { formatDate, formatInr, formatPercent, formatSignedGain } from "@/lib/format";
import { fundsApi } from "@/lib/funds-api";
import { getPortfolioBenchmark } from "@/lib/insights-api";

interface BenchmarkCardProps {
  portfolioId: string;
}

const DEFAULT_BENCHMARK_SCHEME_CODE = 120716;

export function BenchmarkCard({ portfolioId }: BenchmarkCardProps) {
  const [schemeCodeInput, setSchemeCodeInput] = React.useState(
    String(DEFAULT_BENCHMARK_SCHEME_CODE),
  );
  const [activeSchemeCode, setActiveSchemeCode] = React.useState<number>(
    DEFAULT_BENCHMARK_SCHEME_CODE,
  );
  const [fundSearch, setFundSearch] = React.useState("");
  const [trackMessage, setTrackMessage] = React.useState<string | null>(null);

  const { data: searchData, isFetching: isSearching } = useQuery({
    queryKey: ["benchmark-fund-search", fundSearch],
    queryFn: () => {
      const qs = new URLSearchParams();
      qs.set("q", fundSearch.trim());
      qs.set("limit", "6");
      return fundsApi.searchFunds(qs);
    },
    enabled: fundSearch.trim().length >= 2,
  });

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["benchmark-comparison", portfolioId, activeSchemeCode],
    queryFn: () => getPortfolioBenchmark(portfolioId, activeSchemeCode),
    enabled: !!portfolioId && activeSchemeCode > 0,
    retry: false,
  });

  const trackMutation = useMutation({
    mutationFn: (code: number) => fundsApi.trackFund(code),
    onSuccess: (res) => {
      setTrackMessage(
        res.status === "queued"
          ? `NAV backfill queued for AMFI ${res.scheme_code}. Retry in a few seconds.`
          : `AMFI ${res.scheme_code} is already tracked.`,
      );
      void refetch();
    },
  });

  const apiError = error instanceof ApiError ? error : null;

  const formatXirrPct = (rate: string | null) => {
    if (rate === null) return "N/A";
    const pct = (parseFloat(rate) * 100).toFixed(2);
    return `${pct}%`;
  };

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
          <div>
            <CardTitle className="text-lg font-semibold flex items-center gap-2">
              <BarChart3 className="h-5 w-5 text-primary" />
              Benchmark Comparison
            </CardTitle>
            <CardDescription>
              Replays your exact external cash flows against a mutual fund benchmark&apos;s
              historical NAVs.
            </CardDescription>
          </div>
          {data && (
            <div className="text-xs text-muted-foreground">
              As of <span className="font-mono font-medium">{formatDate(data.as_of)}</span>
            </div>
          )}
        </div>
      </CardHeader>

      <CardContent className="space-y-4">
        {/* Benchmark Picker */}
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          <form
            className="flex items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              const parsed = parseInt(schemeCodeInput, 10);
              if (!Number.isNaN(parsed) && parsed > 0) {
                setTrackMessage(null);
                setActiveSchemeCode(parsed);
              }
            }}
          >
            <div className="flex-1 space-y-1">
              <Label htmlFor="benchmark-scheme-input" className="text-xs">
                Benchmark AMFI Scheme Code
              </Label>
              <Input
                id="benchmark-scheme-input"
                type="number"
                min={1}
                value={schemeCodeInput}
                onChange={(e) => setSchemeCodeInput(e.target.value)}
              />
            </div>
            <Button type="submit" size="sm">
              Compare
            </Button>
          </form>

          <div className="space-y-1 relative">
            <Label htmlFor="benchmark-search-input" className="text-xs">
              Search Index / Benchmark Fund
            </Label>
            <div className="relative">
              <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-muted-foreground" />
              <Input
                id="benchmark-search-input"
                placeholder="Search e.g. Nifty 50 Index..."
                className="pl-8"
                value={fundSearch}
                onChange={(e) => setFundSearch(e.target.value)}
              />
            </div>
            {isSearching && (
              <div className="text-xs text-muted-foreground flex items-center gap-1 pt-1">
                <Loader2 className="h-3 w-3 animate-spin" /> Searching funds...
              </div>
            )}
            {searchData?.items && searchData.items.length > 0 && (
              <div className="border rounded-md divide-y max-h-40 overflow-y-auto bg-popover text-popover-foreground">
                {searchData.items.map((item) => (
                  <button
                    key={item.scheme_code}
                    type="button"
                    className="w-full text-left px-2.5 py-1.5 text-xs hover:bg-muted"
                    onClick={() => {
                      setSchemeCodeInput(String(item.scheme_code));
                      setActiveSchemeCode(item.scheme_code);
                      setFundSearch("");
                      setTrackMessage(null);
                    }}
                  >
                    <div className="font-medium">{item.name}</div>
                    <div className="text-muted-foreground font-mono">
                      AMFI {item.scheme_code} • {item.amc}
                    </div>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>

        {trackMessage && (
          <Alert>
            <AlertDescription className="text-xs">{trackMessage}</AlertDescription>
          </Alert>
        )}

        {isLoading ? (
          <div className="flex h-28 items-center justify-center">
            <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
          </div>
        ) : apiError?.code === "BENCHMARK_NOT_TRACKED" ? (
          <Alert>
            <AlertTriangle className="h-4 w-4" />
            <AlertTitle>Benchmark Fund Not Tracked Yet</AlertTitle>
            <AlertDescription className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 pt-1">
              <span>{apiError.message}</span>
              <Button
                size="sm"
                variant="outline"
                disabled={trackMutation.isPending}
                onClick={() => trackMutation.mutate(activeSchemeCode)}
              >
                {trackMutation.isPending ? "Tracking..." : "Track this fund"}
              </Button>
            </AlertDescription>
          </Alert>
        ) : apiError?.code === "BENCHMARK_NO_HISTORY" ? (
          <Alert>
            <AlertTriangle className="h-4 w-4" />
            <AlertTitle>Benchmark History Pending Backfill</AlertTitle>
            <AlertDescription className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2 pt-1">
              <span>{apiError.message}</span>
              <Button size="sm" variant="outline" onClick={() => refetch()}>
                <RefreshCw className="h-3.5 w-3.5 mr-1" /> Retry
              </Button>
            </AlertDescription>
          </Alert>
        ) : error ? (
          <Alert variant="destructive">
            <AlertCircle className="h-4 w-4" />
            <AlertTitle>Benchmark Comparison Error</AlertTitle>
            <AlertDescription>
              {error instanceof Error ? error.message : "Failed to load benchmark comparison"}
            </AlertDescription>
          </Alert>
        ) : data ? (
          <div className="space-y-4">
            <div className="text-sm font-medium">
              Comparing against: <span className="text-foreground">{data.benchmark.name}</span>{" "}
              <span className="text-xs text-muted-foreground font-mono">
                (AMFI {data.benchmark.scheme_code})
              </span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div className="rounded-md border p-3 bg-muted/20">
                <div className="text-xs text-muted-foreground">Actual Portfolio Value</div>
                <div className="text-lg font-bold font-mono mt-0.5">
                  {formatInr(data.portfolio_value)}
                </div>
                <div className="text-xs text-muted-foreground mt-1">
                  XIRR: <span className="font-mono">{formatXirrPct(data.portfolio_xirr.rate)}</span>
                </div>
              </div>
              <div className="rounded-md border p-3 bg-muted/20">
                <div className="text-xs text-muted-foreground">Benchmark Equivalent</div>
                <div className="text-lg font-bold font-mono mt-0.5">
                  {formatInr(data.benchmark_value)}
                </div>
                <div className="text-xs text-muted-foreground mt-1">
                  XIRR:{" "}
                  <span className="font-mono">{formatXirrPct(data.benchmark_xirr.rate)}</span>
                </div>
              </div>
              <div className="rounded-md border p-3 bg-muted/20">
                <div className="text-xs text-muted-foreground">Outperformance / Difference</div>
                <div className="text-lg font-bold font-mono mt-0.5">
                  {formatSignedGain(data.difference)}
                </div>
                <div className="text-xs text-muted-foreground mt-1">
                  XIRR diff:{" "}
                  <span className="font-mono">
                    {data.xirr_difference !== null
                      ? formatPercent(parseFloat(data.xirr_difference) * 100)
                      : "N/A"}
                  </span>
                </div>
              </div>
            </div>

            {(data.flags.benchmark_insufficient_units ||
              data.flags.benchmark_history_starts_late ||
              data.flags.nav_gap_count > 0) && (
              <div className="flex flex-wrap gap-2">
                {data.flags.benchmark_history_starts_late && (
                  <Badge variant="outline" className="text-xs bg-amber-500/10 text-amber-800">
                    Benchmark history starts after earliest transaction
                  </Badge>
                )}
                {data.flags.benchmark_insufficient_units && (
                  <Badge variant="outline" className="text-xs bg-amber-500/10 text-amber-800">
                    Sell exceeded synthetic benchmark units (clamped to 0)
                  </Badge>
                )}
                {data.flags.nav_gap_count > 0 && (
                  <Badge variant="outline" className="text-xs">
                    NAV date fallback on {data.flags.nav_gap_count} txn(s) (
                    {data.flags.nav_gap_days} gap day(s))
                  </Badge>
                )}
              </div>
            )}
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}
