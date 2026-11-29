"use client";

import * as React from "react";
import { useMutation } from "@tanstack/react-query";
import { AlertCircle, Info, Loader2, Sparkles } from "lucide-react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { formatInr, formatPercent } from "@/lib/format";
import { calculateGoalProbability, GoalProbabilityRequestPayload } from "@/lib/insights-api";
import type { GoalProbabilityResponse } from "@/lib/schemas/contract";

interface GoalProbabilityPanelProps {
  goalId: string;
}

type Mode = "default" | "mix" | "override";

export function GoalProbabilityPanel({ goalId }: GoalProbabilityPanelProps) {
  const [mode, setMode] = React.useState<Mode>("default");
  const [equityPct, setEquityPct] = React.useState("60");
  const [annualReturnPct, setAnnualReturnPct] = React.useState("12");
  const [annualVolPct, setAnnualVolPct] = React.useState("15");
  const [paths, setPaths] = React.useState(5000);
  const [seedInput, setSeedInput] = React.useState("");
  const [result, setResult] = React.useState<GoalProbabilityResponse | null>(null);
  const [errMsg, setErrMsg] = React.useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: (payload: GoalProbabilityRequestPayload) =>
      calculateGoalProbability(goalId, payload),
    onSuccess: (res) => {
      setErrMsg(null);
      setResult(res);
    },
    onError: (err: Error) => {
      setErrMsg(err.message);
    },
  });

  const handleRun = () => {
    const payload: GoalProbabilityRequestPayload = {
      paths,
    };
    if (seedInput.trim() !== "") {
      const parsedSeed = parseInt(seedInput, 10);
      if (!Number.isNaN(parsedSeed)) {
        payload.seed = parsedSeed;
      }
    }
    if (mode === "mix") {
      payload.mix = { equity_pct: equityPct };
    } else if (mode === "override") {
      payload.assumptions = {
        annual_return_pct: annualReturnPct,
        annual_vol_pct: annualVolPct,
      };
    }
    mutation.mutate(payload);
  };

  return (
    <div className="mt-3 rounded-md border bg-muted/20 p-3 space-y-3 text-xs">
      <div className="flex items-center justify-between gap-2">
        <div className="font-semibold flex items-center gap-1.5 text-sm">
          <Sparkles className="h-4 w-4 text-primary" />
          Monte Carlo Probability
        </div>
        <Button size="sm" onClick={handleRun} disabled={mutation.isPending}>
          {mutation.isPending ? (
            <>
              <Loader2 className="h-3.5 w-3.5 mr-1 animate-spin" /> Running...
            </>
          ) : result ? (
            "Re-run Simulation"
          ) : (
            "Run Simulation"
          )}
        </Button>
      </div>

      <Alert className="py-2 bg-background">
        <Info className="h-3.5 w-3.5" />
        <AlertDescription className="text-[11px]">
          Illustrative assumptions, not a forecast. Past or simulated return distributions do not
          guarantee future performance.
        </AlertDescription>
      </Alert>

      {/* Mode Selector */}
      <div className="flex flex-wrap gap-1.5">
        <Button
          type="button"
          size="sm"
          variant={mode === "default" ? "default" : "outline"}
          className="h-7 text-[11px]"
          onClick={() => setMode("default")}
        >
          Portfolio Default
        </Button>
        <Button
          type="button"
          size="sm"
          variant={mode === "mix" ? "default" : "outline"}
          className="h-7 text-[11px]"
          onClick={() => setMode("mix")}
        >
          Equity/Debt Mix
        </Button>
        <Button
          type="button"
          size="sm"
          variant={mode === "override" ? "default" : "outline"}
          className="h-7 text-[11px]"
          onClick={() => setMode("override")}
        >
          Custom Return &amp; Vol
        </Button>
      </div>

      <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
        {mode === "mix" && (
          <div className="space-y-1">
            <Label htmlFor={`mc-eq-${goalId}`} className="text-[11px]">
              Equity %
            </Label>
            <Input
              id={`mc-eq-${goalId}`}
              className="h-7 text-xs font-mono"
              type="number"
              min={0}
              max={100}
              value={equityPct}
              onChange={(e) => setEquityPct(e.target.value)}
            />
          </div>
        )}
        {mode === "override" && (
          <>
            <div className="space-y-1">
              <Label htmlFor={`mc-ret-${goalId}`} className="text-[11px]">
                Annual Return %
              </Label>
              <Input
                id={`mc-ret-${goalId}`}
                className="h-7 text-xs font-mono"
                type="number"
                step="0.5"
                value={annualReturnPct}
                onChange={(e) => setAnnualReturnPct(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor={`mc-vol-${goalId}`} className="text-[11px]">
                Annual Vol %
              </Label>
              <Input
                id={`mc-vol-${goalId}`}
                className="h-7 text-xs font-mono"
                type="number"
                step="0.5"
                min={0}
                value={annualVolPct}
                onChange={(e) => setAnnualVolPct(e.target.value)}
              />
            </div>
          </>
        )}
        <div className="space-y-1">
          <Label htmlFor={`mc-paths-${goalId}`} className="text-[11px]">
            Paths
          </Label>
          <Input
            id={`mc-paths-${goalId}`}
            className="h-7 text-xs font-mono"
            type="number"
            min={1}
            max={10000}
            value={paths}
            onChange={(e) => setPaths(Math.max(1, Math.min(10000, Number(e.target.value || 100))))}
          />
        </div>
        <div className="space-y-1">
          <Label htmlFor={`mc-seed-${goalId}`} className="text-[11px]">
            Seed (optional)
          </Label>
          <Input
            id={`mc-seed-${goalId}`}
            className="h-7 text-xs font-mono"
            placeholder="Auto"
            value={seedInput}
            onChange={(e) => setSeedInput(e.target.value)}
          />
        </div>
      </div>

      {errMsg && (
        <Alert variant="destructive" className="py-2">
          <AlertCircle className="h-3.5 w-3.5" />
          <AlertDescription className="text-xs">{errMsg}</AlertDescription>
        </Alert>
      )}

      {result && (
        <div className="space-y-2 pt-1 border-t">
          <div className="flex items-center justify-between">
            <span className="text-muted-foreground">Success Probability</span>
            <Badge className="text-sm font-mono font-bold">
              {formatPercent(result.probability_pct)}
            </Badge>
          </div>
          <div className="grid grid-cols-3 gap-2">
            <div className="rounded border bg-background p-2">
              <div className="text-[10px] text-muted-foreground">P10 (Conservative)</div>
              <div className="font-mono font-semibold">{formatInr(result.p10)}</div>
            </div>
            <div className="rounded border bg-background p-2">
              <div className="text-[10px] text-muted-foreground">P50 (Median)</div>
              <div className="font-mono font-semibold">{formatInr(result.p50)}</div>
            </div>
            <div className="rounded border bg-background p-2">
              <div className="text-[10px] text-muted-foreground">P90 (Optimistic)</div>
              <div className="font-mono font-semibold">{formatInr(result.p90)}</div>
            </div>
          </div>
          <div className="flex items-center justify-between text-[11px] text-muted-foreground">
            <span>
              Deterministic Baseline:{" "}
              <span className="font-mono text-foreground">
                {formatInr(result.deterministic_projected_value)}
              </span>
            </span>
            <span className="font-mono">
              {formatPercent(result.assumptions.annual_return_pct)} /{" "}
              {formatPercent(result.assumptions.annual_vol_pct)} vol • seed {result.seed}
            </span>
          </div>
        </div>
      )}
    </div>
  );
}
