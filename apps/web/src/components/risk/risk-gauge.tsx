"use client";

import * as React from "react";
import { Badge } from "@/components/ui/badge";

interface RiskGaugeProps {
  score: number | null;
  label: string | null;
}

export function RiskGauge({ score, label }: RiskGaugeProps) {
  if (score === null || label === null) {
    return (
      <div className="flex flex-col items-center justify-center p-6 text-center border rounded-lg bg-muted/20">
        <span className="text-sm font-medium text-muted-foreground">Risk score unavailable (no open positions)</span>
      </div>
    );
  }

  // Clamped percent position for the indicator arrow
  const pct = Math.max(0, Math.min(100, score));

  // Determine label variant
  const getBadgeVariant = (lbl: string) => {
    switch (lbl.toLowerCase()) {
      case "conservative":
        return "secondary";
      case "moderate":
        return "default";
      case "aggressive":
        return "destructive";
      default:
        return "outline";
    }
  };

  return (
    <div className="space-y-4 rounded-lg border bg-card p-6 shadow-sm">
      <div className="flex items-center justify-between">
        <div>
          <span className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
            Risk Profile
          </span>
          <div className="flex items-center gap-3 mt-1">
            <span className="text-3xl font-bold font-mono">{score}</span>
            <span className="text-sm text-muted-foreground">/ 100</span>
            <Badge variant={getBadgeVariant(label)} className="text-sm px-2.5 py-0.5">
              {label}
            </Badge>
          </div>
        </div>
        <div className="text-right text-xs text-muted-foreground hidden sm:block">
          <div>Conservative: 0 – 33</div>
          <div>Moderate: 34 – 66</div>
          <div>Aggressive: 67 – 100</div>
        </div>
      </div>

      {/* SVG Bar Gauge ("Never color alone" - labeled bands and pointer) */}
      <div className="relative pt-2 pb-6">
        <svg
          viewBox="0 0 100 8"
          className="w-full h-3 rounded-full overflow-hidden"
          preserveAspectRatio="none"
          role="img"
          aria-label={`Risk score gauge: ${score} out of 100, ${label}`}
        >
          {/* Conservative Band (0 to 33.3) */}
          <rect x="0" y="0" width="33.5" height="8" fill="#10b981" />
          {/* Moderate Band (33.5 to 66.5) */}
          <rect x="33.5" y="0" width="33" height="8" fill="#f59e0b" />
          {/* Aggressive Band (66.5 to 100) */}
          <rect x="66.5" y="0" width="33.5" height="8" fill="#ef4444" />
        </svg>

        {/* Indicator marker */}
        <div
          className="absolute top-1 transform -translate-x-1/2 flex flex-col items-center pointer-events-none"
          style={{ left: `${pct}%` }}
        >
          <div className="w-0 h-0 border-l-[6px] border-l-transparent border-r-[6px] border-r-transparent border-t-[8px] border-t-foreground" />
          <span className="text-[10px] font-mono font-bold mt-0.5 text-foreground">
            {score}
          </span>
        </div>

        {/* Range Labels beneath gauge */}
        <div className="flex justify-between text-[11px] text-muted-foreground mt-2 font-medium">
          <span>0 (Conservative)</span>
          <span>34</span>
          <span>67</span>
          <span>100 (Aggressive)</span>
        </div>
      </div>
    </div>
  );
}
