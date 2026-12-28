import { z } from "zod";

/**
 * Custom Error thrown when an API response violates the runtime contract schema.
 */
export class ApiContractError extends Error {
  public readonly code = "CONTRACT_MISMATCH";
  public readonly path: string;
  public readonly issues: z.ZodIssue[];

  constructor(message: string, path: string, issues: z.ZodIssue[]) {
    super(message);
    this.name = "ApiContractError";
    this.path = path;
    this.issues = issues;
    Object.setPrototypeOf(this, ApiContractError.prototype);
  }
}

/**
 * Validates data against a Zod schema or throws a typed ApiContractError.
 */
export function validateContract<T>(
  schema: z.ZodType<T, z.ZodTypeDef, any>,
  data: unknown,
  contextName = "API Response"
): T {
  const result = schema.safeParse(data);
  if (!result.success) {
    const errorPath =
      result.error.issues.map((i) => i.path.join(".")).filter(Boolean).join(", ") || "root";
    throw new ApiContractError(
      `Contract mismatch in ${contextName}: invalid field [${errorPath}] - ${result.error.issues[0]?.message}`,
      errorPath,
      result.error.issues,
    );
  }
  return result.data;
}

// -------------------------------------------------------------
// Target Allocations
// -------------------------------------------------------------
export const TargetAllocationSchema = z.object({
  asset_class: z.string(),
  target_pct: z.string(),
});
export type TargetAllocation = z.infer<typeof TargetAllocationSchema>;

// -------------------------------------------------------------
// Portfolios
// -------------------------------------------------------------
export const PortfolioSummarySchema = z.object({
  id: z.string().uuid(),
  name: z.string(),
  description: z.string().nullable(),
  created_at: z.string(),
  updated_at: z.string(),
  targets: z.array(TargetAllocationSchema).default([]),
});
export type PortfolioSummary = z.infer<typeof PortfolioSummarySchema>;

export const PortfolioDetailSchema = PortfolioSummarySchema.extend({
  total_cost_basis: z.string(),
  open_positions: z.number(),
  total_transactions: z.number(),
});
export type PortfolioDetail = z.infer<typeof PortfolioDetailSchema>;

// -------------------------------------------------------------
// Holdings
// -------------------------------------------------------------
export const FundSummarySchema = z.object({
  name: z.string(),
  amc: z.string(),
  asset_class: z.string(),
  sub_category: z.string().nullable(),
  plan_type: z.string(),
  option_type: z.string(),
  latest_nav: z.string().nullable().optional(),
  latest_nav_date: z.string().nullable().optional(),
});
export type FundSummary = z.infer<typeof FundSummarySchema>;

export const HoldingSchema = z.object({
  scheme_code: z.number(),
  fund: FundSummarySchema,
  units: z.string(),
  avg_cost: z.string(),
  cost_basis: z.string(),
  total_bought: z.string(),
  total_sold: z.string(),
  first_txn_date: z.string(),
  last_txn_date: z.string(),
  txn_count: z.number(),
  is_closed: z.boolean(),
});
export type Holding = z.infer<typeof HoldingSchema>;

export const HoldingsTotalsSchema = z.object({
  cost_basis: z.string(),
  open_positions: z.number(),
});
export type HoldingsTotals = z.infer<typeof HoldingsTotalsSchema>;

export const HoldingsResponseSchema = z.object({
  items: z.array(HoldingSchema),
  totals: HoldingsTotalsSchema,
});
export type HoldingsResponse = z.infer<typeof HoldingsResponseSchema>;

// -------------------------------------------------------------
// Transactions
// -------------------------------------------------------------
export const TransactionTypeEnum = z.enum(["buy", "sell", "dividend_reinvest"]);
export type TransactionType = z.infer<typeof TransactionTypeEnum>;

export const TransactionItemSchema = z.object({
  id: z.string().uuid(),
  portfolio_id: z.string().uuid(),
  fund_id: z.string().uuid(),
  scheme_code: z.number().nullable().optional(),
  fund_name: z.string().nullable().optional(),
  txn_type: TransactionTypeEnum,
  txn_date: z.string(),
  units: z.string(),
  nav: z.string(),
  amount: z.string(),
  notes: z.string().nullable().optional(),
  sip_installment_id: z.string().uuid().nullable().optional(),
  import_id: z.string().uuid().nullable().optional(),
  created_at: z.string(),
  updated_at: z.string().nullable().optional(),
});
export type TransactionItem = z.infer<typeof TransactionItemSchema>;

export const TransactionListResponseSchema = z.object({
  items: z.array(TransactionItemSchema),
  has_more: z.boolean().default(false),
});
export type TransactionListResponse = z.infer<typeof TransactionListResponseSchema>;

// -------------------------------------------------------------
// Funds & NAV
// -------------------------------------------------------------
export const FundSearchItemSchema = z.object({
  id: z.string().uuid(),
  scheme_code: z.number(),
  name: z.string(),
  amc: z.string(),
  category_raw: z.string(),
  asset_class: z.string(),
  sub_category: z.string().nullable(),
  plan_type: z.string(),
  option_type: z.string(),
  latest_nav: z.union([z.string(), z.number()]).nullable(),
  latest_nav_date: z.string().nullable(),
  is_active: z.boolean(),
  is_tracked: z.boolean(),
});
export type FundSearchItem = z.infer<typeof FundSearchItemSchema>;

export const FundSearchResponseSchema = z.object({
  items: z.array(FundSearchItemSchema),
  has_more: z.boolean(),
});
export type FundSearchResponse = z.infer<typeof FundSearchResponseSchema>;

export const FundDetailResponseSchema = z.object({
  id: z.string().uuid(),
  scheme_code: z.number(),
  isin_growth: z.string().nullable(),
  isin_reinvest: z.string().nullable(),
  name: z.string(),
  amc: z.string(),
  scheme_type_raw: z.string().nullable(),
  category_raw: z.string(),
  asset_class: z.string(),
  sub_category: z.string().nullable(),
  classification_source: z.string(),
  plan_type: z.string(),
  option_type: z.string(),
  latest_nav: z.union([z.string(), z.number()]).nullable(),
  latest_nav_date: z.string().nullable(),
  is_active: z.boolean(),
  is_tracked: z.boolean(),
});
export type FundDetailResponse = z.infer<typeof FundDetailResponseSchema>;

export const NavPointSchema = z.object({
  date: z.string(),
  nav: z.union([z.string(), z.number()]),
});
export type NavPoint = z.infer<typeof NavPointSchema>;

export const FundNavHistoryResponseSchema = z.object({
  scheme_code: z.number(),
  name: z.string(),
  history_available: z.boolean(),
  points: z.array(NavPointSchema),
});
export type FundNavHistoryResponse = z.infer<typeof FundNavHistoryResponseSchema>;

export const TrackFundResponseSchema = z.object({
  scheme_code: z.number(),
  status: z.enum(["queued", "already_tracked"]),
});
export type TrackFundResponse = z.infer<typeof TrackFundResponseSchema>;

export const NavStatusResponseSchema = z.object({
  last_run_time: z.string().nullable(),
  last_run_status: z.string().nullable(),
  last_success_time: z.string().nullable(),
  schemes_parsed: z.number(),
  funds_created: z.number(),
  funds_updated: z.number(),
  nav_rows_written: z.number(),
  is_stale: z.boolean(),
});
export type NavStatusResponse = z.infer<typeof NavStatusResponseSchema>;

// -------------------------------------------------------------
// Spec Error Details Schemas
// -------------------------------------------------------------
export const InsufficientUnitsErrorSchema = z.object({
  code: z.literal("INSUFFICIENT_UNITS"),
  message: z.string(),
  details: z.object({
    available_units: z.string(),
    date: z.string(),
  }),
});

export const LedgerInconsistentErrorSchema = z.object({
  code: z.literal("LEDGER_INCONSISTENT"),
  message: z.string(),
  details: z.object({
    fund: z.string().optional(),
    fund_id: z.string().optional(),
    date: z.string(),
  }),
});

// -------------------------------------------------------------
// SIPs (Systematic Investment Plans)
// -------------------------------------------------------------
export const SipStatusEnum = z.enum(["scheduled", "active", "paused", "ended"]);
export type SipStatus = z.infer<typeof SipStatusEnum>;

export const SipFundSchema = z.object({
  scheme_code: z.number(),
  name: z.string(),
  amc: z.string(),
  plan_type: z.string(),
  option_type: z.string(),
  asset_class: z.string(),
  sub_category: z.string().nullable().optional(),
});
export type SipFund = z.infer<typeof SipFundSchema>;

export const SipPauseSchema = z.object({
  id: z.string().uuid(),
  paused_from: z.string(),
  resumed_on: z.string().nullable(),
});
export type SipPause = z.infer<typeof SipPauseSchema>;

export const SipStatsSchema = z.object({
  installments_total: z.number(),
  executed: z.number(),
  pending: z.number(),
  skipped: z.number(),
  total_invested: z.string(),
  units_acquired: z.string(),
});
export type SipStats = z.infer<typeof SipStatsSchema>;

export const SipDetailSchema = z.object({
  id: z.string().uuid(),
  portfolio_id: z.string().uuid(),
  fund: SipFundSchema,
  amount: z.string(),
  day_of_month: z.number(),
  start_date: z.string(),
  end_date: z.string().nullable(),
  step_up_percent: z.string(),
  notes: z.string().nullable().optional(),
  status: SipStatusEnum,
  next_due_date: z.string().nullable().optional(),
  next_installment_amount: z.string().nullable().optional(),
  pauses: z.array(SipPauseSchema),
  stats: SipStatsSchema,
  created_at: z.string(),
});
export type SipDetail = z.infer<typeof SipDetailSchema>;

export const SipListResponseSchema = z.object({
  items: z.array(SipDetailSchema),
  total: z.number(),
});
export type SipListResponse = z.infer<typeof SipListResponseSchema>;

export const SipInstallmentTransactionSchema = z.object({
  id: z.string().uuid(),
  txn_date: z.string(),
  units: z.string(),
  nav: z.string(),
  amount: z.string(),
});
export type SipInstallmentTransaction = z.infer<typeof SipInstallmentTransactionSchema>;

export const SipInstallmentStatusEnum = z.enum(["pending", "executed", "skipped"]);
export type SipInstallmentStatus = z.infer<typeof SipInstallmentStatusEnum>;

export const SipInstallmentSchema = z.object({
  id: z.string().uuid(),
  sip_id: z.string().uuid(),
  due_date: z.string(),
  planned_amount: z.string(),
  status: SipInstallmentStatusEnum,
  nav_date: z.string().nullable().optional(),
  transaction: SipInstallmentTransactionSchema.nullable().optional(),
});
export type SipInstallment = z.infer<typeof SipInstallmentSchema>;

export const SipInstallmentsListResponseSchema = z.object({
  items: z.array(SipInstallmentSchema),
  total: z.number(),
  has_more: z.boolean(),
  limit: z.number(),
  offset: z.number(),
});
export type SipInstallmentsListResponse = z.infer<typeof SipInstallmentsListResponseSchema>;

export const SipPreviewItemSchema = z.object({
  due_date: z.string(),
  planned_amount: z.string(),
});
export type SipPreviewItem = z.infer<typeof SipPreviewItemSchema>;

export const SipPreviewResponseSchema = z.object({
  items: z.array(SipPreviewItemSchema),
  count: z.number(),
});
export type SipPreviewResponse = z.infer<typeof SipPreviewResponseSchema>;

// -------------------------------------------------------------
// SIP Specific Error Details Schemas
// -------------------------------------------------------------
export const SipInvalidScheduleErrorSchema = z.object({
  code: z.literal("SIP_INVALID_SCHEDULE"),
  message: z.string(),
  details: z.record(z.unknown()).optional(),
});

export const SipAlreadyPausedErrorSchema = z.object({
  code: z.literal("SIP_ALREADY_PAUSED"),
  message: z.string(),
  details: z.record(z.unknown()).optional(),
});

export const SipNotPausedErrorSchema = z.object({
  code: z.literal("SIP_NOT_PAUSED"),
  message: z.string(),
  details: z.record(z.unknown()).optional(),
});

export const SipAlreadyEndedErrorSchema = z.object({
  code: z.literal("SIP_ALREADY_ENDED"),
  message: z.string(),
  details: z.record(z.unknown()).optional(),
});

export const TransactionManagedBySipErrorSchema = z.object({
  code: z.literal("TRANSACTION_MANAGED_BY_SIP"),
  message: z.string(),
  details: z.record(z.unknown()).optional(),
});

export const InstallmentNotSkippableErrorSchema = z.object({
  code: z.literal("INSTALLMENT_NOT_SKIPPABLE"),
  message: z.string(),
  details: z.record(z.unknown()).optional(),
});

export const FundInactiveErrorSchema = z.object({
  code: z.literal("FUND_INACTIVE"),
  message: z.string(),
  details: z.record(z.unknown()).optional(),
});

// -------------------------------------------------------------
// Excel Transaction Imports (Phase 4)
// -------------------------------------------------------------
export const ImportFundSummarySchema = z.object({
  scheme_code: z.number(),
  name: z.string(),
  amc: z.string().nullable().optional(),
  plan_type: z.string().nullable().optional(),
  option_type: z.string().nullable().optional(),
  is_active: z.boolean().default(true),
});
export type ImportFundSummary = z.infer<typeof ImportFundSummarySchema>;

export const RowMessageSchema = z.object({
  level: z.enum(["error", "warning", "info"]),
  code: z.string(),
  field: z.string().nullable().optional(),
  message: z.string(),
  details: z.unknown().optional(),
});
export type RowMessage = z.infer<typeof RowMessageSchema>;

export const ImportRowResponseSchema = z.object({
  row_number: z.number(),
  status: z.enum(["ok", "warning", "duplicate", "error"]),
  fund: ImportFundSummarySchema.nullable().optional(),
  fund_name_in_file: z.string().nullable().optional(),
  txn_type: z.string().nullable().optional(),
  txn_date: z.string().nullable().optional(),
  units: z.string().nullable().optional(),
  nav: z.string().nullable().optional(),
  amount: z.string().nullable().optional(),
  notes: z.string().nullable().optional(),
  raw: z.record(z.string()).default({}),
  messages: z.array(RowMessageSchema).default([]),
});
export type ImportRow = z.infer<typeof ImportRowResponseSchema>;

export const ImportDateRangeSchema = z.object({
  from: z.string().nullable().optional(),
  to: z.string().nullable().optional(),
});

export const ImportTotalsSchema = z.object({
  buy_amount: z.string().default("0.00"),
  sell_amount: z.string().default("0.00"),
});

export const ImportSummaryResponseSchema = z.object({
  id: z.string().uuid(),
  portfolio_id: z.string().uuid(),
  filename: z.string(),
  file_sha256: z.string(),
  status: z.enum(["previewed", "committed", "undone"]),
  rows_total: z.number(),
  rows_ok: z.number(),
  rows_warning: z.number(),
  rows_duplicate: z.number(),
  rows_error: z.number(),
  will_import: z.number(),
  plan_fingerprint: z.string(),
  extra_columns: z.array(z.string()).nullable().optional(),
  funds_count: z.number().default(0),
  date_range: ImportDateRangeSchema.nullable().optional(),
  totals: ImportTotalsSchema.default({ buy_amount: "0.00", sell_amount: "0.00" }),
  blocking_errors: z.array(z.string()).default([]),
  previewed_at: z.string(),
  expires_at: z.string(),
  committed_count: z.number().nullable().optional(),
  committed_at: z.string().nullable().optional(),
  undone_count: z.number().nullable().optional(),
  undone_at: z.string().nullable().optional(),
});
export type ImportSummary = z.infer<typeof ImportSummaryResponseSchema>;

export const ImportUploadResponseSchema = z.object({
  import: ImportSummaryResponseSchema,
  rows: z.array(ImportRowResponseSchema),
});
export type ImportUploadResponse = z.infer<typeof ImportUploadResponseSchema>;

export const ImportRowsPageResponseSchema = z.object({
  items: z.array(ImportRowResponseSchema),
  has_more: z.boolean().default(false),
});
export type ImportRowsPageResponse = z.infer<typeof ImportRowsPageResponseSchema>;

export const ImportHistoryListSchema = z.array(ImportSummaryResponseSchema);
export type ImportHistoryList = z.infer<typeof ImportHistoryListSchema>;

// Phase 4 Import Errors
export const ImportFileInvalidErrorSchema = z.object({
  code: z.literal("IMPORT_FILE_INVALID"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const ImportFileTooLargeErrorSchema = z.object({
  code: z.literal("IMPORT_FILE_TOO_LARGE"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const ImportTemplateMismatchErrorSchema = z.object({
  code: z.literal("IMPORT_TEMPLATE_MISMATCH"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const ImportHasErrorsErrorSchema = z.object({
  code: z.literal("IMPORT_HAS_ERRORS"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const ImportStaleErrorSchema = z.object({
  code: z.literal("IMPORT_STALE"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const ImportNothingToImportErrorSchema = z.object({
  code: z.literal("IMPORT_NOTHING_TO_IMPORT"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const ImportAlreadyCommittedErrorSchema = z.object({
  code: z.literal("IMPORT_ALREADY_COMMITTED"),
  message: z.string(),
  details: z.unknown().optional(),
});

// -------------------------------------------------------------
// Phase 5: Valuation, XIRR, and Value Series
// -------------------------------------------------------------

export const XirrResultSchema = z.object({
  rate: z.string().nullable(),
  reason: z.string().nullable(),
  short_period: z.boolean(),
  ambiguous: z.boolean(),
  flows_count: z.number(),
  first_flow_date: z.string().nullable(),
  last_flow_date: z.string().nullable(),
  excluded_funds: z.number(),
});
export type XirrResult = z.infer<typeof XirrResultSchema>;

export const FundBasicSummarySchema = z.object({
  name: z.string(),
  amc: z.string(),
  asset_class: z.string(),
  sub_category: z.string().nullable(),
  plan_type: z.string(),
  option_type: z.string(),
});
export type FundBasicSummary = z.infer<typeof FundBasicSummarySchema>;

export const ValuationItemSchema = z.object({
  scheme_code: z.number(),
  fund: FundBasicSummarySchema,
  units: z.string(),
  avg_cost: z.string(),
  cost_basis: z.string(),
  nav: z.string(),
  nav_date: z.string().nullable(),
  nav_source: z.string(),
  nav_age_days: z.number(),
  is_stale: z.boolean(),
  nav_older_than_ledger: z.boolean(),
  current_value: z.string(),
  unrealized_gain: z.string(),
  unrealized_gain_pct: z.string().nullable(),
  realized_gain: z.string(),
  xirr: XirrResultSchema,
  is_closed: z.boolean(),
});
export type ValuationItem = z.infer<typeof ValuationItemSchema>;

export const ValuationTotalsSchema = z.object({
  cost_basis: z.string(),
  current_value: z.string(),
  unrealized_gain: z.string(),
  unrealized_gain_pct: z.string().nullable(),
  realized_gain: z.string(),
  total_gain: z.string(),
  open_positions: z.number(),
  fallback_positions: z.number(),
  stale_positions: z.number(),
  xirr: XirrResultSchema,
});
export type ValuationTotals = z.infer<typeof ValuationTotalsSchema>;

export const ValuationResponseSchema = z.object({
  as_of: z.string().nullable(),
  items: z.array(ValuationItemSchema),
  totals: ValuationTotalsSchema,
});
export type ValuationResponse = z.infer<typeof ValuationResponseSchema>;

export const PortfolioSummaryItemSchema = z.object({
  id: z.string().uuid(),
  name: z.string(),
  cost_basis: z.string(),
  current_value: z.string(),
  unrealized_gain: z.string(),
  unrealized_gain_pct: z.string().nullable(),
  realized_gain: z.string(),
  total_gain: z.string(),
  open_positions: z.number(),
  fallback_positions: z.number(),
  stale_positions: z.number(),
  xirr: XirrResultSchema,
});
export type PortfolioSummaryItem = z.infer<typeof PortfolioSummaryItemSchema>;

export const AssetClassAllocationItemSchema = z.object({
  asset_class: z.string(),
  current_value: z.string(),
  percent: z.string(),
});
export type AssetClassAllocationItem = z.infer<typeof AssetClassAllocationItemSchema>;

export const SubCategoryAllocationItemSchema = z.object({
  sub_category: z.string(),
  current_value: z.string(),
  percent: z.string(),
});
export type SubCategoryAllocationItem = z.infer<typeof SubCategoryAllocationItemSchema>;

export const AllocationSchema = z.object({
  by_asset_class: z.array(AssetClassAllocationItemSchema),
  by_sub_category: z.array(SubCategoryAllocationItemSchema),
});
export type Allocation = z.infer<typeof AllocationSchema>;

export const TopHoldingSchema = z.object({
  scheme_code: z.number(),
  fund: FundBasicSummarySchema,
  units: z.string(),
  current_value: z.string(),
  unrealized_gain: z.string(),
});
export type TopHolding = z.infer<typeof TopHoldingSchema>;

export const SummaryCountsSchema = z.object({
  portfolios: z.number(),
  open_positions: z.number(),
  fallback_positions: z.number(),
  stale_positions: z.number(),
});
export type SummaryCounts = z.infer<typeof SummaryCountsSchema>;

export const ValuationSummaryResponseSchema = z.object({
  as_of: z.string().nullable(),
  totals: ValuationTotalsSchema,
  portfolios: z.array(PortfolioSummaryItemSchema),
  allocation: AllocationSchema,
  top_holdings: z.array(TopHoldingSchema),
  counts: SummaryCountsSchema,
});
export type ValuationSummaryResponse = z.infer<typeof ValuationSummaryResponseSchema>;

export const SeriesPointSchema = z.object({
  date: z.string(),
  value: z.string(),
  cost_basis: z.string(),
});
export type SeriesPoint = z.infer<typeof SeriesPointSchema>;

export const ValueSeriesResponseSchema = z.object({
  range: z.string(),
  start_date: z.string(),
  end_date: z.string(),
  points: z.array(SeriesPointSchema),
});
export type ValueSeriesResponse = z.infer<typeof ValueSeriesResponseSchema>;

// -------------------------------------------------------------
// Phase 6: Rebalancing, Risk Scoring, and Goals
// -------------------------------------------------------------

// Rebalance schemas
export const RebalanceRowSchema = z.object({
  asset_class: z.string(),
  has_target: z.boolean(),
  current_value: z.string(),
  current_pct: z.string(),
  target_pct: z.string(),
  target_value: z.string(),
  difference: z.string(),
  class_drift: z.string(),
  action: z.enum(["buy", "sell", "hold"]),
  amount: z.string().nullable().optional(),
});
export type RebalanceRow = z.infer<typeof RebalanceRowSchema>;

export const RebalanceSuggestionSchema = z.object({
  asset_class: z.string(),
  action: z.enum(["buy", "sell"]),
  amount: z.string(),
  reason: z.string(),
});
export type RebalanceSuggestion = z.infer<typeof RebalanceSuggestionSchema>;

export const RebalanceThresholdsSchema = z.object({
  min_amount: z.string(),
  min_class_drift_pct: z.string(),
});
export type RebalanceThresholds = z.infer<typeof RebalanceThresholdsSchema>;

export const RebalanceFlagsSchema = z.object({
  fallback_positions: z.number(),
  stale_positions: z.number(),
});
export type RebalanceFlags = z.infer<typeof RebalanceFlagsSchema>;

export const RebalanceResponseSchema = z.object({
  portfolio_id: z.string(),
  as_of: z.string().nullable(),
  total_value: z.string(),
  drift_score: z.string().nullable(),
  reason: z.string().nullable(),
  thresholds: RebalanceThresholdsSchema,
  rows: z.array(RebalanceRowSchema),
  suggestions: z.array(RebalanceSuggestionSchema),
  flags: RebalanceFlagsSchema,
  methodology_version: z.number(),
  disclaimer: z.string(),
});
export type RebalanceResponse = z.infer<typeof RebalanceResponseSchema>;

export const RebalanceRunSummarySchema = z.object({
  id: z.string(),
  portfolio_id: z.string(),
  created_at: z.string(),
  as_of: z.string().nullable(),
  total_value: z.string(),
  drift_score: z.string(),
  suggestions_count: z.number(),
  methodology_version: z.number(),
});
export type RebalanceRunSummary = z.infer<typeof RebalanceRunSummarySchema>;

export const RebalanceRunDetailResponseSchema = z.object({
  id: z.string(),
  portfolio_id: z.string(),
  created_at: z.string(),
  as_of: z.string().nullable(),
  total_value: z.string(),
  drift_score: z.string(),
  suggestions_count: z.number(),
  methodology_version: z.number(),
  snapshot: z.record(z.unknown()),
});
export type RebalanceRunDetailResponse = z.infer<typeof RebalanceRunDetailResponseSchema>;

export const RebalanceRunsListResponseSchema = z.object({
  items: z.array(RebalanceRunSummarySchema),
  has_more: z.boolean(),
});
export type RebalanceRunsListResponse = z.infer<typeof RebalanceRunsListResponseSchema>;

// Risk schemas
export const RiskFactorDetailSchema = z.object({
  key: z.string(),
  score: z.string(),
  max: z.number(),
  detail: z.record(z.unknown()),
  explanation: z.string(),
});
export type RiskFactorDetail = z.infer<typeof RiskFactorDetailSchema>;

export const LargestHoldingSchema = z.object({
  scheme_code: z.number(),
  name: z.string(),
  share_pct: z.string(),
});
export type LargestHolding = z.infer<typeof LargestHoldingSchema>;

export const RiskFlagsSchema = z.object({
  fallback_positions: z.number(),
  stale_positions: z.number(),
  hybrid_equity_estimated: z.boolean(),
});
export type RiskFlags = z.infer<typeof RiskFlagsSchema>;

export const RiskResponseSchema = z.object({
  scope: z.string(),
  portfolio_id: z.string().nullable().optional(),
  as_of: z.string().nullable(),
  score: z.number().nullable(),
  label: z.string().nullable(),
  reason: z.string().nullable(),
  total_value: z.string(),
  factors: z.array(RiskFactorDetailSchema),
  largest_holding: LargestHoldingSchema.nullable(),
  flags: RiskFlagsSchema,
  methodology_version: z.number(),
  methodology_note: z.string(),
  disclaimer: z.string(),
});
export type RiskResponse = z.infer<typeof RiskResponseSchema>;

export const PortfolioRiskSummaryItemSchema = z.object({
  portfolio_id: z.string(),
  portfolio_name: z.string(),
  score: z.number().nullable(),
  label: z.string().nullable(),
  reason: z.string().nullable(),
  total_value: z.string(),
});
export type PortfolioRiskSummaryItem = z.infer<typeof PortfolioRiskSummaryItemSchema>;

export const RiskSummaryResponseSchema = z.object({
  overall: RiskResponseSchema,
  portfolios: z.array(PortfolioRiskSummaryItemSchema),
  as_of: z.string().nullable(),
});
export type RiskSummaryResponse = z.infer<typeof RiskSummaryResponseSchema>;

// Goals schemas
export const GoalInputsSchema = z.object({
  manual_current_value: z.string(),
  linked_portfolios_value: z.string(),
  current_value: z.string(),
  manual_monthly_sip: z.string(),
  linked_sips_monthly: z.string(),
  monthly_sip: z.string(),
});
export type GoalInputs = z.infer<typeof GoalInputsSchema>;

export const GoalProjectionSchema = z.object({
  assumed_annual_return_pct: z.string(),
  projected_value: z.string(),
  shortfall: z.string(),
  required_sip: z.string().nullable(),
  additional_monthly_needed: z.string().nullable(),
  progress_pct: z.string(),
});
export type GoalProjection = z.infer<typeof GoalProjectionSchema>;

export const LinkedPortfolioSchema = z.object({
  id: z.string(),
  name: z.string(),
  current_value: z.string(),
});
export type LinkedPortfolio = z.infer<typeof LinkedPortfolioSchema>;

export const LinkedSipSchema = z.object({
  id: z.string(),
  fund_name: z.string(),
  status: z.string(),
  monthly_amount_used: z.string(),
});
export type LinkedSip = z.infer<typeof LinkedSipSchema>;

export const GoalFlagsSchema = z.object({
  fallback_positions: z.number(),
  stale_positions: z.number(),
  shares_portfolios: z.boolean(),
  has_step_up_sips: z.boolean(),
});
export type GoalFlags = z.infer<typeof GoalFlagsSchema>;

export const GoalResponseSchema = z.object({
  id: z.string().nullable().optional(),
  name: z.string(),
  target_amount: z.string(),
  target_date: z.string(),
  months_remaining: z.number(),
  status: z.string(),
  inputs: GoalInputsSchema,
  projection: GoalProjectionSchema,
  linked_portfolios: z.array(LinkedPortfolioSchema),
  linked_sips: z.array(LinkedSipSchema),
  flags: GoalFlagsSchema,
  as_of: z.string(),
  disclaimer: z.string(),
  created_at: z.string().nullable().optional(),
});
export type GoalResponse = z.infer<typeof GoalResponseSchema>;

export const GoalsListResponseSchema = z.array(GoalResponseSchema);

export const GoalScenarioResponseSchema = z.object({
  as_of: z.string(),
  current_value: z.string(),
  monthly_sip: z.string(),
  annual_return_pct: z.string(),
  inflation_pct: z.string(),
  cases: z.array(z.object({
    kind: z.enum(["current", "annual_step_up", "lump_sum", "alternate_date"]),
    target_date: z.string(),
    months: z.number().int().nonnegative(),
    annual_sip_step_up_pct: z.string(),
    lump_sum: z.string(),
    projected_value: z.string(),
    target_at_date: z.string(),
    value_in_todays_rupees: z.string(),
    shortfall: z.string(),
    surplus: z.string(),
    new_contributions: z.string(),
  })),
});
export type GoalScenarioResponse = z.infer<typeof GoalScenarioResponseSchema>;
export type GoalsListResponse = z.infer<typeof GoalsListResponseSchema>;

// Phase 6 Error Schemas
export const RebalanceNoTargetsErrorSchema = z.object({
  code: z.literal("REBALANCE_NO_TARGETS"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const RebalanceNoHoldingsErrorSchema = z.object({
  code: z.literal("REBALANCE_NO_HOLDINGS"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const RebalanceRunNotFoundErrorSchema = z.object({
  code: z.literal("REBALANCE_RUN_NOT_FOUND"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const GoalNotFoundErrorSchema = z.object({
  code: z.literal("GOAL_NOT_FOUND"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const GoalLimitReachedErrorSchema = z.object({
  code: z.literal("GOAL_LIMIT_REACHED"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const GoalInvalidDateErrorSchema = z.object({
  code: z.literal("GOAL_INVALID_DATE"),
  message: z.string(),
  details: z.unknown().optional(),
});

// -------------------------------------------------------------
// Phase 7: AI Assistant Schemas
// -------------------------------------------------------------
export const AssistantStatusResponseSchema = z.object({
  configured: z.boolean(),
  provider: z.string(),
  model: z.string(),
  daily_budget_tokens: z.number(),
  daily_used_tokens: z.number(),
  daily_remaining_tokens: z.number(),
});
export type AssistantStatusResponse = z.infer<typeof AssistantStatusResponseSchema>;

export const ConversationSummarySchema = z.object({
  id: z.string().uuid(),
  title: z.string(),
  message_count: z.number(),
  created_at: z.string(),
  updated_at: z.string().nullable().optional(),
});
export type ConversationSummary = z.infer<typeof ConversationSummarySchema>;

export const ConversationListResponseSchema = z.object({
  items: z.array(ConversationSummarySchema),
  has_more: z.boolean(),
});
export type ConversationListResponse = z.infer<typeof ConversationListResponseSchema>;

export const CitationItemSchema = z.object({
  n: z.number(),
  document_id: z.string().uuid().nullable().optional(),
  title: z.string().nullable().optional(),
  page: z.number().nullable().optional(),
  section: z.string().nullable().optional(),
  chunk_id: z.string().uuid().nullable().optional(),
  snippet: z.string(),
  as_of_date: z.string().nullable().optional(),
});
export type CitationItem = z.infer<typeof CitationItemSchema>;

export const CitationIssueSchema = z.object({
  code: z.enum(["INVALID_MARKER", "NO_CITATIONS"]),
  marker: z.number().nullable().optional(),
  message: z.string(),
});
export type CitationIssue = z.infer<typeof CitationIssueSchema>;

export const AssistantMessageSchema = z.object({
  id: z.string().uuid(),
  conversation_id: z.string().uuid(),
  role: z.enum(["user", "assistant"]),
  content: z.string(),
  status: z.enum(["complete", "incomplete", "error"]),
  tool_trace: z.array(z.record(z.unknown())).default([]),
  ungrounded_numbers: z.array(z.record(z.unknown())).default([]),
  citations: z.array(CitationItemSchema).default([]),
  citation_issues: z.array(CitationIssueSchema).default([]),
  prompt_version: z.number().nullable().optional(),
  created_at: z.string(),
});
export type AssistantMessage = z.infer<typeof AssistantMessageSchema>;

export const ConversationDetailResponseSchema = z.object({
  id: z.string().uuid(),
  title: z.string(),
  message_count: z.number(),
  created_at: z.string(),
  updated_at: z.string().nullable().optional(),
  messages: z.array(AssistantMessageSchema),
});
export type ConversationDetailResponse = z.infer<typeof ConversationDetailResponseSchema>;

export const DailyUsageItemSchema = z.object({
  date: z.string(),
  requests: z.number(),
  input_tokens: z.number(),
  output_tokens: z.number(),
  cost_usd: z.string(),
});
export type DailyUsageItem = z.infer<typeof DailyUsageItemSchema>;

export const UsageSummaryResponseSchema = z.object({
  total_requests: z.number(),
  total_input_tokens: z.number(),
  total_output_tokens: z.number(),
  total_cost_usd: z.string(),
  p50_latency_ms: z.number(),
  p95_latency_ms: z.number(),
  p50_ttft_ms: z.number(),
  p95_ttft_ms: z.number(),
  daily_usage: z.array(DailyUsageItemSchema).default([]),
});
export type UsageSummaryResponse = z.infer<typeof UsageSummaryResponseSchema>;

export const GoalDraftResponseSchema = z.object({
  name: z.string(),
  target_amount: z.string(),
  target_date: z.string(),
  category: z.string(),
  confidence: z.number(),
  suggested_portfolio_ids: z.array(z.string()).default([]),
  extracted_horizon_months: z.number().nullable().optional(),
});
export type GoalDraftResponse = z.infer<typeof GoalDraftResponseSchema>;

export const SSEResultSchema = z.discriminatedUnion("event", [
  z.object({
    event: z.literal("message_start"),
    data: z.object({
      message_id: z.string(),
      role: z.literal("assistant"),
    }),
  }),
  z.object({
    event: z.literal("text_delta"),
    data: z.object({
      text: z.string(),
    }),
  }),
  z.object({
    event: z.literal("tool_start"),
    data: z.object({
      tool_call_id: z.string(),
      tool_name: z.string(),
      args: z.record(z.unknown()),
    }),
  }),
  z.object({
    event: z.literal("tool_result"),
    data: z.object({
      tool_call_id: z.string(),
      tool_name: z.string(),
      output: z.record(z.unknown()),
      duration_ms: z.number(),
      is_error: z.boolean(),
    }),
  }),
  z.object({
    event: z.literal("message_complete"),
    data: z.object({
      message_id: z.string(),
      status: z.enum(["complete", "incomplete", "error"]),
      finish_reason: z.string(),
      ungrounded_numbers: z.array(z.record(z.unknown())),
      citations: z.array(CitationItemSchema).default([]),
      citation_issues: z.array(CitationIssueSchema).default([]),
      usage: z.object({
        input_tokens: z.number(),
        output_tokens: z.number(),
        latency_ms: z.number(),
        ttft_ms: z.number().nullable().optional(),
      }),
    }),
  }),
  z.object({
    event: z.literal("error"),
    data: z.object({
      code: z.string(),
      message: z.string(),
    }),
  }),
]);
export type SSEResult = z.infer<typeof SSEResultSchema>;

export const AssistantNotConfiguredErrorSchema = z.object({
  code: z.literal("ASSISTANT_NOT_CONFIGURED"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const AssistantBudgetExceededErrorSchema = z.object({
  code: z.literal("ASSISTANT_BUDGET_EXCEEDED"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const AssistantBusyErrorSchema = z.object({
  code: z.literal("ASSISTANT_BUSY"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const ConversationLimitReachedErrorSchema = z.object({
  code: z.literal("CONVERSATION_LIMIT_REACHED"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const ConversationNotFoundErrorSchema = z.object({
  code: z.literal("CONVERSATION_NOT_FOUND"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const ConversationFullErrorSchema = z.object({
  code: z.literal("CONVERSATION_FULL"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const GoalParseFailedErrorSchema = z.object({
  code: z.literal("GOAL_PARSE_FAILED"),
  message: z.string(),
  details: z.unknown().optional(),
});

// -------------------------------------------------------------
// Phase 8: Document RAG Schemas
// -------------------------------------------------------------
export const DocumentFundSummarySchema = z.object({
  scheme_code: z.number(),
  name: z.string(),
});
export type DocumentFundSummary = z.infer<typeof DocumentFundSummarySchema>;

export const DocumentSummarySchema = z.object({
  id: z.string().uuid(),
  title: z.string(),
  doc_type: z.enum(["factsheet", "scheme_document", "other"]),
  fund: DocumentFundSummarySchema.nullable(),
  as_of_date: z.string().nullable(),
  filename: z.string(),
  file_size: z.number(),
  page_count: z.number().nullable(),
  status: z.enum(["queued", "processing", "ready", "failed"]),
  failure_code: z.string().nullable(),
  chunk_count: z.number(),
  embedding_status: z.enum(["none", "pending", "done", "failed"]),
  embedding_model: z.string().nullable(),
  browser_chunks_embedded: z.number().int().nonnegative().optional(),
  created_at: z.string(),
});
export type DocumentSummary = z.infer<typeof DocumentSummarySchema>;

export const DocumentListResponseSchema = z.object({
  items: z.array(DocumentSummarySchema),
  has_more: z.boolean(),
});
export type DocumentListResponse = z.infer<typeof DocumentListResponseSchema>;

export const DocumentChunkSchema = z.object({
  chunk_index: z.number(),
  page_number: z.number(),
  chunk_type: z.enum(["text", "table"]),
  section: z.string().nullable(),
  text: z.string(),
  char_count: z.number(),
  has_embedding: z.boolean(),
});
export type DocumentChunk = z.infer<typeof DocumentChunkSchema>;

export const DocumentChunkListResponseSchema = z.object({
  items: z.array(DocumentChunkSchema),
  has_more: z.boolean(),
});
export type DocumentChunkListResponse = z.infer<typeof DocumentChunkListResponseSchema>;

export const PassageScoresSchema = z.object({
  rrf: z.string(),
  cosine: z.string().nullable(),
  keyword_overlap: z.string(),
});
export type PassageScores = z.infer<typeof PassageScoresSchema>;

export const DocumentSearchPassageSchema = z.object({
  chunk_id: z.string().uuid(),
  document_id: z.string().uuid(),
  title: z.string(),
  doc_type: z.string(),
  scheme_code: z.number().nullable(),
  fund_name: z.string().nullable(),
  as_of_date: z.string().nullable(),
  page: z.number(),
  section: z.string().nullable(),
  chunk_type: z.enum(["text", "table"]),
  text: z.string(),
  scores: PassageScoresSchema,
});
export type DocumentSearchPassage = z.infer<typeof DocumentSearchPassageSchema>;

export const DocumentSearchFlagsSchema = z.object({
  embedding_unavailable: z.boolean(),
});
export type DocumentSearchFlags = z.infer<typeof DocumentSearchFlagsSchema>;

export const DocumentSearchResponseSchema = z.object({
  retrieval_mode: z.enum(["hybrid", "keyword_only"]),
  reason: z.enum(["NO_DOCUMENTS", "NO_RELEVANT_DOCUMENTS"]).nullable(),
  flags: DocumentSearchFlagsSchema,
  passages: z.array(DocumentSearchPassageSchema),
});
export type DocumentSearchResponse = z.infer<typeof DocumentSearchResponseSchema>;

export const DocumentLimitsSchema = z.object({
  max_bytes: z.number(),
  max_pages: z.number(),
  max_chunks: z.number(),
  max_documents_per_user: z.number(),
  max_chunks_per_user: z.number(),
  uploads_per_hour: z.number(),
});
export type DocumentLimits = z.infer<typeof DocumentLimitsSchema>;

export const DocumentStatusResponseSchema = z.object({
  embedding_provider: z.string(),
  embedding_model: z.string().nullable(),
  retrieval_mode: z.enum(["hybrid", "keyword_only"]),
  documents_ready: z.number(),
  chunks_total: z.number(),
  chunks_embedded: z.number(),
  browser_embedding: z.object({
    model: z.string(),
    chunks_embedded: z.number().int().nonnegative(),
  }).optional(),
  limits: DocumentLimitsSchema,
});
export type DocumentStatusResponse = z.infer<typeof DocumentStatusResponseSchema>;

export const FundOverlapResponseSchema = z.object({
  valuation_as_of: z.string().nullable(),
  total_funds: z.number(),
  covered_funds: z.number(),
  recognized_pct: z.string(),
  shared_exposure_pct: z.string().nullable(),
  shared_security_count: z.number().nullable(),
  sector_coverage_pct: z.string(),
  sources: z.array(z.object({
    scheme_code: z.number(),
    fund_name: z.string(),
    state: z.enum(["available", "missing", "processing", "unreadable"]),
    disclosure: z.object({ id: z.string().uuid(), title: z.string(), as_of_date: z.string().nullable() }).nullable(),
    holdings_weight_pct: z.string().nullable(),
    estimated_value: z.boolean(),
  })),
  securities: z.array(z.object({
    name: z.string(),
    isin: z.string().nullable(),
    portfolio_pct: z.string(),
    funds: z.array(z.object({ scheme_code: z.number(), weight_pct: z.string(), page: z.number() })),
  })),
  sectors: z.array(z.object({ name: z.string(), portfolio_pct: z.string() })),
  fund_pairs: z.array(z.object({ first_code: z.number(), second_code: z.number(), shared_count: z.number(), overlap_pct: z.string() })),
});
export type FundOverlapResponse = z.infer<typeof FundOverlapResponseSchema>;

export const BrowserIndexBatchSchema = z.object({
  items: z.array(z.object({
    id: z.string().uuid(),
    chunk_type: z.enum(["text", "table"]),
    section: z.string().nullable(),
    text: z.string(),
  })),
});
export const BrowserIndexProgressSchema = z.object({ chunks_embedded: z.number().int().nonnegative() });

export const DocumentNotFoundErrorSchema = z.object({
  code: z.literal("DOCUMENT_NOT_FOUND"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const DocumentFileInvalidErrorSchema = z.object({
  code: z.literal("DOCUMENT_FILE_INVALID"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const DocumentTooLargeErrorSchema = z.object({
  code: z.literal("DOCUMENT_TOO_LARGE"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const DocumentDuplicateErrorSchema = z.object({
  code: z.literal("DOCUMENT_DUPLICATE"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const DocumentLimitReachedErrorSchema = z.object({
  code: z.literal("DOCUMENT_LIMIT_REACHED"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const DocumentNotReadyErrorSchema = z.object({
  code: z.literal("DOCUMENT_NOT_READY"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const EmbeddingsNotConfiguredErrorSchema = z.object({
  code: z.literal("EMBEDDINGS_NOT_CONFIGURED"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const EmbeddingModelChangedErrorSchema = z.object({
  code: z.literal("EMBEDDING_MODEL_CHANGED"),
  message: z.string(),
  details: z.unknown().optional(),
});

// ==============================================================================
// Phase 10: SIP Health, Benchmark Comparison, Cost Drag & Goal Probability
// ==============================================================================

export const SipHealthItemSchema = z.object({
  sip_id: z.string().uuid(),
  scheme_code: z.number(),
  fund_name: z.string(),
  status: z.string(),
  health_label: z.enum(["healthy", "attention", "at_risk"]),
  expected_installments: z.number(),
  executed: z.number(),
  skipped: z.number(),
  pending_delayed: z.number(),
  missed: z.number(),
  adherence_pct: z.string().nullable(),
  current_streak: z.number(),
  total_invested: z.string(),
  units_acquired: z.string(),
  next_due_date: z.string().nullable(),
});
export type SipHealthItem = z.infer<typeof SipHealthItemSchema>;

export const SipHealthSummarySchema = z.object({
  total_sips: z.number(),
  healthy_count: z.number(),
  attention_count: z.number(),
  at_risk_count: z.number(),
  expected_installments: z.number(),
  executed: z.number(),
  skipped: z.number(),
  pending_delayed: z.number(),
  missed: z.number(),
  overall_adherence_pct: z.string().nullable(),
});
export type SipHealthSummary = z.infer<typeof SipHealthSummarySchema>;

export const SipStopWhatIfSchema = z.object({
  monthly_amount: z.string(),
  months_total: z.number(),
  stop_after_months: z.number(),
  annual_return_pct: z.string(),
  stopped_corpus: z.string(),
  continuing_corpus: z.string(),
  difference: z.string(),
});
export type SipStopWhatIf = z.infer<typeof SipStopWhatIfSchema>;

export const SipHealthResponseSchema = z.object({
  portfolio_id: z.string().uuid(),
  as_of: z.string(),
  summary: SipHealthSummarySchema,
  sips: z.array(SipHealthItemSchema),
  what_if: SipStopWhatIfSchema.nullable(),
});
export type SipHealthResponse = z.infer<typeof SipHealthResponseSchema>;

export const BenchmarkFundSchema = z.object({
  scheme_code: z.number(),
  name: z.string(),
  amc: z.string().nullable(),
});

export const BenchmarkFlagsSchema = z.object({
  benchmark_insufficient_units: z.boolean(),
  benchmark_history_starts_late: z.boolean(),
  nav_gap_days: z.number(),
  nav_gap_count: z.number(),
});

export const BenchmarkComparisonResponseSchema = z.object({
  portfolio_id: z.string().uuid(),
  benchmark: BenchmarkFundSchema,
  as_of: z.string(),
  benchmark_value: z.string(),
  portfolio_value: z.string(),
  difference: z.string(),
  benchmark_xirr: XirrResultSchema,
  portfolio_xirr: XirrResultSchema,
  xirr_difference: z.string().nullable(),
  benchmark_units: z.string(),
  terminal_nav: z.string().nullable(),
  terminal_nav_date: z.string().nullable(),
  flags: BenchmarkFlagsSchema,
});
export type BenchmarkComparisonResponse = z.infer<
  typeof BenchmarkComparisonResponseSchema
>;

export const FundCostItemSchema = z.object({
  scheme_code: z.number(),
  fund_name: z.string(),
  asset_class: z.string(),
  expense_ratio_pct: z.string(),
  updated_at: z.string(),
});
export type FundCostItem = z.infer<typeof FundCostItemSchema>;

export const FundCostListResponseSchema = z.object({
  items: z.array(FundCostItemSchema),
  note: z.string(),
});
export type FundCostListResponse = z.infer<typeof FundCostListResponseSchema>;

export const DeleteFundCostResponseSchema = z.object({
  scheme_code: z.number(),
  deleted: z.boolean(),
});
export type DeleteFundCostResponse = z.infer<typeof DeleteFundCostResponseSchema>;

export const CostDragFundRowSchema = z.object({
  scheme_code: z.number(),
  fund_name: z.string(),
  asset_class: z.string(),
  position_value: z.string(),
  expense_ratio_pct: z.string().nullable(),
  annual_cost_inr: z.string().nullable(),
  projected_drag_inr: z.string().nullable(),
  has_ter: z.boolean(),
});
export type CostDragFundRow = z.infer<typeof CostDragFundRowSchema>;

export const MissingTerFundSchema = z.object({
  scheme_code: z.number(),
  fund_name: z.string(),
  asset_class: z.string(),
  position_value: z.string(),
});
export type MissingTerFund = z.infer<typeof MissingTerFundSchema>;

export const PortfolioCostDragResponseSchema = z.object({
  portfolio_id: z.string().uuid(),
  years: z.number(),
  gross_return_pct: z.string(),
  total_portfolio_value: z.string(),
  covered_value: z.string(),
  weighted_avg_ter_pct: z.string().nullable(),
  total_annual_cost_inr: z.string(),
  total_projected_drag_inr: z.string(),
  funds: z.array(CostDragFundRowSchema),
  missing_ter_funds: z.array(MissingTerFundSchema),
  note: z.string(),
});
export type PortfolioCostDragResponse = z.infer<typeof PortfolioCostDragResponseSchema>;

export const ProbabilityAssumptionsSchema = z.object({
  annual_return_pct: z.string(),
  annual_vol_pct: z.string(),
  source: z.string(),
  equity_pct: z.string().nullable().optional(),
  note: z.string(),
});
export type ProbabilityAssumptions = z.infer<typeof ProbabilityAssumptionsSchema>;

export const GoalProbabilityResponseSchema = z.object({
  goal_id: z.string().uuid().nullable().optional(),
  goal_name: z.string().nullable().optional(),
  target_amount: z.string(),
  target_date: z.string(),
  months: z.number(),
  current_value: z.string(),
  monthly_sip: z.string(),
  probability_pct: z.string(),
  p10: z.string(),
  p50: z.string(),
  p90: z.string(),
  mean: z.string(),
  deterministic_projected_value: z.string(),
  paths: z.number(),
  seed: z.number(),
  assumptions: ProbabilityAssumptionsSchema,
  note: z.string(),
});
export type GoalProbabilityResponse = z.infer<typeof GoalProbabilityResponseSchema>;

export const BenchmarkNotTrackedErrorSchema = z.object({
  code: z.literal("BENCHMARK_NOT_TRACKED"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const BenchmarkNoHistoryErrorSchema = z.object({
  code: z.literal("BENCHMARK_NO_HISTORY"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const CostInputInvalidErrorSchema = z.object({
  code: z.literal("COST_INPUT_INVALID"),
  message: z.string(),
  details: z.unknown().optional(),
});

export const ProbabilityInputInvalidErrorSchema = z.object({
  code: z.literal("PROBABILITY_INPUT_INVALID"),
  message: z.string(),
  details: z.unknown().optional(),
});

// ==============================================================================
// Phase 11: Alerts, Notifications, Delivery Channels & Evaluation
// ==============================================================================

export const AlertRuleItemSchema = z.object({
  id: z.string().uuid(),
  rule_type: z.enum(["DRIFT_ABOVE", "SIP_DELAYED", "GOAL_OFF_TRACK"]),
  portfolio_id: z.string().uuid().nullable(),
  portfolio_name: z.string().nullable(),
  goal_id: z.string().uuid().nullable(),
  goal_name: z.string().nullable(),
  threshold_pct: z.string().nullable(),
  enabled: z.boolean(),
  has_open_event: z.boolean(),
  last_evaluated_at: z.string().nullable(),
  last_value: z.string().nullable(),
  created_at: z.string(),
  updated_at: z.string(),
});
export type AlertRuleItem = z.infer<typeof AlertRuleItemSchema>;

export const AlertRulesListResponseSchema = z.object({
  items: z.array(AlertRuleItemSchema),
  max_rules: z.number(),
});
export type AlertRulesListResponse = z.infer<typeof AlertRulesListResponseSchema>;

export const DeleteAlertRuleResponseSchema = z.object({
  id: z.string().uuid(),
  deleted: z.boolean(),
});

export const NotificationItemSchema = z.object({
  id: z.string().uuid(),
  event_id: z.string().uuid().nullable(),
  title: z.string(),
  body: z.string(),
  severity: z.enum(["info", "warning"]),
  read_at: z.string().nullable(),
  created_at: z.string(),
});
export type NotificationItem = z.infer<typeof NotificationItemSchema>;

export const NotificationsListResponseSchema = z.object({
  items: z.array(NotificationItemSchema),
  has_more: z.boolean(),
});
export type NotificationsListResponse = z.infer<typeof NotificationsListResponseSchema>;

export const UnreadCountResponseSchema = z.object({
  unread_count: z.number(),
});
export type UnreadCountResponse = z.infer<typeof UnreadCountResponseSchema>;

export const MarkAllReadResponseSchema = z.object({
  marked_count: z.number(),
});

export const DeleteNotificationResponseSchema = z.object({
  id: z.string().uuid(),
  deleted: z.boolean(),
});

export const DeliverySummarySchema = z.object({
  id: z.string().uuid(),
  status: z.enum(["pending", "sent", "failed", "suppressed"]),
  attempts: z.number(),
  last_status_code: z.number().nullable(),
  last_error: z.string().nullable(),
  created_at: z.string(),
});

export const AlertChannelItemSchema = z.object({
  id: z.string().uuid(),
  kind: z.enum(["webhook", "email"]),
  url_host: z.string().nullable(),
  url: z.string().nullable(),
  secret_version: z.number(),
  enabled: z.boolean(),
  created_at: z.string(),
  updated_at: z.string(),
  recent_deliveries: z.array(DeliverySummarySchema),
});
export type AlertChannelItem = z.infer<typeof AlertChannelItemSchema>;

export const AlertChannelsListResponseSchema = z.object({
  items: z.array(AlertChannelItemSchema),
  email_configured: z.boolean(),
  account_email: z.string(),
  max_webhooks: z.number(),
});
export type AlertChannelsListResponse = z.infer<typeof AlertChannelsListResponseSchema>;

export const CreateAlertChannelResponseSchema = z.object({
  channel: AlertChannelItemSchema,
  signing_secret: z.string().nullable(),
});
export type CreateAlertChannelResponse = z.infer<typeof CreateAlertChannelResponseSchema>;

export const RotateSecretResponseSchema = z.object({
  channel_id: z.string().uuid(),
  secret_version: z.number(),
  signing_secret: z.string(),
});
export type RotateSecretResponse = z.infer<typeof RotateSecretResponseSchema>;

export const DeleteAlertChannelResponseSchema = z.object({
  id: z.string().uuid(),
  deleted: z.boolean(),
});

export const TestChannelResponseSchema = z.object({
  channel_id: z.string().uuid(),
  delivery_id: z.string().uuid(),
  status: z.enum(["pending", "sent", "failed", "suppressed"]),
  last_status_code: z.number().nullable(),
  last_error: z.string().nullable(),
});
export type TestChannelResponse = z.infer<typeof TestChannelResponseSchema>;

export const AlertsStatusResponseSchema = z.object({
  email_configured: z.boolean(),
  email_enabled: z.boolean(),
  webhooks_count: z.number(),
  max_webhooks: z.number(),
  rules_count: z.number(),
  max_rules: z.number(),
  unread_count: z.number(),
  last_evaluated_at: z.string().nullable(),
});
export type AlertsStatusResponse = z.infer<typeof AlertsStatusResponseSchema>;

export const EvaluateAlertsResponseSchema = z.object({
  evaluated_rules: z.number(),
  opened_events: z.number(),
  renotified_events: z.number(),
  resolved_events: z.number(),
  notifications_created: z.number(),
  deliveries_enqueued: z.number(),
  skipped_rules: z.number(),
});
export type EvaluateAlertsResponse = z.infer<typeof EvaluateAlertsResponseSchema>;

export const AlertRuleNotFoundErrorSchema = z.object({
  code: z.literal("ALERT_RULE_NOT_FOUND"),
  message: z.string(),
  details: z.unknown().optional(),
});
export const AlertRuleLimitReachedErrorSchema = z.object({
  code: z.literal("ALERT_RULE_LIMIT_REACHED"),
  message: z.string(),
  details: z.unknown().optional(),
});
export const AlertRuleDuplicateErrorSchema = z.object({
  code: z.literal("ALERT_RULE_DUPLICATE"),
  message: z.string(),
  details: z.unknown().optional(),
});
export const AlertRuleInvalidErrorSchema = z.object({
  code: z.literal("ALERT_RULE_INVALID"),
  message: z.string(),
  details: z.unknown().optional(),
});
export const ChannelNotFoundErrorSchema = z.object({
  code: z.literal("CHANNEL_NOT_FOUND"),
  message: z.string(),
  details: z.unknown().optional(),
});
export const ChannelLimitReachedErrorSchema = z.object({
  code: z.literal("CHANNEL_LIMIT_REACHED"),
  message: z.string(),
  details: z.unknown().optional(),
});
export const WebhookUrlInvalidErrorSchema = z.object({
  code: z.literal("WEBHOOK_URL_INVALID"),
  message: z.string(),
  details: z.unknown().optional(),
});
export const EmailNotConfiguredErrorSchema = z.object({
  code: z.literal("EMAIL_NOT_CONFIGURED"),
  message: z.string(),
  details: z.unknown().optional(),
});
export const NotificationNotFoundErrorSchema = z.object({
  code: z.literal("NOTIFICATION_NOT_FOUND"),
  message: z.string(),
  details: z.unknown().optional(),
});





