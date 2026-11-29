import * as React from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderToString } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { GoalCard } from "@/components/goals/goal-card";
import { GoalProbabilityPanel } from "@/components/goals/goal-probability-panel";
import { BenchmarkCard } from "@/components/insights/benchmark-card";
import { CostDragCard } from "@/components/insights/cost-drag-card";
import { SipHealthCard } from "@/components/insights/sip-health-card";
import goalDetailFixture from "./fixtures/contract/goal-detail.json";

describe("Phase 10 Insights & Probability SSR Hydration Safety", () => {
  let consoleErrorSpy: ReturnType<typeof vi.spyOn>;
  let consoleWarnSpy: ReturnType<typeof vi.spyOn>;

  beforeEach(() => {
    consoleErrorSpy = vi.spyOn(console, "error").mockImplementation(() => {});
    consoleWarnSpy = vi.spyOn(console, "warn").mockImplementation(() => {});
  });

  afterEach(() => {
    consoleErrorSpy.mockRestore();
    consoleWarnSpy.mockRestore();
  });

  it("renderToString of Insights cards and GoalProbabilityPanel produces clean HTML without hydration warnings", () => {
    const qc = new QueryClient();
    const html = renderToString(
      <QueryClientProvider client={qc}>
        <div>
          <SipHealthCard portfolioId="11111111-1111-1111-1111-111111111111" />
          <BenchmarkCard portfolioId="11111111-1111-1111-1111-111111111111" />
          <CostDragCard portfolioId="11111111-1111-1111-1111-111111111111" />
          <GoalCard goal={goalDetailFixture} onEdit={() => {}} onDelete={() => {}} />
          <GoalProbabilityPanel goalId={goalDetailFixture.id} />
        </div>
      </QueryClientProvider>,
    );

    expect(html).toContain("SIP Health");
    expect(html).toContain("Benchmark Comparison");
    expect(html).toContain("User-Entered TER Notice");
    expect(html).toContain("Illustrative assumptions, not a forecast");
    expect(consoleErrorSpy).not.toHaveBeenCalled();
    expect(consoleWarnSpy).not.toHaveBeenCalled();
  });
});
