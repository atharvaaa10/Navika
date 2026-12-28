"use client";

import * as React from "react";
import { use, useEffect, useState } from "react";
import Link from "next/link";
import Decimal from "decimal.js";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  ArrowLeft,
  Edit2,
  FileSpreadsheet,
  HelpCircle,
  Loader2,
  Plus,
  PlusCircle,
  RefreshCw,
  Search,
  Trash2,
} from "lucide-react";

import {
  portfoliosApi,
  type HoldingsResponse,
  type PortfolioDetail,
  type TargetAllocation,
  type TransactionItem,
  type TransactionEntryPayload,
  type TransactionListResponse,
  type UpdateTransactionPayload,
} from "@/lib/portfolios-api";
import { sipsApi } from "@/lib/sips-api";
import type { SipDetail, SipListResponse } from "@/lib/schemas/contract";
import { CreateSipDialog } from "@/components/sips/create-sip-dialog";
import { SipCard } from "@/components/sips/sip-card";
import { InstallmentsDialog } from "@/components/sips/installments-dialog";
import { TransactionEntryFields, type TransactionDraft } from "@/components/portfolios/transaction-entry-fields";
import { ImportDialog } from "@/components/imports/import-dialog";
import { ImportHistory } from "@/components/imports/import-history";
import { RebalanceSection } from "@/components/rebalance/rebalance-section";
import { BenchmarkCard } from "@/components/insights/benchmark-card";
import { CostDragCard } from "@/components/insights/cost-drag-card";
import { FundOverlapCard } from "@/components/insights/fund-overlap-card";
import { SipHealthCard } from "@/components/insights/sip-health-card";
import { ValuationCards, formatXirrPercent, getXirrMessage } from "@/components/valuation/valuation-cards";
import { ValueSeriesChart } from "@/components/valuation/value-series-chart";
import { getPortfolioValuation } from "@/lib/valuation-api";
import { fundsApi } from "@/lib/funds-api";
import {
  formatDate,
  formatInr,
  formatNav,
  formatSignedGain,
  formatUnits,
  getAssetClassBadge,
  getTodayIsoDate,
} from "@/lib/format";
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from "@/components/ui/tooltip";

import { evaluateTargets, VALID_ASSET_CLASSES } from "@/lib/targets";
import { deriveTransactionValues } from "@/lib/transaction-hint";
import { useWorkspaceAction } from "@/hooks/use-workspace-action";
import { useDebounce } from "@/hooks/use-debounce";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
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
import { WorkspaceLoading } from "@/components/ui/workspace-loading";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import type { FundSearchItem, FundSearchResponse } from "@/types/funds";

interface PageProps {
  params: Promise<{ id: string }>;
}

function newTransactionDraft(id: number, date: string): TransactionDraft {
  return { id, date, type: "buy", units: "", nav: "", amount: "", notes: "", usedSuggestedNav: false };
}

export default function PortfolioDetailPage({ params }: PageProps) {
  const { id } = use(params);
  const queryClient = useQueryClient();
  const todayIso = getTodayIsoDate();

  // Portfolio Detail Query
  const {
    data: portfolio,
    isLoading: isPortfolioLoading,
    error: portfolioError,
    refetch: refetchPortfolio,
  } = useQuery<PortfolioDetail>({
    queryKey: ["portfolio", id],
    queryFn: () => portfoliosApi.get(id),
  });

  // Holdings Query (Phase 3A derived positions)
  const {
    data: holdingsData,
    isLoading: isHoldingsLoading,
    error: holdingsError,
    refetch: refetchHoldings,
  } = useQuery<HoldingsResponse>({
    queryKey: ["holdings", id],
    queryFn: () => portfoliosApi.getHoldings(id),
  });

  // Transactions Query
  const {
    data: transactionsData,
    isLoading: isTxnsLoading,
    error: txnsError,
    refetch: refetchTxns,
  } = useQuery<TransactionListResponse>({
    queryKey: ["transactions", id],
    queryFn: () => portfoliosApi.listTransactions(id),
  });

  const transactions = transactionsData?.items || [];

  // SIPs Query
  const {
    data: sipsData,
    isLoading: isSipsLoading,
    error: sipsError,
    refetch: refetchSips,
  } = useQuery<SipListResponse>({
    queryKey: ["sips", id],
    queryFn: () => sipsApi.list(id),
  });

  const sips = sipsData?.items || [];
  const [isCreateSipOpen, setIsCreateSipOpen] = useState(false);
  const [selectedSipForInstallments, setSelectedSipForInstallments] = useState<SipDetail | null>(null);

  // Valuation Query (Phase 5 live valuation, gains, XIRR)
  const { data: valuationData, isLoading: isValuationLoading } = useQuery({
    queryKey: ["portfolio-valuation", id],
    queryFn: () => getPortfolioValuation(id, true),
  });

  const sectionReady = Boolean(
    portfolio &&
    !portfolioError &&
    !isValuationLoading &&
    !isHoldingsLoading &&
    !isTxnsLoading,
  );
  useEffect(() => {
    if (!sectionReady) return;
    const idFromHash = window.location.hash.slice(1);
    if (!idFromHash) return;
    // A direct link can arrive before the portfolio sections are rendered.
    document.getElementById(idFromHash)?.scrollIntoView({ block: "start" });
  }, [id, sectionReady]);


  // Target Allocations State
  const [targetRows, setTargetRows] = useState<TargetAllocation[]>([]);
  const [hasTargetsChanged, setHasTargetsChanged] = useState(false);
  const [targetsMessage, setTargetsMessage] = useState<string | null>(null);

  // Sync initial targets
  useEffect(() => {
    if (portfolio) {
      setTargetRows(portfolio.targets || []);
      setHasTargetsChanged(false);
    }
  }, [portfolio]);

  const targetsEvaluation = evaluateTargets(targetRows);

  const updateTargetsMutation = useMutation({
    mutationFn: (newTargets: TargetAllocation[]) =>
      portfoliosApi.updateTargets(id, newTargets),
    onSuccess: (savedTargets) => {
      setTargetRows(savedTargets);
      setHasTargetsChanged(false);
      setTargetsMessage("Target allocations saved successfully.");
      queryClient.invalidateQueries({ queryKey: ["portfolio", id] });
      setTimeout(() => setTargetsMessage(null), 3000);
    },
    onError: (err: { message?: string }) => {
      setTargetsMessage(err.message || "Failed to update target allocations.");
    },
  });

  // Add Transaction Modal State
  const [isAddTxnOpen, setIsAddTxnOpen] = useState(false);
  const [isImportOpen, setIsImportOpen] = useState(false);
  useWorkspaceAction((action) => {
    if (!portfolio) return false;
    if (action === "record") setIsAddTxnOpen(true);
    else if (action === "import") setIsImportOpen(true);
    else return false;
    return true;
  });
  const [fundSearch, setFundSearch] = useState("");
  const debouncedFundSearch = useDebounce(fundSearch, 300);
  const [selectedFund, setSelectedFund] = useState<FundSearchItem | null>(null);
  const [manualSchemeCode, setManualSchemeCode] = useState("");
  const [entries, setEntries] = useState(() => [newTransactionDraft(0, todayIso)]);
  const nextEntryId = React.useRef(1);
  const [txnError, setTxnError] = useState<string | null>(null);
  const [savedTransactionCount, setSavedTransactionCount] = useState<number | null>(null);
  const parsedSchemeCode = Number(manualSchemeCode);
  const schemeCode = selectedFund?.scheme_code ?? (
    Number.isSafeInteger(parsedSchemeCode) && parsedSchemeCode > 0 ? parsedSchemeCode : undefined
  );

  // Edit Transaction Modal State
  const [isEditTxnOpen, setIsEditTxnOpen] = useState(false);
  const [editingTxn, setEditingTxn] = useState<TransactionItem | null>(null);
  const [editDate, setEditDate] = useState("");
  const [editUnits, setEditUnits] = useState("");
  const [editNav, setEditNav] = useState("");
  const [editAmount, setEditAmount] = useState("");
  const [editNotes, setEditNotes] = useState("");
  const [editError, setEditError] = useState<string | null>(null);

  // Fund search dropdown query
  const { data: searchResults, isLoading: isSearchingFunds } =
    useQuery<FundSearchResponse>({
      queryKey: ["fund-picker", debouncedFundSearch],
      queryFn: () => {
        const p = new URLSearchParams();
        p.set("q", debouncedFundSearch);
        p.set("limit", "8");
        return fundsApi.searchFunds(p);
      },
      enabled: isAddTxnOpen && debouncedFundSearch.trim().length >= 2,
    });

  const { buyTotal, sellTotal } = entries.reduce((totals, entry) => {
    const hint = deriveTransactionValues(entry);
    if (!hint.isValid || [entry.units, entry.nav, entry.amount].filter(Boolean).length < 2) return totals;
    const amount = entry.amount || (hint.derivedField === "amount" ? hint.derivedValue : null);
    if (amount) {
      const key = entry.type === "buy" ? "buyTotal" : "sellTotal";
      totals[key] = totals[key].plus(amount);
    }
    return totals;
  }, { buyTotal: new Decimal(0), sellTotal: new Decimal(0) });

  // Calculate live derivation hints for Edit
  const editHintResult = deriveTransactionValues({
    units: editUnits,
    nav: editNav,
    amount: editAmount,
  });

  const clearSuggestedNavs = () => {
    setEntries((previous) => previous.map((entry) => entry.usedSuggestedNav
      ? { ...entry, nav: "", usedSuggestedNav: false }
      : entry));
  };

  const invalidatePortfolioLedgerQueries = React.useCallback(() => {
    queryClient.invalidateQueries({ queryKey: ["portfolio", id] });
    queryClient.invalidateQueries({ queryKey: ["holdings", id] });
    queryClient.invalidateQueries({ queryKey: ["transactions", id] });
    queryClient.invalidateQueries({ queryKey: ["portfolio-valuation", id] });
    queryClient.invalidateQueries({ queryKey: ["fund-overlap", id] });
    queryClient.invalidateQueries({ queryKey: ["cost-drag", id] });
    queryClient.invalidateQueries({ queryKey: ["benchmark-comparison", id] });
    queryClient.invalidateQueries({ queryKey: ["sip-health", id] });
    queryClient.invalidateQueries({ queryKey: ["portfolios"] });
    queryClient.invalidateQueries({ queryKey: ["manager"] });
  }, [queryClient, id]);

  const addTxnMutation = useMutation({
    mutationFn: async ({ code, transactions }: { code: number; transactions: TransactionEntryPayload[] }) => {
      const [first] = transactions;
      if (first && transactions.length === 1) {
        await portfoliosApi.createTransaction(id, { ...first, scheme_code: code });
      } else {
        await portfoliosApi.createTransactions(id, code, transactions);
      }
    },
    onSuccess: (_, { transactions }) => {
      invalidatePortfolioLedgerQueries();
      setSavedTransactionCount(transactions.length);
      setIsAddTxnOpen(false);
      resetTxnForm();
    },
    onError: (err: { message?: string }) => {
      setTxnError(err.message || "Failed to record transaction.");
    },
  });

  const updateTxnMutation = useMutation({
    mutationFn: (payload: UpdateTransactionPayload) => {
      if (!editingTxn) throw new Error("No transaction selected for edit");
      return portfoliosApi.updateTransaction(id, editingTxn.id, payload);
    },
    onSuccess: () => {
      invalidatePortfolioLedgerQueries();
      setIsEditTxnOpen(false);
      setEditingTxn(null);
    },
    onError: (err: any) => {
      const code = err?.response?.data?.error?.code;
      if (code === "TRANSACTION_MANAGED_BY_SIP") {
        setEditError(
          "This transaction was created by a SIP and cannot be modified directly. Skip the installment in the SIP schedule instead."
        );
      } else {
        setEditError(
          err?.response?.data?.error?.message || err?.message || "Failed to update transaction."
        );
      }
    },
  });

  const deleteTxnMutation = useMutation({
    mutationFn: (txnId: string) => portfoliosApi.deleteTransaction(id, txnId),
    onSuccess: () => {
      invalidatePortfolioLedgerQueries();
    },
    onError: (err: any) => {
      const code = err?.response?.data?.error?.code;
      if (code === "TRANSACTION_MANAGED_BY_SIP") {
        alert(
          "This transaction was created by a SIP and cannot be deleted directly. Skip the installment in the SIP schedule instead."
        );
      } else {
        alert(
          err?.response?.data?.error?.message || err?.message || "Failed to delete transaction."
        );
      }
    },
  });

  const resetTxnForm = () => {
    setFundSearch("");
    setSelectedFund(null);
    setManualSchemeCode("");
    setEntries([newTransactionDraft(0, todayIso)]);
    setTxnError(null);
  };

  const handleTxnSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setTxnError(null);

    if (!schemeCode) {
      setTxnError("Please select a mutual fund scheme or enter a valid scheme code.");
      return;
    }

    const transactions: TransactionEntryPayload[] = [];
    for (const [index, entry] of entries.entries()) {
      const hint = deriveTransactionValues(entry);
      const missingValues = [entry.units, entry.nav, entry.amount].filter(Boolean).length < 2;
      if (!hint.isValid || missingValues) {
        setTxnError(`Transaction ${index + 1}: ${hint.error || "Enter at least two of Units, NAV, and Amount."}`);
        return;
      }
      transactions.push({
        txn_type: entry.type,
        txn_date: entry.date,
        units: entry.units || undefined,
        nav: entry.nav || undefined,
        amount: entry.amount || undefined,
        notes: entry.notes || undefined,
      });
    }

    addTxnMutation.mutate({ code: schemeCode, transactions });
  };

  const handleEditSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setEditError(null);

    if (!editHintResult.isValid) {
      setEditError(editHintResult.hintMessage || "Please supply valid numeric values.");
      return;
    }

    updateTxnMutation.mutate({
      txn_date: editDate,
      units: editUnits ? editUnits : undefined,
      nav: editNav ? editNav : undefined,
      amount: editAmount ? editAmount : undefined,
      notes: editNotes,
    });
  };

  const openEditModal = (txn: TransactionItem) => {
    setEditingTxn(txn);
    setEditDate(txn.txn_date);
    setEditUnits(txn.units);
    setEditNav(txn.nav);
    setEditAmount(txn.amount);
    setEditNotes(txn.notes || "");
    setEditError(null);
    setIsEditTxnOpen(true);
  };

  // Top-level Loading State
  if (isPortfolioLoading) {
    return <WorkspaceLoading label="Loading portfolio…" />;
  }

  // Top-level Error State with Retry Button
  if (portfolioError || !portfolio) {
    return (
      <div className="space-y-4">
        <Link
          href="/portfolios"
          className="inline-flex items-center gap-2 text-sm font-medium text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to Portfolios
        </Link>
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Error Loading Portfolio</AlertTitle>
          <AlertDescription className="space-y-2">
            <p>{portfolioError?.message || "Failed to load portfolio."}</p>
            <Button
              variant="outline"
              size="sm"
              onClick={() => refetchPortfolio()}
              className="mt-2 inline-flex items-center gap-1.5"
            >
              <RefreshCw className="h-3.5 w-3.5" /> Retry
            </Button>
          </AlertDescription>
        </Alert>
      </div>
    );
  }

  const holdings = holdingsData?.items || [];
  const holdingsTotals = holdingsData?.totals;

  return (
    <div className="workspace-page min-w-0 space-y-5">
      {/* Top Header */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <Link
            href="/portfolios"
            className="mb-2 inline-flex items-center gap-2 text-sm font-medium text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="h-4 w-4" />
            Back to Portfolios
          </Link>
          <h1 className="workspace-title">
            {portfolio.name}
          </h1>
          {portfolio.description && (
            <p className="mt-1 text-sm text-muted-foreground">
              {portfolio.description}
            </p>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button
            variant="outline"
            onClick={() => setIsImportOpen(true)}
            className="inline-flex items-center gap-1.5"
          >
            <FileSpreadsheet className="h-4 w-4" />
            <span>Import from Excel</span>
          </Button>
          <Button
            onClick={() => {
              resetTxnForm();
              setIsAddTxnOpen(true);
            }}
            className="inline-flex items-center gap-1.5"
          >
            <Plus className="h-4 w-4" />
            <span>Add Transaction</span>
          </Button>
        </div>
      </div>

      <nav aria-label="Portfolio sections" className="flex gap-4 overflow-x-auto border-b">
        <a className="workspace-tab" href="#holdings">Holdings</a>
        <a className="workspace-tab" href="#transactions">Transactions</a>
        <a className="workspace-tab" href="#sips">SIPs</a>
        <a className="workspace-tab" href="#allocation">Allocation</a>
        <a className="workspace-tab" href="#insights-heading">Insights</a>
        <a className="workspace-tab" href="#fund-overlap">Fund overlap</a>
        <a className="workspace-tab" href="#imports">Excel history</a>
      </nav>

      {/* Valuation & Summary Performance Cards */}
      {valuationData ? (
        <div className="space-y-6">
          {savedTransactionCount !== null && (
            <p role="status" className="text-sm text-muted-foreground">
              {savedTransactionCount} {savedTransactionCount === 1 ? "transaction" : "transactions"} recorded.
            </p>
          )}
          <ValuationCards
            totals={valuationData.totals}
            hasSales={transactionsData?.items.some((txn) => txn.txn_type === "sell")}
          />
          <ValueSeriesChart
            portfolioId={id}
            refreshKey={`${transactions.length}-${valuationData.totals.current_value}`}
          />
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-3">
          <Card>
            <CardHeader className="pb-2">
              <CardDescription className="text-xs uppercase tracking-wide">
                Total Cost Basis
              </CardDescription>
              <CardTitle className="text-2xl font-mono font-bold">
                {formatInr(holdingsTotals?.cost_basis ?? portfolio.total_cost_basis)}
              </CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-xs text-muted-foreground">
                Total capital invested across open positions
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardDescription className="text-xs uppercase tracking-wide">
                Open Positions
              </CardDescription>
              <CardTitle className="text-2xl font-bold">
                {holdingsTotals?.open_positions ?? portfolio.open_positions}
              </CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-xs text-muted-foreground">
                Schemes currently held in this portfolio
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="pb-2">
              <CardDescription className="text-xs uppercase tracking-wide">
                Transactions
              </CardDescription>
              <CardTitle className="text-2xl font-bold">
                {transactions.length || portfolio.total_transactions}
              </CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-xs text-muted-foreground">
                Ledger records in chronological history
              </p>
            </CardContent>
          </Card>
        </div>
      )}


      {/* Target Asset Allocation Editor Card (Always Visible) */}
      <Card id="allocation">
        <CardHeader>
          <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <CardTitle className="text-lg font-semibold">
                Target Asset Allocation
              </CardTitle>
              <CardDescription>
                Define target percentages across asset classes (must sum to exactly 100%).
              </CardDescription>
            </div>

            <div className="flex items-center gap-2">
              <Badge
                variant="outline"
                className={`font-mono font-semibold ${
                  targetsEvaluation.isExactHundred
                    ? "border-emerald-500 text-emerald-600 bg-emerald-500/10"
                    : "border-amber-500 text-amber-600 bg-amber-500/10"
                }`}
              >
                Total: {targetsEvaluation.totalPct}%
              </Badge>

              <Button
                size="sm"
                disabled={
                  !hasTargetsChanged ||
                  !targetsEvaluation.canSave ||
                  updateTargetsMutation.isPending
                }
                onClick={() => updateTargetsMutation.mutate(targetRows)}
              >
                {updateTargetsMutation.isPending ? (
                  <>
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                    Saving...
                  </>
                ) : (
                  "Save Targets"
                )}
              </Button>
            </div>
          </div>
        </CardHeader>

        <CardContent className="space-y-4">
          {targetsMessage && (
            <Alert
              variant={
                targetsMessage.includes("success") ? "default" : "destructive"
              }
            >
              <AlertDescription>{targetsMessage}</AlertDescription>
            </Alert>
          )}

          {targetsEvaluation.generalError && (
            <Alert variant="destructive">
              <AlertCircle className="h-4 w-4" />
              <AlertDescription>
                {targetsEvaluation.generalError}
              </AlertDescription>
            </Alert>
          )}

          {targetRows.length === 0 ? (
            <div className="rounded-md border border-dashed p-6 text-center text-sm text-muted-foreground space-y-3">
              <p>No targets set. Define your target asset allocations below.</p>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => {
                  setTargetRows([
                    { asset_class: "equity", target_pct: "60.00" },
                    { asset_class: "debt", target_pct: "30.00" },
                    { asset_class: "gold", target_pct: "10.00" },
                  ]);
                  setHasTargetsChanged(true);
                }}
                className="inline-flex items-center gap-1.5"
              >
                <PlusCircle className="h-4 w-4" />
                <span>Initialize Default (60/30/10)</span>
              </Button>
            </div>
          ) : (
            <div className="space-y-3">
              {targetRows.map((target, index) => {
                const classErr = targetsEvaluation.errors.find(
                  (e) => e.index === index && e.field === "asset_class",
                );
                const pctErr = targetsEvaluation.errors.find(
                  (e) => e.index === index && e.field === "target_pct",
                );

                return (
                  <div
                    key={index}
                    className="flex flex-col gap-2 sm:flex-row sm:items-center"
                  >
                    <div className="w-full sm:w-1/3">
                      <Select
                        value={target.asset_class}
                        onValueChange={(val) => {
                          const updated = [...targetRows];
                          const current = updated[index];
                          if (current) {
                            updated[index] = { ...current, asset_class: val };
                            setTargetRows(updated);
                            setHasTargetsChanged(true);
                          }
                        }}
                      >
                        <SelectTrigger className={classErr ? "border-destructive" : ""}>
                          <SelectValue placeholder="Select asset class" />
                        </SelectTrigger>
                        <SelectContent>
                          {VALID_ASSET_CLASSES.map((cls) => (
                            <SelectItem key={cls} value={cls}>
                              {cls.charAt(0).toUpperCase() + cls.slice(1)}
                            </SelectItem>
                          ))}
                        </SelectContent>
                      </Select>
                      {classErr && (
                        <p className="mt-1 text-xs text-destructive">
                          {classErr.message}
                        </p>
                      )}
                    </div>

                    <div className="flex flex-1 items-center gap-2">
                      <Input
                        type="number"
                        step="0.01"
                        placeholder="e.g. 60.00"
                        value={target.target_pct}
                        onChange={(e) => {
                          const updated = [...targetRows];
                          const current = updated[index];
                          if (current) {
                            updated[index] = {
                              ...current,
                              target_pct: e.target.value,
                            };
                            setTargetRows(updated);
                            setHasTargetsChanged(true);
                          }
                        }}
                        className={pctErr ? "border-destructive" : ""}
                      />
                      <span className="text-sm font-medium text-muted-foreground">
                        %
                      </span>
                      {pctErr && (
                        <p className="mt-1 text-xs text-destructive">
                          {pctErr.message}
                        </p>
                      )}
                    </div>

                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      className="h-9 w-9 p-0 text-muted-foreground hover:text-destructive"
                      onClick={() => {
                        const updated = targetRows.filter((_, i) => i !== index);
                        setTargetRows(updated);
                        setHasTargetsChanged(true);
                      }}
                    >
                      <Trash2 className="h-4 w-4" />
                      <span className="sr-only">Remove row</span>
                    </Button>
                  </div>
                );
              })}
            </div>
          )}

          {targetRows.length > 0 && targetRows.length < 5 && (
            <Button
              type="button"
              variant="outline"
              size="sm"
              onClick={() => {
                const unusedClass =
                  VALID_ASSET_CLASSES.find(
                    (c) => !targetRows.some((r) => r.asset_class === c),
                  ) || "equity";
                setTargetRows([
                  ...targetRows,
                  { asset_class: unusedClass, target_pct: "" },
                ]);
                setHasTargetsChanged(true);
              }}
              className="inline-flex items-center gap-1.5"
            >
              <PlusCircle className="h-4 w-4" />
              <span>Add Target Row</span>
            </Button>
          )}
        </CardContent>
      </Card>

      {/* Asset Class Rebalancing Section */}
      <div id="rebalancing"><RebalanceSection portfolioId={id} /></div>

      {/* Holdings Table (Average Cost Derived Positions) */}
      <Card>
        <CardHeader>
          <CardTitle id="holdings" className="text-lg font-semibold">Holdings</CardTitle>
          <CardDescription>
            Positions derived deterministically from the transaction ledger via the average cost method.
          </CardDescription>
        </CardHeader>

        <CardContent>
          {isHoldingsLoading ? (
            <div className="flex h-32 items-center justify-center">
              <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
            </div>
          ) : holdingsError ? (
            <Alert variant="destructive">
              <AlertCircle className="h-4 w-4" />
              <AlertTitle>Error Loading Holdings</AlertTitle>
              <AlertDescription className="space-y-2">
                <p>{holdingsError.message}</p>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => refetchHoldings()}
                  className="inline-flex items-center gap-1.5"
                >
                  <RefreshCw className="h-3.5 w-3.5" /> Retry
                </Button>
              </AlertDescription>
            </Alert>
          ) : holdings.length === 0 ? (
            <div className="py-8 text-center text-sm text-muted-foreground">
              No holdings yet. Add buy transactions to build positions.
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Scheme / Fund</TableHead>
                  <TableHead>Class</TableHead>
                  <TableHead className="text-right">Units</TableHead>
                  <TableHead className="text-right">Avg Cost</TableHead>
                  <TableHead className="text-right">Cost Basis</TableHead>
                  <TableHead className="text-right">NAV & Date</TableHead>
                  <TableHead className="text-right">Current Value</TableHead>
                  <TableHead className="text-right">Gain</TableHead>
                  <TableHead className="text-right">XIRR</TableHead>
                  <TableHead className="text-center">Status</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {holdings.map((h) => {
                  const badge = getAssetClassBadge(h.fund.asset_class);
                  const valItem = valuationData?.items.find((v) => v.scheme_code === h.scheme_code);
                  return (
                    <TableRow key={h.scheme_code}>
                      <TableCell>
                        <div className="font-medium text-foreground">
                          {h.fund.name}
                        </div>
                        <div className="text-xs text-muted-foreground font-mono">
                          Scheme: {h.scheme_code}
                        </div>
                      </TableCell>
                      <TableCell>
                        <Badge
                          variant="outline"
                          className={`${badge.className} text-xs uppercase`}
                        >
                          {badge.label}
                        </Badge>
                      </TableCell>
                      <TableCell className="text-right font-mono">
                        {formatUnits(h.units)}
                      </TableCell>
                      <TableCell className="text-right font-mono">
                        {formatNav(h.avg_cost)}
                      </TableCell>
                      <TableCell className="text-right font-mono font-medium">
                        {formatInr(h.cost_basis)}
                      </TableCell>
                      <TableCell className="text-right font-mono">
                        <div>{formatNav(valItem?.nav || h.fund.latest_nav)}</div>
                        {(valItem?.nav_date || h.fund.latest_nav_date) && (
                          <div className="text-xs text-muted-foreground font-sans">
                            {formatDate(valItem?.nav_date || h.fund.latest_nav_date)}
                          </div>
                        )}
                        <div className="flex flex-wrap gap-1 justify-end mt-1">
                          {valItem?.nav_source === "fallback_cost" && (
                            <Badge variant="outline" className="text-[10px] text-amber-600 border-amber-500">
                              Fallback Cost
                            </Badge>
                          )}
                          {valItem?.is_stale && (
                            <Badge variant="outline" className="text-[10px] text-amber-600 border-amber-500">
                              Stale
                            </Badge>
                          )}
                          {valItem?.nav_older_than_ledger && (
                            <Badge variant="outline" className="text-[10px] text-amber-600 border-amber-500">
                              NAV &lt; Ledger
                            </Badge>
                          )}
                        </div>
                      </TableCell>
                      <TableCell className="text-right font-mono font-semibold">
                        {formatInr(valItem?.current_value)}
                      </TableCell>
                      <TableCell className="text-right font-mono text-sm">
                        {valItem?.nav_source === "fallback_cost" ? "—"
                          : formatSignedGain(valItem?.unrealized_gain, valItem?.unrealized_gain_pct)}
                      </TableCell>
                      <TableCell className="text-right font-mono text-sm">
                        <TooltipProvider>
                          <Tooltip>
                            <TooltipTrigger asChild>
                              <span className="cursor-help underline decoration-dotted underline-offset-4">
                                {formatXirrPercent(valItem?.xirr?.rate)}
                              </span>
                            </TooltipTrigger>
                            <TooltipContent className="max-w-xs text-xs">
                              {valItem?.xirr ? getXirrMessage(valItem.xirr) : "XIRR not computed"}
                            </TooltipContent>
                          </Tooltip>
                        </TooltipProvider>
                      </TableCell>
                      <TableCell className="text-center">
                        <Badge variant={h.is_closed ? "secondary" : "default"}>
                          {h.is_closed ? "Closed" : "Open"}
                        </Badge>
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>

            </Table>
          )}
        </CardContent>
      </Card>

      {/* Systematic Investment Plans (SIPs) Section */}
      <Card id="sips">
        <CardHeader>
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-lg font-semibold leading-none tracking-tight">
                Recurring Investments (SIPs)
              </h2>
              <CardDescription>
                Systematic investment plans that automatically execute monthly installments into the ledger.
              </CardDescription>
            </div>
            <Button
              size="sm"
              onClick={() => setIsCreateSipOpen(true)}
              className="inline-flex items-center gap-1.5"
            >
              <Plus className="h-4 w-4" /> New SIP
            </Button>
          </div>
        </CardHeader>

        <CardContent>
          {isSipsLoading ? (
            <div className="flex h-28 items-center justify-center">
              <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
            </div>
          ) : sipsError ? (
            <Alert variant="destructive">
              <AlertCircle className="h-4 w-4" />
              <AlertTitle>Error Loading SIPs</AlertTitle>
              <AlertDescription className="space-y-2">
                <p>{sipsError.message}</p>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => refetchSips()}
                  className="inline-flex items-center gap-1.5"
                >
                  <RefreshCw className="h-3.5 w-3.5" /> Retry
                </Button>
              </AlertDescription>
            </Alert>
          ) : sips.length === 0 ? (
            <div className="py-8 text-center text-sm text-muted-foreground border rounded-lg border-dashed">
              No systematic investment plans created yet. Click &quot;New SIP&quot; to set up recurring investments.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {sips.map((sip) => (
                <SipCard
                  key={sip.id}
                  portfolioId={id}
                  sip={sip}
                  onViewInstallments={setSelectedSipForInstallments}
                />
              ))}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Portfolio Insights (SIP Health, Benchmark Comparison, Cost Drag) */}
      <section aria-labelledby="insights-heading" className="space-y-4">
        <div>
          <h2 id="insights-heading" className="text-xl font-bold tracking-tight">
            Insights
          </h2>
          <p className="text-sm text-muted-foreground">
            Deterministic SIP discipline, benchmark NAV replay, and user-entered expense ratio drag.
          </p>
        </div>
        <FundOverlapCard portfolioId={id} />
        <SipHealthCard portfolioId={id} />
        <BenchmarkCard portfolioId={id} />
        <CostDragCard portfolioId={id} />
      </section>

      {/* Transaction Ledger Table */}
      <Card id="transactions">
        <CardHeader>
          <div className="flex items-center justify-between">
            <div>
              <CardTitle className="text-lg font-semibold">
                Transaction Ledger
              </CardTitle>
              <CardDescription>
                Deterministic append-only ledger entries ordered by transaction date.
              </CardDescription>
            </div>
          </div>
        </CardHeader>

        <CardContent>
          {isTxnsLoading ? (
            <div className="flex h-32 items-center justify-center">
              <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" />
            </div>
          ) : txnsError ? (
            <Alert variant="destructive">
              <AlertCircle className="h-4 w-4" />
              <AlertTitle>Error Loading Transactions</AlertTitle>
              <AlertDescription className="space-y-2">
                <p>{txnsError.message}</p>
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => refetchTxns()}
                  className="inline-flex items-center gap-1.5"
                >
                  <RefreshCw className="h-3.5 w-3.5" /> Retry
                </Button>
              </AlertDescription>
            </Alert>
          ) : transactions.length === 0 ? (
            <div className="py-8 text-center text-sm text-muted-foreground">
              No transactions recorded yet. Click &quot;Add Transaction&quot; to begin.
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Date</TableHead>
                  <TableHead>Type</TableHead>
                  <TableHead>Scheme / Fund</TableHead>
                  <TableHead className="text-right">Units</TableHead>
                  <TableHead className="text-right">NAV</TableHead>
                  <TableHead className="text-right">Amount</TableHead>
                  <TableHead>Notes</TableHead>
                  <TableHead className="text-right">Actions</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {transactions.map((txn) => (
                  <TableRow key={txn.id}>
                    <TableCell className="font-mono text-xs whitespace-nowrap">
                      {formatDate(txn.txn_date)}
                    </TableCell>
                    <TableCell>
                      <div className="flex items-center">
                        <Badge
                          variant="outline"
                          className={
                            txn.txn_type === "buy" || txn.txn_type === "dividend_reinvest"
                              ? "bg-emerald-500/10 text-emerald-600 border-emerald-500/20 uppercase text-xs"
                              : "bg-rose-500/10 text-rose-600 border-rose-500/20 uppercase text-xs"
                          }
                        >
                          {txn.txn_type}
                        </Badge>
                        {txn.sip_installment_id && (
                          <Badge
                            variant="secondary"
                            className="bg-blue-500/10 text-blue-600 border-blue-500/20 text-[10px] ml-1.5 uppercase font-medium"
                            title="Created automatically by a SIP"
                          >
                            SIP
                          </Badge>
                        )}
                        {txn.import_id && (
                          <Badge
                            variant="secondary"
                            className="bg-purple-500/10 text-purple-600 border-purple-500/20 text-[10px] ml-1.5 uppercase font-medium"
                            title="Imported from Excel file"
                          >
                            Imported
                          </Badge>
                        )}
                      </div>
                    </TableCell>
                    <TableCell>
                      <div className="font-medium">
                        {txn.fund_name || `Scheme ${txn.scheme_code || "Unknown"}`}
                      </div>
                      {txn.scheme_code && (
                        <div className="text-xs text-muted-foreground font-mono">
                          {txn.scheme_code}
                        </div>
                      )}
                    </TableCell>
                    <TableCell className="text-right font-mono">
                      {formatUnits(txn.units)}
                    </TableCell>
                    <TableCell className="text-right font-mono">
                      ₹{txn.nav}
                    </TableCell>
                    <TableCell className="text-right font-mono font-medium">
                      {formatInr(txn.amount)}
                    </TableCell>
                    <TableCell className="text-xs text-muted-foreground max-w-xs truncate">
                      {txn.notes || "—"}
                    </TableCell>
                    <TableCell className="text-right">
                      <div className="flex items-center justify-end gap-1">
                        <Button
                          variant="ghost"
                          size="sm"
                          className="h-8 w-8 p-0"
                          title={
                            txn.sip_installment_id
                              ? "Managed by SIP. Skip the installment in the SIP schedule to remove."
                              : "Edit transaction"
                          }
                          disabled={!!txn.sip_installment_id}
                          onClick={() => openEditModal(txn)}
                        >
                          <Edit2 className="h-4 w-4" />
                          <span className="sr-only">Edit</span>
                        </Button>
                        <Button
                          variant="ghost"
                          size="sm"
                          className="h-8 w-8 p-0 text-muted-foreground hover:text-destructive"
                          title={
                            txn.sip_installment_id
                              ? "Managed by SIP. Skip the installment in the SIP schedule to remove."
                              : "Delete transaction"
                          }
                          disabled={deleteTxnMutation.isPending || !!txn.sip_installment_id}
                          onClick={() => {
                            if (
                              confirm(
                                "Are you sure you want to delete this transaction?",
                              )
                            ) {
                              deleteTxnMutation.mutate(txn.id);
                            }
                          }}
                        >
                          <Trash2 className="h-4 w-4" />
                          <span className="sr-only">Delete</span>
                        </Button>
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      {/* Import History */}
      <div id="imports"><ImportHistory portfolioId={id} /></div>

      {/* Add Transaction Dialog */}
      <Dialog open={isAddTxnOpen} onOpenChange={(open) => {
        if (!addTxnMutation.isPending) setIsAddTxnOpen(open);
      }}>
        <DialogContent className="max-h-[90dvh] max-w-2xl overflow-y-auto">
          <DialogHeader>
            <DialogTitle>Add Transaction</DialogTitle>
            <DialogDescription>
              Select a fund once and enter one or more buys or sells. Fill any two of units, NAV, or amount for each entry.
            </DialogDescription>
          </DialogHeader>

          <form onSubmit={handleTxnSubmit} className="space-y-4 py-2">
            {txnError && (
              <Alert variant="destructive">
                <AlertCircle className="h-4 w-4" />
                <AlertDescription>{txnError}</AlertDescription>
              </Alert>
            )}

            <fieldset disabled={addTxnMutation.isPending} className="min-w-0 space-y-4">
              {/* Fund Selector */}
              <div className="space-y-2">
                <Label>Mutual Fund Scheme</Label>
                {selectedFund ? (
                  <div className="flex items-center justify-between rounded-md border p-2 text-sm bg-muted/40">
                    <div>
                      <p className="font-medium">{selectedFund.name}</p>
                      <p className="text-xs text-muted-foreground">
                        Scheme Code: {selectedFund.scheme_code} • {selectedFund.amc}
                      </p>
                    </div>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => {
                        setSelectedFund(null);
                        setManualSchemeCode("");
                        clearSuggestedNavs();
                      }}
                    >
                      Change
                    </Button>
                  </div>
                ) : (
                  <div className="space-y-2">
                    <div className="relative">
                      <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
                      <Input
                        type="text"
                        placeholder="Search scheme name or AMFI code..."
                        value={fundSearch}
                        onChange={(e) => setFundSearch(e.target.value)}
                        className="pl-9"
                      />
                    </div>

                    {isSearchingFunds && (
                      <div className="py-2 text-center text-xs text-muted-foreground flex items-center justify-center gap-1">
                        <Loader2 className="h-3 w-3 animate-spin" /> Searching...
                      </div>
                    )}

                    {searchResults?.items && searchResults.items.length > 0 && (
                      <div className="max-h-48 overflow-y-auto rounded-md border bg-popover text-popover-foreground shadow-sm divide-y">
                        {searchResults.items.map((fund) => (
                          <button
                            key={fund.scheme_code}
                            type="button"
                            className="w-full text-left p-2 hover:bg-muted text-xs transition-colors"
                            onClick={() => {
                              setSelectedFund(fund);
                              clearSuggestedNavs();
                              setFundSearch("");
                            }}
                          >
                            <div className="font-medium text-foreground">
                              {fund.name}
                            </div>
                            <div className="text-muted-foreground">
                              AMFI: {fund.scheme_code} • {fund.amc}
                            </div>
                          </button>
                        ))}
                      </div>
                    )}

                    <div className="pt-1">
                      <Label className="text-xs text-muted-foreground">
                        Or enter scheme code directly:
                      </Label>
                      <Input
                        type="number"
                        placeholder="e.g. 122639"
                        value={manualSchemeCode}
                        onChange={(e) => {
                          setManualSchemeCode(e.target.value);
                          clearSuggestedNavs();
                        }}
                        className="mt-1"
                      />
                    </div>
                  </div>
                )}
              </div>

              {entries.map((entry, index) => (
                <TransactionEntryFields
                  key={entry.id}
                  entry={entry}
                  number={index + 1}
                  today={todayIso}
                  schemeCode={schemeCode}
                  latestNav={selectedFund?.latest_nav_date === entry.date && selectedFund.latest_nav != null
                    ? String(selectedFund.latest_nav) : null}
                  onChange={(changes) => setEntries((previous) => previous.map((row) =>
                    row.id === entry.id ? { ...row, ...changes } : row))}
                  onRemove={entries.length > 1
                    ? () => setEntries((previous) => previous.filter((row) => row.id !== entry.id))
                    : undefined}
                />
              ))}

              <Button
                type="button"
                variant="outline"
                disabled={entries.length >= 50}
                onClick={() => {
                  const entry = newTransactionDraft(nextEntryId.current++, todayIso);
                  setEntries((previous) => [...previous, entry]);
                }}
              >
                <Plus className="mr-2 h-4 w-4" /> Add another transaction
              </Button>
              <div aria-label="Transaction totals" className="grid gap-3 rounded-lg border bg-muted/30 p-3 text-sm sm:grid-cols-3">
                <div>Total purchases <strong className="block">{formatInr(buyTotal.toFixed(2))}</strong></div>
                <div>Total sales <strong className="block">{formatInr(sellTotal.toFixed(2))}</strong></div>
                <div>Net invested <strong className="block">{formatInr(buyTotal.minus(sellTotal).toFixed(2))}</strong></div>
              </div>
            </fieldset>
            <DialogFooter className="pt-2">
              <Button
                type="button"
                variant="outline"
                disabled={addTxnMutation.isPending}
                onClick={() => setIsAddTxnOpen(false)}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                disabled={addTxnMutation.isPending}
              >
                {addTxnMutation.isPending ? (
                  <>
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                    Recording...
                  </>
                ) : (
                  entries.length === 1 ? "Record Transaction" : `Record ${entries.length} Transactions`
                )}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      {/* Edit Transaction Dialog */}
      <Dialog open={isEditTxnOpen} onOpenChange={setIsEditTxnOpen}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle>Edit Transaction</DialogTitle>
            <DialogDescription>
              Update transaction details. Date, units, NAV, amount, and notes may be edited under full ledger re-validation.
            </DialogDescription>
          </DialogHeader>

          <form onSubmit={handleEditSubmit} className="space-y-4 py-2">
            {editError && (
              <Alert variant="destructive">
                <AlertCircle className="h-4 w-4" />
                <AlertDescription>{editError}</AlertDescription>
              </Alert>
            )}

            {/* Read-only Fund & Type */}
            <div className="rounded-md border p-3 bg-muted/40 text-xs space-y-1">
              <p className="font-medium text-foreground">
                {editingTxn?.fund_name || `Scheme ${editingTxn?.scheme_code}`}
              </p>
              <p className="text-muted-foreground">
                Type: <span className="font-semibold uppercase">{editingTxn?.txn_type}</span> (Immutable)
              </p>
            </div>

            {/* Date */}
            <div className="space-y-2">
              <Label>Date</Label>
              <Input
                type="date"
                value={editDate}
                max={todayIso}
                onChange={(e) => setEditDate(e.target.value)}
                required
              />
            </div>

            {/* Math Inputs: Any 2 of 3 */}
            <div className="space-y-3 rounded-lg border p-3 bg-muted/20">
              <div className="flex items-center justify-between text-xs text-muted-foreground">
                <span className="font-medium text-foreground">
                  Transaction Values
                </span>
                <span className="flex items-center gap-1">
                  <HelpCircle className="h-3.5 w-3.5" /> Any two required
                </span>
              </div>

              <div className="grid grid-cols-3 gap-3">
                <div className="space-y-1">
                  <Label className="text-xs">Units</Label>
                  <Input
                    type="number"
                    step="0.0001"
                    placeholder="0.0000"
                    value={editUnits}
                    onChange={(e) => setEditUnits(e.target.value)}
                  />
                </div>

                <div className="space-y-1">
                  <Label className="text-xs">NAV (₹)</Label>
                  <Input
                    type="number"
                    step="0.00000001"
                    placeholder="0.0000"
                    value={editNav}
                    onChange={(e) => setEditNav(e.target.value)}
                  />
                </div>

                <div className="space-y-1">
                  <Label className="text-xs">Amount (₹)</Label>
                  <Input
                    type="number"
                    step="0.01"
                    placeholder="0.00"
                    value={editAmount}
                    onChange={(e) => setEditAmount(e.target.value)}
                  />
                </div>
              </div>

              {/* Dynamic Live Hint */}
              {editHintResult.hintMessage && (
                <div
                  className={`text-xs p-2 rounded ${
                    editHintResult.isValid
                      ? "bg-emerald-500/10 text-emerald-600 dark:text-emerald-400"
                      : "bg-destructive/10 text-destructive"
                  }`}
                >
                  {editHintResult.hintMessage}
                </div>
              )}
            </div>

            {/* Notes */}
            <div className="space-y-2">
              <Label>Notes (Optional)</Label>
              <Input
                type="text"
                placeholder="Notes..."
                value={editNotes}
                onChange={(e) => setEditNotes(e.target.value)}
              />
            </div>

            <DialogFooter className="pt-2">
              <Button
                type="button"
                variant="outline"
                onClick={() => setIsEditTxnOpen(false)}
              >
                Cancel
              </Button>
              <Button
                type="submit"
                disabled={updateTxnMutation.isPending || !editHintResult.isValid}
              >
                {updateTxnMutation.isPending ? (
                  <>
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                    Saving Changes...
                  </>
                ) : (
                  "Save Changes"
                )}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>

      <CreateSipDialog
        portfolioId={id}
        open={isCreateSipOpen}
        onOpenChange={setIsCreateSipOpen}
      />

      <InstallmentsDialog
        portfolioId={id}
        sip={selectedSipForInstallments}
        open={!!selectedSipForInstallments}
        onOpenChange={(open) => !open && setSelectedSipForInstallments(null)}
      />

      <ImportDialog
        portfolioId={id}
        open={isImportOpen}
        onOpenChange={setIsImportOpen}
      />
    </div>
  );
}
