import * as React from "react";
import Link from "next/link";
import Decimal from "decimal.js";
import { ArrowUpRight, ChartPie, Compass, Files } from "lucide-react";
import { NavikaArtwork } from "@/components/navika-artwork";
import { formatInr, getAssetClassBadge } from "@/lib/format";
import type {
  ValuationResponse,
  ValuationSummaryResponse,
} from "@/lib/schemas/contract";

type Allocation = ValuationSummaryResponse["allocation"]["by_asset_class"];
const classColors: Record<string, string> = {
  equity: "#2c7465",
  debt: "#ba694e",
  hybrid: "#5c7690",
  gold: "#ba8829",
  other: "#7a6c82",
};

function portfolioAllocation(valuation: ValuationResponse): Allocation {
  const values = new Map<string, Decimal>();
  for (const holding of valuation.items) {
    if (holding.is_closed) continue;
    const key = holding.fund.asset_class;
    values.set(
      key,
      (values.get(key) ?? new Decimal(0)).plus(holding.current_value),
    );
  }
  const total = new Decimal(valuation.totals.current_value);
  return [...values.entries()]
    .sort((a, b) => b[1].comparedTo(a[1]))
    .map(([asset_class, value]) => ({
      asset_class,
      current_value: value.toFixed(2),
      percent: total.gt(0) ? value.div(total).times(100).toFixed(2) : "0.00",
    }));
}

export function ManagerAllocation({
  summary,
  valuation,
  portfolioId,
}: {
  summary: ValuationSummaryResponse;
  valuation?: ValuationResponse;
  portfolioId?: string;
}) {
  const items = (
    valuation
      ? portfolioAllocation(valuation)
      : summary.allocation.by_asset_class
  ).filter((item) => Number(item.current_value) > 0);
  if (!items.length) return null;

  return (
    <section className="workspace-panel p-5 sm:p-6">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="mb-3 grid size-9 place-items-center rounded-full bg-secondary text-primary">
            <ChartPie className="size-4" aria-hidden="true" />
          </div>
          <h2 className="workspace-section-title">Where your money sits</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Current holdings by asset class
          </p>
        </div>
        <Link
          href={
            portfolioId ? "/portfolios/" + portfolioId + "#allocation" : "/risk"
          }
          aria-label="Review allocation"
          className="grid size-8 shrink-0 place-items-center rounded-full border bg-card transition-colors hover:bg-accent"
        >
          <ArrowUpRight className="size-4" aria-hidden="true" />
        </Link>
      </div>
      <div
        className="mt-5 flex h-2.5 gap-0.5 overflow-hidden rounded-full bg-muted"
        aria-hidden="true"
      >
        {items.map((item) => (
          <span
            key={item.asset_class}
            style={{
              flexGrow: Number(item.percent),
              flexBasis: 0,
              background: classColors[item.asset_class] ?? classColors.other,
            }}
          />
        ))}
      </div>
      <ul className="mt-4 divide-y divide-border">
        {items.map((item) => (
          <li
            key={item.asset_class}
            className="workspace-number grid grid-cols-[minmax(0,1fr)_auto] items-center gap-2 py-2.5 text-sm"
          >
            <span className="flex items-center gap-2 font-medium">
              <span
                className="size-2.5 rounded-full"
                aria-hidden="true"
                style={{
                  background:
                    classColors[item.asset_class] ?? classColors.other,
                }}
              />
              {getAssetClassBadge(item.asset_class).label}
            </span>
            <span className="text-right">
              <strong className="font-semibold">{item.percent}%</strong>{" "}
              <span className="ml-1 text-xs text-muted-foreground">
                {formatInr(item.current_value)}
              </span>
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function ManagerNextSteps() {
  return (
    <section
      aria-label="Portfolio resources"
      className="grid gap-5 md:grid-cols-2"
    >
      <Link
        href="/funds"
        className="navika-mist group relative isolate min-h-44 overflow-hidden rounded-lg border border-border p-5 transition-transform hover:-translate-y-0.5 sm:p-6"
      >
        <NavikaArtwork
          scene="gauge"
          className="absolute bottom-0 right-1 h-[94%] w-[37%] max-w-52"
        />
        <div className="relative max-w-[68%]">
          <span className="mb-3 inline-flex rounded-full bg-card/75 p-2.5">
            <Compass className="size-4" aria-hidden="true" />
          </span>
          <h2 className="workspace-section-title">Explore funds</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Look up a scheme, its category, and its published NAV history.
          </p>
          <span className="mt-3 inline-flex items-center gap-1.5 text-sm font-semibold text-primary">
            Open fund explorer{" "}
            <ArrowUpRight className="size-4" aria-hidden="true" />
          </span>
        </div>
      </Link>
      <Link
        href="/documents"
        className="navika-clay group relative isolate min-h-44 overflow-hidden rounded-lg border border-border p-5 transition-transform hover:-translate-y-0.5 sm:p-6"
      >
        <NavikaArtwork
          scene="logbook"
          className="absolute bottom-0 right-0 h-[94%] w-[37%] max-w-56 opacity-90"
        />
        <div className="relative max-w-[66%]">
          <span className="mb-3 inline-flex rounded-full bg-card/75 p-2.5">
            <Files className="size-4" aria-hidden="true" />
          </span>
          <h2 className="workspace-section-title">Read your factsheets</h2>
          <p className="mt-1 text-sm text-muted-foreground">
            Search the fund documents behind your holdings and check cited
            sources.
          </p>
          <span className="mt-3 inline-flex items-center gap-1.5 text-sm font-semibold text-primary">
            Open documents{" "}
            <ArrowUpRight className="size-4" aria-hidden="true" />
          </span>
        </div>
      </Link>
    </section>
  );
}
