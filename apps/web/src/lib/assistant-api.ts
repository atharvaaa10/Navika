/**
 * Typed API client for AI Assistant endpoints and Server-Sent Events streaming.
 */

import { ApiError, apiClient, getBaseApiUrl } from "./api";
import { getAccessToken } from "./auth-token";
import {
  AssistantStatusResponse,
  AssistantStatusResponseSchema,
  ConversationDetailResponse,
  ConversationDetailResponseSchema,
  ConversationListResponse,
  ConversationListResponseSchema,
  ConversationSummary,
  ConversationSummarySchema,
  GoalDraftResponse,
  GoalDraftResponseSchema,
  SSEResult,
  SSEResultSchema,
  UsageSummaryResponse,
  UsageSummaryResponseSchema,
  validateContract,
} from "./schemas/contract";

export function getNowIso(): string {
  return new Date().toISOString();
}

export function generateTempId(prefix: string): string {
  return `${prefix}-${Date.now()}`;
}

export function getDefaultTargetDate(): string {
  const d = new Date();
  d.setFullYear(d.getFullYear() + 1);
  return d.toISOString().split("T")[0] || "";
}

export async function getAssistantStatus(): Promise<AssistantStatusResponse> {
  const raw = await apiClient<unknown>("/api/v1/assistant/status", {
    method: "GET",
  });
  return validateContract(AssistantStatusResponseSchema, raw, "GET /assistant/status");
}

export async function listConversations(
  limit = 20,
  offset = 0,
): Promise<ConversationListResponse> {
  const raw = await apiClient<unknown>(
    `/api/v1/assistant/conversations?limit=${limit}&offset=${offset}`,
    {
      method: "GET",
    },
  );
  return validateContract(ConversationListResponseSchema, raw, "GET /assistant/conversations");
}

export async function getConversation(
  conversationId: string,
): Promise<ConversationDetailResponse> {
  const raw = await apiClient<unknown>(`/api/v1/assistant/conversations/${conversationId}`, {
    method: "GET",
  });
  return validateContract(
    ConversationDetailResponseSchema,
    raw,
    `GET /assistant/conversations/${conversationId}`,
  );
}

export async function createConversation(title?: string): Promise<ConversationSummary> {
  const raw = await apiClient<unknown>("/api/v1/assistant/conversations", {
    method: "POST",
    body: JSON.stringify({ title: title || "New conversation" }),
  });
  return validateContract(ConversationSummarySchema, raw, "POST /assistant/conversations");
}

export async function deleteConversation(conversationId: string): Promise<void> {
  await apiClient<unknown>(`/api/v1/assistant/conversations/${conversationId}`, {
    method: "DELETE",
  });
}

export async function deleteAllConversations(): Promise<number> {
  const res = await apiClient<{ deleted_count: number }>("/api/v1/assistant/conversations", {
    method: "DELETE",
  });
  return res.deleted_count || 0;
}

export async function getAssistantUsage(): Promise<UsageSummaryResponse> {
  const raw = await apiClient<unknown>("/api/v1/assistant/usage", {
    method: "GET",
  });
  return validateContract(UsageSummaryResponseSchema, raw, "GET /assistant/usage");
}

export async function parseGoalDescription(text: string): Promise<GoalDraftResponse> {
  const raw = await apiClient<unknown>("/api/v1/assistant/parse-goal", {
    method: "POST",
    body: JSON.stringify({ text }),
  });
  return validateContract(GoalDraftResponseSchema, raw, "POST /assistant/parse-goal");
}

/**
 * Parses a single raw SSE event block string into a typed SSEResult, or null if comment/heartbeat.
 */
export function parseSSEBlock(block: string): SSEResult | null {
  const trimmed = block.trim();
  if (!trimmed || trimmed.startsWith(":")) {
    return null;
  }

  const lines = trimmed.split("\n");
  let eventType = "message";
  let dataStr = "";

  for (const line of lines) {
    if (line.startsWith("event:")) {
      eventType = line.slice(6).trim();
    } else if (line.startsWith("data:")) {
      dataStr = line.slice(5).trim();
    }
  }

  if (!dataStr) {
    return null;
  }

  const parsedData = JSON.parse(dataStr);
  return validateContract(
    SSEResultSchema,
    { event: eventType, data: parsedData },
    `SSE event ${eventType}`,
  );
}

/**
 * Connects to the assistant streaming endpoint and yields parsed typed SSE events.
 */
export async function streamMessage(
  conversationId: string,
  content: string,
  onEvent: (event: SSEResult) => void,
  signal?: AbortSignal,
): Promise<void> {
  const token = getAccessToken();
  const url = `${getBaseApiUrl()}/api/v1/assistant/conversations/${conversationId}/messages`;

  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    Accept: "text/event-stream",
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }

  const response = await fetch(url, {
    method: "POST",
    headers,
    body: JSON.stringify({ content }),
    signal,
    credentials: "include",
  });

  if (!response.ok) {
    let errCode = "STREAM_ERROR";
    let errMsg = `Request failed with status ${response.status}`;
    try {
      const errJson = await response.json();
      if (errJson?.error) {
        errCode = errJson.error.code || errCode;
        errMsg = errJson.error.message || errMsg;
      }
    } catch {
      // ignore JSON parse error on non-JSON response
    }
    throw new ApiError(errMsg, errCode, response.status);
  }

  const reader = response.body?.getReader();
  if (!reader) {
    throw new ApiError("Response body is not readable", "STREAM_ERROR", 500);
  }

  const decoder = new TextDecoder();
  let buffer = "";

  try {
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const blocks = buffer.split("\n\n");
      buffer = blocks.pop() || "";

      for (const block of blocks) {
        try {
          const event = parseSSEBlock(block);
          if (event) {
            onEvent(event);
          }
        } catch (e) {
          console.warn("Failed to process SSE block:", block, e);
        }
      }
    }
  } finally {
    reader.releaseLock();
  }
}
