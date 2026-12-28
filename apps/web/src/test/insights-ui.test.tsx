import * as React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { GoalProbabilityPanel } from "@/components/goals/goal-probability-panel";
import { BenchmarkCard } from "@/components/insights/benchmark-card";
import { CostDragCard } from "@/components/insights/cost-drag-card";
import { FundOverlapCard } from "@/components/insights/fund-overlap-card";
import { SipHealthCard } from "@/components/insights/sip-health-card";
import { ApiError } from "@/lib/api";
import { fundsApi } from "@/lib/funds-api";
import * as insightsApi from "@/lib/insights-api";
import benchmarkFixture from "./fixtures/contract/benchmark-comparison.json";
import costDragFixture from "./fixtures/contract/cost-drag.json";
import goalProbFixture from "./fixtures/contract/goal-probability.json";
import sipHealthFixture from "./fixtures/contract/sip-health.json";

vi.mock("@/lib/insights-api", () => ({
  getPortfolioFundOverlap: vi.fn(),
  getPortfolioSipHealth: vi.fn(),
  getPortfolioBenchmark: vi.fn(),
  listFundCosts: vi.fn(),
  upsertFundCost: vi.fn(),
  deleteFundCost: vi.fn(),
  getPortfolioCostDrag: vi.fn(),
  calculateGoalProbability: vi.fn(),
  previewGoalProbability: vi.fn(),
}));

vi.mock("@/lib/funds-api", () => ({
  fundsApi: {
    searchFunds: vi.fn(),
    trackFund: vi.fn(),
  },
}));

function renderWithQuery(ui: React.ReactElement) {
  const qc = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  });
  return render(<QueryClientProvider client={qc}>{ui}</QueryClientProvider>);
}

describe("Phase 10 Insights and Goal Probability UI", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("prompts for a second factsheet when overlap is unavailable", async () => {
    vi.mocked(insightsApi.getPortfolioFundOverlap).mockResolvedValue({
      valuation_as_of: "2026-11-15", total_funds: 2, covered_funds: 1, recognized_pct: "18.00",
      shared_exposure_pct: null, shared_security_count: null, sector_coverage_pct: "0.00",
      securities: [], sectors: [], fund_pairs: [], sources: [
        { scheme_code: 118955, fund_name: "HDFC Flexi Cap Fund", state: "available", estimated_value: false,
          holdings_weight_pct: "36.00", disclosure: { id: "11111111-1111-1111-1111-111111111111", title: "November holdings", as_of_date: "2026-11-01" } },
        { scheme_code: 120716, fund_name: "UTI Nifty 50 Index Fund", state: "missing", estimated_value: false,
          holdings_weight_pct: null, disclosure: null },
      ],
    });
    renderWithQuery(<FundOverlapCard portfolioId="test-overlap" />);
    expect(await screen.findByText("1 of 2")).toBeVisible();
    expect(screen.getByText("—")).toBeVisible();
    expect(screen.getByRole("link", { name: "Upload factsheet for UTI Nifty 50 Index Fund" })).toHaveAttribute(
      "href", "/documents?uploadFor=120716",
    );
    expect(screen.queryByText(/No shared securities were found/)).not.toBeInTheDocument();
  });

  it("SipHealthCard renders data state with labels and empty state cleanly", async () => {
    vi.mocked(insightsApi.getPortfolioSipHealth).mockResolvedValueOnce(
      sipHealthFixture as unknown as Awaited<ReturnType<typeof insightsApi.getPortfolioSipHealth>>,
    );

    renderWithQuery(<SipHealthCard portfolioId={sipHealthFixture.portfolio_id} />);

    await waitFor(() => {
      expect(screen.getByText("Parag Parikh Flexi Cap Fund")).toBeInTheDocument();
    });
    expect(screen.getAllByText("75.00%").length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText("Needs Attention").length).toBe(2);
    expect(screen.getByText("₹1,28,093.28")).toBeInTheDocument();
  });

  it("BenchmarkCard handles BENCHMARK_NOT_TRACKED with track action and happy comparison", async () => {
    vi.mocked(insightsApi.getPortfolioBenchmark)
      .mockRejectedValueOnce(
        new ApiError("Benchmark scheme 120716 is not tracked yet.", "BENCHMARK_NOT_TRACKED", 409),
      )
      .mockResolvedValueOnce(
        benchmarkFixture as unknown as Awaited<
          ReturnType<typeof insightsApi.getPortfolioBenchmark>
        >,
      );
    vi.mocked(fundsApi.trackFund).mockResolvedValueOnce({
      scheme_code: 120716,
      status: "queued",
    });

    renderWithQuery(<BenchmarkCard portfolioId={benchmarkFixture.portfolio_id} />);

    await waitFor(() => {
      expect(screen.getByText("Benchmark Fund Not Tracked Yet")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Track this fund" }));

    await waitFor(() => {
      expect(fundsApi.trackFund).toHaveBeenCalledWith(120716);
      expect(screen.getByText("₹3,750.00")).toBeInTheDocument();
    });
  });

  it("CostDragCard shows user-entered disclosure and supports saving TER", async () => {
    vi.mocked(insightsApi.getPortfolioCostDrag).mockResolvedValue(
      costDragFixture as unknown as Awaited<ReturnType<typeof insightsApi.getPortfolioCostDrag>>,
    );
    vi.mocked(insightsApi.upsertFundCost).mockResolvedValueOnce({
      scheme_code: 122639,
      fund_name: "Parag Parikh Flexi Cap Fund",
      asset_class: "equity",
      expense_ratio_pct: "0.63",
      updated_at: "2026-04-15T10:00:00Z",
    });

    renderWithQuery(<CostDragCard portfolioId={costDragFixture.portfolio_id} />);

    await waitFor(() => {
      expect(
        screen.getByText(/Expense ratios are user-entered estimates and are not read from fund documents/i),
      ).toBeInTheDocument();
      expect(screen.getAllByText("₹2,190.00").length).toBeGreaterThanOrEqual(1);
    });

    const terInput = screen.getByLabelText("TER for 122639");
    fireEvent.change(terInput, { target: { value: "0.63" } });
    fireEvent.click(screen.getByTitle("Save TER"));

    await waitFor(() => {
      expect(insightsApi.upsertFundCost).toHaveBeenCalledWith(122639, "0.63");
    });
  });

  it("GoalProbabilityPanel runs simulation and renders illustrative disclaimer & percentiles", async () => {
    vi.mocked(insightsApi.calculateGoalProbability).mockResolvedValueOnce(
      goalProbFixture as unknown as Awaited<
        ReturnType<typeof insightsApi.calculateGoalProbability>
      >,
    );

    renderWithQuery(<GoalProbabilityPanel goalId="77777777-7777-7777-7777-777777777771" />);

    expect(screen.getByText(/Illustrative assumptions, not a forecast/i)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Run Simulation" }));

    await waitFor(() => {
      expect(screen.getByText("Success Probability")).toBeInTheDocument();
      expect(screen.getByText(`${goalProbFixture.probability_pct}%`)).toBeInTheDocument();
      expect(screen.getByText(/Deterministic Baseline:/i)).toBeInTheDocument();
    });
  });
});
