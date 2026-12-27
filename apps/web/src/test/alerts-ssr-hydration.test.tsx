import * as React from "react";
import { act } from "@testing-library/react";
import { renderToString } from "react-dom/server";
import { hydrateRoot } from "react-dom/client";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import AlertsPage from "@/app/(authenticated)/alerts/page";
import { NavHeader } from "@/components/nav-header";

vi.mock("next/navigation", () => ({
  usePathname: () => "/alerts",
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

vi.mock("next/link", () => ({
  default: ({ children, href, ...props }: React.AnchorHTMLAttributes<HTMLAnchorElement> & { href: string }) => (
    <a href={href} {...props}>
      {children}
    </a>
  ),
}));

vi.mock("@/components/providers/auth-provider", () => ({
  useAuth: () => ({
    status: "authenticated",
    user: { id: "u1", email: "user@example.com", is_active: true, created_at: "2026-01-01T00:00:00Z" },
    logout: vi.fn(),
  }),
}));

describe("Alerts & NavHeader SSR and hydration safety", () => {
  let consoleErrorSpy: ReturnType<typeof vi.spyOn>;
  let activeClients: QueryClient[] = [];

  beforeEach(() => {
    consoleErrorSpy = vi.spyOn(console, "error").mockImplementation(() => {});
  });

  afterEach(() => {
    activeClients.forEach((c) => c.clear());
    activeClients = [];
    consoleErrorSpy.mockRestore();
    document.body.innerHTML = "";
  });

  function createTestQueryClient() {
    const client = new QueryClient({
      defaultOptions: {
        queries: { retry: false, refetchOnWindowFocus: false, staleTime: Infinity },
      },
    });
    activeClients.push(client);
    return client;
  }

  it("hydrates NavHeader and AlertsPage cleanly with no React hydration warnings", () => {
    const qc = createTestQueryClient();
    qc.setQueryData(["alerts-unread-count"], { unread_count: 1 });
    qc.setQueryData(["alerts-status"], {
      email_configured: false,
      email_enabled: false,
      webhooks_count: 0,
      max_webhooks: 3,
      rules_count: 1,
      max_rules: 30,
      unread_count: 1,
      last_evaluated_at: "2026-11-01T07:15:00Z",
    });
    qc.setQueryData(["alerts-notifications", "all"], {
      items: [],
      has_more: false,
    });

    const ui = (
      <QueryClientProvider client={qc}>
        <NavHeader pathname="/alerts" assistantOpen={false} onAsk={() => {}} askRef={{ current: null }} />
        <AlertsPage />
      </QueryClientProvider>
    );

    const html = renderToString(ui);
    expect(html).toContain("Alerts");
    expect(html).toContain("Last checked:");
    expect(html).toContain("—");

    const container = document.createElement("div");
    container.innerHTML = html;
    document.body.appendChild(container);

    let root: ReturnType<typeof hydrateRoot> | null = null;
    act(() => {
      root = hydrateRoot(container, ui);
    });

    expect(consoleErrorSpy).not.toHaveBeenCalled();

    act(() => {
      root?.unmount();
    });
  });
});
