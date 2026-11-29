"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertCircle, Info, Loader2, Plus, Trash2 } from "lucide-react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { LocalTime } from "@/components/ui/local-time";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { alertsApi } from "@/lib/alerts-api";
import { listGoals } from "@/lib/goals-api";
import { portfoliosApi } from "@/lib/portfolios-api";

const RULE_DESCRIPTIONS: Record<"DRIFT_ABOVE" | "SIP_DELAYED" | "GOAL_OFF_TRACK", string> = {
  DRIFT_ABOVE:
    "Fires when asset-class drift meets or exceeds your threshold (skipped if no targets or holdings). Clears only once drift drops 0.50 points below threshold to avoid flapping. Re-notifies at most once every 7 days.",
  SIP_DELAYED:
    "Fires when any SIP installment stays pending more than 7 days past its due date. User-skipped installments never trigger this alert. Clears once delayed count drops to 0. Re-notifies every 7 days.",
  GOAL_OFF_TRACK:
    "Fires when a financial goal's projection status becomes Off Track or Past Due. Clears when it returns to On Track or Achieved. Re-notifies every 7 days while off track.",
};

export function RulesTab() {
  const queryClient = useQueryClient();
  const [isCreateOpen, setIsCreateOpen] = React.useState(false);
  const [ruleType, setRuleType] = React.useState<"DRIFT_ABOVE" | "SIP_DELAYED" | "GOAL_OFF_TRACK">(
    "DRIFT_ABOVE",
  );
  const [portfolioId, setPortfolioId] = React.useState("");
  const [goalId, setGoalId] = React.useState("");
  const [thresholdPct, setThresholdPct] = React.useState("5.00");
  const [formError, setFormError] = React.useState<string | null>(null);

  const { data: rulesData, isLoading, error } = useQuery({
    queryKey: ["alerts-rules"],
    queryFn: () => alertsApi.listRules(),
  });

  const { data: portfoliosData } = useQuery({
    queryKey: ["portfolios"],
    queryFn: () => portfoliosApi.list(),
    enabled: isCreateOpen,
  });

  const { data: goalsData } = useQuery({
    queryKey: ["goals"],
    queryFn: () => listGoals(),
    enabled: isCreateOpen,
  });

  React.useEffect(() => {
    if (!portfolioId && portfoliosData?.length) {
      setPortfolioId(portfoliosData[0]!.id);
    }
  }, [portfolioId, portfoliosData]);

  React.useEffect(() => {
    if (!goalId && goalsData?.length && goalsData[0]?.id) {
      setGoalId(goalsData[0].id);
    }
  }, [goalId, goalsData]);

  const invalidateRules = () => {
    void queryClient.invalidateQueries({ queryKey: ["alerts-rules"] });
    void queryClient.invalidateQueries({ queryKey: ["alerts-status"] });
  };

  const createMutation = useMutation({
    mutationFn: () => {
      if (ruleType === "GOAL_OFF_TRACK") {
        return alertsApi.createRule({
          rule_type: ruleType,
          goal_id: goalId,
          enabled: true,
        });
      }
      return alertsApi.createRule({
        rule_type: ruleType,
        portfolio_id: portfolioId,
        threshold_pct: ruleType === "DRIFT_ABOVE" ? thresholdPct.trim() : null,
        enabled: true,
      });
    },
    onSuccess: () => {
      setFormError(null);
      setIsCreateOpen(false);
      invalidateRules();
    },
    onError: (err: Error) => {
      setFormError(err.message);
    },
  });

  const toggleMutation = useMutation({
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) =>
      alertsApi.updateRule(id, { enabled }),
    onSuccess: invalidateRules,
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => alertsApi.deleteRule(id),
    onSuccess: invalidateRules,
  });

  return (
    <div className="space-y-4">
      <Alert className="bg-muted/30">
        <Info className="h-4 w-4" />
        <AlertTitle className="text-xs font-semibold">How Rules &amp; Cooldown Work</AlertTitle>
        <AlertDescription className="text-xs space-y-1">
          <div>
            Rules are evaluated twice daily (07:15 &amp; 23:15 IST) or when you click Check now.
            Each breached rule keeps at most one open incident, re-notifies after a 7-day cooldown,
            and auto-resolves without spamming when metrics recover.
          </div>
        </AlertDescription>
      </Alert>

      <Card>
        <CardHeader>
          <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
            <div>
              <CardTitle>Alert Rules</CardTitle>
              <CardDescription>
                Configure up to {rulesData?.max_rules ?? 30} automated monitoring rules.
              </CardDescription>
            </div>
            <Button type="button" size="sm" onClick={() => setIsCreateOpen(true)}>
              <Plus className="h-4 w-4 mr-1.5" /> Create Rule
            </Button>
          </div>
        </CardHeader>

        <CardContent>
          {isLoading ? (
            <div className="flex h-28 items-center justify-center">
              <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
            </div>
          ) : error ? (
            <Alert variant="destructive">
              <AlertTitle>Failed to Load Rules</AlertTitle>
              <AlertDescription>
                {error instanceof Error ? error.message : "Error loading rules"}
              </AlertDescription>
            </Alert>
          ) : !rulesData || rulesData.items.length === 0 ? (
            <div className="py-8 text-center text-sm text-muted-foreground border rounded-md bg-muted/20">
              No alert rules configured yet. Create a rule to start monitoring drift, delayed SIPs,
              or off-track goals.
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Rule Type</TableHead>
                  <TableHead>Target</TableHead>
                  <TableHead>Condition</TableHead>
                  <TableHead>State</TableHead>
                  <TableHead>Last Checked</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rulesData.items.map((rule) => (
                  <TableRow key={rule.id}>
                    <TableCell className="font-medium text-xs">{rule.rule_type}</TableCell>
                    <TableCell className="text-sm">
                      {rule.portfolio_name || rule.goal_name || "Unknown Target"}
                    </TableCell>
                    <TableCell className="text-xs font-mono">
                      {rule.rule_type === "DRIFT_ABOVE"
                        ? `Drift >= ${rule.threshold_pct}%`
                        : rule.rule_type === "SIP_DELAYED"
                          ? "Delayed > 0"
                          : "Off Track / Past Due"}
                    </TableCell>
                    <TableCell>
                      <div className="flex flex-wrap gap-1.5">
                        <Badge variant={rule.enabled ? "default" : "secondary"} className="text-xs">
                          {rule.enabled ? "Enabled" : "Disabled"}
                        </Badge>
                        {rule.has_open_event && (
                          <Badge
                            variant="outline"
                            className="bg-amber-500/10 text-amber-800 border-amber-500/30 text-xs"
                          >
                            Active Incident
                          </Badge>
                        )}
                      </div>
                    </TableCell>
                    <TableCell className="text-xs text-muted-foreground">
                      {rule.last_evaluated_at ? (
                        <LocalTime
                          timestamp={rule.last_evaluated_at}
                          formatOptions={{ month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }}
                        />
                      ) : (
                        "Never"
                      )}
                    </TableCell>
                    <TableCell className="text-right">
                      <div className="flex items-center justify-end gap-1.5">
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          disabled={toggleMutation.isPending}
                          onClick={() =>
                            toggleMutation.mutate({ id: rule.id, enabled: !rule.enabled })
                          }
                        >
                          {rule.enabled ? "Disable" : "Enable"}
                        </Button>
                        <Button
                          type="button"
                          size="sm"
                          variant="ghost"
                          className="text-destructive"
                          disabled={deleteMutation.isPending}
                          onClick={() => {
                            if (confirm("Delete this alert rule and its event history?")) {
                              deleteMutation.mutate(rule.id);
                            }
                          }}
                          aria-label="Delete rule"
                        >
                          <Trash2 className="h-4 w-4" />
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Dialog open={isCreateOpen} onOpenChange={setIsCreateOpen}>
        <DialogContent className="max-w-md">
          <DialogHeader>
            <DialogTitle>Create Alert Rule</DialogTitle>
            <DialogDescription>
              Choose a deterministic rule type and target to monitor on schedule.
            </DialogDescription>
          </DialogHeader>

          <form
            noValidate
            className="space-y-4"
            onSubmit={(e) => {
              e.preventDefault();
              setFormError(null);
              if (ruleType === "GOAL_OFF_TRACK" && !goalId) {
                setFormError("Please select a goal.");
                return;
              }
              if (ruleType !== "GOAL_OFF_TRACK" && !portfolioId) {
                setFormError("Please select a portfolio.");
                return;
              }
              if (ruleType === "DRIFT_ABOVE") {
                const n = Number(thresholdPct);
                if (Number.isNaN(n) || n < 1 || n > 50) {
                  setFormError("Drift threshold must be between 1.00% and 50.00%.");
                  return;
                }
              }
              createMutation.mutate();
            }}
          >
            {formError && (
              <Alert variant="destructive">
                <AlertCircle className="h-4 w-4" />
                <AlertDescription className="text-xs">{formError}</AlertDescription>
              </Alert>
            )}

            <div className="space-y-1.5">
              <Label htmlFor="alert-rule-type">Rule Type</Label>
              <select
                id="alert-rule-type"
                className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm"
                value={ruleType}
                onChange={(e) =>
                  setRuleType(
                    e.target.value as "DRIFT_ABOVE" | "SIP_DELAYED" | "GOAL_OFF_TRACK",
                  )
                }
              >
                <option value="DRIFT_ABOVE">Portfolio Drift Above Threshold</option>
                <option value="SIP_DELAYED">Delayed SIP Installment</option>
                <option value="GOAL_OFF_TRACK">Financial Goal Off Track</option>
              </select>
              <div className="text-[11px] text-muted-foreground rounded bg-muted/40 p-2">
                {RULE_DESCRIPTIONS[ruleType]}
              </div>
            </div>

            {ruleType === "GOAL_OFF_TRACK" ? (
              <div className="space-y-1.5">
                <Label htmlFor="alert-goal-select">Goal</Label>
                <select
                  id="alert-goal-select"
                  className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm"
                  value={goalId}
                  onChange={(e) => setGoalId(e.target.value)}
                >
                  {(goalsData ?? []).map((g) => (
                    <option key={g.id ?? ""} value={g.id ?? ""}>
                      {g.name}
                    </option>
                  ))}
                </select>
              </div>
            ) : (
              <div className="space-y-1.5">
                <Label htmlFor="alert-portfolio-select">Portfolio</Label>
                <select
                  id="alert-portfolio-select"
                  className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm"
                  value={portfolioId}
                  onChange={(e) => setPortfolioId(e.target.value)}
                >
                  {(portfoliosData ?? []).map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name}
                    </option>
                  ))}
                </select>
              </div>
            )}

            {ruleType === "DRIFT_ABOVE" && (
              <div className="space-y-1.5">
                <Label htmlFor="alert-threshold-input">Drift Threshold (%)</Label>
                <Input
                  id="alert-threshold-input"
                  type="number"
                  step="0.01"
                  min={1}
                  max={50}
                  value={thresholdPct}
                  onChange={(e) => setThresholdPct(e.target.value)}
                />
              </div>
            )}

            <DialogFooter>
              <Button type="button" variant="outline" onClick={() => setIsCreateOpen(false)}>
                Cancel
              </Button>
              <Button type="submit" disabled={createMutation.isPending}>
                {createMutation.isPending ? "Creating..." : "Create Rule"}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </div>
  );
}
