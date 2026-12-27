"use client";

import * as React from "react";
import { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  ArrowUpRight,
  FileSpreadsheet,
  FolderPlus,
  Loader2,
  Trash2,
} from "lucide-react";

import { portfoliosApi, type PortfolioSummary } from "@/lib/portfolios-api";
import { NavikaArtwork } from "@/components/navika-artwork";
import { ImportHistory } from "@/components/imports/import-history";
import { useWorkspaceAction } from "@/hooks/use-workspace-action";
import { getValuationSummary } from "@/lib/valuation-api";
import { formatXirrPercent } from "@/components/valuation/valuation-cards";
import { formatDateString, formatInr, formatSignedGain } from "@/lib/format";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button, buttonClassName } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";

export default function PortfoliosPage() {
  const queryClient = useQueryClient();
  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [importChooserOpen, setImportChooserOpen] = useState(false);
  const [historyId, setHistoryId] = useState("");
  useWorkspaceAction((action) => {
    if (action !== "create") return false;
    setIsCreateOpen(true);
    return true;
  });
  const [newName, setNewName] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  const [deletingId, setDeletingId] = useState<string | null>(null);

  const {
    data: portfolios = [],
    isLoading,
    error,
  } = useQuery<PortfolioSummary[]>({
    queryKey: ["portfolios"],
    queryFn: portfoliosApi.list,
  });

  const { data: valuation, isPending: loadingValuation } = useQuery({
    queryKey: ["manager", "valuation"],
    queryFn: getValuationSummary,
    enabled: portfolios.length > 0,
    staleTime: 0,
    refetchOnMount: "always",
  });
  const historyPortfolio =
    portfolios.find((portfolio) => portfolio.id === historyId) ?? portfolios[0];

  const createMutation = useMutation({
    mutationFn: () =>
      portfoliosApi.create({
        name: newName.trim(),
        description: newDesc.trim() || undefined,
      }),
    onSuccess: async () => {
      await queryClient.cancelQueries({
        queryKey: ["portfolios"],
        exact: true,
      });
      await queryClient.invalidateQueries({ queryKey: ["portfolios"] });
      void queryClient.invalidateQueries({ queryKey: ["manager"] });
      setIsCreateOpen(false);
      setNewName("");
      setNewDesc("");
      setFormError(null);
    },
    onError: (err: { message?: string }) => {
      setFormError(err.message || "Failed to create portfolio");
    },
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => portfoliosApi.delete(id),
    onSuccess: async () => {
      await queryClient.cancelQueries({
        queryKey: ["portfolios"],
        exact: true,
      });
      await queryClient.invalidateQueries({ queryKey: ["portfolios"] });
      void queryClient.invalidateQueries({ queryKey: ["manager"] });
      setDeletingId(null);
    },
    onError: (err: { message?: string }) => {
      alert(err.message || "Failed to delete portfolio");
      setDeletingId(null);
    },
  });

  const handleCreateSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!newName.trim()) {
      setFormError("Portfolio name is required");
      return;
    }
    setFormError(null);
    createMutation.mutate();
  };

  return (
    <div className="workspace-page space-y-4">
      <div className="workspace-panel navika-mist flex flex-col gap-4 p-5 sm:flex-row sm:items-center sm:justify-between sm:p-7">
        <div>
          <h1 className="workspace-title">Portfolios</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {portfolios.length}{" "}
            {portfolios.length === 1 ? "portfolio" : "portfolios"}
            {valuation?.as_of &&
              " · As of " + formatDateString(valuation.as_of)}
          </p>
        </div>

        <NavikaArtwork
          scene="chart"
          className="ml-auto hidden h-24 w-40 shrink-0 md:block lg:mr-4 lg:h-28 lg:w-52"
        />
        <div className="flex flex-wrap gap-2">
          {portfolios.length > 0 && (
            <Button
              type="button"
              variant="outline"
              onClick={() => setImportChooserOpen(true)}
            >
              <FileSpreadsheet className="size-4" /> Import Excel
            </Button>
          )}
          <Dialog open={isCreateOpen} onOpenChange={setIsCreateOpen}>
            <Button
              onClick={() => setIsCreateOpen(true)}
              className="inline-flex items-center gap-2"
            >
              <FolderPlus className="h-4 w-4" />
              <span>Create Portfolio</span>
            </Button>
            <DialogContent>
              <form onSubmit={handleCreateSubmit}>
                <DialogHeader>
                  <DialogTitle>Create New Portfolio</DialogTitle>
                  <DialogDescription>
                    Give your portfolio a distinct name to organize your
                    investments.
                  </DialogDescription>
                </DialogHeader>

                <div className="space-y-4 py-4">
                  {formError && (
                    <Alert variant="destructive">
                      <AlertCircle className="h-4 w-4" />
                      <AlertTitle>Error</AlertTitle>
                      <AlertDescription>{formError}</AlertDescription>
                    </Alert>
                  )}

                  <div className="space-y-2">
                    <Label htmlFor="portfolio-name">Portfolio Name *</Label>
                    <Input
                      id="portfolio-name"
                      placeholder="e.g. Retirement 2045 or Core Wealth"
                      value={newName}
                      onChange={(e) => setNewName(e.target.value)}
                      required
                    />
                  </div>

                  <div className="space-y-2">
                    <Label htmlFor="portfolio-desc">
                      Description (Optional)
                    </Label>
                    <Input
                      id="portfolio-desc"
                      placeholder="Short description of this portfolio's objective"
                      value={newDesc}
                      onChange={(e) => setNewDesc(e.target.value)}
                    />
                  </div>
                </div>

                <DialogFooter>
                  <Button
                    type="button"
                    variant="outline"
                    onClick={() => setIsCreateOpen(false)}
                  >
                    Cancel
                  </Button>
                  <Button type="submit" disabled={createMutation.isPending}>
                    {createMutation.isPending ? (
                      <>
                        <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                        Creating...
                      </>
                    ) : (
                      "Create Portfolio"
                    )}
                  </Button>
                </DialogFooter>
              </form>
            </DialogContent>
          </Dialog>
        </div>
        <Dialog open={importChooserOpen} onOpenChange={setImportChooserOpen}>
          <DialogContent>
            <DialogTitle>Import Excel</DialogTitle>
            <DialogDescription>
              Choose a portfolio to receive the transactions.
            </DialogDescription>
            <div className="grid gap-2">
              {portfolios.map((portfolio) => (
                <Link
                  key={portfolio.id}
                  href={"/portfolios/" + portfolio.id + "?action=import"}
                  onClick={() => setImportChooserOpen(false)}
                  className={buttonClassName({
                    variant: "outline",
                    className: "justify-between",
                  })}
                >
                  {portfolio.name}
                  <ArrowUpRight className="size-4" />
                </Link>
              ))}
            </div>
          </DialogContent>
        </Dialog>
      </div>

      {error && (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Error Loading Portfolios</AlertTitle>
          <AlertDescription>
            {(error as { message?: string }).message ||
              "Unable to retrieve your portfolios."}
          </AlertDescription>
        </Alert>
      )}

      {isLoading ? (
        <div className="grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-3">
          {[1, 2, 3].map((i) => (
            <Card key={i} className="animate-pulse">
              <CardHeader className="h-28 bg-muted/40" />
              <CardContent className="h-20" />
            </Card>
          ))}
        </div>
      ) : portfolios.length === 0 ? (
        <Card className="navika-sand relative isolate overflow-hidden px-6 py-12 text-center sm:p-12">
          <NavikaArtwork
            scene="beacon"
            className="absolute -bottom-5 right-1 -z-10 hidden h-48 w-52 opacity-80 lg:block"
          />
          <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-full bg-primary/10 text-primary">
            <FolderPlus className="h-8 w-8" />
          </div>
          <h3 className="mt-4 text-lg font-semibold">
            No portfolios created yet
          </h3>
          <p className="mt-2 text-sm text-muted-foreground">
            Create your first portfolio to start recording transactions,
            tracking holdings, and configuring target allocations.
          </p>
          <Button
            onClick={() => setIsCreateOpen(true)}
            className="mt-6 inline-flex items-center gap-2"
          >
            <FolderPlus className="h-4 w-4" />
            <span>Create Portfolio</span>
          </Button>
        </Card>
      ) : (
        <>
          {loadingValuation && (
            <div
              role="status"
              className="workspace-panel min-h-[6rem] animate-pulse p-5 text-sm text-muted-foreground"
            >
              Loading combined valuation…
            </div>
          )}
          {valuation && (
            <div className="workspace-panel workspace-number grid grid-cols-2 items-center gap-4 p-5 xl:grid-cols-[2fr_1fr_1fr_1fr]">
              <div className="col-span-2 xl:col-span-1">
                <p className="text-xs text-muted-foreground">
                  Combined portfolio value
                </p>
                <p className="font-display text-4xl font-medium tracking-tight">
                  {formatInr(valuation.totals.current_value)}
                </p>
              </div>
              <div>
                <p className="text-xs text-muted-foreground">
                  Total cost basis
                </p>
                <p className="font-medium">
                  {formatInr(valuation.totals.cost_basis)}
                </p>
              </div>
              <div>
                <p className="text-xs text-muted-foreground">Unrealized gain</p>
                <p className="font-medium">
                  {formatSignedGain(
                    valuation.totals.unrealized_gain,
                    valuation.totals.unrealized_gain_pct,
                  )}
                </p>
              </div>
              <div>
                <p className="text-xs text-muted-foreground">Combined XIRR</p>
                <p className="font-medium">
                  {formatXirrPercent(valuation.totals.xirr.rate)}
                </p>
              </div>
            </div>
          )}
          <div className="grid gap-4 lg:grid-cols-2">
            {portfolios.map((portfolio) => {
              const performance = valuation?.portfolios.find(
                (item) => item.id === portfolio.id,
              );
              return (
                <Card key={portfolio.id}>
                  <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-2 space-y-0 p-5 pb-3">
                    <div className="min-w-0">
                      <CardTitle className="text-lg">
                        <Link
                          href={"/portfolios/" + portfolio.id}
                          className="hover:text-primary hover:underline"
                        >
                          {portfolio.name}
                        </Link>
                      </CardTitle>
                      <CardDescription className="mt-1">
                        {portfolio.description ||
                          "Created " +
                            formatDateString(portfolio.created_at.slice(0, 10))}
                      </CardDescription>
                    </div>
                    <Link
                      href={
                        "/dashboard?portfolio=" +
                        encodeURIComponent(portfolio.id)
                      }
                      className={buttonClassName({
                        variant: "outline",
                        size: "sm",
                      })}
                    >
                      Open in Manager <ArrowUpRight className="size-3.5" />
                    </Link>
                  </CardHeader>
                  {performance && (
                    <CardContent className="px-5 pb-3">
                      <dl className="workspace-number grid grid-cols-2 gap-3 border-y py-3 text-sm sm:grid-cols-4">
                        <div>
                          <dt className="text-xs text-muted-foreground">
                            Current value
                          </dt>
                          <dd className="font-medium">
                            {formatInr(performance.current_value)}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-xs text-muted-foreground">
                            Cost basis
                          </dt>
                          <dd>{formatInr(performance.cost_basis)}</dd>
                        </div>
                        <div>
                          <dt className="text-xs text-muted-foreground">
                            Unrealized gain
                          </dt>
                          <dd>
                            {formatSignedGain(
                              performance.unrealized_gain,
                              performance.unrealized_gain_pct,
                            )}
                          </dd>
                        </div>
                        <div>
                          <dt className="text-xs text-muted-foreground">
                            XIRR
                          </dt>
                          <dd>{formatXirrPercent(performance.xirr.rate)}</dd>
                        </div>
                      </dl>
                    </CardContent>
                  )}
                  <CardFooter className="flex flex-wrap items-center gap-2 px-5 pb-4">
                    <Link
                      href={"/portfolios/" + portfolio.id + "?action=record"}
                      className={buttonClassName({
                        variant: "outline",
                        size: "sm",
                      })}
                    >
                      Record transaction
                    </Link>
                    <Link
                      href={"/portfolios/" + portfolio.id + "#imports"}
                      className={buttonClassName({
                        variant: "outline",
                        size: "sm",
                      })}
                    >
                      Excel batches
                    </Link>
                    <Button
                      type="button"
                      variant="ghost"
                      size="icon"
                      onClick={() => setDeletingId(portfolio.id)}
                      className="ml-auto text-destructive"
                      aria-label={"Delete " + portfolio.name}
                      title="Delete portfolio"
                    >
                      <Trash2 className="size-4" />
                    </Button>
                  </CardFooter>
                </Card>
              );
            })}
          </div>
          {historyPortfolio && (
            <div className="space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h2 className="text-lg font-semibold">
                  Recent Excel import batches
                </h2>
                <select
                  aria-label="Import history portfolio"
                  value={historyPortfolio.id}
                  onChange={(event) => setHistoryId(event.target.value)}
                  className="h-9 max-w-56 rounded-[10px] border bg-card px-3 text-sm"
                >
                  {portfolios.map((portfolio) => (
                    <option key={portfolio.id} value={portfolio.id}>
                      {portfolio.name}
                    </option>
                  ))}
                </select>
              </div>
              <ImportHistory
                key={historyPortfolio.id}
                portfolioId={historyPortfolio.id}
              />
            </div>
          )}
        </>
      )}
      <Dialog
        open={Boolean(deletingId)}
        onOpenChange={(open) => {
          if (!open && !deleteMutation.isPending) setDeletingId(null);
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete Portfolio</DialogTitle>
            <DialogDescription>
              This permanently deletes{" "}
              {portfolios.find((item) => item.id === deletingId)?.name ||
                "this portfolio"}{" "}
              and its transaction records.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              disabled={deleteMutation.isPending}
              onClick={() => setDeletingId(null)}
            >
              Cancel
            </Button>
            <Button
              type="button"
              variant="destructive"
              disabled={deleteMutation.isPending || !deletingId}
              onClick={() => {
                if (deletingId) deleteMutation.mutate(deletingId);
              }}
            >
              {deleteMutation.isPending ? "Deleting..." : "Delete Portfolio"}
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
