import * as React from "react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";

import { RebalanceSection } from "@/components/rebalance/rebalance-section";
import * as rebalanceApi from "@/lib/rebalance-api";
import rebalancePlanFixture from "./fixtures/contract/rebalance-response.json";
import rebalanceRunsFixture from "./fixtures/contract/rebalance-runs-list.json";

vi.mock("@/lib/rebalance-api", () => ({
  getPortfolioRebalance: vi.fn(),
  listPortfolioRebalanceRuns: vi.fn(),
  savePortfolioRebalanceRun: vi.fn(),
  deletePortfolioRebalanceRun: vi.fn(),
}));

describe("Rebalance UI Components", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("renders empty state when reason is NO_TARGETS", async () => {
    vi.mocked(rebalanceApi.getPortfolioRebalance).mockResolvedValueOnce({
      portfolio_id: "port-123",
      total_value: "0.00",
      drift_score: null,
      reason: "NO_TARGETS",
      thresholds: { min_amount: "500.00", min_class_drift_pct: "1.00" },
      rows: [],
      suggestions: [],
      flags: { fallback_positions: 0, stale_positions: 0 },
      methodology_version: 1,
      disclaimer: "Disclaimer text",
      as_of: null,
    });
    vi.mocked(rebalanceApi.listPortfolioRebalanceRuns).mockResolvedValueOnce({
      items: [],
      has_more: false,
    });

    render(<RebalanceSection portfolioId="port-123" />);

    await waitFor(() => {
      expect(screen.getByText("No Target Allocations Set")).toBeInTheDocument();
    });
  });

  it("renders empty state when reason is NO_HOLDINGS", async () => {
    vi.mocked(rebalanceApi.getPortfolioRebalance).mockResolvedValueOnce({
      portfolio_id: "port-123",
      total_value: "0.00",
      drift_score: null,
      reason: "NO_HOLDINGS",
      thresholds: { min_amount: "500.00", min_class_drift_pct: "1.00" },
      rows: [],
      suggestions: [],
      flags: { fallback_positions: 0, stale_positions: 0 },
      methodology_version: 1,
      disclaimer: "Disclaimer text",
      as_of: null,
    });
    vi.mocked(rebalanceApi.listPortfolioRebalanceRuns).mockResolvedValueOnce({
      items: [],
      has_more: false,
    });

    render(<RebalanceSection portfolioId="port-123" />);

    await waitFor(() => {
      expect(screen.getByText("No Open Holdings")).toBeInTheDocument();
    });
  });

  it("renders rebalance table, suggestions, and drift score when plan is available", async () => {
    vi.mocked(rebalanceApi.getPortfolioRebalance).mockResolvedValueOnce(
      rebalancePlanFixture as any
    );
    vi.mocked(rebalanceApi.listPortfolioRebalanceRuns).mockResolvedValueOnce(rebalanceRunsFixture);

    render(<RebalanceSection portfolioId="port-123" />);

    await waitFor(() => {
      expect(screen.getByText("Actionable Suggestions")).toBeInTheDocument();
    });

    // Verify drift score badge
    expect(screen.getByText(/Drift Score:/)).toBeInTheDocument();

    // Verify save button exists
    expect(screen.getByRole("button", { name: /Save this run/i })).toBeInTheDocument();

    // Verify history section shows saved runs
    expect(screen.getByText("Saved Run History")).toBeInTheDocument();
  });
});
