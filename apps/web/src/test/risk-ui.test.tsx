import * as React from "react";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";

import RiskPage from "@/app/(authenticated)/risk/page";
import { RiskGauge } from "@/components/risk/risk-gauge";
import { FactorCard } from "@/components/risk/factor-card";
import * as riskApi from "@/lib/risk-api";
import * as portfoliosApi from "@/lib/portfolios-api";
import riskResponseFixture from "./fixtures/contract/risk-response.json";
import riskSummaryFixture from "./fixtures/contract/risk-summary.json";

vi.mock("@/components/auth/auth-gate", () => ({
  AuthGate: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));

vi.mock("@/lib/risk-api", () => ({
  getPortfolioRisk: vi.fn(),
  getRiskSummary: vi.fn(),
}));

vi.mock("@/lib/portfolios-api", () => ({
  listPortfolios: vi.fn(),
}));

describe("Risk UI Components", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  describe("RiskGauge", () => {
    it("renders score and text badge without relying on color alone", () => {
      render(<RiskGauge score={74} label="Aggressive" />);
      expect(screen.getAllByText("74").length).toBeGreaterThanOrEqual(1);
      expect(screen.getByText("Aggressive")).toBeInTheDocument();
      expect(screen.getByText("0 (Conservative)")).toBeInTheDocument();
      expect(screen.getByText("100 (Aggressive)")).toBeInTheDocument();
    });

    it("renders not evaluated state when score is null", () => {
      render(<RiskGauge score={null} label={null} />);
      expect(screen.getByText(/Risk score unavailable/)).toBeInTheDocument();
    });
  });

  describe("FactorCard", () => {
    it("renders factor score, max, and explanation", () => {
      render(
        <FactorCard
          factor={{
            key: "equity",
            score: "24.00",
            max: 40,
            detail: { share_pct: "60.00" },
            explanation: "Effective equity exposure of 60.00% contributes 24.00 points.",
          }}
        />
      );
      expect(screen.getByText("Equity Allocation Factor")).toBeInTheDocument();
      expect(screen.getByText("24.00")).toBeInTheDocument();
      expect(
        screen.getByText("Effective equity exposure of 60.00% contributes 24.00 points.")
      ).toBeInTheDocument();
    });
  });

  describe("RiskPage", () => {
    it("renders overall risk summary and factors", async () => {
      vi.mocked(riskApi.getRiskSummary).mockResolvedValueOnce(riskSummaryFixture);
      vi.mocked(portfoliosApi.listPortfolios).mockResolvedValueOnce([]);

      render(<RiskPage />);

      await waitFor(() => {
        expect(screen.getByText("Portfolio Risk Scoring")).toBeInTheDocument();
      });

      // Factor breakdown titles
      expect(screen.getByText("Equity Allocation Factor")).toBeInTheDocument();
      expect(screen.getByText("Small-Cap Concentration Factor")).toBeInTheDocument();
      expect(screen.getByText("Single Fund Concentration")).toBeInTheDocument();
      expect(screen.getByText("Category Volatility Factor")).toBeInTheDocument();
    });
  });
});
