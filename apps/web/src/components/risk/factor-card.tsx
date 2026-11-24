"use client";

import * as React from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { RiskFactorDetail } from "@/lib/schemas/contract";

interface FactorCardProps {
  factor: RiskFactorDetail;
}

export function FactorCard({ factor }: FactorCardProps) {
  const titles: Record<string, string> = {
    equity: "Equity Allocation Factor",
    small_cap: "Small-Cap Concentration Factor",
    concentration: "Single Fund Concentration",
    volatility: "Category Volatility Factor",
  };

  const scoreNum = parseFloat(factor.score);
  const pct = Math.min(100, Math.max(0, (scoreNum / factor.max) * 100));

  return (
    <Card className="flex flex-col justify-between">
      <CardHeader className="pb-2">
        <div className="flex items-center justify-between">
          <CardTitle className="text-sm font-semibold">
            {titles[factor.key] || factor.key}
          </CardTitle>
          <div className="font-mono text-sm font-bold">
            {factor.score} <span className="text-xs text-muted-foreground">/ {factor.max}</span>
          </div>
        </div>
      </CardHeader>
      <CardContent className="space-y-3">
        {/* Progress bar */}
        <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
          <div
            className="h-full bg-primary transition-all"
            style={{ width: `${pct}%` }}
          />
        </div>
        <p className="text-xs text-muted-foreground leading-relaxed">
          {factor.explanation}
        </p>
      </CardContent>
    </Card>
  );
}
