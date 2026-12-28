"use client";

import * as React from "react";
import { useMutation } from "@tanstack/react-query";
import { ChartNoAxesCombined, Loader2 } from "lucide-react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { formatDate, formatInr, formatPercent } from "@/lib/format";
import { compareGoalScenarios, type GoalScenarioPayload } from "@/lib/goals-api";
import type { GoalResponse, GoalScenarioResponse } from "@/lib/schemas/contract";

type Scenario = GoalScenarioResponse["cases"][number];

const scenarioNames: Record<Scenario["kind"], string> = {
  current: "Keep the current plan",
  annual_step_up: "Increase SIP annually",
  lump_sum: "Add a lump sum today",
  alternate_date: "Change the target date",
};

function ScenarioResult({ item, asOf, inflation }: { item: Scenario; asOf: string; inflation: boolean }) {
  const isPast = item.target_date < asOf;
  const short = Number(item.shortfall) > 0;

  return (
    <article className={`min-w-0 space-y-3 rounded-lg border p-3 ${item.kind === "current" ? "border-primary/20 bg-primary/5" : "bg-card"}`}>
      <div>
        <h4 className="text-sm font-semibold">{scenarioNames[item.kind]}</h4>
        <p className="mt-0.5 text-xs text-muted-foreground">
          {isPast ? `Saved date passed · ${formatDate(item.target_date)}` : `${formatDate(item.target_date)} · ${item.months} full months`}
        </p>
        {item.kind === "annual_step_up" && (
          <p className="mt-1 text-xs text-muted-foreground">{formatPercent(item.annual_sip_step_up_pct)} each year</p>
        )}
        {item.kind === "lump_sum" && <p className="mt-1 text-xs text-muted-foreground">{formatInr(item.lump_sum)} upfront</p>}
      </div>
      <div>
        <p className="text-xs text-muted-foreground">{isPast ? "Current balance" : "Projected value"}</p>
        <p className="break-words text-lg font-semibold tabular-nums">{formatInr(item.projected_value)}</p>
        {inflation && !isPast && (
          <p className="break-words text-xs text-muted-foreground">{formatInr(item.value_in_todays_rupees)} in today’s rupees</p>
        )}
      </div>
      <dl className="grid grid-cols-2 gap-2 border-t pt-2 text-xs">
        <div className="min-w-0">
          <dt className="text-muted-foreground">{inflation && !isPast ? "Inflation-adjusted target" : "Goal target"}</dt>
          <dd className="break-words font-medium tabular-nums">{formatInr(item.target_at_date)}</dd>
        </div>
        <div className="min-w-0">
          <dt className="text-muted-foreground">New contributions</dt>
          <dd className="break-words font-medium tabular-nums">{formatInr(item.new_contributions)}</dd>
        </div>
      </dl>
      <p className={`break-words rounded-md px-2.5 py-1.5 text-xs font-medium ${short ? "bg-amber-500/10 text-amber-800 dark:text-amber-300" : "bg-emerald-500/10 text-emerald-800 dark:text-emerald-300"}`}>
        {short ? `Shortfall ${formatInr(item.shortfall)}` : Number(item.surplus) > 0 ? `Surplus ${formatInr(item.surplus)}` : "Meets target"}
      </p>
    </article>
  );
}

export function GoalScenariosPanel({ goal, goalId }: { goal: GoalResponse; goalId: string }) {
  const prefix = React.useId();
  const [annualReturn, setAnnualReturn] = React.useState(goal.projection.assumed_annual_return_pct);
  const [inflation, setInflation] = React.useState("0");
  const [stepUp, setStepUp] = React.useState("10");
  const [lumpSum, setLumpSum] = React.useState("");
  const [alternateDate, setAlternateDate] = React.useState("");
  const isPast = goal.target_date < goal.as_of;
  const tomorrow = new Date(`${goal.as_of}T00:00:00Z`);
  tomorrow.setUTCDate(tomorrow.getUTCDate() + 1);
  const mutation = useMutation({
    mutationFn: (inputs: GoalScenarioPayload) => compareGoalScenarios(goalId, inputs),
  });
  const { data, error, isPending } = mutation;

  return (
    <section aria-labelledby={`${prefix}-title`} className="space-y-4">
      <div>
        <h3 id={`${prefix}-title`} className="flex items-center gap-2 text-sm font-semibold">
          <ChartNoAxesCombined aria-hidden="true" className="size-4 text-primary" /> Compare goal scenarios
        </h3>
        <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
          See how each change affects this goal. Comparisons use your current balance and SIPs and are kept separate from your saved plan.
        </p>
      </div>

      <form className="space-y-3" onChange={() => mutation.reset()} onSubmit={(event) => {
        event.preventDefault();
        if (isPending) return;
        mutation.mutate({
          annual_return_pct: annualReturn,
          inflation_pct: inflation,
          annual_sip_step_up_pct: isPast ? "0" : stepUp || "0",
          lump_sum: isPast ? "0" : lumpSum || "0",
          alternate_target_date: alternateDate || undefined,
        });
      }}>
        <fieldset disabled={isPending} className="grid grid-cols-2 gap-3 rounded-lg border p-3">
          <legend className="px-1 text-xs font-semibold">Assumptions for every case</legend>
          <div className="space-y-1">
            <Label htmlFor={`${prefix}-return`} className="text-xs">Annual return (%)</Label>
            <Input id={`${prefix}-return`} type="number" step="0.01" min={-30} max={30} required value={annualReturn} onChange={(event) => setAnnualReturn(event.target.value)} />
          </div>
          <div className="space-y-1">
            <Label htmlFor={`${prefix}-inflation`} className="text-xs">Annual inflation (%)</Label>
            <Input id={`${prefix}-inflation`} aria-describedby={`${prefix}-price-note`} type="number" step="0.01" min={0} max={20} required value={inflation} onChange={(event) => setInflation(event.target.value)} />
          </div>
          <p id={`${prefix}-price-note`} className="col-span-2 text-xs text-muted-foreground">
            Leave inflation at 0% if your saved target already includes future price increases.
          </p>
        </fieldset>

        <fieldset disabled={isPending} className="grid gap-3 rounded-lg border p-3 sm:grid-cols-2">
          <legend className="px-1 text-xs font-semibold">Changes to compare</legend>
          {isPast ? (
            <p className="text-xs text-muted-foreground sm:col-span-2">The saved date has passed. Set a future comparison date to see a new projection.</p>
          ) : (
            <>
              <div className="space-y-1">
                <Label htmlFor={`${prefix}-step`} className="text-xs">Annual SIP increase (%)</Label>
                <Input id={`${prefix}-step`} type="number" step="0.01" min={0} max={30} value={stepUp} onChange={(event) => setStepUp(event.target.value)} />
              </div>
              <div className="space-y-1">
                <Label htmlFor={`${prefix}-lump`} className="text-xs">Lump sum today (₹)</Label>
                <Input id={`${prefix}-lump`} type="number" step="0.01" min={0} max={1000000000} placeholder="Optional" value={lumpSum} onChange={(event) => setLumpSum(event.target.value)} />
              </div>
            </>
          )}
          <div className="space-y-1">
            <Label htmlFor={`${prefix}-date`} className="text-xs">Alternative target date (optional)</Label>
            <Input id={`${prefix}-date`} type="date" className="min-w-0" min={tomorrow.toISOString().slice(0, 10)} value={alternateDate} onChange={(event) => setAlternateDate(event.target.value)} />
          </div>
        </fieldset>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-xs text-muted-foreground">
            Starting balance {formatInr(data?.current_value ?? goal.inputs.current_value)} · SIP {formatInr(data?.monthly_sip ?? goal.inputs.monthly_sip)}/mo
          </p>
          <Button type="submit" size="sm" disabled={isPending}>
            {isPending && <Loader2 aria-hidden="true" className="size-4 animate-spin motion-reduce:animate-none" />}
            {isPending ? "Comparing…" : "Compare scenarios"}
          </Button>
        </div>
      </form>

      {error && <Alert variant="destructive"><AlertDescription>{error.message || "Couldn’t compare scenarios."}</AlertDescription></Alert>}
      {data && (
        <div className="space-y-2" aria-live="polite">
          <div className="flex flex-wrap items-baseline justify-between gap-1">
            <h4 className="text-sm font-semibold">Scenario results</h4>
            <p className="text-xs text-muted-foreground">{formatPercent(data.annual_return_pct)} return · {formatPercent(data.inflation_pct)} inflation</p>
          </div>
          <div className="grid gap-3 sm:grid-cols-2">
            {data.cases.map((item) => (
              <ScenarioResult key={item.kind} item={item} asOf={data.as_of} inflation={Number(data.inflation_pct) > 0} />
            ))}
          </div>
          <p className="text-xs leading-relaxed text-muted-foreground">
            The annual return is divided by 12 for monthly growth. SIPs are added at the start of each full month. In the step-up case, the SIP increases after every 12 contributions. Figures exclude taxes and fees.
          </p>
        </div>
      )}
    </section>
  );
}
