/**
 * Typed API client functions for 4-factor risk score evaluation.
 */

import { apiClient } from "./api";
import {
  RiskResponse,
  RiskResponseSchema,
  RiskSummaryResponse,
  RiskSummaryResponseSchema,
  validateContract,
} from "./schemas/contract";

export async function getPortfolioRisk(portfolioId: string): Promise<RiskResponse> {
  const raw = await apiClient<unknown>(`/api/v1/portfolios/${portfolioId}/risk`, {
    method: "GET",
  });
  return validateContract(RiskResponseSchema, raw, "GET /portfolios/{id}/risk");
}

export async function getRiskSummary(): Promise<RiskSummaryResponse> {
  const raw = await apiClient<unknown>("/api/v1/risk/summary", {
    method: "GET",
  });
  return validateContract(RiskSummaryResponseSchema, raw, "GET /risk/summary");
}
