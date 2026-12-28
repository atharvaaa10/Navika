/**
 * Typed API client functions for financial goals and projections.
 */

import { apiClient } from "./api";
import {
  GoalResponse,
  GoalResponseSchema,
  GoalsListResponseSchema,
  GoalScenarioResponseSchema,
  validateContract,
} from "./schemas/contract";

export interface GoalPayload {
  name: string;
  target_amount: string | number;
  target_date: string;
  manual_current_value?: string | number;
  manual_monthly_sip?: string | number;
  portfolio_ids?: string[];
  sip_ids?: string[];
}

export interface GoalScenarioPayload {
  annual_return_pct: string;
  inflation_pct: string;
  annual_sip_step_up_pct: string;
  lump_sum: string;
  alternate_target_date?: string;
}

export async function compareGoalScenarios(goalId: string, payload: GoalScenarioPayload) {
  const raw = await apiClient<unknown>(`/api/v1/goals/${encodeURIComponent(goalId)}/scenarios`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return validateContract(GoalScenarioResponseSchema, raw, "POST /goals/{id}/scenarios");
}

export async function listGoals(): Promise<GoalResponse[]> {
  const raw = await apiClient<unknown>("/api/v1/goals", {
    method: "GET",
  });
  return validateContract(GoalsListResponseSchema, raw, "GET /goals");
}

export async function createGoal(payload: GoalPayload): Promise<GoalResponse> {
  const raw = await apiClient<unknown>("/api/v1/goals", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return validateContract(GoalResponseSchema, raw, "POST /goals");
}

export async function previewGoal(payload: GoalPayload): Promise<GoalResponse> {
  const raw = await apiClient<unknown>("/api/v1/goals/preview", {
    method: "POST",
    body: JSON.stringify(payload),
  });
  return validateContract(GoalResponseSchema, raw, "POST /goals/preview");
}

export async function getGoal(goalId: string): Promise<GoalResponse> {
  const raw = await apiClient<unknown>(`/api/v1/goals/${goalId}`, {
    method: "GET",
  });
  return validateContract(GoalResponseSchema, raw, "GET /goals/{id}");
}

export async function updateGoal(
  goalId: string,
  payload: Partial<GoalPayload>,
): Promise<GoalResponse> {
  const raw = await apiClient<unknown>(`/api/v1/goals/${goalId}`, {
    method: "PATCH",
    body: JSON.stringify(payload),
  });
  return validateContract(GoalResponseSchema, raw, "PATCH /goals/{id}");
}

export async function deleteGoal(goalId: string): Promise<{ deleted: boolean }> {
  return await apiClient<{ deleted: boolean }>(`/api/v1/goals/${goalId}`, {
    method: "DELETE",
  });
}
