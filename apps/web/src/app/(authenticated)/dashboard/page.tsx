"use client";

import * as React from "react";
import { useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  CircleAlert,
  FileSpreadsheet,
  FolderPlus,
  Info,
  Plus,
  RefreshCw,
  Shield,
} from "lucide-react";
import { NavikaArtwork } from "@/components/navika-artwork";
import { NavSyncStatus } from "@/components/funds/nav-sync-status";
import {
  ManagerAllocation,
  ManagerNextSteps,
} from "@/components/valuation/manager-context";
import { ValueSeriesChart } from "@/components/valuation/value-series-chart";
import { AllocationDonut } from "@/components/valuation/allocation-donut";
import {
  formatXirrPercent,
  getXirrMessage,
} from "@/components/valuation/valuation-cards";
import { Button, buttonClassName } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import {
  formatDate,
  formatInr,
  formatSignedGain,
  formatUnits,
  getAssetClassBadge,
} from "@/lib/format";
import { listGoals } from "@/lib/goals-api";
import { getPortfolioRisk, getRiskSummary } from "@/lib/risk-api";
import type {
  GoalResponse,
  ValuationSummaryResponse,
  ValuationResponse,
  ValuationTotals,
} from "@/lib/schemas/contract";
import {
  getPortfolioValuation,
  getValuationSummary,
} from "@/lib/valuation-api";
import { cn } from "@/lib/utils";
import { useWorkspaceAction } from "@/hooks/use-workspace-action";

type PortfolioAction = "record" | "import" | "transactions" | "sips";
const actionLabels: Record<PortfolioAction, string> = {
  record: "Record transaction",
  import: "Import Excel",
  transactions: "Transactions",
  sips: "SIPs",
};
const actionSuffix: Record<PortfolioAction, string> = {
  record: "?action=record",
  import: "?action=import",
  transactions: "#transactions",
  sips: "#sips",
};
const selectStyle =
  "h-9 min-w-0 rounded-[10px] border bg-card px-2.5 text-sm font-medium text-foreground";
const textLink =
  "inline-flex shrink-0 items-center gap-1.5 text-sm font-semibold text-primary hover:underline";

function gainTone(value: string) {
  const number = Number(value);
  if (number > 0) return "text-success";
  if (number < 0) return "text-destructive";
  return "";
}

function Balance({ totals }: { totals: ValuationTotals }) {
  const xirr = totals.xirr;
  return (
    <>
      <div className="pb-6">
        <p className="text-sm font-medium text-muted-foreground">
          Current Value
        </p>
        <p className="workspace-number mt-2 break-words font-display text-[clamp(2.3rem,5.1vw,4.6rem)] font-medium leading-none tracking-[-.04em]">
          {formatInr(totals.current_value)}
        </p>
      </div>
      <dl className="workspace-number grid grid-cols-2 gap-3 rounded-md border bg-muted/50 px-4 py-4 text-sm sm:grid-cols-4 lg:px-5">
        <div>
          <dt className="text-xs text-muted-foreground">Cost Basis</dt>
          <dd className="mt-1 break-words font-medium">
            {formatInr(totals.cost_basis)}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">Unrealized Gain</dt>
          <dd
            className={cn(
              "mt-1 break-words font-medium",
              gainTone(totals.unrealized_gain),
            )}
          >
            {formatSignedGain(
              totals.unrealized_gain,
              totals.unrealized_gain_pct,
            )}
          </dd>
        </div>
        <div>
          <dt className="text-xs text-muted-foreground">Realized Gain</dt>
          <dd
            className={cn(
              "mt-1 break-words font-medium",
              gainTone(totals.realized_gain),
            )}
          >
            {formatSignedGain(totals.realized_gain)}
          </dd>
        </div>
        <div>
          <dt className="flex items-center gap-1 text-xs text-muted-foreground">
            XIRR
            <TooltipProvider>
              <Tooltip>
                <TooltipTrigger asChild>
                  <button
                    type="button"
                    aria-label="About XIRR"
                    className="inline-flex size-4 items-center justify-center"
                  >
                    <Info className="size-3.5" />
                  </button>
                </TooltipTrigger>
                <TooltipContent className="max-w-64">
                  {getXirrMessage(xirr)}
                </TooltipContent>
              </Tooltip>
            </TooltipProvider>
          </dt>
          <dd className={cn("mt-1 font-medium", gainTone(xirr.rate ?? "0"))}>
            {formatXirrPercent(xirr.rate)}
          </dd>
        </div>
      </dl>
    </>
  );
}

function GoalPreview({ goal }: { goal: GoalResponse }) {
  const progress = Math.max(
    0,
    Math.min(100, Number(goal.projection.progress_pct) || 0),
  );
  const onTrack = goal.status === "on_track" || goal.status === "achieved";
  return (
    <Link
      href="/goals"
      className="block rounded-md border bg-card/95 p-4 transition-colors hover:border-primary"
    >
      <div className="flex items-start justify-between gap-2">
        <h3 className="text-sm font-medium">{goal.name}</h3>
        <span
          className={cn(
            "shrink-0 rounded-full px-2 py-0.5 text-[10px] font-medium capitalize",
            onTrack
              ? "bg-success/10 text-success"
              : "bg-[var(--navika-sand)] text-[var(--navika-teak)]",
          )}
        >
          {goal.status.replaceAll("_", " ")}
        </span>
      </div>
      <div className="workspace-number my-2 flex flex-wrap justify-between gap-x-2 gap-y-1 text-xs text-muted-foreground">
        <span>
          <strong className="font-medium text-foreground">
            {formatInr(goal.inputs.current_value)}
          </strong>{" "}
          of {formatInr(goal.target_amount)}
        </span>
        <span>{formatDate(goal.target_date)}</span>
      </div>
      <div
        role="progressbar"
        aria-label={goal.name + " current progress"}
        aria-valuenow={progress}
        className="h-2 overflow-hidden rounded-full bg-border"
      >
        <div
          style={{ width: progress + "%" }}
          className={cn(
            "h-full rounded-full",
            onTrack ? "bg-primary" : "bg-[var(--navika-teak)]",
          )}
        />
      </div>
    </Link>
  );
}

function Holdings({
  summary,
  valuation,
  scoped,
  portfolioId,
}: {
  summary: ValuationSummaryResponse;
  valuation?: ValuationResponse;
  scoped: boolean;
  portfolioId?: string;
}) {
  const [query, setQuery] = useState("");
  const totals = scoped ? valuation?.totals : summary.totals;
  const allRows = scoped
    ? (valuation?.items ?? []).map((row) => ({
        ...row,
        costBasis: row.cost_basis,
        navDate: row.nav_date,
        stale: row.is_stale,
        gainPct: row.unrealized_gain_pct,
      }))
    : summary.top_holdings.map((row) => ({
        ...row,
        costBasis: undefined,
        navDate: null,
        stale: false,
        gainPct: undefined,
      }));
  const search = query.trim().toLowerCase();
  const rows = allRows.filter((row) =>
    (row.fund.name + " " + row.fund.amc + " " + row.fund.asset_class)
      .toLowerCase()
      .includes(search),
  );
  return (
    <section id="holdings" className="workspace-panel overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b px-5 py-5 sm:px-7">
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <h2 className="workspace-section-title">
            {scoped ? "Holdings" : "Top Holdings"}
          </h2>
          <span className="workspace-number text-xs text-muted-foreground">
            {allRows.length} {allRows.length === 1 ? "fund" : "funds"}
            {totals && " · " + formatInr(totals.current_value)}
          </span>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Input
            type="search"
            aria-label="Filter holdings"
            placeholder="Filter holdings"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            className="workspace-subtle h-8 w-36 sm:w-44"
          />
          <Link
            href={
              portfolioId
                ? "/portfolios/" + portfolioId + "#holdings"
                : "/portfolios"
            }
            className={textLink}
          >
            View all <ArrowRight className="size-3.5" aria-hidden="true" />
          </Link>
        </div>
      </div>
      {rows.length === 0 ? (
        <p className="px-4 py-6 text-sm text-muted-foreground">
          {search
            ? "No holdings match your search."
            : "There are no open holdings in this view."}
        </p>
      ) : (
        <table className="w-full text-left text-sm">
          <thead className="workspace-subtle hidden text-xs font-medium text-muted-foreground sm:table-header-group">
            <tr>
              <th scope="col" className="px-5 py-2 font-medium">
                Fund & AMC
              </th>
              <th
                scope="col"
                className="hidden px-3 py-2 font-medium md:table-cell"
              >
                Class
              </th>
              <th
                scope="col"
                className="hidden px-3 py-2 text-right font-medium lg:table-cell"
              >
                Units
              </th>
              {scoped && (
                <th
                  scope="col"
                  className="hidden px-3 py-2 text-right font-medium xl:table-cell"
                >
                  Cost basis
                </th>
              )}
              <th scope="col" className="px-3 py-2 text-right font-medium">
                Current value
              </th>
              <th scope="col" className="px-5 py-2 text-right font-medium">
                Unrealized gain
              </th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {rows.map((row) => {
              const { costBasis, navDate, stale } = row;
              const assetClass = getAssetClassBadge(row.fund.asset_class).label;
              const gain = formatSignedGain(row.unrealized_gain, row.gainPct);
              return (
                <tr key={row.scheme_code} className="hover:bg-muted/35">
                  <td className="px-4 py-3 sm:px-5">
                    <Link
                      href={"/funds/" + row.scheme_code}
                      className="font-medium hover:text-primary hover:underline"
                    >
                      {row.fund.name}
                    </Link>
                    <p className="mt-0.5 text-xs text-muted-foreground">
                      {row.fund.amc}
                      {navDate && " · NAV as of " + formatDate(navDate)}
                    </p>
                    <p className="mt-0.5 text-xs text-muted-foreground sm:hidden">
                      {assetClass} · {formatUnits(row.units)} units
                    </p>
                    {stale && (
                      <span className="mt-1 inline-flex rounded-full bg-[var(--navika-sand)] px-2 py-0.5 text-[10px] text-[var(--navika-teak)]">
                        Stale NAV
                      </span>
                    )}
                  </td>
                  <td className="hidden px-3 py-3 text-xs text-muted-foreground md:table-cell">
                    {assetClass}
                  </td>
                  <td className="workspace-number hidden px-3 py-3 text-right text-muted-foreground lg:table-cell">
                    {formatUnits(row.units)}
                  </td>
                  {scoped && (
                    <td className="workspace-number hidden whitespace-nowrap px-3 py-3 text-right text-muted-foreground xl:table-cell">
                      {formatInr(costBasis)}
                    </td>
                  )}
                  <td className="workspace-number px-3 py-3 text-right font-medium">
                    <span className="sr-only">Current value </span>
                    {formatInr(row.current_value)}
                    <span
                      className={cn(
                        "mt-0.5 block text-xs font-normal sm:hidden",
                        gainTone(row.unrealized_gain),
                      )}
                    >
                      <span className="sr-only">Unrealized gain </span>
                      {gain}
                    </span>
                  </td>
                  <td
                    className={cn(
                      "workspace-number hidden whitespace-nowrap px-5 py-3 text-right sm:table-cell",
                      gainTone(row.unrealized_gain),
                    )}
                  >
                    {gain}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </section>
  );
}

export default function DashboardPage() {
  const scope = useSearchParams()?.get("portfolio") ?? "";
  const setScope = (id: string) => {
    const url = new URL(window.location.href);
    if (id) url.searchParams.set("portfolio", id);
    else url.searchParams.delete("portfolio");
    window.history.replaceState(null, "", url);
  };
  const [trend, setTrend] = useState("");
  const [action, setAction] = useState<PortfolioAction>();
  const [plan, setPlan] = useState(false);
  const summaryQuery = useQuery({
    queryKey: ["manager", "valuation"],
    queryFn: getValuationSummary,
    staleTime: 0,
    refetchOnMount: "always",
    refetchInterval: 300_000,
  });
  const summary = summaryQuery.data;
  const portfolios = summary?.portfolios ?? [];
  useWorkspaceAction((requestedAction) => {
    if (requestedAction !== "sips" || !summary) return false;
    if (summary.portfolios.length > 0) setAction("sips");
    return true;
  });
  const portfolio = portfolios.find((item) => item.id === scope);
  const trendPortfolio =
    portfolio ?? portfolios.find((item) => item.id === trend) ?? portfolios[0];
  const valuation = useQuery({
    queryKey: ["manager", "portfolio", portfolio?.id],
    queryFn: () => getPortfolioValuation(portfolio!.id),
    enabled: Boolean(portfolio),
    staleTime: 0,
    refetchOnMount: "always",
    refetchInterval: 300_000,
  });
  const goals = useQuery({
    queryKey: ["manager", "goals"],
    queryFn: listGoals,
    staleTime: 0,
    refetchOnMount: "always",
  });
  const risk = useQuery({
    queryKey: ["manager", "risk", portfolio?.id],
    queryFn: async () =>
      portfolio
        ? await getPortfolioRisk(portfolio.id)
        : (await getRiskSummary()).overall,
    enabled: plan,
  });
  const totals = portfolio ? valuation.data?.totals : summary?.totals;
  const asOf = portfolio ? valuation.data?.as_of : summary?.as_of;
  const relevantGoals = goals.data?.filter(
    (goal) =>
      !portfolio ||
      goal.linked_portfolios.some((link) => link.id === portfolio.id),
  );
  const chartVersion =
    String(summaryQuery.dataUpdatedAt) + ":" + String(valuation.dataUpdatedAt);
  const noActivity =
    totals?.open_positions === 0 &&
    totals.xirr.flows_count === 0 &&
    Number(totals.cost_basis) === 0 &&
    Number(totals.realized_gain) === 0;
  const refresh = () => {
    void summaryQuery.refetch();
    if (portfolio) void valuation.refetch();
    void goals.refetch();
    if (plan) void risk.refetch();
  };

  function actionControl(kind: PortfolioAction, primary = false) {
    const Icon =
      kind === "record" ? Plus : kind === "import" ? FileSpreadsheet : null;
    const label = (
      <>
        {Icon && <Icon className="size-4" aria-hidden="true" />}
        {actionLabels[kind]}
      </>
    );
    const className = buttonClassName({
      variant: primary ? "default" : kind === "import" ? "outline" : "ghost",
      className: "px-3",
    });
    if (portfolio)
      return (
        <Link
          className={className}
          href={"/portfolios/" + portfolio.id + actionSuffix[kind]}
        >
          {label}
        </Link>
      );
    return (
      <button
        type="button"
        className={className}
        onClick={() => setAction(kind)}
      >
        {label}
      </button>
    );
  }

  return (
    <div className="workspace-page space-y-6 pb-12 lg:space-y-8 lg:pb-16">
      <header className="navika-ink relative isolate overflow-hidden rounded-lg">
        <NavikaArtwork
          scene="harbor"
          priority
          className="absolute inset-y-0 right-0 w-[68%] opacity-55 [mask-image:linear-gradient(to_right,transparent,black_66%)] sm:w-[55%] sm:opacity-100 sm:[mask-image:linear-gradient(to_right,transparent,black_36%)]"
          imageClassName="object-[73%_54%]"
        />
        <div className="relative flex min-h-[12rem] max-w-[66ch] flex-col justify-center px-5 py-7 sm:min-h-[14rem] sm:px-8 lg:px-10">
          <h1 className="max-w-[15ch] font-display text-[clamp(2.2rem,5vw,4.6rem)] font-medium leading-[1.02] tracking-[-.035em]">
            Mutual Fund Manager
          </h1>
          <p className="mt-3 max-w-[34ch] text-sm leading-relaxed text-[#e4ebdb] sm:text-lg">
            See how your holdings are performing and how close you are to your
            goals.
          </p>
        </div>
      </header>

      {portfolios.length > 0 && (
        <div className="workspace-panel flex flex-wrap items-center justify-between gap-3 px-4 py-3.5 sm:px-5">
          <div className="flex min-w-0 flex-wrap items-center gap-x-3 gap-y-2">
            <select
              aria-label="Portfolio scope"
              value={portfolio?.id ?? ""}
              onChange={(event) => setScope(event.target.value)}
              className={cn(selectStyle, "max-w-56")}
            >
              <option value="">All portfolios ({portfolios.length})</option>
              {portfolios.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.name}
                </option>
              ))}
            </select>
            {asOf && (
              <span className="text-xs text-muted-foreground">
                Latest holdings NAV{" "}
                <time dateTime={asOf}>{formatDate(asOf)}</time>
              </span>
            )}
            <NavSyncStatus />
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              aria-label="Refresh valuation"
              title="Refresh valuation"
              size="icon"
              variant="ghost"
              onClick={refresh}
              disabled={summaryQuery.isFetching || valuation.isFetching}
            >
              <RefreshCw className="size-4" />
            </Button>
            {actionControl("import")}
            {actionControl("record", true)}
          </div>
        </div>
      )}

      {summaryQuery.isError && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-destructive/25 bg-card px-4 py-3 text-sm"
        >
          <span>Couldn’t load portfolio valuation.</span>
          <Button type="button" variant="outline" size="sm" onClick={refresh}>
            Retry
          </Button>
        </div>
      )}
      {summaryQuery.isPending && (
        <div role="status" className="grid gap-4 lg:grid-cols-[2fr_1fr]">
          <span className="sr-only">Loading portfolios and valuations</span>
          <div aria-hidden="true" className="workspace-panel space-y-5 p-6">
            <div className="navika-skeleton h-4 w-28 rounded-full" />
            <div className="navika-skeleton h-10 w-48 max-w-full rounded-md" />
            <div className="navika-skeleton h-56 rounded-md" />
          </div>
          <div
            aria-hidden="true"
            className="workspace-panel hidden space-y-4 p-6 lg:block"
          >
            <div className="navika-skeleton h-6 w-36 rounded-md" />
            <div className="navika-skeleton h-32 rounded-md" />
            <div className="navika-skeleton h-16 rounded-md" />
          </div>
        </div>
      )}

      {summary && portfolios.length === 0 && (
        <section className="workspace-empty navika-mist min-h-[17rem]">
          <span className="mb-4 rounded-xl bg-secondary p-3 text-primary">
            <FolderPlus className="size-7" aria-hidden="true" />
          </span>
          <h2 className="text-xl font-semibold">No portfolios yet</h2>
          <p className="mt-2 max-w-sm text-sm text-muted-foreground">
            Create a portfolio, then record or import transactions to see
            current value, holdings, and performance.
          </p>
          <Link
            href="/portfolios?action=create"
            className={buttonClassName({ className: "mt-5" })}
          >
            <Plus className="size-4" /> Create portfolio
          </Link>
        </section>
      )}

      {summary && portfolios.length > 0 && (
        <>
          <div
            className="flex flex-wrap items-center gap-1.5 rounded-lg border border-border bg-card/65 p-1.5"
            aria-label="Manager views"
            role="group"
          >
            <button
              type="button"
              aria-pressed={!plan}
              onClick={() => setPlan(false)}
              className={cn(
                "rounded-md px-3 py-2 text-sm",
                !plan && "bg-secondary font-medium text-primary",
              )}
            >
              Holdings
            </button>
            {actionControl("transactions")}
            {actionControl("sips")}
            <button
              type="button"
              aria-pressed={plan}
              onClick={() => setPlan(true)}
              className={cn(
                "rounded-md px-3 py-2 text-sm",
                plan && "bg-secondary font-medium text-primary",
              )}
            >
              Plan
            </button>
          </div>
          {portfolio && valuation.isError && (
            <div
              role="alert"
              className="workspace-panel flex items-center justify-between gap-3 p-4 text-sm"
            >
              Couldn’t load this portfolio.
              <Button
                type="button"
                variant="outline"
                onClick={() => void valuation.refetch()}
              >
                Retry
              </Button>
            </div>
          )}
          {portfolio && valuation.isPending && (
            <div
              className="workspace-panel h-64 animate-pulse bg-muted"
              aria-label="Loading portfolio valuation"
              aria-busy="true"
            />
          )}

          {plan ? (
            <div className="grid gap-5 lg:grid-cols-2">
              <section className="workspace-panel p-5">
                <h2 className="flex items-center gap-2 font-semibold">
                  <Shield className="size-4 text-primary" /> Overall Risk
                  Profile
                </h2>
                <p className="mt-3 text-sm text-muted-foreground">
                  {risk.isPending
                    ? "Loading risk…"
                    : risk.isError
                      ? "Risk is temporarily unavailable."
                      : risk.data?.score != null
                        ? risk.data.score + " / 100 · " + risk.data.label
                        : "No open holdings to evaluate."}
                </p>
                <Link href="/risk" className={cn(textLink, "mt-4")}>
                  Risk & allocation <ArrowRight className="size-3.5" />
                </Link>
              </section>
              {!portfolio && (
                <AllocationDonut items={summary.allocation.by_asset_class} />
              )}
              {portfolio && (
                <Link
                  className="workspace-panel p-5 hover:border-primary"
                  href={"/portfolios/" + portfolio.id + "#allocation"}
                >
                  <h2 className="font-semibold">Target allocation</h2>
                  <p className="mt-2 text-sm text-muted-foreground">
                    Review targets and rebalancing for {portfolio.name}.
                  </p>
                </Link>
              )}
              <Link
                href="/goals"
                className="workspace-panel p-5 hover:border-primary"
              >
                <h2 className="font-semibold">Financial Goals</h2>
                <p className="mt-2 text-sm text-muted-foreground">
                  {relevantGoals?.length
                    ? relevantGoals.filter(
                        (goal) =>
                          goal.status === "on_track" ||
                          goal.status === "achieved",
                      ).length +
                      " on track out of " +
                      relevantGoals.length +
                      (relevantGoals.length === 1 ? " goal" : " goals")
                    : "Review goals, linked investments, and projection assumptions."}
                </p>
              </Link>
            </div>
          ) : (
            totals && (
              <div className="grid gap-6 lg:grid-cols-[minmax(0,1.95fr)_minmax(0,1fr)]">
                <div className="workspace-panel p-5 sm:p-7 xl:p-8">
                  {noActivity ? (
                    <div className="flex min-h-52 flex-col items-center justify-center gap-3 text-center">
                      <h2 className="text-lg font-semibold">
                        {portfolio
                          ? "This portfolio has no transactions"
                          : "No investment activity yet"}
                      </h2>
                      <p className="max-w-sm text-sm text-muted-foreground">
                        Record or import transactions to start tracking your
                        holdings and valuation.
                      </p>
                      <div className="flex flex-wrap justify-center gap-2">
                        {actionControl("record", true)}
                        {actionControl("import")}
                      </div>
                    </div>
                  ) : (
                    <>
                      <Balance totals={totals} />
                      {trendPortfolio && (
                        <div className="pt-6">
                          {!portfolio && portfolios.length > 1 && (
                            <label className="mb-2 flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
                              Chart portfolio
                              <select
                                value={trendPortfolio.id}
                                onChange={(event) =>
                                  setTrend(event.target.value)
                                }
                                className={cn(
                                  selectStyle,
                                  "h-7 max-w-44 text-xs",
                                )}
                              >
                                {portfolios.map((item) => (
                                  <option key={item.id} value={item.id}>
                                    {item.name}
                                  </option>
                                ))}
                              </select>
                            </label>
                          )}
                          <ValueSeriesChart
                            key={trendPortfolio.id}
                            embedded
                            portfolioId={trendPortfolio.id}
                            seriesName={trendPortfolio.name}
                            title="Performance"
                            refreshKey={chartVersion}
                          />
                        </div>
                      )}
                    </>
                  )}
                </div>
                {!noActivity && (
                  <div className="lg:col-span-2 lg:row-start-2">
                    <Holdings
                      key={portfolio?.id ?? "all"}
                      summary={summary}
                      valuation={valuation.data}
                      scoped={Boolean(portfolio)}
                      portfolioId={portfolio?.id}
                    />
                  </div>
                )}
                <aside className="flex min-w-0 flex-col gap-5 lg:col-start-2 lg:row-start-1">
                  <section className="workspace-panel navika-mist relative isolate overflow-hidden p-5 sm:p-6">
                    <div className="relative mb-5 flex min-h-[7.5rem] max-w-[65%] flex-col items-start justify-end gap-2">
                      <h2 className="workspace-section-title">
                        Financial goals
                      </h2>
                      <Link href="/goals" className={textLink}>
                        View all goals <ArrowRight className="size-3.5" />
                      </Link>
                    </div>
                    <NavikaArtwork
                      scene="beacon"
                      className="absolute right-2 top-0 -z-10 h-36 w-[45%] max-w-44"
                    />
                    {goals.isPending ? (
                      <div
                        aria-label="Loading goals"
                        className="h-20 animate-pulse rounded-lg bg-muted"
                      />
                    ) : goals.isError ? (
                      <p className="text-sm text-muted-foreground">
                        Couldn’t load goals.{" "}
                        <button
                          className={textLink}
                          onClick={() => void goals.refetch()}
                        >
                          Retry
                        </button>
                      </p>
                    ) : relevantGoals?.length ? (
                      <div className="space-y-3">
                        {relevantGoals.slice(0, 2).map((goal) => (
                          <GoalPreview key={goal.id ?? goal.name} goal={goal} />
                        ))}
                      </div>
                    ) : (
                      <div className="rounded-md border bg-card/90 p-4">
                        <p className="text-sm text-muted-foreground">
                          {portfolio
                            ? "No goals are linked to this portfolio."
                            : "Link investments to a financial goal and track what you’ve set aside."}
                        </p>
                        <Link
                          href="/goals?action=create"
                          className={cn(textLink, "mt-3")}
                        >
                          Create goal <ArrowRight className="size-3.5" />
                        </Link>
                      </div>
                    )}
                  </section>
                  {(totals.stale_positions > 0 ||
                    totals.fallback_positions > 0) && (
                    <section className="workspace-panel navika-clay flex items-start justify-between gap-3 p-5">
                      <div>
                        <h2 className="flex items-center gap-1.5 text-xs font-semibold text-[var(--navika-teak)]">
                          <CircleAlert className="size-4" /> Needs attention
                        </h2>
                        {totals.stale_positions > 0 && (
                          <p className="mt-1 text-xs text-muted-foreground">
                            {totals.stale_positions} position(s) have NAV data
                            older than seven days.
                          </p>
                        )}
                        {totals.fallback_positions > 0 && (
                          <p className="mt-1 text-xs text-muted-foreground">
                            {totals.fallback_positions} position(s) use cost
                            basis because an official NAV is unavailable. These
                            positions are excluded from XIRR.
                          </p>
                        )}
                      </div>
                      <Link
                        href={
                          portfolio
                            ? "/portfolios/" + portfolio.id + "#holdings"
                            : "/portfolios"
                        }
                        className={textLink}
                      >
                        Review <ArrowRight className="size-3.5" />
                      </Link>
                    </section>
                  )}
                  <ManagerAllocation
                    summary={summary}
                    valuation={portfolio ? valuation.data : undefined}
                    portfolioId={portfolio?.id}
                  />
                </aside>
              </div>
            )
          )}
        </>
      )}

      {summary && <ManagerNextSteps />}

      <Dialog
        open={Boolean(action)}
        onOpenChange={(open) => {
          if (!open) setAction(undefined);
        }}
      >
        <DialogContent>
          <DialogTitle>
            {action ? actionLabels[action] : "Choose a portfolio"}
          </DialogTitle>
          <DialogDescription>
            Choose the portfolio you want to work with.
          </DialogDescription>
          <div className="grid gap-2">
            {action &&
              portfolios.map((item) => (
                <Link
                  onClick={() => setAction(undefined)}
                  key={item.id}
                  href={"/portfolios/" + item.id + actionSuffix[action]}
                  className={buttonClassName({
                    variant: "outline",
                    className: "justify-between",
                  })}
                >
                  {item.name}
                  <ArrowRight className="size-4" aria-hidden="true" />
                </Link>
              ))}
          </div>
        </DialogContent>
      </Dialog>
    </div>
  );
}
