/**
 * Typed API client functions for portfolio rebalance recommendations and run history.
 */

import { apiClient } from "./api";
import {
  RebalanceResponse,
  RebalanceResponseSchema,
  RebalanceRunDetailResponse,
  RebalanceRunDetailResponseSchema,
  RebalanceRunSummary,
  RebalanceRunSummarySchema,
  RebalanceRunsListResponse,
  RebalanceRunsListResponseSchema,
  validateContract,
} from "./schemas/contract";

export async function getPortfolioRebalance(
  portfolioId: string,
): Promise<RebalanceResponse> {
  const raw = await apiClient<unknown>(
    `/api/v1/portfolios/${portfolioId}/rebalance`,
    { method: "GET" },
  );
  return validateContract(
    RebalanceResponseSchema,
    raw,
    "GET /portfolios/{id}/rebalance",
  );
}

export async function savePortfolioRebalanceRun(
  portfolioId: string,
): Promise<RebalanceRunSummary> {
  const raw = await apiClient<unknown>(
    `/api/v1/portfolios/${portfolioId}/rebalance-runs`,
    { method: "POST" },
  );
  return validateContract(
    RebalanceRunSummarySchema,
    raw,
    "POST /portfolios/{id}/rebalance-runs",
  );
}

export async function listPortfolioRebalanceRuns(
  portfolioId: string,
  limit = 20,
  offset = 0,
): Promise<RebalanceRunsListResponse> {
  const raw = await apiClient<unknown>(
    `/api/v1/portfolios/${portfolioId}/rebalance-runs?limit=${limit}&offset=${offset}`,
    { method: "GET" },
  );
  return validateContract(
    RebalanceRunsListResponseSchema,
    raw,
    "GET /portfolios/{id}/rebalance-runs",
  );
}

export async function getPortfolioRebalanceRun(
  portfolioId: string,
  runId: string,
): Promise<RebalanceRunDetailResponse> {
  const raw = await apiClient<unknown>(
    `/api/v1/portfolios/${portfolioId}/rebalance-runs/${runId}`,
    { method: "GET" },
  );
  return validateContract(
    RebalanceRunDetailResponseSchema,
    raw,
    "GET /portfolios/{id}/rebalance-runs/{runId}",
  );
}

export async function deletePortfolioRebalanceRun(
  portfolioId: string,
  runId: string,
): Promise<{ deleted: boolean }> {
  return await apiClient<{ deleted: boolean }>(
    `/api/v1/portfolios/${portfolioId}/rebalance-runs/${runId}`,
    { method: "DELETE" },
  );
}
