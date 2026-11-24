"use client";

import * as React from "react";
import { useEffect, useState } from "react";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { getAssistantUsage } from "@/lib/assistant-api";
import { UsageSummaryResponse } from "@/lib/schemas/contract";

interface UsageCardProps {
  dailyUsedTokens: number;
  dailyBudgetTokens: number;
  refreshTrigger?: number;
}

export function UsageCard({
  dailyUsedTokens,
  dailyBudgetTokens,
  refreshTrigger,
}: UsageCardProps) {
  const [usage, setUsage] = useState<UsageSummaryResponse | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let mounted = true;
    getAssistantUsage()
      .then((data) => {
        if (mounted) {
          setUsage(data);
          setLoading(false);
        }
      })
      .catch(() => {
        if (mounted) setLoading(false);
      });
    return () => {
      mounted = false;
    };
  }, [refreshTrigger]);

  const usedPct = Math.min(100, Math.round((dailyUsedTokens / dailyBudgetTokens) * 100));
  const remainingTokens = Math.max(0, dailyBudgetTokens - dailyUsedTokens);

  return (
    <Card className="w-full">
      <CardHeader className="py-3 px-4">
        <CardTitle className="text-sm font-semibold">Assistant Usage & Budget</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3 px-4 pb-4 pt-0 text-xs">
        <div>
          <div className="flex justify-between text-muted-foreground mb-1">
            <span>Today's Token Budget</span>
            <span className="font-mono">
              {dailyUsedTokens.toLocaleString("en-IN")} / {dailyBudgetTokens.toLocaleString("en-IN")} ({usedPct}%)
            </span>
          </div>
          <div className="h-2 w-full overflow-hidden rounded-full bg-secondary">
            <div
              className={`h-full transition-all duration-300 ${
                usedPct > 90 ? "bg-destructive" : usedPct > 70 ? "bg-amber-500" : "bg-primary"
              }`}
              style={{ width: `${usedPct}%` }}
            />
          </div>
          <div className="mt-1 text-right text-[10px] text-muted-foreground">
            {remainingTokens.toLocaleString("en-IN")} tokens remaining today
          </div>
        </div>

        {usage && !loading && (
          <div className="grid grid-cols-2 gap-2 border-t pt-2 text-[11px]">
            <div>
              <span className="text-muted-foreground">Requests: </span>
              <span className="font-medium">{usage.total_requests}</span>
            </div>
            <div>
              <span className="text-muted-foreground">Cost: </span>
              <span className="font-mono font-medium">${usage.total_cost_usd}</span>
            </div>
            <div>
              <span className="text-muted-foreground">p50 Latency: </span>
              <span className="font-mono font-medium">{Math.round(usage.p50_latency_ms)}ms</span>
            </div>
            <div>
              <span className="text-muted-foreground">p95 Latency: </span>
              <span className="font-mono font-medium">{Math.round(usage.p95_latency_ms)}ms</span>
            </div>
          </div>
        )}
      </CardContent>
    </Card>
  );
}
