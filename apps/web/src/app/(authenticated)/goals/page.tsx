"use client";

import * as React from "react";
import { AlertCircle, PlusCircle, RefreshCw, Target } from "lucide-react";

import { NavikaArtwork } from "@/components/navika-artwork";
import { AuthGate } from "@/components/auth/auth-gate";
import { GoalCard } from "@/components/goals/goal-card";
import { GoalProbabilityPanel } from "@/components/goals/goal-probability-panel";
import { GoalScenariosPanel } from "@/components/goals/goal-scenarios-panel";
import { useWorkspaceAction } from "@/hooks/use-workspace-action";
import { formatDate, formatInr, formatPercent } from "@/lib/format";
import { GoalDialog } from "@/components/goals/goal-dialog";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { deleteGoal, listGoals } from "@/lib/goals-api";
import type { GoalResponse } from "@/lib/schemas/contract";

function GoalsContent() {
  const [goals, setGoals] = React.useState<GoalResponse[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const [selectedGoalId, setSelectedGoalId] = React.useState<string | null>(
    null,
  );
  const [analysis, setAnalysis] = React.useState<"scenarios" | "probability">("scenarios");
  const [dialogOpen, setDialogOpen] = React.useState(false);
  const [editingGoal, setEditingGoal] = React.useState<GoalResponse | null>(
    null,
  );

  const fetchGoals = React.useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await listGoals();
      setGoals(data);
    } catch (err: any) {
      setError(err?.message || "Failed to load financial goals.");
    } finally {
      setLoading(false);
    }
  }, []);

  React.useEffect(() => {
    fetchGoals();
  }, [fetchGoals]);

  const handleCreateNew = () => {
    setEditingGoal(null);
    setDialogOpen(true);
  };

  useWorkspaceAction((action) => {
    if (action !== "create" || loading) return false;
    handleCreateNew();
    return true;
  });

  const handleEdit = (goal: GoalResponse) => {
    setEditingGoal(goal);
    setDialogOpen(true);
  };

  const handleDelete = async (goalId: string) => {
    if (
      !window.confirm(
        "Are you sure you want to delete this goal? Linked portfolios and SIPs will not be modified.",
      )
    ) {
      return;
    }
    try {
      await deleteGoal(goalId);
      setGoals((prev) => prev.filter((g) => g.id !== goalId));
    } catch (err: any) {
      alert(err?.message || "Failed to delete goal.");
    }
  };

  const selected = goals.find((goal) => goal.id === selectedGoalId) ?? goals[0];

  if (loading && goals.length === 0) {
    return (
      <div className="workspace-page space-y-5">
        <div className="flex justify-between items-center">
          <div className="h-8 w-48 animate-pulse rounded bg-muted" />
          <div className="h-9 w-32 animate-pulse rounded bg-muted" />
        </div>
        <div className="grid gap-6 md:grid-cols-2">
          {Array.from({ length: 4 }).map((_, i) => (
            <div key={i} className="h-64 animate-pulse rounded-lg bg-muted" />
          ))}
        </div>
      </div>
    );
  }

  if (error && goals.length === 0) {
    return (
      <div className="workspace-page space-y-5">
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Error Loading Goals</AlertTitle>
          <AlertDescription className="flex items-center justify-between">
            <span>{error}</span>
            <Button variant="outline" size="sm" onClick={fetchGoals}>
              <RefreshCw className="mr-2 h-4 w-4" /> Retry
            </Button>
          </AlertDescription>
        </Alert>
      </div>
    );
  }

  return (
    <div className="workspace-page space-y-5">
      {/* Header */}
      <div className="workspace-panel navika-mist relative isolate flex flex-col gap-4 overflow-hidden p-5 sm:flex-row sm:items-center sm:justify-between sm:p-7">
        <div>
          <h1 className="workspace-title">Financial Goals &amp; Projections</h1>
          <p className="text-sm text-muted-foreground">
            Track future value projections, shortfalls, and required monthly
            contributions
          </p>
        </div>

        <div className="relative flex shrink-0 items-center gap-4 self-start sm:self-auto">
          <NavikaArtwork
            scene="beacon"
            className="hidden h-24 w-28 md:block lg:h-28 lg:w-32"
          />
          <Button onClick={handleCreateNew}>
            <PlusCircle className="mr-2 h-4 w-4" /> Create Goal
          </Button>
        </div>
      </div>

      {/* Goals Grid */}
      {goals.length === 0 ? (
        <div className="rounded-xl border border-dashed p-12 text-center bg-card">
          <Target className="mx-auto h-12 w-12 text-muted-foreground mb-4" />
          <h3 className="text-lg font-semibold">No Goals Created Yet</h3>
          <p className="mt-1 text-sm text-muted-foreground max-w-sm mx-auto">
            Set up your first financial target (retirement, home purchase,
            education) and link portfolios or SIPs to project outcomes.
          </p>
          <Button onClick={handleCreateNew} className="mt-6">
            <PlusCircle className="mr-2 h-4 w-4" /> Create Your First Goal
          </Button>
        </div>
      ) : (
        <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
          <div className="space-y-4">
            {goals.map((goal) => (
              <GoalCard
                key={goal.id || goal.name}
                goal={goal}
                onEdit={handleEdit}
                onDelete={handleDelete}
                selected={selected?.id === goal.id}
                activeAnalysis={analysis}
                onSelect={() => { setSelectedGoalId(goal.id ?? null); setAnalysis("probability"); }}
                onCompare={() => { setSelectedGoalId(goal.id ?? null); setAnalysis("scenarios"); }}
              />
            ))}
          </div>
          {selected?.id && (
            <section
              id="goal-projection"
              className="workspace-panel space-y-4 p-5"
            >
              <div className="flex flex-wrap items-start justify-between gap-3 border-b pb-4">
                <div>
                  <p className="text-xs font-medium text-primary">
                    Goal analysis
                  </p>
                  <h2 className="mt-1 text-xl font-semibold">
                    {selected.name}
                  </h2>
                  <p className="mt-1 text-xs text-muted-foreground">
                    Target date {formatDate(selected.target_date)}
                  </p>
                </div>
                <div>
                  <p className="text-xs text-muted-foreground">
                    Saved projection at{" "}
                    {formatPercent(
                      selected.projection.assumed_annual_return_pct,
                    )}
                  </p>
                  <p className="workspace-number text-2xl font-semibold">
                    {formatInr(selected.projection.projected_value)}
                  </p>
                </div>
              </div>
              <div role="group" aria-label="Goal analysis views" className="flex gap-2">
                <Button type="button" size="sm" aria-pressed={analysis === "scenarios"} variant={analysis === "scenarios" ? "default" : "outline"} onClick={() => setAnalysis("scenarios")}>
                  Scenarios
                </Button>
                <Button type="button" size="sm" aria-pressed={analysis === "probability"} variant={analysis === "probability" ? "default" : "outline"} onClick={() => setAnalysis("probability")}>
                  Probability
                </Button>
              </div>
              <div hidden={analysis !== "scenarios"}>
                <GoalScenariosPanel
                  key={[selected.id, selected.as_of, selected.target_date, selected.target_amount, selected.inputs.current_value, selected.inputs.monthly_sip].join(":")}
                  goal={selected}
                  goalId={selected.id}
                />
              </div>
              <div hidden={analysis !== "probability"}>
                <GoalProbabilityPanel key={selected.id} goalId={selected.id} />
              </div>
            </section>
          )}
        </div>
      )}

      {/* Create / Edit Dialog */}
      <GoalDialog
        open={dialogOpen}
        onOpenChange={setDialogOpen}
        goalToEdit={editingGoal}
        onSuccess={fetchGoals}
      />
    </div>
  );
}

export default function GoalsPage() {
  return (
    <AuthGate>
      <GoalsContent />
    </AuthGate>
  );
}
