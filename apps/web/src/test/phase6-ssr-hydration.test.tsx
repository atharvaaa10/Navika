import * as React from "react";
import { renderToString } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { RiskGauge } from "@/components/risk/risk-gauge";
import { FactorCard } from "@/components/risk/factor-card";
import { GoalCard } from "@/components/goals/goal-card";
import { RebalanceSection } from "@/components/rebalance/rebalance-section";
import goalDetailFixture from "./fixtures/contract/goal-detail.json";

describe("Phase 6 Components SSR Hydration Safety", () => {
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

  it("renderToString of RiskGauge produces clean HTML without throwing", () => {
    let html = "";
    expect(() => {
      html = renderToString(<RiskGauge score={74} label="Aggressive" />);
    }).not.toThrow();

    expect(html).toContain("74");
    expect(html).toContain("Aggressive");
    expect(consoleErrorSpy).not.toHaveBeenCalled();
  });

  it("renderToString of FactorCard produces clean HTML", () => {
    let html = "";
    expect(() => {
      html = renderToString(
        <FactorCard
          factor={{
            key: "small_cap",
            score: "5.00",
            max: 25,
            detail: { share_pct: "20.00" },
            explanation: "Small-cap equity allocation of 20.00% contributes 5.00 points.",
          }}
        />
      );
    }).not.toThrow();

    expect(html).toContain("Small-Cap Concentration Factor");
    expect(html).toContain("5.00");
    expect(consoleErrorSpy).not.toHaveBeenCalled();
  });

  it("renderToString of GoalCard produces clean HTML without hydration skew", () => {
    let html = "";
    expect(() => {
      html = renderToString(
        <GoalCard
          goal={goalDetailFixture}
          onEdit={() => {}}
          onDelete={() => {}}
        />
      );
    }).not.toThrow();

    expect(html).toContain(goalDetailFixture.name);
    expect(html).toContain("Off Track");
    expect(consoleErrorSpy).not.toHaveBeenCalled();
  });

  it("renderToString of RebalanceSection renders loading skeleton without errors", () => {
    let html = "";
    expect(() => {
      html = renderToString(<RebalanceSection portfolioId="port-123" />);
    }).not.toThrow();

    expect(html).toContain("animate-pulse");
    expect(consoleErrorSpy).not.toHaveBeenCalled();
  });
});
