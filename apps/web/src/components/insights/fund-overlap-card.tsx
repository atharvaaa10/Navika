"use client";

import * as React from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Layers3, RefreshCw } from "lucide-react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button, buttonClassName } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { formatDate, formatPercent } from "@/lib/format";
import { getPortfolioFundOverlap } from "@/lib/insights-api";

const sourceLabels = {
  available: "Holdings read",
  missing: "Factsheet needed",
  processing: "Processing PDF",
  unreadable: "No readable holdings table",
};

export function FundOverlapCard({ portfolioId }: { portfolioId: string }) {
  const { data, isLoading, isFetching, isError, refetch } = useQuery({
    queryKey: ["fund-overlap", portfolioId],
    queryFn: () => getPortfolioFundOverlap(portfolioId),
    staleTime: 0,
    retry: false,
  });
  const fundsByCode = new Map(data?.sources.map((fund) => [fund.scheme_code, fund]));

  return (
    <Card id="fund-overlap" className="scroll-mt-24">
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3 space-y-0">
        <div>
          <CardTitle className="flex items-center gap-2 text-lg">
            <Layers3 aria-hidden="true" className="size-5 text-primary" /> Fund overlap
          </CardTitle>
          <CardDescription className="mt-1">See which securities your funds share and how much of your portfolio they represent.</CardDescription>
        </div>
        <Button type="button" size="sm" variant="outline" disabled={isFetching} onClick={() => void refetch()}>
          <RefreshCw aria-hidden="true" className={`size-4 ${isFetching ? "animate-spin motion-reduce:animate-none" : ""}`} />
          Refresh overlap
        </Button>
      </CardHeader>
      <CardContent className="space-y-5">
        {isLoading && <p role="status" className="text-sm text-muted-foreground">Checking holdings and linked factsheets…</p>}
        {isError && (
          <Alert variant="destructive"><AlertDescription>Fund overlap couldn’t be loaded. Try refreshing.</AlertDescription></Alert>
        )}
        {data?.total_funds === 0 && (
          <p className="rounded-lg border border-dashed p-4 text-sm text-muted-foreground">Add an open fund holding to start tracking its disclosed securities.</p>
        )}
        {!!data?.total_funds && (
          <>
            <dl className="grid grid-cols-2 gap-3 sm:grid-cols-3">
              <div className="rounded-lg border bg-muted/25 p-3">
                <dt className="text-xs text-muted-foreground">Funds with holdings data</dt>
                <dd className="mt-1 text-lg font-semibold tabular-nums">{data.covered_funds} of {data.total_funds}</dd>
              </div>
              <div className="rounded-lg border bg-muted/25 p-3">
                <dt className="text-xs text-muted-foreground">Portfolio covered</dt>
                <dd className="mt-1 text-lg font-semibold tabular-nums">{data.covered_funds ? formatPercent(data.recognized_pct) : "—"}</dd>
              </div>
              <div className="col-span-2 rounded-lg border border-primary/15 bg-primary/5 p-3 sm:col-span-1">
                <dt className="text-xs text-muted-foreground">Known shared exposure</dt>
                <dd className="mt-1 text-lg font-semibold tabular-nums">{data.shared_exposure_pct === null ? "—" : formatPercent(data.shared_exposure_pct)}</dd>
              </div>
            </dl>

            {data.covered_funds < 2 ? (
              <p className="rounded-lg border border-dashed p-4 text-sm text-muted-foreground">
                {data.total_funds < 2
                  ? "Overlap needs at least two open funds. You can still see sector exposure for a linked factsheet."
                  : "Link a factsheet with a holdings table to at least two open funds. Use a PDF for one scheme and enter the date printed on the factsheet."}
              </p>
            ) : (
              <p className="text-xs leading-relaxed text-muted-foreground">
                Estimates apply each factsheet’s weights to your portfolio values{data.valuation_as_of ? ` as of ${formatDate(data.valuation_as_of)}` : ""}. Coverage can be partial, and disclosure dates can differ across funds.
                {data.sources.some((source) => source.estimated_value && source.state === "available") && " Cost is used for positions without a published NAV."}
              </p>
            )}

            {data.shared_security_count === 0 && (
              <p className="rounded-lg border border-dashed p-4 text-sm text-muted-foreground">No shared securities were found in the holdings these factsheets disclose.</p>
            )}

            {data.securities.length > 0 && (
              <section className="space-y-2" aria-label="Shared securities">
                <h3 className="text-sm font-semibold">Shared securities</h3>
                <p className="text-xs text-muted-foreground">
                  {data.shared_security_count === data.securities.length
                    ? `${data.shared_security_count} found across the available factsheets.`
                    : `Showing the top ${data.securities.length} of ${data.shared_security_count ?? 0} by portfolio exposure.`}
                </p>
                <div className="rounded-lg border">
                  <Table aria-label="Shared securities" className="min-w-[500px]">
                    <TableHeader><TableRow>
                      <TableHead scope="col">Security</TableHead><TableHead scope="col">Fund weight and page</TableHead>
                      <TableHead scope="col" className="text-right">Portfolio weight</TableHead>
                    </TableRow></TableHeader>
                    <TableBody>{data.securities.map((security) => (
                      <TableRow key={security.isin ?? `${security.name}-${security.funds.map((item) => item.scheme_code).join("-")}`}>
                        <TableCell className="text-sm font-medium">{security.name}{security.isin && <div className="mt-1 text-xs font-normal text-muted-foreground">{security.isin}</div>}</TableCell>
                        <TableCell className="space-y-1 text-xs text-muted-foreground">
                          {security.funds.map((item) => {
                            const source = fundsByCode.get(item.scheme_code);
                            return <div key={item.scheme_code}>{source?.fund_name} · {formatPercent(item.weight_pct)} · {source?.disclosure ? (
                              <Link className="font-medium text-primary underline underline-offset-2" href={`/documents?highlight=${source.disclosure.id}`} aria-label={`${source.fund_name} factsheet, page ${item.page}`}>p. {item.page}</Link>
                            ) : `p. ${item.page}`}</div>;
                          })}
                        </TableCell>
                        <TableCell className="text-right font-semibold tabular-nums">{formatPercent(security.portfolio_pct)}</TableCell>
                      </TableRow>
                    ))}</TableBody>
                  </Table>
                </div>
              </section>
            )}

            <div className="grid gap-4 lg:grid-cols-2">
              {data.covered_funds > 0 && data.sectors.length === 0 && (
                <p className="rounded-lg border border-dashed p-3 text-xs text-muted-foreground">These holdings tables do not include readable sector labels.</p>
              )}
              {data.sectors.length > 0 && (
                <section className="space-y-3 rounded-lg border p-4" aria-label="Reported sector exposure">
                  <h3 className="text-sm font-semibold">Reported sector exposure</h3>
                  <p className="text-xs text-muted-foreground">Sector labels cover {formatPercent(data.sector_coverage_pct)} of the portfolio.</p>
                  <ul className="space-y-2.5">
                    {data.sectors.map((sector) => (
                      <li key={sector.name} className="space-y-1">
                        <div className="flex justify-between gap-2 text-xs"><span>{sector.name}</span><span className="font-medium tabular-nums">{formatPercent(sector.portfolio_pct)}</span></div>
                        <div aria-hidden="true" className="h-1.5 overflow-hidden rounded-full bg-muted"><div className="h-full rounded-full bg-primary/65" style={{ width: `${Math.min(100, Number(sector.portfolio_pct))}%` }} /></div>
                      </li>
                    ))}
                  </ul>
                </section>
              )}
              {data.fund_pairs.length > 0 && (
                <section className="space-y-3 rounded-lg border p-4" aria-label="Highest fund-pair overlap">
                  <h3 className="text-sm font-semibold">Highest fund-pair overlap</h3>
                  <p className="text-xs text-muted-foreground">Adds the smaller of the two disclosed weights for each shared security.</p>
                  <ul className="divide-y">
                    {data.fund_pairs.map((pair) => (
                      <li key={`${pair.first_code}-${pair.second_code}`} className="flex justify-between gap-3 py-2 text-xs first:pt-0">
                        <span>{fundsByCode.get(pair.first_code)?.fund_name}<br />{fundsByCode.get(pair.second_code)?.fund_name}</span>
                        <span className="shrink-0 text-right tabular-nums"><strong>{formatPercent(pair.overlap_pct)}</strong><br /><span className="text-muted-foreground">{pair.shared_count} shared</span></span>
                      </li>
                    ))}
                  </ul>
                </section>
              )}
            </div>

            <section aria-label="Factsheet sources" className="space-y-2">
              <h3 className="text-sm font-semibold">Factsheet sources</h3>
              <ul className="divide-y rounded-lg border px-3">
                {data.sources.map((source) => (
                  <li key={source.scheme_code} className="flex flex-wrap items-center justify-between gap-2 py-3">
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2"><span className="text-sm font-medium">{source.fund_name}</span><Badge variant="outline">{sourceLabels[source.state]}</Badge></div>
                      {source.disclosure && (
                        <p className="text-xs text-muted-foreground">
                          <Link className="font-medium text-primary underline underline-offset-2" href={`/documents?highlight=${source.disclosure.id}`}>{source.disclosure.title}</Link>
                          {source.disclosure.as_of_date ? ` · ${formatDate(source.disclosure.as_of_date)}` : " · Disclosure date unavailable"}
                          {source.holdings_weight_pct !== null && ` · ${formatPercent(source.holdings_weight_pct)} of fund read`}
                        </p>
                      )}
                    </div>
                    {source.state !== "available" && source.state !== "processing" && (
                      <Link href={`/documents?uploadFor=${source.scheme_code}`} className={buttonClassName({ variant: "outline", size: "sm" })} aria-label={`Upload factsheet for ${source.fund_name}`}>Upload factsheet</Link>
                    )}
                  </li>
                ))}
              </ul>
            </section>
          </>
        )}
      </CardContent>
    </Card>
  );
}
