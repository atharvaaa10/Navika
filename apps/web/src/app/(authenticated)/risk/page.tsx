"use client";

import * as React from "react";
import { AlertCircle, RefreshCw, ShieldAlert } from "lucide-react";

import { AuthGate } from "@/components/auth/auth-gate";
import { FactorCard } from "@/components/risk/factor-card";
import { RiskGauge } from "@/components/risk/risk-gauge";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { formatPercent } from "@/lib/format";
import { getPortfolioRisk, getRiskSummary } from "@/lib/risk-api";
import type {
  RiskResponse,
  RiskSummaryResponse,
} from "@/lib/schemas/contract";

function RiskContent() {
  const [summaryData, setSummaryData] = React.useState<RiskSummaryResponse | null>(null);
  const [activePortfolioId, setActivePortfolioId] = React.useState<string>("all");
  const [portfolioRisk, setPortfolioRisk] = React.useState<RiskResponse | null>(null);
  const [loading, setLoading] = React.useState<boolean>(true);
  const [error, setError] = React.useState<string | null>(null);

  const fetchSummary = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const summary = await getRiskSummary();
      setSummaryData(summary);
    } catch (err: any) {
      setError(err?.message || "Failed to load risk analysis.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    fetchSummary();
  }, [fetchSummary]);

  const handleScopeChange = async (scope: string) => {
    setActivePortfolioId(scope);
    if (scope === "all") {
      setPortfolioRisk(null);
    } else {
      try {
        setLoading(true);
        const pRisk = await getPortfolioRisk(scope);
        setPortfolioRisk(pRisk);
      } catch (err: any) {
        setError(err?.message || "Failed to load portfolio risk.");
      } finally {
        setLoading(false);
      }
    }
  };

  if (loading && !summaryData) {
    return (
      <div className="container mx-auto max-w-5xl space-y-8 p-4 py-8 sm:px-8">
        <div className="h-8 w-48 animate-pulse rounded bg-muted" />
        <div className="h-32 animate-pulse rounded bg-muted" />
        <div className="grid gap-4 sm:grid-cols-2">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="h-28 animate-pulse rounded bg-muted" />
          ))}
        </div>
      </div>
    );
  }

  if (error && !summaryData) {
    return (
      <div className="container mx-auto max-w-5xl space-y-8 p-4 py-8 sm:px-8">
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Error Loading Risk</AlertTitle>
          <AlertDescription className="flex items-center justify-between">
            <span>{error}</span>
            <Button variant="outline" size="sm" onClick={fetchSummary}>
              <RefreshCw className="mr-2 h-4 w-4" /> Retry
            </Button>
          </AlertDescription>
        </Alert>
      </div>
    );
  }

  const currentRisk: RiskResponse | undefined =
    activePortfolioId === "all" ? summaryData?.overall : portfolioRisk || undefined;

  return (
    <div className="container mx-auto max-w-5xl space-y-8 p-4 py-8 sm:px-8">
      {/* Header & Scope Selector */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Portfolio Risk Scoring</h1>
          <p className="text-sm text-muted-foreground">
            4-factor quantitative risk model assessing equity exposure, small-cap concentration, and volatility
          </p>
        </div>

        <div className="w-full sm:w-64">
          <Select value={activePortfolioId} onValueChange={handleScopeChange}>
            <SelectTrigger>
              <SelectValue placeholder="Select Scope" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All Portfolios (Aggregated)</SelectItem>
              {summaryData?.portfolios.map((p) => (
                <SelectItem key={p.portfolio_id} value={p.portfolio_id}>
                  {p.portfolio_name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
      </div>

      {currentRisk && currentRisk.reason === "NO_HOLDINGS" ? (
        <Card>
          <CardHeader>
            <CardTitle>Risk Evaluation</CardTitle>
            <CardDescription>4-Factor risk analysis</CardDescription>
          </CardHeader>
          <CardContent>
            <div className="rounded-lg border border-dashed p-8 text-center">
              <ShieldAlert className="mx-auto h-8 w-8 text-muted-foreground mb-3" />
              <h3 className="font-semibold text-lg">No Open Positions</h3>
              <p className="mt-1 text-sm text-muted-foreground">
                There are no open investment positions to evaluate risk for this selection.
              </p>
            </div>
          </CardContent>
        </Card>
      ) : currentRisk ? (
        <>
          {/* Main Risk Gauge */}
          <RiskGauge score={currentRisk.score} label={currentRisk.label} />

          {/* 4 Factor Cards Grid */}
          <div className="grid gap-4 sm:grid-cols-2">
            {currentRisk.factors.map((factor) => (
              <FactorCard key={factor.key} factor={factor} />
            ))}
          </div>

          {/* Largest Holding & Quality Flags */}
          <div className="grid gap-4 sm:grid-cols-2">
            {currentRisk.largest_holding && (
              <Card>
                <CardHeader className="pb-2">
                  <CardTitle className="text-sm font-semibold">
                    Largest Single Holding
                  </CardTitle>
                </CardHeader>
                <CardContent className="space-y-1">
                  <div className="font-medium text-base">
                    {currentRisk.largest_holding.name}
                  </div>
                  <div className="text-xs text-muted-foreground flex items-center gap-2">
                    <span>Scheme Code: {currentRisk.largest_holding.scheme_code}</span>
                    <span>•</span>
                    <span className="font-mono font-semibold">
                      {formatPercent(currentRisk.largest_holding.share_pct)} of portfolio
                    </span>
                  </div>
                </CardContent>
              </Card>
            )}

            <Card>
              <CardHeader className="pb-2">
                <CardTitle className="text-sm font-semibold">Data Quality & Flags</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                <div className="flex flex-wrap gap-2">
                  {currentRisk.flags.hybrid_equity_estimated && (
                    <Badge variant="outline" className="text-xs">
                      Hybrid equity share estimated
                    </Badge>
                  )}
                  {currentRisk.flags.fallback_positions > 0 && (
                    <Badge variant="secondary" className="text-xs">
                      {currentRisk.flags.fallback_positions} position(s) using cost fallback
                    </Badge>
                  )}
                  {currentRisk.flags.stale_positions > 0 && (
                    <Badge variant="destructive" className="text-xs">
                      {currentRisk.flags.stale_positions} stale NAV position(s)
                    </Badge>
                  )}
                  {!currentRisk.flags.hybrid_equity_estimated &&
                    currentRisk.flags.fallback_positions === 0 &&
                    currentRisk.flags.stale_positions === 0 && (
                      <span className="text-xs text-muted-foreground">
                        All positions valued with verified live AMFI NAVs.
                      </span>
                    )}
                </div>
              </CardContent>
            </Card>
          </div>

          {/* Notes and Disclaimers */}
          <div className="rounded-lg border bg-muted/30 p-4 space-y-2 text-xs text-muted-foreground leading-relaxed">
            <p>
              <span className="font-semibold text-foreground">Methodology Note: </span>
              {currentRisk.methodology_note}
            </p>
            <p className="italic">{currentRisk.disclaimer}</p>
          </div>
        </>
      ) : null}
    </div>
  );
}

export default function RiskPage() {
  return (
    <AuthGate>
      <RiskContent />
    </AuthGate>
  );
}
