/**
 * Typed API client functions for Phase 10 Insights (SIP Health, Benchmark, Cost Drag)
 * and Monte Carlo Goal Probability.
 */

import { apiClient } from "./api";
import {
  BenchmarkComparisonResponse,
  BenchmarkComparisonResponseSchema,
  DeleteFundCostResponse,
  DeleteFundCostResponseSchema,
  FundOverlapResponseSchema,
  FundCostItem,
  FundCostItemSchema,
  FundCostListResponse,
  FundCostListResponseSchema,
  GoalProbabilityResponse,
  GoalProbabilityResponseSchema,
  PortfolioCostDragResponse,
  PortfolioCostDragResponseSchema,
  SipHealthResponse,
  SipHealthResponseSchema,
  validateContract,
} from "./schemas/contract";

export interface SipHealthParams {
  stop_after_months?: number;
  horizon_months?: number;
  annual_return_pct?: string;
}

export async function getPortfolioFundOverlap(portfolioId: string) {
  const raw = await apiClient<unknown>(`/api/v1/portfolios/${encodeURIComponent(portfolioId)}/fund-overlap`);
  return validateContract(FundOverlapResponseSchema, raw, "GET /portfolios/{id}/fund-overlap");
}

export interface CostDragParams {
  years?: number;
  gross_return_pct?: string;
}

export interface GoalProbabilityRequestPayload {
  paths?: number;
  seed?: number;
  assumptions?: {
    annual_return_pct: string;
    annual_vol_pct: string;
  };
  mix?: {
    equity_pct: string;
  };
}

export interface GoalProbabilityPreviewPayload extends GoalProbabilityRequestPayload {
  target_amount: string;
  target_date: string;
  manual_current_value?: string;
  manual_monthly_sip?: string;
  portfolio_ids?: string[];
  sip_ids?: string[];
}

export async function getPortfolioSipHealth(
  portfolioId: string,
  params: SipHealthParams = {},
): Promise<SipHealthResponse> {
  const qs = new URLSearchParams();
  if (params.stop_after_months !== undefined) {
    qs.set("stop_after_months", String(params.stop_after_months));
  }
  if (params.horizon_months !== undefined) {
    qs.set("horizon_months", String(params.horizon_months));
  }
  if (params.annual_return_pct !== undefined) {
    qs.set("annual_return_pct", params.annual_return_pct);
  }
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  const raw = await apiClient<unknown>(`/api/v1/portfolios/${portfolioId}/sip-health${suffix}`, {
    method: "GET",
  });
  return validateContract(SipHealthResponseSchema, raw, "GET /portfolios/{id}/sip-health");
}

export async function getPortfolioBenchmark(
  portfolioId: string,
  schemeCode: number,
): Promise<BenchmarkComparisonResponse> {
  const raw = await apiClient<unknown>(
    `/api/v1/portfolios/${portfolioId}/benchmark?scheme_code=${schemeCode}`,
    { method: "GET" },
  );
  return validateContract(
    BenchmarkComparisonResponseSchema,
    raw,
    "GET /portfolios/{id}/benchmark",
  );
}

export async function listFundCosts(): Promise<FundCostListResponse> {
  const raw = await apiClient<unknown>("/api/v1/fund-costs", { method: "GET" });
  return validateContract(FundCostListResponseSchema, raw, "GET /fund-costs");
}

export async function upsertFundCost(
  schemeCode: number,
  expenseRatioPct: string,
): Promise<FundCostItem> {
  const raw = await apiClient<unknown>(`/api/v1/fund-costs/${schemeCode}`, {
    method: "PUT",
    body: JSON.stringify({ expense_ratio_pct: expenseRatioPct }),
  });
  return validateContract(FundCostItemSchema, raw, `PUT /fund-costs/${schemeCode}`);
}

export async function deleteFundCost(schemeCode: number): Promise<DeleteFundCostResponse> {
  const raw = await apiClient<unknown>(`/api/v1/fund-costs/${schemeCode}`, {
    method: "DELETE",
  });
  return validateContract(DeleteFundCostResponseSchema, raw, `DELETE /fund-costs/${schemeCode}`);
}

export async function getPortfolioCostDrag(
  portfolioId: string,
  params: CostDragParams = {},
): Promise<PortfolioCostDragResponse> {
  const qs = new URLSearchParams();
  if (params.years !== undefined) {
    qs.set("years", String(params.years));
  }
  if (params.gross_return_pct !== undefined) {
    qs.set("gross_return_pct", params.gross_return_pct);
  }
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  const raw = await apiClient<unknown>(`/api/v1/portfolios/${portfolioId}/cost-drag${suffix}`, {
    method: "GET",
  });
  return validateContract(PortfolioCostDragResponseSchema, raw, "GET /portfolios/{id}/cost-drag");
}

export async function calculateGoalProbability(
  goalId: string,
  payload: GoalProbabilityRequestPayload = {},
): Promise<GoalProbabilityResponse> {
  const raw = await apiClient<unknown>(`/api/v1/goals/${goalId}/probability`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return validateContract(GoalProbabilityResponseSchema, raw, `POST /goals/${goalId}/probability`);
}

export async function previewGoalProbability(
  payload: GoalProbabilityPreviewPayload,
): Promise<GoalProbabilityResponse> {
  const raw = await apiClient<unknown>("/api/v1/goals/probability-preview", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return validateContract(
    GoalProbabilityResponseSchema,
    raw,
    "POST /goals/probability-preview",
  );
}
