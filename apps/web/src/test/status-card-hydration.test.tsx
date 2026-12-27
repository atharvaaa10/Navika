import * as React from "react";
import { act, render, screen, within } from "@testing-library/react";
import { renderToString } from "react-dom/server";
import { hydrateRoot } from "react-dom/client";
import { describe, expect, it, vi, beforeEach, afterEach } from "vitest";
import HomePage from "@/app/page";
import type { AuthStatus } from "@/components/providers/auth-provider";
import { LocalTime } from "@/components/ui/local-time";

const auth = vi.hoisted(() => ({ status: "loading" as AuthStatus }));
vi.mock("@/components/providers/auth-provider", () => ({
  useAuth: () => ({ status: auth.status }),
}));

describe("Homepage SSR & hydration safety", () => {
  let consoleErrorSpy: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    auth.status = "loading";
    consoleErrorSpy = vi.spyOn(console, "error").mockImplementation(() => {});
  });

  afterEach(() => {
    consoleErrorSpy.mockRestore();
    document.body.innerHTML = "";
  });

  it("renders the branded homepage and identifies illustrative figures on the server", () => {
    const html = renderToString(<HomePage />);

    expect(html).toContain("One atlas for all your mutual funds.");
    expect(html).toContain("Demo data");
    expect(html).not.toContain("Create account");
  });

  it("offers workspace links to a restored session and signup only to guests", () => {
    const { rerender } = render(<HomePage />);
    expect(
      screen.queryByRole("link", { name: "Create account" }),
    ).not.toBeInTheDocument();

    auth.status = "authenticated";
    rerender(<HomePage />);
    expect(
      screen.getByRole("link", { name: "Open Mutual Fund Manager" }),
    ).toHaveAttribute("href", "/dashboard");
    expect(screen.getByRole("link", { name: "Manage SIPs" })).toHaveAttribute(
      "href",
      "/dashboard?action=sips",
    );
    const footer = within(screen.getByRole("contentinfo"));
    expect(
      footer.getByRole("link", { name: "Go to your workspace" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("link", { name: "Create account" }),
    ).not.toBeInTheDocument();

    auth.status = "unauthenticated";
    rerender(<HomePage />);
    expect(
      screen.getAllByRole("link", { name: "Create account" }),
    ).toHaveLength(2);
    expect(
      screen.queryByRole("link", { name: "Open Mutual Fund Manager" }),
    ).not.toBeInTheDocument();
  });

  it("hydrates HomePage without any React hydration console errors", () => {
    const ui = <HomePage />;

    const serverHtml = renderToString(ui);

    const container = document.createElement("div");
    document.body.appendChild(container);
    container.innerHTML = serverHtml;

    act(() => {
      hydrateRoot(container, ui);
    });

    const hydrationErrors = consoleErrorSpy.mock.calls
      .map((call) =>
        call.map((arg) => (typeof arg === "string" ? arg : "")).join(" "),
      )
      .filter(
        (msg) =>
          msg.toLowerCase().includes("hydration") ||
          msg.toLowerCase().includes("did not match") ||
          msg.toLowerCase().includes("server-rendered html"),
      );

    expect(hydrationErrors).toHaveLength(0);
  });

  it("hydrates LocalTime cleanly even when timezone/timestamps differ across boundaries", () => {
    const fixedTimestamp = 1700000000000;
    const ui = <LocalTime timestamp={fixedTimestamp} />;

    const serverHtml = renderToString(ui);
    expect(serverHtml).toContain("—");
    expect(serverHtml).not.toMatch(/\d{1,2}:\d{2}/);

    const container = document.createElement("div");
    document.body.appendChild(container);
    container.innerHTML = serverHtml;

    // Simulate different timezone context on client
    const originalTZ = process.env.TZ;
    process.env.TZ = "Asia/Kolkata";

    try {
      act(() => {
        hydrateRoot(container, ui);
      });

      const hydrationErrors = consoleErrorSpy.mock.calls
        .map((call) =>
          call.map((arg) => (typeof arg === "string" ? arg : "")).join(" "),
        )
        .filter(
          (msg) =>
            msg.toLowerCase().includes("hydration") ||
            msg.toLowerCase().includes("did not match"),
        );

      expect(hydrationErrors).toHaveLength(0);
    } finally {
      process.env.TZ = originalTZ;
    }
  });
});
