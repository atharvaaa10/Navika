import * as React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import LoginPage from "@/app/(auth)/login/page";
import { QueryProvider } from "@/components/providers/query-provider";
import { AuthProvider } from "@/components/providers/auth-provider";

// Mock next/navigation
vi.mock("next/navigation", () => ({
  useRouter: () => ({
    push: vi.fn(),
    replace: vi.fn(),
  }),
  useSearchParams: () => ({
    get: vi.fn().mockReturnValue(null),
    toString: () => "",
  }),
  usePathname: () => "/login",
}));

describe("LoginPage Form", () => {
  it("renders email and password inputs with submit button", () => {
    render(
      <QueryProvider><AuthProvider>
        <LoginPage />
      </AuthProvider></QueryProvider>,
    );

    expect(screen.getByLabelText(/email/i)).toBeInTheDocument();
    expect(screen.getByLabelText("Password", { exact: true })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /sign in/i })).toBeInTheDocument();
  });

  it("displays client-side validation errors when submitting invalid email", async () => {
    render(
      <QueryProvider><AuthProvider>
        <LoginPage />
      </AuthProvider></QueryProvider>,
    );

    const emailInput = screen.getByLabelText(/email/i);
    const form = screen.getByRole("button", { name: /sign in/i }).closest("form")!;

    fireEvent.change(emailInput, { target: { value: "not-an-email" } });
    fireEvent.submit(form);

    await waitFor(() => {
      expect(screen.getByText(/please enter a valid email address/i)).toBeInTheDocument();
    });
  });
});
