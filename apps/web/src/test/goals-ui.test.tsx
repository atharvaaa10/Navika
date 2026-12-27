import { QueryProvider } from "@/components/providers/query-provider";
import * as React from "react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";

import GoalsPage from "@/app/(authenticated)/goals/page";
import { GoalCard } from "@/components/goals/goal-card";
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
    });
  });
});
