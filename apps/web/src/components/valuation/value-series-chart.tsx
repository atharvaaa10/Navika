"use client";

import * as React from "react";
import { useEffect, useId, useState } from "react";
import {
  Area,
  CartesianGrid,
  ComposedChart,
  Line,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { formatDate, formatInr } from "@/lib/format";
import type { SeriesPoint } from "@/lib/schemas/contract";
import { getPortfolioValueSeries } from "@/lib/valuation-api";
import { cn } from "@/lib/utils";

export type RangeOption = "1m" | "6m" | "1y" | "3y" | "5y" | "max";
const ranges: RangeOption[] = ["1m", "6m", "1y", "3y", "5y", "max"];
const chartCurrency = new Intl.NumberFormat("en-IN", {
  notation: "compact",
  maximumFractionDigits: 1,
});

interface ValueSeriesChartProps {
  portfolioId?: string;
  initialPoints?: SeriesPoint[];
  title?: string;
  refreshKey?: string | number;
  embedded?: boolean;
  seriesName?: string;
}

export function ValueSeriesChart({
  portfolioId,
  initialPoints,
  title = "Portfolio Value Over Time",
  refreshKey,
  embedded = false,
  seriesName,
}: ValueSeriesChartProps) {
  const gradientId = useId();
  const [range, setRange] = useState<RangeOption>("1y");
  const [retry, setRetry] = useState(0);
  const [result, setResult] = useState<{
    key: string;
    points: SeriesPoint[];
    failed?: boolean;
  }>();
  const useInitial =
    Boolean(initialPoints?.length) &&
    range === "1y" &&
    refreshKey === undefined;
  const requestKey = JSON.stringify([portfolioId, range, refreshKey, retry]);
  const currentResult = result?.key === requestKey ? result : undefined;

  useEffect(() => {
    if (!portfolioId || useInitial) return;
    let ignore = false;
    getPortfolioValueSeries(portfolioId, range).then(
      (data) => {
        if (!ignore) setResult({ key: requestKey, points: data.points });
      },
      () => {
        if (!ignore) setResult({ key: requestKey, points: [], failed: true });
      },
    );
    return () => {
      ignore = true;
    };
  }, [portfolioId, range, requestKey, useInitial]);

  const points = useInitial
    ? (initialPoints ?? [])
    : (currentResult?.points ?? []);
  const loading = Boolean(portfolioId) && !useInitial && !currentResult;
  const chartData = points.map((point) => ({
    date: point.date,
    value: Number(point.value),
    cost_basis: Number(point.cost_basis),
    rawValue: point.value,
    rawBasis: point.cost_basis,
  }));
  const height = embedded ? "h-[230px] lg:h-[292px]" : "h-[300px] lg:h-[340px]";
  const lastPoint = points.at(-1);
  const chartStyle = "min-w-0 w-full " + height;

  return (
    <section className={cn("min-w-0", !embedded && "workspace-panel p-5")}>
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div className="flex min-w-0 flex-wrap items-baseline gap-x-2">
          <h2 className="workspace-section-title">{title}</h2>
          {seriesName && (
            <p
              className="truncate text-xs text-muted-foreground"
              title={seriesName}
            >
              Series: {seriesName}
            </p>
          )}
        </div>
        <div
          role="group"
          aria-label="Chart range"
          className="inline-flex rounded-[10px] border bg-muted/50 p-0.5"
        >
          {ranges.map((option) => (
            <button
              key={option}
              type="button"
              aria-pressed={range === option}
              onClick={() => setRange(option)}
              className={cn(
                "min-h-8 rounded-[8px] px-2.5 text-xs font-medium text-muted-foreground hover:text-primary",
                range === option && "bg-card text-foreground shadow-sm",
              )}
            >
              {option.toUpperCase()}
            </button>
          ))}
        </div>
      </div>
      {loading || !points.length ? (
        <div
          className={cn(
            chartStyle,
            "grid place-items-center rounded-md bg-muted/40 px-4 text-center text-sm text-muted-foreground",
          )}
          aria-busy={loading}
        >
          {loading ? (
            <span className="animate-pulse">Loading chart...</span>
          ) : currentResult?.failed ? (
            <div>
              <p>Couldn’t load historical valuation.</p>
              <button
                type="button"
                onClick={() => setRetry(retry + 1)}
                className="mt-2 font-medium text-primary hover:underline"
              >
                Retry chart
              </button>
            </div>
          ) : (
            "No historical valuation data available for this range."
          )}
        </div>
      ) : (
        <>
          <p className="sr-only">
            Latest chart point: {formatDate(lastPoint?.date)}, portfolio value{" "}
            {formatInr(lastPoint?.value)}, cost basis{" "}
            {formatInr(lastPoint?.cost_basis)}.
          </p>
          <div className="mb-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
            <span className="inline-flex items-center gap-1.5">
              <span className="w-4 border-t-2 border-primary" /> Value
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="w-4 border-t-2 border-dashed border-[var(--navika-coral)]" />{" "}
              Cost basis
            </span>
          </div>
          <div className={cn(chartStyle, "overflow-x-clip")}>
            <ResponsiveContainer
              width="100%"
              height="100%"
              initialDimension={{ width: 500, height: embedded ? 230 : 300 }}
            >
              <ComposedChart
                data={chartData}
                margin={{ top: 6, right: 10, left: 0, bottom: 0 }}
                accessibilityLayer
              >
                <defs>
                  <linearGradient id={gradientId} x1="0" x2="0" y1="0" y2="1">
                    <stop offset="0%" stopColor="#3575b2" stopOpacity={0.17} />
                    <stop
                      offset="100%"
                      stopColor="#3575b2"
                      stopOpacity={0.01}
                    />
                  </linearGradient>
                </defs>
                <CartesianGrid vertical={false} stroke="#d2e1ef" />
                <XAxis
                  dataKey="date"
                  axisLine={false}
                  tickLine={false}
                  tickMargin={8}
                  minTickGap={35}
                  tick={{ fontSize: 10, fill: "#4f6680" }}
                  tickFormatter={(date: string) => formatDate(date).slice(3)}
                />
                <YAxis
                  width={46}
                  axisLine={false}
                  tickLine={false}
                  domain={[
                    (minimum: number) => Math.max(0, minimum * 0.9),
                    (maximum: number) => (maximum ? maximum * 1.12 : 1),
                  ]}
                  tick={{ fontSize: 11, fill: "#4f6680" }}
                  tickFormatter={(value: number) =>
                    "₹" + chartCurrency.format(value)
                  }
                />
                <Tooltip
                  formatter={(_value, name, entry) => [
                    formatInr(
                      name === "Value"
                        ? entry.payload.rawValue
                        : entry.payload.rawBasis,
                    ),
                    name,
                  ]}
                  labelFormatter={(label) => formatDate(String(label))}
                  cursor={{ stroke: "#4f6680", strokeDasharray: "4 4" }}
                  contentStyle={{
                    borderColor: "#d2e1ef",
                    borderRadius: "10px",
                    fontSize: "12px",
                  }}
                />
                <Area
                  type="linear"
                  dataKey="value"
                  name="Value"
                  stroke="#3575b2"
                  fill={"url(#" + gradientId + ")"}
                  strokeWidth={2}
                  dot={points.length === 1}
                  activeDot={{ r: 4 }}
                  isAnimationActive={false}
                />
                <Line
                  type="linear"
                  dataKey="cost_basis"
                  name="Cost basis"
                  stroke="#a54f37"
                  strokeDasharray="5 4"
                  strokeWidth={1.5}
                  dot={points.length === 1}
                  isAnimationActive={false}
                />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
          {points.length === 1 && (
            <p className="mt-3 rounded-md bg-secondary/50 px-3 py-2.5 text-sm text-muted-foreground">
              Only one valuation is available for this period. Choose a longer
              range to check for earlier values.
            </p>
          )}
        </>
      )}
    </section>
  );
}
