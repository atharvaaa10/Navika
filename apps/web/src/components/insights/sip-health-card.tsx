"use client";

import * as React from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Loader2,
  TrendingDown,
  XCircle,
} from "lucide-react";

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
import { formatDate, formatInr, formatPercent, formatUnits } from "@/lib/format";
import { getPortfolioSipHealth } from "@/lib/insights-api";

interface SipHealthCardProps {
  portfolioId: string;
}

function getHealthBadge(label: "healthy" | "attention" | "at_risk") {
  switch (label) {
    case "healthy":
      return (
        <Badge
          variant="outline"
          className="bg-emerald-500/10 text-emerald-700 border-emerald-500/30 inline-flex items-center gap-1"
        >
          <CheckCircle2 className="h-3 w-3" /> Healthy
        </Badge>
      );
    case "attention":
      return (
        <Badge
          variant="outline"
          className="bg-amber-500/10 text-amber-800 border-amber-500/30 inline-flex items-center gap-1"
        >
          <AlertTriangle className="h-3 w-3" /> Needs Attention
        </Badge>
      );
    case "at_risk":
      return (
        <Badge
          variant="outline"
          className="bg-rose-500/10 text-rose-700 border-rose-500/30 inline-flex items-center gap-1"
        >
          <XCircle className="h-3 w-3" /> At Risk
        </Badge>
      );
  }
}

export function SipHealthCard({ portfolioId }: SipHealthCardProps) {
  const [horizonMonths, setHorizonMonths] = React.useState(60);
  const [stopAfterMonths, setStopAfterMonths] = React.useState(12);
  const [annualReturnPct, setAnnualReturnPct] = React.useState("12");

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["sip-health", portfolioId, stopAfterMonths, horizonMonths, annualReturnPct],
    queryFn: () =>
      getPortfolioSipHealth(portfolioId, {
        stop_after_months: stopAfterMonths,
        horizon_months: horizonMonths,
        annual_return_pct: annualReturnPct,
      }),
    enabled: !!portfolioId,
  });

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
          <div>
            <CardTitle className="text-lg font-semibold flex items-center gap-2">
              <Activity className="h-5 w-5 text-primary" />
              SIP Health &amp; Adherence
            </CardTitle>
            <CardDescription>
              Schedule discipline, streak continuity, delayed installments, and stop-contributing
              what-if projections.
            </CardDescription>
          </div>
          {data && (
            <div className="text-xs text-muted-foreground">
              As of <span className="font-mono font-medium">{formatDate(data.as_of)}</span>
            </div>
          )}
        </div>
      </CardHeader>

      <CardContent className="space-y-5">
        {isLoading ? (
          <div className="flex h-28 items-center justify-center">
            <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
          </div>
        ) : error ? (
          <Alert variant="destructive">
            <AlertTitle>Unable to Load SIP Health</AlertTitle>
            <AlertDescription className="flex items-center justify-between gap-2">
              <span>{error instanceof Error ? error.message : "Failed to load SIP health"}</span>
              <Button variant="outline" size="sm" onClick={() => refetch()}>
                Retry
              </Button>
            </AlertDescription>
          </Alert>
        ) : !data || data.summary.total_sips === 0 ? (
          <div className="py-6 text-center text-sm text-muted-foreground border rounded-md bg-muted/20">
            No SIP schedules configured in this portfolio yet.
          </div>
        ) : (
          <>
            {/* Summary KPIs */}
            <div className="grid grid-cols-2 md:grid-cols-5 gap-3">
              <div className="rounded-md border p-3 bg-muted/20">
                <div className="text-xs text-muted-foreground">Overall Adherence</div>
                <div className="text-lg font-bold font-mono mt-0.5">
                  {data.summary.overall_adherence_pct !== null
                    ? formatPercent(data.summary.overall_adherence_pct)
                    : "N/A"}
                </div>
              </div>
              <div className="rounded-md border p-3 bg-emerald-500/5">
                <div className="text-xs text-muted-foreground">Healthy</div>
                <div className="text-lg font-bold font-mono text-emerald-700 mt-0.5">
                  {data.summary.healthy_count}
                </div>
              </div>
              <div className="rounded-md border p-3 bg-amber-500/5">
                <div className="text-xs text-muted-foreground">Needs Attention</div>
                <div className="text-lg font-bold font-mono text-amber-700 mt-0.5">
                  {data.summary.attention_count}
                </div>
              </div>
              <div className="rounded-md border p-3 bg-rose-500/5">
                <div className="text-xs text-muted-foreground">At Risk</div>
                <div className="text-lg font-bold font-mono text-rose-700 mt-0.5">
                  {data.summary.at_risk_count}
                </div>
              </div>
              <div className="rounded-md border p-3 bg-muted/20">
                <div className="text-xs text-muted-foreground">Executed / Expected</div>
                <div className="text-lg font-bold font-mono mt-0.5">
                  {data.summary.executed} / {data.summary.expected_installments}
                </div>
              </div>
            </div>

            {/* Per-SIP Table */}
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Fund</TableHead>
                  <TableHead>Health</TableHead>
                  <TableHead className="text-right">Adherence</TableHead>
                  <TableHead className="text-right">Streak</TableHead>
                  <TableHead className="text-right">Missed / Delayed</TableHead>
                  <TableHead className="text-right">Invested</TableHead>
                  <TableHead className="text-right">Next Due</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {data.sips.map((sip) => (
                  <TableRow key={sip.sip_id}>
                    <TableCell>
                      <div className="font-medium text-sm">{sip.fund_name}</div>
                      <div className="text-xs text-muted-foreground font-mono">
                        AMFI {sip.scheme_code} • {sip.status}
                      </div>
                    </TableCell>
                    <TableCell>{getHealthBadge(sip.health_label)}</TableCell>
                    <TableCell className="text-right font-mono">
                      {sip.adherence_pct !== null ? formatPercent(sip.adherence_pct) : "—"}
                    </TableCell>
                    <TableCell className="text-right font-mono">{sip.current_streak} mo</TableCell>
                    <TableCell className="text-right font-mono">
                      {sip.missed} ({sip.pending_delayed} delayed)
                    </TableCell>
                    <TableCell className="text-right font-mono">
                      <div>{formatInr(sip.total_invested)}</div>
                      <div className="text-xs text-muted-foreground">
                        {formatUnits(sip.units_acquired)} u
                      </div>
                    </TableCell>
                    <TableCell className="text-right font-mono text-xs">
                      {sip.next_due_date ? (
                        <span className="inline-flex items-center gap-1">
                          <Clock className="h-3 w-3 text-muted-foreground" />
                          {formatDate(sip.next_due_date)}
                        </span>
                      ) : (
                        "—"
                      )}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>

            {/* What-If Simulator */}
            <div className="rounded-lg border p-4 bg-muted/20 space-y-3">
              <div className="flex items-center gap-2 font-medium text-sm">
                <TrendingDown className="h-4 w-4 text-primary" />
                Stop Contributing What-If Simulator
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div className="space-y-1">
                  <Label htmlFor="sip-stop-after" className="text-xs">
                    Stop After (months)
                  </Label>
                  <Input
                    id="sip-stop-after"
                    type="number"
                    min={0}
                    max={horizonMonths}
                    value={stopAfterMonths}
                    onChange={(e) => {
                      const val = Math.max(0, Math.min(horizonMonths, Number(e.target.value || 0)));
                      setStopAfterMonths(val);
                    }}
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="sip-horizon" className="text-xs">
                    Total Horizon (months)
                  </Label>
                  <Input
                    id="sip-horizon"
                    type="number"
                    min={1}
                    max={600}
                    value={horizonMonths}
                    onChange={(e) => {
                      const h = Math.max(1, Math.min(600, Number(e.target.value || 1)));
                      setHorizonMonths(h);
                      if (stopAfterMonths > h) setStopAfterMonths(h);
                    }}
                  />
                </div>
                <div className="space-y-1">
                  <Label htmlFor="sip-whatif-return" className="text-xs">
                    Assumed Annual Return (%)
                  </Label>
                  <Input
                    id="sip-whatif-return"
                    type="number"
                    step="0.5"
                    min={0}
                    max={30}
                    value={annualReturnPct}
                    onChange={(e) => setAnnualReturnPct(e.target.value || "0")}
                  />
                </div>
              </div>

              {data.what_if && (
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-1 text-sm">
                  <div className="rounded border bg-background p-2.5">
                    <div className="text-xs text-muted-foreground">
                      If stopped after {data.what_if.stop_after_months}m
                    </div>
                    <div className="font-mono font-bold mt-0.5">
                      {formatInr(data.what_if.stopped_corpus)}
                    </div>
                  </div>
                  <div className="rounded border bg-background p-2.5">
                    <div className="text-xs text-muted-foreground">
                      If continuing {data.what_if.months_total}m
                    </div>
                    <div className="font-mono font-bold mt-0.5">
                      {formatInr(data.what_if.continuing_corpus)}
                    </div>
                  </div>
                  <div className="rounded border bg-background p-2.5">
                    <div className="text-xs text-muted-foreground">Opportunity Difference</div>
                    <div className="font-mono font-bold text-amber-700 mt-0.5">
                      -{formatInr(data.what_if.difference)}
                    </div>
                  </div>
                </div>
              )}
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}
