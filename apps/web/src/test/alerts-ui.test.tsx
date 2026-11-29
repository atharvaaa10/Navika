import * as React from "react";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ChannelsTab } from "@/components/alerts/channels-tab";
import { NotificationBell } from "@/components/alerts/notification-bell";
import { RulesTab } from "@/components/alerts/rules-tab";
import { alertsApi } from "@/lib/alerts-api";
import { portfoliosApi } from "@/lib/portfolios-api";
import * as goalsApi from "@/lib/goals-api";

vi.mock("next/link", () => ({
  default: ({ children, href, ...props }: React.AnchorHTMLAttributes<HTMLAnchorElement> & { href: string }) => (
    <a href={href} {...props}>
      {children}
    </a>
  ),
}));

describe("Phase 11 Alerts UI Components", () => {
  let activeClients: QueryClient[] = [];

  function makeClient() {
    const client = new QueryClient({
      defaultOptions: {
        queries: { retry: false, refetchOnWindowFocus: false },
      },
    });
    activeClients.push(client);
    return client;
  }

  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    activeClients.forEach((c) => c.clear());
    activeClients = [];
    vi.useRealTimers();
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      get: () => "visible",
    });
  });

  it("NotificationBell polls every 60s when visible and pauses when tab is hidden", async () => {
    vi.useFakeTimers();
    let visState: DocumentVisibilityState = "visible";
    Object.defineProperty(document, "visibilityState", {
      configurable: true,
      get: () => visState,
    });

    const unreadSpy = vi
      .spyOn(alertsApi, "getUnreadCount")
      .mockResolvedValue({ unread_count: 2 });
    const listSpy = vi.spyOn(alertsApi, "listNotifications").mockResolvedValue({
      items: [
        {
          id: "00000000-0000-0000-0000-000000000001",
          event_id: null,
          title: "Drift Threshold Exceeded",
          body: "Retirement drift is 7.50%",
          severity: "warning",
          read_at: null,
          created_at: "2026-11-01T07:15:00Z",
        },
      ],
      has_more: false,
    });

    const qc = makeClient();
    render(
      <QueryClientProvider client={qc}>
        <NotificationBell />
      </QueryClientProvider>,
    );

    await act(async () => {
      await vi.advanceTimersByTimeAsync(10);
    });
    expect(unreadSpy).toHaveBeenCalledTimes(1);
    expect(screen.getByTestId("notification-bell-count").textContent).toBe("2");

    // 60s poll while visible triggers second fetch
    await act(async () => {
      await vi.advanceTimersByTimeAsync(60_100);
    });
    expect(unreadSpy).toHaveBeenCalledTimes(2);

    // Hide tab -> 60s advances do not poll while hidden
    visState = "hidden";
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
      await vi.advanceTimersByTimeAsync(120_500);
    });
    expect(unreadSpy).toHaveBeenCalledTimes(2);

    // Clicking bell opens dropdown and loads recent notifications
    visState = "visible";
    await act(async () => {
      document.dispatchEvent(new Event("visibilitychange"));
      fireEvent.click(screen.getByTestId("notification-bell-button"));
      await vi.advanceTimersByTimeAsync(10);
    });
    expect(listSpy).toHaveBeenCalled();
    expect(screen.getByText("Drift Threshold Exceeded")).toBeTruthy();
  });

  it("RulesTab renders cooldown explanation and validates DRIFT_ABOVE bounds cleanly", async () => {
    vi.spyOn(alertsApi, "listRules").mockResolvedValue({
      items: [],
      max_rules: 30,
    });
    vi.spyOn(portfoliosApi, "list").mockResolvedValue([
      {
        id: "00000000-0000-0000-0000-000000000010",
        name: "Core Equity",
        description: null,
        created_at: "2026-10-01T00:00:00Z",
        updated_at: "2026-10-01T00:00:00Z",
        targets: [],
      },
    ]);
    vi.spyOn(goalsApi, "listGoals").mockResolvedValue([]);

    const qc = makeClient();
    render(
      <QueryClientProvider client={qc}>
        <RulesTab />
      </QueryClientProvider>,
    );

    await waitFor(() => {
      expect(screen.getByText(/7-day cooldown/i)).toBeTruthy();
    });

    fireEvent.click(screen.getByRole("button", { name: /Create Rule/i }));
    const thresholdInput = await screen.findByLabelText(/Drift Threshold/i);
    fireEvent.change(thresholdInput, { target: { value: "0.25" } });
    const submitButtons = screen.getAllByRole("button", { name: /Create Rule/i });
    const submitBtn = submitButtons[submitButtons.length - 1];
    expect(submitBtn).toBeDefined();
    if (submitBtn) {
      fireEvent.click(submitBtn);
    }

    expect(
      await screen.findByText(/Drift threshold must be between 1.00% and 50.00%/i),
    ).toBeTruthy();
  });

  it("ChannelsTab shows unconfigured email banner and reveals one-time webhook signing secret", async () => {
    vi.spyOn(alertsApi, "listChannels").mockResolvedValue({
      items: [],
      email_configured: false,
      account_email: "investor@example.com",
      max_webhooks: 3,
    });
    vi.spyOn(alertsApi, "createChannel").mockResolvedValue({
      channel: {
        id: "00000000-0000-0000-0000-000000000020",
        kind: "webhook",
        url_host: "hooks.example.com",
        url: "https://hooks.example.com/hook",
        secret_version: 1,
        enabled: true,
        created_at: "2026-11-01T00:00:00Z",
        updated_at: "2026-11-01T00:00:00Z",
        recent_deliveries: [],
      },
      signing_secret: "whsec_one_time_secret_12345",
    });

    const qc = makeClient();
    render(
      <QueryClientProvider client={qc}>
        <ChannelsTab />
      </QueryClientProvider>,
    );

    expect(
      await screen.findByText(/Email delivery is not configured on this server/i),
    ).toBeTruthy();

    fireEvent.change(screen.getByLabelText(/Webhook URL/i), {
      target: { value: "https://hooks.example.com/hook" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Add Webhook/i }));

    expect(await screen.findByText(/whsec_one_time_secret_12345/i)).toBeTruthy();
  });
});
