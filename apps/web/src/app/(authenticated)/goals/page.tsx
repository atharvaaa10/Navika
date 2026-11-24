"use client";

import * as React from "react";
import { AlertCircle, PlusCircle, RefreshCw, Target } from "lucide-react";

import { AuthGate } from "@/components/auth/auth-gate";
import { GoalCard } from "@/components/goals/goal-card";
import { GoalDialog } from "@/components/goals/goal-dialog";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { deleteGoal, listGoals } from "@/lib/goals-api";
import type { GoalResponse } from "@/lib/schemas/contract";

function GoalsContent() {
  const [goals, setGoals] = React.useState<GoalResponse[]>([]);
  const [loading, setLoading] = React.useState(true);
  const [error, setError] = React.useState<string | null>(null);

  const [dialogOpen, setDialogOpen] = React.useState(false);
  const [editingGoal, setEditingGoal] = React.useState<GoalResponse | null>(null);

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

  const handleEdit = (goal: GoalResponse) => {
    setEditingGoal(goal);
    setDialogOpen(true);
  };

  const handleDelete = async (goalId: string) => {
    if (!window.confirm("Are you sure you want to delete this goal? Linked portfolios and SIPs will not be modified.")) {
      return;
    }
    try {
      await deleteGoal(goalId);
      setGoals((prev) => prev.filter((g) => g.id !== goalId));
    } catch (err: any) {
      alert(err?.message || "Failed to delete goal.");
    }
  };

  if (loading && goals.length === 0) {
    return (
      <div className="container mx-auto max-w-6xl space-y-8 p-4 py-8 sm:px-8">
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
      <div className="container mx-auto max-w-6xl space-y-8 p-4 py-8 sm:px-8">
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
    <div className="container mx-auto max-w-6xl space-y-8 p-4 py-8 sm:px-8">
      {/* Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">Financial Goals</h1>
          <p className="text-sm text-muted-foreground">
            Track future value projections, shortfalls, and required monthly contributions
          </p>
        </div>

        <Button onClick={handleCreateNew} className="self-start sm:self-auto">
          <PlusCircle className="mr-2 h-4 w-4" /> Create Goal
        </Button>
      </div>

      {/* Goals Grid */}
      {goals.length === 0 ? (
        <div className="rounded-xl border border-dashed p-12 text-center bg-card">
          <Target className="mx-auto h-12 w-12 text-muted-foreground mb-4" />
          <h3 className="text-lg font-semibold">No Goals Created Yet</h3>
          <p className="mt-1 text-sm text-muted-foreground max-w-sm mx-auto">
            Set up your first financial target (retirement, home purchase, education) and link portfolios or SIPs to project outcomes.
          </p>
          <Button onClick={handleCreateNew} className="mt-6">
            <PlusCircle className="mr-2 h-4 w-4" /> Create Your First Goal
          </Button>
        </div>
      ) : (
        <div className="grid gap-6 md:grid-cols-2">
          {goals.map((goal) => (
            <GoalCard
              key={goal.id || goal.name}
              goal={goal}
              onEdit={handleEdit}
              onDelete={handleDelete}
            />
          ))}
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
