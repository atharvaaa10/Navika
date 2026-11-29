/**
 * Typed API client for Phase 11 Alerts, Notifications, and Delivery Channels.
 */

import { apiClient } from "./api";
import {
  AlertChannelItem,
  AlertChannelItemSchema,
  AlertChannelsListResponse,
  AlertChannelsListResponseSchema,
  AlertRuleItem,
  AlertRuleItemSchema,
  AlertRulesListResponse,
  AlertRulesListResponseSchema,
  AlertsStatusResponse,
  AlertsStatusResponseSchema,
  CreateAlertChannelResponse,
  CreateAlertChannelResponseSchema,
  DeleteAlertChannelResponseSchema,
  DeleteAlertRuleResponseSchema,
  DeleteNotificationResponseSchema,
  EvaluateAlertsResponse,
  EvaluateAlertsResponseSchema,
  MarkAllReadResponseSchema,
  NotificationItem,
  NotificationItemSchema,
  NotificationsListResponse,
  NotificationsListResponseSchema,
  RotateSecretResponse,
  RotateSecretResponseSchema,
  TestChannelResponse,
  TestChannelResponseSchema,
  UnreadCountResponse,
  UnreadCountResponseSchema,
  validateContract,
} from "./schemas/contract";

export interface CreateAlertRulePayload {
  rule_type: "DRIFT_ABOVE" | "SIP_DELAYED" | "GOAL_OFF_TRACK";
  portfolio_id?: string | null;
  goal_id?: string | null;
  threshold_pct?: string | null;
  enabled?: boolean;
}

export const alertsApi = {
  // Rules
  listRules: async (): Promise<AlertRulesListResponse> => {
    const raw = await apiClient<unknown>("/api/v1/alerts/rules");
    return validateContract(AlertRulesListResponseSchema, raw, "GET /alerts/rules");
  },
  createRule: async (payload: CreateAlertRulePayload): Promise<AlertRuleItem> => {
    const raw = await apiClient<unknown>("/api/v1/alerts/rules", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    return validateContract(AlertRuleItemSchema, raw, "POST /alerts/rules");
  },
  updateRule: async (
    ruleId: string,
    payload: { enabled?: boolean; threshold_pct?: string },
  ): Promise<AlertRuleItem> => {
    const raw = await apiClient<unknown>(`/api/v1/alerts/rules/${ruleId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    });
    return validateContract(AlertRuleItemSchema, raw, `PATCH /alerts/rules/${ruleId}`);
  },
  deleteRule: async (ruleId: string) => {
    const raw = await apiClient<unknown>(`/api/v1/alerts/rules/${ruleId}`, {
      method: "DELETE",
    });
    return validateContract(DeleteAlertRuleResponseSchema, raw, `DELETE /alerts/rules/${ruleId}`);
  },

  // Notifications
  listNotifications: async (
    params: { limit?: number; offset?: number; unread_only?: boolean } = {},
  ): Promise<NotificationsListResponse> => {
    const qs = new URLSearchParams();
    if (params.limit !== undefined) qs.set("limit", String(params.limit));
    if (params.offset !== undefined) qs.set("offset", String(params.offset));
    if (params.unread_only !== undefined) qs.set("unread_only", String(params.unread_only));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    const raw = await apiClient<unknown>(`/api/v1/alerts/notifications${suffix}`);
    return validateContract(
      NotificationsListResponseSchema,
      raw,
      "GET /alerts/notifications",
    );
  },
  getUnreadCount: async (): Promise<UnreadCountResponse> => {
    const raw = await apiClient<unknown>("/api/v1/alerts/notifications/unread-count");
    return validateContract(
      UnreadCountResponseSchema,
      raw,
      "GET /alerts/notifications/unread-count",
    );
  },
  markRead: async (notificationId: string): Promise<NotificationItem> => {
    const raw = await apiClient<unknown>(`/api/v1/alerts/notifications/${notificationId}/read`, {
      method: "POST",
    });
    return validateContract(
      NotificationItemSchema,
      raw,
      `POST /alerts/notifications/${notificationId}/read`,
    );
  },
  markAllRead: async () => {
    const raw = await apiClient<unknown>("/api/v1/alerts/notifications/read-all", {
      method: "POST",
    });
    return validateContract(MarkAllReadResponseSchema, raw, "POST /alerts/notifications/read-all");
  },
  deleteNotification: async (notificationId: string) => {
    const raw = await apiClient<unknown>(`/api/v1/alerts/notifications/${notificationId}`, {
      method: "DELETE",
    });
    return validateContract(
      DeleteNotificationResponseSchema,
      raw,
      `DELETE /alerts/notifications/${notificationId}`,
    );
  },

  // Channels
  listChannels: async (): Promise<AlertChannelsListResponse> => {
    const raw = await apiClient<unknown>("/api/v1/alerts/channels");
    return validateContract(AlertChannelsListResponseSchema, raw, "GET /alerts/channels");
  },
  createChannel: async (payload: {
    kind: "webhook" | "email";
    url?: string;
    enabled?: boolean;
  }): Promise<CreateAlertChannelResponse> => {
    const raw = await apiClient<unknown>("/api/v1/alerts/channels", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    return validateContract(CreateAlertChannelResponseSchema, raw, "POST /alerts/channels");
  },
  updateChannel: async (channelId: string, enabled: boolean): Promise<AlertChannelItem> => {
    const raw = await apiClient<unknown>(`/api/v1/alerts/channels/${channelId}`, {
      method: "PATCH",
      body: JSON.stringify({ enabled }),
    });
    return validateContract(AlertChannelItemSchema, raw, `PATCH /alerts/channels/${channelId}`);
  },
  deleteChannel: async (channelId: string) => {
    const raw = await apiClient<unknown>(`/api/v1/alerts/channels/${channelId}`, {
      method: "DELETE",
    });
    return validateContract(
      DeleteAlertChannelResponseSchema,
      raw,
      `DELETE /alerts/channels/${channelId}`,
    );
  },
  rotateSecret: async (channelId: string): Promise<RotateSecretResponse> => {
    const raw = await apiClient<unknown>(`/api/v1/alerts/channels/${channelId}/rotate-secret`, {
      method: "POST",
    });
    return validateContract(
      RotateSecretResponseSchema,
      raw,
      `POST /alerts/channels/${channelId}/rotate-secret`,
    );
  },
  testChannel: async (channelId: string): Promise<TestChannelResponse> => {
    const raw = await apiClient<unknown>(`/api/v1/alerts/channels/${channelId}/test`, {
      method: "POST",
    });
    return validateContract(TestChannelResponseSchema, raw, `POST /alerts/channels/${channelId}/test`);
  },

  // Status & Evaluation
  getStatus: async (): Promise<AlertsStatusResponse> => {
    const raw = await apiClient<unknown>("/api/v1/alerts/status");
    return validateContract(AlertsStatusResponseSchema, raw, "GET /alerts/status");
  },
  evaluateNow: async (): Promise<EvaluateAlertsResponse> => {
    const raw = await apiClient<unknown>("/api/v1/alerts/evaluate", { method: "POST" });
    return validateContract(EvaluateAlertsResponseSchema, raw, "POST /alerts/evaluate");
  },
};
