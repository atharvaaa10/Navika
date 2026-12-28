import { QueryProvider } from "@/components/providers/query-provider";
import * as React from "react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";

import GoalsPage from "@/app/(authenticated)/goals/page";
import { GoalCard } from "@/components/goals/goal-card";
import { GoalScenariosPanel } from "@/components/goals/goal-scenarios-panel";
import * as goalsApi from "@/lib/goals-api";
import * as portfoliosApi from "@/lib/portfolios-api";
import goalDetailFixture from "./fixtures/contract/goal-detail.json";

vi.mock("@/components/auth/auth-gate", () => ({
  AuthGate: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));

vi.mock("@/lib/goals-api", () => ({
  listGoals: vi.fn(),
  getGoal: vi.fn(),
  createGoal: vi.fn(),
  updateGoal: vi.fn(),
  deleteGoal: vi.fn(),
  previewGoal: vi.fn(),
  compareGoalScenarios: vi.fn(),
}));

vi.mock("@/lib/portfolios-api", () => ({
  listPortfolios: vi.fn(),
}));

describe("Goals UI Components", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  describe("GoalCard", () => {
    it("renders goal details, progress bar, and status badge", () => {
      render(
        <GoalCard
          goal={goalDetailFixture}
          onEdit={vi.fn()}
          onDelete={vi.fn()}
        />
      );

      expect(screen.getByText(goalDetailFixture.name, { exact: true })).toBeInTheDocument();
      // Progress percentage
      expect(screen.getByText(/40\.00%/)).toBeInTheDocument();
      // Target amount
      expect(screen.getByText(/of ₹2,50,000\.00/)).toBeInTheDocument();
      // Status badge
      expect(screen.getByText(/Off Track/)).toBeInTheDocument();
      // Required SIP
      expect(screen.getByText(/₹10,720\.12/)).toBeInTheDocument();
      // Additional monthly needed
      expect(screen.getByText(/\+₹720\.12\/mo/)).toBeInTheDocument();
    });
  });

  describe("GoalsPage", () => {
    it("renders empty state when no goals exist", async () => {
      vi.mocked(goalsApi.listGoals).mockResolvedValueOnce([]);
      vi.mocked(portfoliosApi.listPortfolios).mockResolvedValueOnce([]);

      render(<QueryProvider><GoalsPage /></QueryProvider>);

      await waitFor(() => {
        expect(screen.getByText("No Goals Created Yet")).toBeInTheDocument();
      });
      expect(screen.getByRole("button", { name: /Create Your First Goal/i })).toBeInTheDocument();
    });

    it("renders goal cards when goals exist", async () => {
      vi.mocked(goalsApi.listGoals).mockResolvedValueOnce([goalDetailFixture]);
      vi.mocked(portfoliosApi.listPortfolios).mockResolvedValueOnce([]);

      render(<QueryProvider><GoalsPage /></QueryProvider>);

      await waitFor(() => {
        expect(screen.getByRole('heading', { name: goalDetailFixture.name })).toBeInTheDocument();
      });
      expect(screen.getByRole("button", { name: /Create Goal/i })).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Probability", pressed: false })).toBeVisible();
      expect(screen.getByRole("button", { name: "Compare scenarios" })).toBeVisible();
    });
  });

  it("compares a scenario from draft inputs and clears results when assumptions change", async () => {
    const goal = goalDetailFixture;
    vi.mocked(goalsApi.compareGoalScenarios).mockResolvedValueOnce({
      as_of: goal.as_of, current_value: "100000.00", monthly_sip: "10000.00",
      annual_return_pct: "12.00", inflation_pct: "6.00", cases: [
        { kind: "current", target_date: goal.target_date, months: 12,
          annual_sip_step_up_pct: "0.00", lump_sum: "0.00", projected_value: "240775.78",
          target_at_date: "265000.00", value_in_todays_rupees: "227146.96", shortfall: "24224.22",
          surplus: "0.00", new_contributions: "120000.00" },
      ],
    });
    render(<QueryProvider><GoalScenariosPanel goal={goal} goalId={goal.id} /></QueryProvider>);
    fireEvent.change(screen.getByLabelText("Annual inflation (%)"), { target: { value: "6" } });
    fireEvent.change(screen.getByLabelText("Lump sum today (₹)"), { target: { value: "25000" } });
    fireEvent.click(screen.getByRole("button", { name: "Compare scenarios" }));

    expect(await screen.findByText(/Shortfall ₹24,224\.22/)).toBeVisible();
    expect(goalsApi.compareGoalScenarios).toHaveBeenCalledWith(goal.id, expect.objectContaining({
      inflation_pct: "6", lump_sum: "25000",
    }));
    fireEvent.change(screen.getByLabelText("Annual inflation (%)"), { target: { value: "5" } });
    expect(screen.queryByText("Scenario results")).not.toBeInTheDocument();
  });
});
