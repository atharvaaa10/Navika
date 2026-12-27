"use client";

import * as React from "react";
import { AlertCircle, CheckCircle2, History, RefreshCw, Save, Trash2 } from "lucide-react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatDate, formatInr, formatPercent } from "@/lib/format";
import {
  deletePortfolioRebalanceRun,
  getPortfolioRebalance,
  listPortfolioRebalanceRuns,
  savePortfolioRebalanceRun,
} from "@/lib/rebalance-api";
import type {
  RebalanceResponse,
  RebalanceRunSummary,
} from "@/lib/schemas/contract";

interface RebalanceSectionProps {
  portfolioId: string;
}

export function RebalanceSection({ portfolioId }: RebalanceSectionProps) {
  const [data, setData] = React.useState<RebalanceResponse | null>(null);
  const [history, setHistory] = React.useState<RebalanceRunSummary[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [saving, setSaving] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const [saveSuccess, setSaveSuccess] = React.useState<string | null>(null);
  const [deletingId, setDeletingId] = React.useState<string | null>(null);

  const fetchData = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [rebalanceRes, runsRes] = await Promise.all([
        getPortfolioRebalance(portfolioId),
        listPortfolioRebalanceRuns(portfolioId, 10),
      ]);
      setData(rebalanceRes);
      setHistory(runsRes.items);
    } catch (err: any) {
      setError(err?.message || "Failed to load rebalancing evaluation.");
    } finally {
      setLoading(false);
    }
  }, [portfolioId]);

  React.useEffect(() => {
    fetchData();
  }, [fetchData]);

  const handleSaveRun = async () => {
    setSaving(true);
    setSaveSuccess(null);
    setError(null);
    try {
      const newRun = await savePortfolioRebalanceRun(portfolioId);
      setSaveSuccess("Rebalance snapshot saved successfully.");
      setHistory((prev) => [newRun, ...prev].slice(0, 100));
    } catch (err: any) {
      setError(err?.message || "Failed to save rebalance snapshot.");
    } finally {
      setSaving(false);
    }
  };

  const handleDeleteRun = async (runId: string) => {
    if (!window.confirm("Are you sure you want to delete this historical rebalance run?")) {
      return;
    }
    setDeletingId(runId);
    try {
      await deletePortfolioRebalanceRun(portfolioId, runId);
      setHistory((prev) => prev.filter((r) => r.id !== runId));
    } catch (err: any) {
      alert(err?.message || "Failed to delete run.");
    } finally {
      setDeletingId(null);
    }
  };

  if (loading) {
    return (
      <Card>
        <CardHeader>
          <div className="h-6 w-48 animate-pulse rounded bg-muted" />
          <div className="h-4 w-72 animate-pulse rounded bg-muted" />
        </CardHeader>
        <CardContent>
          <div className="h-40 animate-pulse rounded bg-muted" />
        </CardContent>
      </Card>
    );
  }

  if (error && !data) {
    return (
      <Alert variant="destructive">
        <AlertCircle className="h-4 w-4" />
        <AlertTitle>Error Loading Rebalancing</AlertTitle>
        <AlertDescription className="flex items-center justify-between">
          <span>{error}</span>
          <Button variant="outline" size="sm" onClick={fetchData}>
            <RefreshCw className="mr-2 h-4 w-4" /> Retry
          </Button>
        </AlertDescription>
      </Alert>
    );
  }

  if (!data) return null;

  // Empty state 1: NO_TARGETS
  if (data.reason === "NO_TARGETS") {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Asset Class Rebalancing</CardTitle>
          <CardDescription>Target vs actual allocation analysis</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="rounded-lg border border-dashed p-8 text-center">
            <h3 className="font-semibold text-lg">No Target Allocations Set</h3>
            <p className="mt-1 text-sm text-muted-foreground">
              Configure your desired equity, debt, and gold targets above to see rebalance suggestions and drift score.
            </p>
          </div>
        </CardContent>
      </Card>
    );
  }

  // Empty state 2: NO_HOLDINGS
  if (data.reason === "NO_HOLDINGS") {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Asset Class Rebalancing</CardTitle>
          <CardDescription>Target vs actual allocation analysis</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="rounded-lg border border-dashed p-8 text-center">
            <h3 className="font-semibold text-lg">No Open Holdings</h3>
            <p className="mt-1 text-sm text-muted-foreground">
              Add transactions to this portfolio to begin tracking allocation drift and rebalancing recommendations.
            </p>
          </div>
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="space-y-6">
      {saveSuccess && (
        <Alert className="border-emerald-500 bg-emerald-50 text-emerald-900 dark:bg-emerald-950 dark:text-emerald-100">
          <CheckCircle2 className="h-4 w-4 text-emerald-600" />
          <AlertTitle>Snapshot Saved</AlertTitle>
          <AlertDescription>{saveSuccess}</AlertDescription>
        </Alert>
      )}

      {error && (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Action Failed</AlertTitle>
          <AlertDescription>{error}</AlertDescription>
        </Alert>
      )}

      <Card>
        <CardHeader className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <div className="flex items-center gap-3">
              <CardTitle>Portfolio Rebalancing</CardTitle>
              {data.drift_score !== null && (
                <Badge variant="outline" className="font-mono text-xs">
                  Drift Score: {data.drift_score}
                </Badge>
              )}
            </div>
            <CardDescription>
              Compares current asset class allocation against target percentages
            </CardDescription>
          </div>
          <Button
            size="sm"
            onClick={handleSaveRun}
            disabled={saving}
            className="self-start sm:self-auto"
          >
            <Save className="mr-2 h-4 w-4" />
            {saving ? "Saving..." : "Save this run"}
          </Button>
        </CardHeader>
        <CardContent className="space-y-6">
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3" aria-label="Current versus target allocation">
            {data.rows.map((row) => (
              <div key={row.asset_class} className="workspace-subtle rounded-md border p-3 text-sm">
                <p className="font-semibold capitalize">{row.asset_class}</p>
                <div className="workspace-number mt-1 flex flex-wrap justify-between gap-1 text-xs text-muted-foreground">
                  <span>Current {formatPercent(row.current_pct)}</span>
                  {row.has_target && <span>Target {formatPercent(row.target_pct)}</span>}
                </div>
                <div aria-hidden="true" className="relative mt-2 h-2 rounded-full bg-border">
                  <div className="h-2 rounded-full bg-primary" style={{ width: formatPercent(Math.max(0, Math.min(100, Number(row.current_pct)))) }} />
                  {row.has_target && <span className="absolute -top-0.5 h-3 w-0.5 -translate-x-1/2 rounded bg-[var(--navika-teak)]" style={{ left: formatPercent(Math.max(0, Math.min(100, Number(row.target_pct)))) }} />}
                </div>
              </div>
            ))}
          </div>
          {/* Allocation Comparison Table */}
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Asset Class</TableHead>
                <TableHead className="text-right">Current Value</TableHead>
                <TableHead className="text-right">Current %</TableHead>
                <TableHead className="text-right">Target %</TableHead>
                <TableHead className="text-right">Target Value</TableHead>
                <TableHead className="text-right">Drift</TableHead>
                <TableHead className="text-right">Action</TableHead>
                <TableHead className="text-right">Amount</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.rows.map((r) => (
                <TableRow key={r.asset_class}>
                  <TableCell className="font-medium capitalize">
                    <div className="flex items-center gap-2">
                      <span>{r.asset_class}</span>
                      {!r.has_target && (
                        <Badge variant="secondary" className="text-[10px]">
                          No target
                        </Badge>
                      )}
                    </div>
                  </TableCell>
                  <TableCell className="text-right font-mono text-sm">
                    {formatInr(r.current_value)}
                  </TableCell>
                  <TableCell className="text-right font-mono text-sm">
                    {formatPercent(r.current_pct)}
                  </TableCell>
                  <TableCell className="text-right font-mono text-sm">
                    {formatPercent(r.target_pct)}
                  </TableCell>
                  <TableCell className="text-right font-mono text-sm">
                    {formatInr(r.target_value)}
                  </TableCell>
                  <TableCell className="text-right font-mono text-sm">
                    {formatPercent(r.class_drift)}
                  </TableCell>
                  <TableCell className="text-right">
                    <Badge
                      variant={
                        r.action === "buy"
                          ? "default"
                          : r.action === "sell"
                            ? "destructive"
                            : "outline"
                      }
                      className="capitalize"
                    >
                      {r.action}
                    </Badge>
                  </TableCell>
                  <TableCell className="text-right font-mono text-sm font-semibold">
                    {r.amount ? formatInr(r.amount) : "—"}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>

          {/* Suggestions List */}
          <div className="rounded-lg border bg-muted/40 p-4 space-y-3">
            <h4 className="font-semibold text-sm">Actionable Suggestions</h4>
            {data.suggestions.length === 0 ? (
              <p className="text-sm text-muted-foreground">
                Allocation is aligned within configured thresholds (minimum {formatInr(data.thresholds.min_amount)} and {formatPercent(data.thresholds.min_class_drift_pct)} class drift). No trades suggested.
              </p>
            ) : (
              <ul className="space-y-2">
                {data.suggestions.map((s, idx) => (
                  <li
                    key={idx}
                    className="flex items-center justify-between rounded bg-background p-2.5 text-sm border"
                  >
                    <div className="flex items-center gap-2">
                      <Badge
                        variant={s.action === "buy" ? "default" : "destructive"}
                        className="uppercase"
                      >
                        {s.action}
                      </Badge>
                      <span className="font-medium capitalize">{s.asset_class}</span>
                      <span className="text-muted-foreground">({s.reason})</span>
                    </div>
                    <span className="font-mono font-semibold">{formatInr(s.amount)}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>

          <p className="text-xs text-muted-foreground italic">{data.disclaimer}</p>
        </CardContent>
      </Card>

      {/* Rebalance Run History */}
      {history.length > 0 && (
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <History className="h-5 w-5 text-muted-foreground" />
                <CardTitle className="text-base">Saved Run History</CardTitle>
              </div>
              <span className="text-xs text-muted-foreground">
                Keeps the latest 100 runs
              </span>
            </div>
          </CardHeader>
          <CardContent>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Saved Date</TableHead>
                  <TableHead className="text-right">Total Value</TableHead>
                  <TableHead className="text-right">Drift Score</TableHead>
                  <TableHead className="text-right">Suggestions</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {history.map((run) => (
                  <TableRow key={run.id}>
                    <TableCell className="text-sm font-medium">
                      {formatDate(run.created_at)}
                    </TableCell>
                    <TableCell className="text-right font-mono text-sm">
                      {formatInr(run.total_value)}
                    </TableCell>
                    <TableCell className="text-right font-mono text-sm">
                      {run.drift_score}
                    </TableCell>
                    <TableCell className="text-right text-sm">
                      {run.suggestions_count}
                    </TableCell>
                    <TableCell className="text-right">
                      <Button
                        variant="ghost"
                        size="sm"
                        disabled={deletingId === run.id}
                        onClick={() => handleDeleteRun(run.id)}
                        className="text-destructive hover:text-destructive"
                      >
                        <Trash2 className="h-4 w-4" />
                      </Button>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
