"use client";

import * as React from "react";
import { useEffect, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useInfiniteQuery } from "@tanstack/react-query";
import { PanelRight, Search } from "lucide-react";
import { FundFilters, type FilterState } from "@/components/funds/fund-filters";
import { FundProfile } from "@/components/funds/fund-profile";
import { NavSyncStatus } from "@/components/funds/nav-sync-status";
import { NavikaArtwork } from "@/components/navika-artwork";
import { Button } from "@/components/ui/button";
import { useDebounce } from "@/hooks/use-debounce";
import {
  formatDateString,
  formatNav,
  getAssetClassBadge,
  getOptionBadge,
  getPlanBadge,
} from "@/lib/format";
import { fundsApi } from "@/lib/funds-api";
import { cn } from "@/lib/utils";

const pageSize = 20;
const defaultFilters: FilterState = { assetClass: "", plan: "", option: "" };

export default function FundsPage() {
  const query = useSearchParams()?.get("q") ?? "";
  return <FundExplorer key={query} initialQuery={query} />;
}

function FundExplorer({ initialQuery }: { initialQuery: string }) {
  const [query, setQuery] = useState(initialQuery);
  const [filters, setFilters] = useState(defaultFilters);
  const [preview, setPreview] = useState<number>();
  const [canPreview, setCanPreview] = useState(false);
  useEffect(() => {
    const viewport = window.matchMedia("(min-width: 1280px)");
    const sync = () => setCanPreview(viewport.matches);
    sync();
    viewport.addEventListener("change", sync);
    return () => viewport.removeEventListener("change", sync);
  }, []);
  const debouncedQuery = useDebounce(query.trim(), 300);
  const search = useInfiniteQuery({
    queryKey: [
      "funds-search",
      debouncedQuery,
      filters.assetClass,
      filters.plan,
      filters.option,
    ],
    initialPageParam: 0,
    queryFn: ({ pageParam }) => {
      const params = new URLSearchParams({
        limit: String(pageSize),
        offset: String(pageParam),
      });
      if (debouncedQuery) params.set("q", debouncedQuery);
      if (filters.assetClass) params.set("asset_class", filters.assetClass);
      if (filters.plan) params.set("plan", filters.plan);
      if (filters.option) params.set("option", filters.option);
      return fundsApi.searchFunds(params);
    },
    getNextPageParam: (lastPage, pages) =>
      lastPage.has_more ? pages.length * pageSize : undefined,
    staleTime: 30_000,
  });
  const funds = search.data?.pages.flatMap((page) => page.items) ?? [];
  const selected =
    funds.find((fund) => fund.scheme_code === preview) ?? funds[0];

  return (
    <div className="workspace-page space-y-6">
      <div className="workspace-panel navika-mist relative isolate flex min-h-32 items-center justify-between gap-3 overflow-hidden px-5 py-6 sm:px-7">
        <div className="relative z-10 min-w-0">
          <h1 className="workspace-title">Explore Mutual Funds</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Search AMFI schemes and review published NAV and scheme details.
          </p>
          <div className="mt-3">
            <NavSyncStatus />
          </div>
        </div>
        <NavikaArtwork
          scene="gauge"
          className="hidden h-28 w-40 shrink-0 sm:block lg:h-32 lg:w-52"
        />
      </div>
      <div className="workspace-panel space-y-4 p-5">
        <label className="relative block">
          <Search
            className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
            aria-hidden="true"
          />
          <span className="sr-only">
            Search by fund name, AMFI scheme code, or ISIN
          </span>
          <input
            type="text"
            placeholder="Search by fund name, AMFI scheme code, or ISIN..."
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setPreview(undefined);
            }}
            className="workspace-subtle h-10 w-full rounded-[10px] border pl-9 pr-3 text-sm placeholder:text-muted-foreground"
          />
        </label>
        <FundFilters
          filters={filters}
          onChange={(updated) => {
            setFilters(updated);
            setPreview(undefined);
          }}
          disabled={search.isPending}
        />
      </div>

      <div
        className={cn(
          "grid items-start gap-4",
          selected && "xl:grid-cols-[minmax(0,7fr)_minmax(0,5fr)]",
        )}
      >
        <section className="workspace-panel overflow-hidden">
          <h2 className="workspace-section-title border-b px-5 py-4 sm:px-6">
            Matching schemes
          </h2>
          {search.isPending ? (
            <div
              aria-busy="true"
              aria-label="Loading schemes"
              className="space-y-3 p-4"
            >
              {[0, 1, 2, 3].map((item) => (
                <div
                  key={item}
                  className="h-12 animate-pulse rounded-md bg-muted"
                />
              ))}
            </div>
          ) : (
            <>
              {funds.length > 0 ? (
                <ul className="divide-y">
                  {funds.map((fund) => (
                    <li
                      key={fund.scheme_code}
                      className={cn(
                        "flex items-center gap-2 px-4 py-3.5 transition-colors hover:bg-secondary/40 sm:px-5",
                        selected?.scheme_code === fund.scheme_code &&
                          "xl:bg-secondary",
                      )}
                    >
                      <div className="min-w-0 flex-1">
                        <Link
                          href={"/funds/" + fund.scheme_code}
                          className="block text-sm font-medium hover:text-primary hover:underline"
                        >
                          {fund.name}
                        </Link>
                        <p className="mt-1 break-words text-xs text-muted-foreground">
                          AMFI {fund.scheme_code} · {fund.amc}
                        </p>
                        <p className="mt-0.5 text-xs text-muted-foreground">
                          {getAssetClassBadge(fund.asset_class).label} ·{" "}
                          {getPlanBadge(fund.plan_type).label} ·{" "}
                          {getOptionBadge(fund.option_type).label}
                        </p>
                      </div>
                      <div className="workspace-number shrink-0 text-right text-sm">
                        <p className="font-medium">
                          {formatNav(fund.latest_nav)}
                        </p>
                        <p className="text-[11px] text-muted-foreground">
                          {formatDateString(fund.latest_nav_date)}
                        </p>
                      </div>
                      <Button
                        type="button"
                        size="icon"
                        variant="ghost"
                        aria-label={"Preview " + fund.name}
                        aria-pressed={
                          selected?.scheme_code === fund.scheme_code
                        }
                        onClick={() => setPreview(fund.scheme_code)}
                        className="hidden shrink-0 xl:inline-flex"
                      >
                        <PanelRight className="size-4" />
                      </Button>
                    </li>
                  ))}
                </ul>
              ) : (
                !search.isError && (
                  <p className="p-8 text-center text-sm text-muted-foreground">
                    No mutual funds found. Try a different search or clear your
                    filters.
                  </p>
                )
              )}
              {search.isError && (
                <div
                  role="alert"
                  className="flex flex-wrap items-center justify-between gap-2 p-4 text-sm"
                >
                  <p>Couldn’t load funds.</p>
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() =>
                      void (search.isFetchNextPageError
                        ? search.fetchNextPage()
                        : search.refetch())
                    }
                  >
                    Retry
                  </Button>
                </div>
              )}
              {search.hasNextPage && !search.isFetchNextPageError && (
                <div className="border-t p-3 text-center">
                  <Button
                    variant="outline"
                    size="sm"
                    onClick={() => void search.fetchNextPage()}
                    disabled={search.isFetchingNextPage}
                  >
                    {search.isFetchingNextPage ? "Loading…" : "Load more"}
                  </Button>
                </div>
              )}
            </>
          )}
        </section>
        {selected && canPreview && (
          <aside aria-label="Fund preview" className="hidden min-w-0 xl:block">
            <FundProfile
              key={selected.scheme_code}
              schemeCode={selected.scheme_code}
              compact
            />
          </aside>
        )}
      </div>
    </div>
  );
}
