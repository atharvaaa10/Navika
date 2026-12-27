"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, Info, Loader2, Percent, Save, Trash2 } from "lucide-react";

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
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { formatInr, formatPercent } from "@/lib/format";
import { deleteFundCost, getPortfolioCostDrag, upsertFundCost } from "@/lib/insights-api";

interface CostDragCardProps {
  portfolioId: string;
}

export function CostDragCard({ portfolioId }: CostDragCardProps) {
  const queryClient = useQueryClient();
  const [years, setYears] = React.useState(20);
  const [grossReturnPct, setGrossReturnPct] = React.useState("12");
  const [draftTers, setDraftTers] = React.useState<Record<number, string>>({});
  const [terError, setTerError] = React.useState<string | null>(null);

  const { data, isLoading, error } = useQuery({
    queryKey: ["cost-drag", portfolioId, years, grossReturnPct],
    queryFn: () =>
      getPortfolioCostDrag(portfolioId, {
        years,
        gross_return_pct: grossReturnPct,
      }),
    enabled: !!portfolioId,
  });
  const hasExpenseRatios = data?.funds.some((fund) => fund.has_ter);

  const saveTerMutation = useMutation({
    mutationFn: ({ schemeCode, ter }: { schemeCode: number; ter: string }) =>
      upsertFundCost(schemeCode, ter),
    onSuccess: () => {
      setTerError(null);
      void queryClient.invalidateQueries({ queryKey: ["cost-drag", portfolioId] });
      void queryClient.invalidateQueries({ queryKey: ["fund-costs"] });
    },
    onError: (err: Error) => {
      setTerError(err.message);
    },
  });

  const clearTerMutation = useMutation({
    mutationFn: (schemeCode: number) => deleteFundCost(schemeCode),
    onSuccess: (_, schemeCode) => {
      setTerError(null);
      setDraftTers((prev) => {
        const next = { ...prev };
        delete next[schemeCode];
        return next;
      });
      void queryClient.invalidateQueries({ queryKey: ["cost-drag", portfolioId] });
      void queryClient.invalidateQueries({ queryKey: ["fund-costs"] });
    },
    onError: (err: Error) => {
      setTerError(err.message);
    },
  });

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
          <div>
            <CardTitle className="text-lg font-semibold flex items-center gap-2">
              <Percent className="h-5 w-5 text-primary" />
              Expense Ratio &amp; Compounding Cost Drag
            </CardTitle>
            <CardDescription>
              Cumulative fee drag compounded over your selected horizon using user-entered TER
              percentages.
            </CardDescription>
          </div>
        </div>
      </CardHeader>

      <CardContent className="space-y-4">
        <Alert className="bg-muted/40">
          <Info className="h-4 w-4" />
          <AlertTitle className="text-xs font-semibold">User-Entered TER Notice</AlertTitle>
          <AlertDescription className="text-xs">
            Expense ratios are user-entered estimates and are not read from fund documents.
          </AlertDescription>
        </Alert>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
          <div className="space-y-1">
            <Label htmlFor="cost-drag-years" className="text-xs">
              Projection Horizon (years, 1-40)
            </Label>
            <Input
              id="cost-drag-years"
              type="number"
              min={1}
              max={40}
              value={years}
              onChange={(e) => setYears(Math.max(1, Math.min(40, Number(e.target.value || 1))))}
            />
          </div>
          <div className="space-y-1">
            <Label htmlFor="cost-drag-return" className="text-xs">
              Assumed Gross Return (% p.a.)
            </Label>
            <Input
              id="cost-drag-return"
              type="number"
              step="0.5"
              min={0}
              max={30}
              value={grossReturnPct}
              onChange={(e) => setGrossReturnPct(e.target.value || "0")}
            />
          </div>
        </div>

        {terError && (
          <Alert variant="destructive">
            <AlertCircle className="h-4 w-4" />
            <AlertDescription className="text-xs">{terError}</AlertDescription>
          </Alert>
        )}

        {isLoading ? (
          <div className="flex h-24 items-center justify-center">
            <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
          </div>
        ) : error ? (
          <Alert variant="destructive">
            <AlertTitle>Unable to Compute Cost Drag</AlertTitle>
            <AlertDescription>
              {error instanceof Error ? error.message : "Failed to load cost drag"}
            </AlertDescription>
          </Alert>
        ) : !data || data.funds.length === 0 ? (
          <div className="py-6 text-center text-sm text-muted-foreground border rounded-md bg-muted/20">
            No open holdings in this portfolio to compute expense drag.
          </div>
        ) : (
          <>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div className="rounded-md border p-3 bg-muted/20">
                <div className="text-xs text-muted-foreground">Weighted Avg TER (covered)</div>
                <div className="text-lg font-bold font-mono mt-0.5">
                  {data.weighted_avg_ter_pct !== null
                    ? formatPercent(data.weighted_avg_ter_pct)
                    : "Not set"}
                </div>
              </div>
              <div className="rounded-md border p-3 bg-muted/20">
                <div className="text-xs text-muted-foreground">Estimated Annual Fee</div>
                <div className="text-lg font-bold font-mono mt-0.5">
                  {hasExpenseRatios ? formatInr(data.total_annual_cost_inr) : "—"}
                </div>
              </div>
              <div className="rounded-md border p-3 bg-rose-500/5">
                <div className="text-xs text-muted-foreground">
                  Projected {data.years}y Drag (@ {formatPercent(data.gross_return_pct)})
                </div>
                <div className="text-lg font-bold font-mono text-rose-700 mt-0.5">
                  {hasExpenseRatios ? formatInr(data.total_projected_drag_inr) : "—"}
                </div>
              </div>
            </div>

            {data.missing_ter_funds.length > 0 && (
              <div className="text-xs text-amber-800 bg-amber-500/10 border border-amber-500/30 rounded-md px-3 py-2">
                {data.missing_ter_funds.length} fund(s) have no user-entered TER yet and are
                excluded from drag totals until you save their TER below.
              </div>
            )}

            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Fund</TableHead>
                  <TableHead className="text-right">Value</TableHead>
                  <TableHead className="w-48">User TER (%)</TableHead>
                  <TableHead className="text-right">Annual Cost</TableHead>
                  <TableHead className="text-right">{data.years}y Drag</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.funds.map((row) => {
                  const inputVal =
                    draftTers[row.scheme_code] ?? row.expense_ratio_pct ?? "";
                  return (
                    <TableRow key={row.scheme_code}>
                      <TableCell>
                        <div className="font-medium text-sm">{row.fund_name}</div>
                        <div className="flex items-center gap-1.5 text-xs text-muted-foreground font-mono">
                          <span>AMFI {row.scheme_code}</span>
                          {!row.has_ter && (
                            <Badge variant="outline" className="text-[10px]">
                              TER Missing
                            </Badge>
                          )}
                        </div>
                      </TableCell>
                      <TableCell className="text-right font-mono">
                        {formatInr(row.position_value)}
                      </TableCell>
                      <TableCell>
                        <div className="flex items-center gap-1.5">
                          <Input
                            aria-label={`TER for ${row.scheme_code}`}
                            className="h-8 w-24 font-mono text-xs"
                            placeholder="0.75"
                            value={inputVal}
                            onChange={(e) =>
                              setDraftTers((prev) => ({
                                ...prev,
                                [row.scheme_code]: e.target.value,
                              }))
                            }
                          />
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            className="h-8 px-2"
                            disabled={saveTerMutation.isPending || inputVal.trim() === ""}
                            onClick={() =>
                              saveTerMutation.mutate({
                                schemeCode: row.scheme_code,
                                ter: inputVal.trim(),
                              })
                            }
                            title="Save TER"
                          >
                            <Save className="h-3.5 w-3.5" />
                          </Button>
                          {row.has_ter && (
                            <Button
                              type="button"
                              size="sm"
                              variant="ghost"
                              className="h-8 px-2 text-destructive"
                              disabled={clearTerMutation.isPending}
                              onClick={() => clearTerMutation.mutate(row.scheme_code)}
                              title="Clear TER"
                            >
                              <Trash2 className="h-3.5 w-3.5" />
                            </Button>
                          )}
                        </div>
                      </TableCell>
                      <TableCell className="text-right font-mono">
                        {row.annual_cost_inr !== null ? formatInr(row.annual_cost_inr) : "—"}
                      </TableCell>
                      <TableCell className="text-right font-mono">
                        {row.projected_drag_inr !== null
                          ? formatInr(row.projected_drag_inr)
                          : "—"}
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </>
        )}
      </CardContent>
    </Card>
  );
}
