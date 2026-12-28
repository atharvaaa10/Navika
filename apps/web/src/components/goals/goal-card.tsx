"use client";

import * as React from "react";
import { AlertTriangle, Calendar, ChartNoAxesCombined, CheckCircle2, Clock, Edit2, Layers, Repeat, Sparkles, Trash2 } from "lucide-react";

import { GoalProbabilityPanel } from "@/components/goals/goal-probability-panel";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import { formatDate, formatInr, formatPercent } from "@/lib/format";
import type { GoalResponse } from "@/lib/schemas/contract";

interface GoalCardProps {
  goal: GoalResponse;
  onEdit: (goal: GoalResponse) => void;
  onDelete: (goalId: string) => void;
  selected?: boolean;
  activeAnalysis?: "scenarios" | "probability";
  onSelect?: () => void;
  onCompare?: () => void;
}

export function GoalCard({ goal, onEdit, onDelete, selected, activeAnalysis, onSelect, onCompare }: GoalCardProps) {
  const [showProbability, setShowProbability] = React.useState(false);
  const getStatusBadge = (status: string) => {
    switch (status) {
      case "achieved":
        return (
          <Badge className="bg-emerald-600 hover:bg-emerald-700 text-white flex items-center gap-1">
            <CheckCircle2 className="h-3 w-3" /> Achieved
          </Badge>
        );
      case "on_track":
        return (
          <Badge className="bg-blue-600 hover:bg-blue-700 text-white flex items-center gap-1">
            <Clock className="h-3 w-3" /> On Track
          </Badge>
        );
      case "off_track":
        return (
          <Badge variant="destructive" className="flex items-center gap-1">
            <AlertTriangle className="h-3 w-3" /> Off Track
          </Badge>
        );
      case "past_due":
        return (
          <Badge variant="outline" className="border-destructive text-destructive flex items-center gap-1">
            <AlertTriangle className="h-3 w-3" /> Past Due
          </Badge>
        );
      default:
        return <Badge variant="outline">{status}</Badge>;
    }
  };

  const progressNum = parseFloat(goal.projection.progress_pct);
  const clampedProgress = Math.min(100, Math.max(0, progressNum));

  return (
    <Card className={cn("flex flex-col justify-between", selected && "border-primary ring-1 ring-primary")}>
      <CardHeader className="p-4 pb-3 sm:p-5 sm:pb-3">
        <div className="flex items-start justify-between gap-2">
          <div>
            <CardTitle className="text-lg font-semibold">{goal.name}</CardTitle>
            <div className="mt-1 flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground">
              <Calendar className="h-3.5 w-3.5" />
              <span>Target: {formatDate(goal.target_date)}</span>
              <span>•</span>
              <span>{goal.months_remaining} months left</span>
            </div>
          </div>
          <div>{getStatusBadge(goal.status)}</div>
        </div>
      </CardHeader>

      <CardContent className="space-y-4 px-4 sm:px-5">
        {/* Progress Bar */}
        <div>
          <div className="mb-1 flex flex-wrap justify-between gap-1 text-xs font-medium">
            <span>Progress: {formatPercent(goal.projection.progress_pct)}</span>
            <span className="font-mono">
              {formatInr(goal.inputs.current_value)} of {formatInr(goal.target_amount)}
            </span>
          </div>
          <div className="h-2.5 w-full rounded-full bg-muted overflow-hidden">
            <div
              className={`h-full transition-all ${
                goal.status === "achieved"
                  ? "bg-emerald-500"
                  : goal.status === "on_track"
                    ? "bg-blue-500"
                    : "bg-destructive"
              }`}
              style={{ width: `${clampedProgress}%` }}
            />
          </div>
        </div>

        {/* Projection Metrics */}
        <div className="grid grid-cols-2 gap-2 text-xs rounded-lg bg-muted/40 p-3 border">
          <div>
            <span className="text-muted-foreground">Projected at {formatPercent(goal.projection.assumed_annual_return_pct)}:</span>
            <div className="font-mono font-semibold text-sm">
              {formatInr(goal.projection.projected_value)}
            </div>
          </div>
          <div>
            <span className="text-muted-foreground">Projected Shortfall:</span>
            <div className="font-mono font-semibold text-sm">
              {formatInr(goal.projection.shortfall)}
            </div>
          </div>
          <div className="mt-1">
            <span className="text-muted-foreground">Current Monthly SIP:</span>
            <div className="font-mono text-sm">{formatInr(goal.inputs.monthly_sip)}</div>
          </div>
          <div className="mt-1">
            <span className="text-muted-foreground">Required Monthly SIP:</span>
            <div className="font-mono text-sm font-semibold text-primary">
              {goal.projection.required_sip ? formatInr(goal.projection.required_sip) : "—"}
            </div>
          </div>
        </div>

        {/* Additional Needed Callout */}
        {goal.projection.additional_monthly_needed &&
          goal.projection.additional_monthly_needed !== "0.00" && (
            <div className="rounded border border-amber-300 bg-amber-50 dark:bg-amber-950/40 p-2 text-xs text-amber-900 dark:text-amber-100 flex items-center justify-between">
              <span>Additional Monthly Needed:</span>
              <span className="font-mono font-bold">
                +{formatInr(goal.projection.additional_monthly_needed)}/mo
              </span>
            </div>
          )}

        {/* Linked Summary Tags */}
        <div className="flex flex-wrap gap-1.5 pt-1">
          {goal.linked_portfolios.length > 0 && (
            <Badge variant="outline" className="text-[11px] flex items-center gap-1">
              <Layers className="h-3 w-3 text-muted-foreground" />
              {goal.linked_portfolios.length} portfolio(s) linked
            </Badge>
          )}
          {goal.linked_sips.length > 0 && (
            <Badge variant="outline" className="text-[11px] flex items-center gap-1">
              <Repeat className="h-3 w-3 text-muted-foreground" />
              {goal.linked_sips.length} SIP(s) linked
            </Badge>
          )}
          {goal.flags.shares_portfolios && (
            <Badge variant="secondary" className="text-[11px]">
              Portfolio shared with other goals
            </Badge>
          )}
          {goal.flags.has_step_up_sips && (
            <Badge variant="secondary" className="text-[11px]">
              Step-up SIPs treated flat
            </Badge>
          )}
        </div>

        {!onSelect && showProbability && goal.id && <GoalProbabilityPanel goalId={goal.id} />}
      </CardContent>

      <CardFooter className="flex flex-wrap justify-between gap-2 border-t px-4 pb-3 pt-3 sm:px-5">
        {onSelect ? (
          <div className="flex flex-wrap gap-1">
            {onCompare && (
              <a href="#goal-projection" onClick={onCompare} aria-current={selected && activeAnalysis === "scenarios" ? "true" : undefined} className="inline-flex min-h-8 items-center gap-1.5 rounded-md px-2 text-xs font-medium text-primary hover:bg-accent">
                <ChartNoAxesCombined aria-hidden="true" className="size-3.5" /> Scenarios
              </a>
            )}
            <a href="#goal-projection" onClick={onSelect} aria-current={selected && activeAnalysis === "probability" ? "true" : undefined} className="inline-flex min-h-8 items-center gap-1.5 rounded-md px-2 text-xs font-medium text-primary hover:bg-accent">
              <Sparkles aria-hidden="true" className="size-3.5" /> Probability
            </a>
          </div>
        ) : goal.id ? (
          <Button
            type="button"
            variant={showProbability ? "secondary" : "outline"}
            size="sm"
            onClick={() => setShowProbability((prev) => !prev)}
          >
            <Sparkles className="h-3.5 w-3.5 mr-1" />
            {showProbability ? "Hide Probability" : "Probability"}
          </Button>
        ) : (
          <span />
        )}
        <div className="flex items-center gap-2">
          <Button variant="ghost" size="sm" onClick={() => onEdit(goal)}>
            <Edit2 className="h-4 w-4 mr-1" /> Edit
          </Button>
          <Button
            variant="ghost"
            size="sm"
            onClick={() => goal.id && onDelete(goal.id)}
            className="text-destructive hover:text-destructive"
          >
            <Trash2 className="h-4 w-4 mr-1" /> Delete
          </Button>
        </div>
      </CardFooter>
    </Card>
  );
}
