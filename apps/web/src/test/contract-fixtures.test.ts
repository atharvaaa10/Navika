import { describe, expect, it } from "vitest";
import { z } from "zod";
import {
  FundDetailResponseSchema,
  FundInactiveErrorSchema,
  FundNavHistoryResponseSchema,
  FundSearchResponseSchema,
  HoldingsResponseSchema,
  ImportAlreadyCommittedErrorSchema,
  ImportFileInvalidErrorSchema,
  ImportFileTooLargeErrorSchema,
  ImportHasErrorsErrorSchema,
  ImportHistoryListSchema,
  ImportNothingToImportErrorSchema,
  ImportRowsPageResponseSchema,
  ImportStaleErrorSchema,
  ImportSummaryResponseSchema,
  ImportTemplateMismatchErrorSchema,
  InstallmentNotSkippableErrorSchema,
  InsufficientUnitsErrorSchema,
  LedgerInconsistentErrorSchema,
  NavStatusResponseSchema,
  PortfolioDetailSchema,
  SipAlreadyEndedErrorSchema,
  SipAlreadyPausedErrorSchema,
  SipDetailSchema,
  SipInstallmentsListResponseSchema,
  SipInvalidScheduleErrorSchema,
  SipListResponseSchema,
  SipNotPausedErrorSchema,
  SipPreviewResponseSchema,
  TargetAllocationSchema,
  TrackFundResponseSchema,
  TransactionListResponseSchema,
  TransactionManagedBySipErrorSchema,
  ValuationResponseSchema,
  ValuationSummaryResponseSchema,
  ValueSeriesResponseSchema,
  RebalanceResponseSchema,
  RebalanceRunsListResponseSchema,
  RebalanceRunDetailResponseSchema,
  RiskResponseSchema,
  RiskSummaryResponseSchema,
  GoalResponseSchema,
  GoalsListResponseSchema,
  RebalanceNoTargetsErrorSchema,
  RebalanceNoHoldingsErrorSchema,
  GoalInvalidDateErrorSchema,
  GoalLimitReachedErrorSchema,
  GoalNotFoundErrorSchema,
  AssistantStatusResponseSchema,
  ConversationListResponseSchema,
  ConversationDetailResponseSchema,
  UsageSummaryResponseSchema,
  GoalDraftResponseSchema,
  SSEResultSchema,
  AssistantNotConfiguredErrorSchema,
  AssistantBudgetExceededErrorSchema,
  AssistantBusyErrorSchema,
  ConversationLimitReachedErrorSchema,
  ConversationNotFoundErrorSchema,
  ConversationFullErrorSchema,
  GoalParseFailedErrorSchema,
  DocumentListResponseSchema,
  DocumentSummarySchema,
  DocumentChunkListResponseSchema,
  DocumentSearchResponseSchema,
  DocumentStatusResponseSchema,
  DocumentNotFoundErrorSchema,
  DocumentFileInvalidErrorSchema,
  DocumentTooLargeErrorSchema,
  DocumentDuplicateErrorSchema,
  DocumentLimitReachedErrorSchema,
  DocumentNotReadyErrorSchema,
  EmbeddingsNotConfiguredErrorSchema,
  EmbeddingModelChangedErrorSchema,
  SipHealthResponseSchema,
  BenchmarkComparisonResponseSchema,
  FundCostListResponseSchema,
  PortfolioCostDragResponseSchema,
  GoalProbabilityResponseSchema,
  BenchmarkNotTrackedErrorSchema,
  BenchmarkNoHistoryErrorSchema,
  CostInputInvalidErrorSchema,
  ProbabilityInputInvalidErrorSchema,
  AlertRulesListResponseSchema,
  NotificationsListResponseSchema,
  UnreadCountResponseSchema,
  AlertChannelsListResponseSchema,
  CreateAlertChannelResponseSchema,
  RotateSecretResponseSchema,
  TestChannelResponseSchema,
  AlertsStatusResponseSchema,
  EvaluateAlertsResponseSchema,
  AlertRuleNotFoundErrorSchema,
  AlertRuleLimitReachedErrorSchema,
  AlertRuleDuplicateErrorSchema,
  AlertRuleInvalidErrorSchema,
  ChannelNotFoundErrorSchema,
  ChannelLimitReachedErrorSchema,
  WebhookUrlInvalidErrorSchema,
  EmailNotConfiguredErrorSchema,
  NotificationNotFoundErrorSchema,
  validateContract,
} from "@/lib/schemas/contract";

import portfolioDetailFixture from "./fixtures/contract/portfolio-detail.json";
import holdingsFixture from "./fixtures/contract/holdings.json";
import transactionsFixture from "./fixtures/contract/transactions.json";
import targetsFixture from "./fixtures/contract/targets.json";
import insufficientUnitsFixture from "./fixtures/contract/error-insufficient-units.json";
import ledgerInconsistentFixture from "./fixtures/contract/error-ledger-inconsistent.json";
import fundsSearchFixture from "./fixtures/contract/funds-search.json";
import fundDetailFixture from "./fixtures/contract/fund-detail.json";
import navHistoryFixture from "./fixtures/contract/nav-history.json";
import navStatusFixture from "./fixtures/contract/nav-status.json";
import trackFundFixture from "./fixtures/contract/track-fund.json";
import sipDetailFixture from "./fixtures/contract/sip-detail.json";
import sipsListFixture from "./fixtures/contract/sips-list.json";
import sipInstallmentsFixture from "./fixtures/contract/sip-installments.json";
import sipPreviewFixture from "./fixtures/contract/sip-preview.json";
import errorSipInvalidScheduleFixture from "./fixtures/contract/error-sip-invalid-schedule.json";
import errorSipAlreadyPausedFixture from "./fixtures/contract/error-sip-already-paused.json";
import errorSipNotPausedFixture from "./fixtures/contract/error-sip-not-paused.json";
import errorSipAlreadyEndedFixture from "./fixtures/contract/error-sip-already-ended.json";
import errorTransactionManagedBySipFixture from "./fixtures/contract/error-transaction-managed-by-sip.json";
import errorInstallmentNotSkippableFixture from "./fixtures/contract/error-installment-not-skippable.json";
import errorFundInactiveFixture from "./fixtures/contract/error-fund-inactive.json";
import importSummaryFixture from "./fixtures/contract/import-summary.json";
import importRowsFixture from "./fixtures/contract/import-rows.json";
import importHistoryFixture from "./fixtures/contract/import-history.json";
import errorImportAlreadyCommittedFixture from "./fixtures/contract/error-import-already-committed.json";
import errorImportFileInvalidFixture from "./fixtures/contract/error-import-file-invalid.json";
import errorImportFileTooLargeFixture from "./fixtures/contract/error-import-file-too-large.json";
import errorImportHasErrorsFixture from "./fixtures/contract/error-import-has-errors.json";
import errorImportNothingToImportFixture from "./fixtures/contract/error-import-nothing-to-import.json";
import errorImportStaleFixture from "./fixtures/contract/error-import-stale.json";
import errorImportTemplateMismatchFixture from "./fixtures/contract/error-import-template-mismatch.json";
import valuationResponseFixture from "./fixtures/contract/valuation-response.json";
import valuationWithFallbackFixture from "./fixtures/contract/valuation-with-fallback.json";
import valuationWithStaleFixture from "./fixtures/contract/valuation-with-stale.json";
import valuationWithXirrNullFixture from "./fixtures/contract/valuation-with-xirr-null.json";
import valuationWithAmbiguousXirrFixture from "./fixtures/contract/valuation-with-ambiguous-xirr.json";
import valuationSummaryFixture from "./fixtures/contract/valuation-summary.json";
import valueSeriesFixture from "./fixtures/contract/value-series.json";
import rebalanceResponseFixture from "./fixtures/contract/rebalance-response.json";
import rebalanceNoTargetsFixture from "./fixtures/contract/rebalance-no-targets.json";
import rebalanceNoHoldingsFixture from "./fixtures/contract/rebalance-no-holdings.json";
import rebalanceRunsListFixture from "./fixtures/contract/rebalance-runs-list.json";
import rebalanceRunDetailFixture from "./fixtures/contract/rebalance-run-detail.json";
import riskResponseFixture from "./fixtures/contract/risk-response.json";
import riskSummaryFixture from "./fixtures/contract/risk-summary.json";
import riskWithReasonFixture from "./fixtures/contract/risk-with-reason.json";
import goalsListFixture from "./fixtures/contract/goals-list.json";
import goalDetailFixture from "./fixtures/contract/goal-detail.json";
import goalPreviewFixture from "./fixtures/contract/goal-preview.json";
import errorRebalanceNoTargetsFixture from "./fixtures/contract/error-rebalance-no-targets.json";
import errorRebalanceNoHoldingsFixture from "./fixtures/contract/error-rebalance-no-holdings.json";
import errorGoalInvalidDateFixture from "./fixtures/contract/error-goal-invalid-date.json";
import errorGoalLimitReachedFixture from "./fixtures/contract/error-goal-limit-reached.json";
import errorGoalNotFoundFixture from "./fixtures/contract/error-goal-not-found.json";
import assistantStatusFixture from "./fixtures/contract/assistant-status.json";
import assistantConversationsFixture from "./fixtures/contract/assistant-conversations.json";
import assistantConversationDetailFixture from "./fixtures/contract/assistant-conversation-detail.json";
import assistantUsageFixture from "./fixtures/contract/assistant-usage.json";
import assistantParseGoalFixture from "./fixtures/contract/assistant-parse-goal.json";
import assistantSseStreamFixture from "./fixtures/contract/assistant-sse-stream.json";
import errorAssistantNotConfiguredFixture from "./fixtures/contract/error-assistant-not-configured.json";
import errorAssistantBudgetExceededFixture from "./fixtures/contract/error-assistant-budget-exceeded.json";
import errorAssistantBusyFixture from "./fixtures/contract/error-assistant-busy.json";
import errorConversationLimitReachedFixture from "./fixtures/contract/error-conversation-limit-reached.json";
import errorConversationNotFoundFixture from "./fixtures/contract/error-conversation-not-found.json";
import errorConversationFullFixture from "./fixtures/contract/error-conversation-full.json";
import errorGoalParseFailedFixture from "./fixtures/contract/error-goal-parse-failed.json";
import documentsListFixture from "./fixtures/contract/documents-list.json";
import documentDetailFixture from "./fixtures/contract/document-detail.json";
import documentChunksFixture from "./fixtures/contract/document-chunks.json";
import documentSearchResultsFixture from "./fixtures/contract/document-search-results.json";
import documentSearchNoDocsFixture from "./fixtures/contract/document-search-no-docs.json";
import documentSearchNoRelevantFixture from "./fixtures/contract/document-search-no-relevant.json";
import documentStatusFixture from "./fixtures/contract/document-status.json";
import errorDocumentNotFoundFixture from "./fixtures/contract/error-document-not-found.json";
import errorDocumentFileInvalidFixture from "./fixtures/contract/error-document-file-invalid.json";
import errorDocumentTooLargeFixture from "./fixtures/contract/error-document-too-large.json";
import errorDocumentDuplicateFixture from "./fixtures/contract/error-document-duplicate.json";
import errorDocumentLimitReachedFixture from "./fixtures/contract/error-document-limit-reached.json";
import errorDocumentNotReadyFixture from "./fixtures/contract/error-document-not-ready.json";
import errorEmbeddingsNotConfiguredFixture from "./fixtures/contract/error-embeddings-not-configured.json";
import errorEmbeddingModelChangedFixture from "./fixtures/contract/error-embedding-model-changed.json";
import sipHealthFixture from "./fixtures/contract/sip-health.json";
import benchmarkComparisonFixture from "./fixtures/contract/benchmark-comparison.json";
import fundCostsFixture from "./fixtures/contract/fund-costs.json";
import costDragFixture from "./fixtures/contract/cost-drag.json";
import goalProbabilityFixture from "./fixtures/contract/goal-probability.json";
import errorBenchmarkNotTrackedFixture from "./fixtures/contract/error-benchmark-not-tracked.json";
import errorBenchmarkNoHistoryFixture from "./fixtures/contract/error-benchmark-no-history.json";
import errorCostInputInvalidFixture from "./fixtures/contract/error-cost-input-invalid.json";
import errorProbabilityInputInvalidFixture from "./fixtures/contract/error-probability-input-invalid.json";
import alertRulesListFixture from "./fixtures/contract/alert-rules-list.json";
import alertNotificationsListFixture from "./fixtures/contract/alert-notifications-list.json";
import alertUnreadCountFixture from "./fixtures/contract/alert-unread-count.json";
import alertChannelsListFixture from "./fixtures/contract/alert-channels-list.json";
import alertChannelCreatedFixture from "./fixtures/contract/alert-channel-created.json";
import alertSecretRotatedFixture from "./fixtures/contract/alert-secret-rotated.json";
import alertChannelTestFixture from "./fixtures/contract/alert-channel-test.json";
import alertStatusFixture from "./fixtures/contract/alert-status.json";
import alertEvaluateFixture from "./fixtures/contract/alert-evaluate.json";
import errorAlertRuleNotFoundFixture from "./fixtures/contract/error-alert-rule-not-found.json";
import errorAlertRuleLimitFixture from "./fixtures/contract/error-alert-rule-limit.json";
import errorAlertRuleDuplicateFixture from "./fixtures/contract/error-alert-rule-duplicate.json";
import errorAlertRuleInvalidFixture from "./fixtures/contract/error-alert-rule-invalid.json";
import errorChannelNotFoundFixture from "./fixtures/contract/error-channel-not-found.json";
import errorChannelLimitFixture from "./fixtures/contract/error-channel-limit.json";
import errorWebhookUrlInvalidFixture from "./fixtures/contract/error-webhook-url-invalid.json";
import errorEmailNotConfiguredFixture from "./fixtures/contract/error-email-not-configured.json";
import errorNotificationNotFoundFixture from "./fixtures/contract/error-notification-not-found.json";



describe("Committed Contract Fixtures Validation", () => {
  it("validates portfolio-detail.json against PortfolioDetailSchema", () => {
    const data = validateContract(
      PortfolioDetailSchema,
      portfolioDetailFixture,
      "portfolio-detail.json",
    );
    expect(data.name).toBe("Retirement");
    expect(data.open_positions).toBe(1);
    expect(data.total_cost_basis).toBe("6400.00");
  });

  it("validates holdings.json against HoldingsResponseSchema", () => {
    const data = validateContract(
      HoldingsResponseSchema,
      holdingsFixture,
      "holdings.json",
    );
    expect(data.items.length).toBe(1);
    expect(data.items[0]?.fund.sub_category).toBe("flexi-cap");
    expect(data.totals.cost_basis).toBe("6400.00");
  });

  it("validates transactions.json against TransactionListResponseSchema", () => {
    const data = validateContract(
      TransactionListResponseSchema,
      transactionsFixture,
      "transactions.json",
    );
    expect(data.items.length).toBe(3);
    expect(data.items[0]?.txn_type).toBe("buy");
    expect(data.items[2]?.txn_type).toBe("sell");
  });

  it("validates targets.json against TargetAllocationSchema array", () => {
    const data = validateContract(
      z.array(TargetAllocationSchema),
      targetsFixture,
      "targets.json",
    );
    expect(data.length).toBe(3);
  });

  it("validates error fixtures against spec error schemas", () => {
    const errUnits = validateContract(
      InsufficientUnitsErrorSchema,
      insufficientUnitsFixture,
      "error-insufficient-units.json",
    );
    expect(errUnits.code).toBe("INSUFFICIENT_UNITS");
    expect(errUnits.details.available_units).toBe("120.0000");

    const errLedger = validateContract(
      LedgerInconsistentErrorSchema,
      ledgerInconsistentFixture,
      "error-ledger-inconsistent.json",
    );
    expect(errLedger.code).toBe("LEDGER_INCONSISTENT");
    expect(errLedger.details.date).toBe("2025-04-10");
  });

  it("validates funds fixtures against fund schemas", () => {
    const searchData = validateContract(
      FundSearchResponseSchema,
      fundsSearchFixture,
      "funds-search.json",
    );
    expect(searchData.items.length).toBe(1);

    const detailData = validateContract(
      FundDetailResponseSchema,
      fundDetailFixture,
      "fund-detail.json",
    );
    expect(detailData.scheme_code).toBe(122639);

    const navHist = validateContract(
      FundNavHistoryResponseSchema,
      navHistoryFixture,
      "nav-history.json",
    );
    expect(navHist.points.length).toBe(3);

    const navStatus = validateContract(
      NavStatusResponseSchema,
      navStatusFixture,
      "nav-status.json",
    );
    expect(navStatus.is_stale).toBe(false);

    const track = validateContract(
      TrackFundResponseSchema,
      trackFundFixture,
      "track-fund.json",
    );
    expect(track.status).toBe("already_tracked");
  });

  it("validates SIP fixtures against SIP schemas", () => {
    const sipDetail = validateContract(
      SipDetailSchema,
      sipDetailFixture,
      "sip-detail.json",
    );
    expect(sipDetail.amount).toBe("5000.00");
    expect(sipDetail.day_of_month).toBe(10);
    expect(sipDetail.fund.scheme_code).toBe(122639);
    expect(sipDetail.status).toBe("active");

    const sipsList = validateContract(
      SipListResponseSchema,
      sipsListFixture,
      "sips-list.json",
    );
    expect(sipsList.items.length).toBe(1);
    expect(sipsList.total).toBe(1);

    const installments = validateContract(
      SipInstallmentsListResponseSchema,
      sipInstallmentsFixture,
      "sip-installments.json",
    );
    expect(installments.items.length).toBe(2);
    expect(installments.items[0]?.status).toBe("executed");
    expect(installments.items[0]?.transaction?.units).toBe("90.2527");
    expect(installments.items[1]?.status).toBe("pending");
    expect(installments.items[1]?.transaction).toBeNull();

    const preview = validateContract(
      SipPreviewResponseSchema,
      sipPreviewFixture,
      "sip-preview.json",
    );
    expect(preview.items.length).toBe(6);
    expect(preview.count).toBe(6);
  });

  it("validates SIP error fixtures against spec error schemas", () => {
    const errSched = validateContract(
      SipInvalidScheduleErrorSchema,
      errorSipInvalidScheduleFixture,
      "error-sip-invalid-schedule.json",
    );
    expect(errSched.code).toBe("SIP_INVALID_SCHEDULE");

    const errPaused = validateContract(
      SipAlreadyPausedErrorSchema,
      errorSipAlreadyPausedFixture,
      "error-sip-already-paused.json",
    );
    expect(errPaused.code).toBe("SIP_ALREADY_PAUSED");

    const errNotPaused = validateContract(
      SipNotPausedErrorSchema,
      errorSipNotPausedFixture,
      "error-sip-not-paused.json",
    );
    expect(errNotPaused.code).toBe("SIP_NOT_PAUSED");

    const errEnded = validateContract(
      SipAlreadyEndedErrorSchema,
      errorSipAlreadyEndedFixture,
      "error-sip-already-ended.json",
    );
    expect(errEnded.code).toBe("SIP_ALREADY_ENDED");

    const errManaged = validateContract(
      TransactionManagedBySipErrorSchema,
      errorTransactionManagedBySipFixture,
      "error-transaction-managed-by-sip.json",
    );
    expect(errManaged.code).toBe("TRANSACTION_MANAGED_BY_SIP");

    const errNotSkip = validateContract(
      InstallmentNotSkippableErrorSchema,
      errorInstallmentNotSkippableFixture,
      "error-installment-not-skippable.json",
    );
    expect(errNotSkip.code).toBe("INSTALLMENT_NOT_SKIPPABLE");

    const errInactive = validateContract(
      FundInactiveErrorSchema,
      errorFundInactiveFixture,
      "error-fund-inactive.json",
    );
    expect(errInactive.code).toBe("FUND_INACTIVE");
  });

  it("validates Phase 4 import contract fixtures and error schemas", () => {
    const summary = validateContract(
      ImportSummaryResponseSchema,
      importSummaryFixture,
      "import-summary.json",
    );
    expect(summary.status).toBe("previewed");
    expect(summary.rows_total).toBe(3);
    expect(summary.will_import).toBe(3);

    const rows = validateContract(
      ImportRowsPageResponseSchema,
      importRowsFixture,
      "import-rows.json",
    );
    expect(rows.items.length).toBe(1);
    expect(rows.items[0]?.status).toBe("ok");

    const history = validateContract(
      ImportHistoryListSchema,
      importHistoryFixture,
      "import-history.json",
    );
    expect(history.length).toBe(1);
    expect(history[0]?.status).toBe("previewed");

    const errCommitted = validateContract(
      ImportAlreadyCommittedErrorSchema,
      errorImportAlreadyCommittedFixture,
      "error-import-already-committed.json",
    );
    expect(errCommitted.code).toBe("IMPORT_ALREADY_COMMITTED");

    const errInvalid = validateContract(
      ImportFileInvalidErrorSchema,
      errorImportFileInvalidFixture,
      "error-import-file-invalid.json",
    );
    expect(errInvalid.code).toBe("IMPORT_FILE_INVALID");

    const errTooLarge = validateContract(
      ImportFileTooLargeErrorSchema,
      errorImportFileTooLargeFixture,
      "error-import-file-too-large.json",
    );
    expect(errTooLarge.code).toBe("IMPORT_FILE_TOO_LARGE");

    const errHasErrors = validateContract(
      ImportHasErrorsErrorSchema,
      errorImportHasErrorsFixture,
      "error-import-has-errors.json",
    );
    expect(errHasErrors.code).toBe("IMPORT_HAS_ERRORS");

    const errNothing = validateContract(
      ImportNothingToImportErrorSchema,
      errorImportNothingToImportFixture,
      "error-import-nothing-to-import.json",
    );
    expect(errNothing.code).toBe("IMPORT_NOTHING_TO_IMPORT");

    const errStale = validateContract(
      ImportStaleErrorSchema,
      errorImportStaleFixture,
      "error-import-stale.json",
    );
    expect(errStale.code).toBe("IMPORT_STALE");

    const errMismatch = validateContract(
      ImportTemplateMismatchErrorSchema,
      errorImportTemplateMismatchFixture,
      "error-import-template-mismatch.json",
    );
    expect(errMismatch.code).toBe("IMPORT_TEMPLATE_MISMATCH");
  });

  it("validates Phase 5 valuation fixtures against ValuationResponseSchema", () => {
    const val = validateContract(
      ValuationResponseSchema,
      valuationResponseFixture,
      "valuation-response.json",
    );
    expect(val.as_of).toBe("2026-11-14");
    expect(val.totals.current_value).toBe("9600.00");
    expect(val.items[0]?.xirr.rate).toBe("0.100000");

    const fb = validateContract(
      ValuationResponseSchema,
      valuationWithFallbackFixture,
      "valuation-with-fallback.json",
    );
    expect(fb.items[0]?.nav_source).toBe("fallback_cost");
    expect(fb.totals.fallback_positions).toBe(1);

    const stale = validateContract(
      ValuationResponseSchema,
      valuationWithStaleFixture,
      "valuation-with-stale.json",
    );
    expect(stale.items[0]?.is_stale).toBe(true);
    expect(stale.totals.stale_positions).toBe(1);

    const xnull = validateContract(
      ValuationResponseSchema,
      valuationWithXirrNullFixture,
      "valuation-with-xirr-null.json",
    );
    expect(xnull.totals.xirr.rate).toBeNull();
    expect(xnull.totals.xirr.reason).toBe("PERIOD_TOO_SHORT");

    const amb = validateContract(
      ValuationResponseSchema,
      valuationWithAmbiguousXirrFixture,
      "valuation-with-ambiguous-xirr.json",
    );
    expect(amb.totals.xirr.ambiguous).toBe(true);
  });

  it("validates Phase 5 valuation-summary.json against ValuationSummaryResponseSchema", () => {
    const sum = validateContract(
      ValuationSummaryResponseSchema,
      valuationSummaryFixture,
      "valuation-summary.json",
    );
    expect(sum.as_of).toBe("2026-11-14");
    expect(sum.portfolios.length).toBe(1);
    expect(sum.allocation.by_asset_class[0]?.asset_class).toBe("equity");
    expect(sum.top_holdings[0]?.units).toBe("120.0000");
    expect(sum.counts.portfolios).toBe(1);
  });

  it("validates Phase 5 value-series.json against ValueSeriesResponseSchema", () => {
    const ser = validateContract(
      ValueSeriesResponseSchema,
      valueSeriesFixture,
      "value-series.json",
    );
    expect(ser.range).toBe("1y");
    expect(ser.points.length).toBe(2);
    expect(ser.points[0]?.value).toBe("5000.00");
    expect(ser.points[1]?.value).toBe("9600.00");
  });

  // Phase 6 tests
  it("validates Phase 6 rebalance fixtures", () => {
    const reb = validateContract(
      RebalanceResponseSchema,
      rebalanceResponseFixture,
      "rebalance-response.json",
    );
    expect(reb.drift_score).toBe("10.0000");
    expect(reb.suggestions.length).toBe(2);

    const noTgt = validateContract(
      RebalanceResponseSchema,
      rebalanceNoTargetsFixture,
      "rebalance-no-targets.json",
    );
    expect(noTgt.reason).toBe("NO_TARGETS");

    const noHld = validateContract(
      RebalanceResponseSchema,
      rebalanceNoHoldingsFixture,
      "rebalance-no-holdings.json",
    );
    expect(noHld.reason).toBe("NO_HOLDINGS");

    const runsList = validateContract(
      RebalanceRunsListResponseSchema,
      rebalanceRunsListFixture,
      "rebalance-runs-list.json",
    );
    expect(runsList.items.length).toBe(1);

    const runDetail = validateContract(
      RebalanceRunDetailResponseSchema,
      rebalanceRunDetailFixture,
      "rebalance-run-detail.json",
    );
    expect(runDetail.suggestions_count).toBe(2);
  });

  it("validates Phase 6 risk fixtures", () => {
    const risk = validateContract(
      RiskResponseSchema,
      riskResponseFixture,
      "risk-response.json",
    );
    expect(risk.score).toBe(48);
    expect(risk.label).toBe("Moderate");
    expect(risk.factors.length).toBe(4);

    const riskSum = validateContract(
      RiskSummaryResponseSchema,
      riskSummaryFixture,
      "risk-summary.json",
    );
    expect(riskSum.overall.score).toBe(48);
    expect(riskSum.portfolios.length).toBe(1);

    const riskReason = validateContract(
      RiskResponseSchema,
      riskWithReasonFixture,
      "risk-with-reason.json",
    );
    expect(riskReason.reason).toBe("NO_HOLDINGS");
    expect(riskReason.score).toBeNull();
  });

  it("validates Phase 6 goals fixtures", () => {
    const goalsList = validateContract(
      GoalsListResponseSchema,
      goalsListFixture,
      "goals-list.json",
    );
    expect(goalsList.length).toBe(1);

    const goalDetail = validateContract(
      GoalResponseSchema,
      goalDetailFixture,
      "goal-detail.json",
    );
    expect(goalDetail.name).toBe("House Down Payment");
    expect(goalDetail.projection.projected_value).toBe("240775.78");

    const goalPrev = validateContract(
      GoalResponseSchema,
      goalPreviewFixture,
      "goal-preview.json",
    );
    expect(goalPrev.projection.required_sip).toBe("10720.12");
  });

  it("validates Phase 6 error fixtures", () => {
    validateContract(
      RebalanceNoTargetsErrorSchema,
      errorRebalanceNoTargetsFixture,
      "error-rebalance-no-targets.json",
    );
    validateContract(
      RebalanceNoHoldingsErrorSchema,
      errorRebalanceNoHoldingsFixture,
      "error-rebalance-no-holdings.json",
    );
    validateContract(
      GoalInvalidDateErrorSchema,
      errorGoalInvalidDateFixture,
      "error-goal-invalid-date.json",
    );
    validateContract(
      GoalLimitReachedErrorSchema,
      errorGoalLimitReachedFixture,
      "error-goal-limit-reached.json",
    );
    validateContract(
      GoalNotFoundErrorSchema,
      errorGoalNotFoundFixture,
      "error-goal-not-found.json",
    );
  });

  it("validates Phase 7 assistant fixtures", () => {
    const status = validateContract(
      AssistantStatusResponseSchema,
      assistantStatusFixture,
      "assistant-status.json",
    );
    expect(status.configured).toBe(true);
    expect(status.daily_budget_tokens).toBe(200000);

    const conversations = validateContract(
      ConversationListResponseSchema,
      assistantConversationsFixture,
      "assistant-conversations.json",
    );
    expect(conversations.items.length).toBe(1);
    expect(conversations.has_more).toBe(false);

    const detail = validateContract(
      ConversationDetailResponseSchema,
      assistantConversationDetailFixture,
      "assistant-conversation-detail.json",
    );
    expect(detail.messages.length).toBe(2);
    expect(detail.messages[1]?.role).toBe("assistant");

    const usage = validateContract(
      UsageSummaryResponseSchema,
      assistantUsageFixture,
      "assistant-usage.json",
    );
    expect(usage.total_requests).toBe(12);
    expect(usage.p50_latency_ms).toBe(350);

    const goalDraft = validateContract(
      GoalDraftResponseSchema,
      assistantParseGoalFixture,
      "assistant-parse-goal.json",
    );
    expect(goalDraft.name).toBe("Retirement Fund");
    expect(goalDraft.target_amount).toBe("25000000.00");

    expect(Array.isArray(assistantSseStreamFixture)).toBe(true);
    for (const eventObj of assistantSseStreamFixture) {
      validateContract(SSEResultSchema, eventObj, "assistant-sse-stream.json item");
    }
  });

  it("validates Phase 7 assistant error fixtures", () => {
    validateContract(
      AssistantNotConfiguredErrorSchema,
      errorAssistantNotConfiguredFixture,
      "error-assistant-not-configured.json",
    );
    validateContract(
      AssistantBudgetExceededErrorSchema,
      errorAssistantBudgetExceededFixture,
      "error-assistant-budget-exceeded.json",
    );
    validateContract(
      AssistantBusyErrorSchema,
      errorAssistantBusyFixture,
      "error-assistant-busy.json",
    );
    validateContract(
      ConversationLimitReachedErrorSchema,
      errorConversationLimitReachedFixture,
      "error-conversation-limit-reached.json",
    );
    validateContract(
      ConversationNotFoundErrorSchema,
      errorConversationNotFoundFixture,
      "error-conversation-not-found.json",
    );
    validateContract(
      ConversationFullErrorSchema,
      errorConversationFullFixture,
      "error-conversation-full.json",
    );
    validateContract(
      GoalParseFailedErrorSchema,
      errorGoalParseFailedFixture,
      "error-goal-parse-failed.json",
    );
  });

  it("validates Phase 8 document RAG fixtures", () => {
    const docsList = validateContract(
      DocumentListResponseSchema,
      documentsListFixture,
      "documents-list.json",
    );
    expect(docsList.items.length).toBe(1);

    const docDetail = validateContract(
      DocumentSummarySchema,
      documentDetailFixture,
      "document-detail.json",
    );
    expect(docDetail.status).toBe("ready");

    const chunks = validateContract(
      DocumentChunkListResponseSchema,
      documentChunksFixture,
      "document-chunks.json",
    );
    expect(chunks.items.length).toBe(2);

    const searchHits = validateContract(
      DocumentSearchResponseSchema,
      documentSearchResultsFixture,
      "document-search-results.json",
    );
    expect(searchHits.passages.length).toBe(1);
    expect(searchHits.reason).toBeNull();

    const searchNoDocs = validateContract(
      DocumentSearchResponseSchema,
      documentSearchNoDocsFixture,
      "document-search-no-docs.json",
    );
    expect(searchNoDocs.reason).toBe("NO_DOCUMENTS");

    const searchNoRel = validateContract(
      DocumentSearchResponseSchema,
      documentSearchNoRelevantFixture,
      "document-search-no-relevant.json",
    );
    expect(searchNoRel.reason).toBe("NO_RELEVANT_DOCUMENTS");

    const docStatus = validateContract(
      DocumentStatusResponseSchema,
      documentStatusFixture,
      "document-status.json",
    );
    expect(docStatus.retrieval_mode).toBe("hybrid");
  });

  it("validates Phase 8 document error fixtures", () => {
    validateContract(
      DocumentNotFoundErrorSchema,
      errorDocumentNotFoundFixture,
      "error-document-not-found.json",
    );
    validateContract(
      DocumentFileInvalidErrorSchema,
      errorDocumentFileInvalidFixture,
      "error-document-file-invalid.json",
    );
    validateContract(
      DocumentTooLargeErrorSchema,
      errorDocumentTooLargeFixture,
      "error-document-too-large.json",
    );
    validateContract(
      DocumentDuplicateErrorSchema,
      errorDocumentDuplicateFixture,
      "error-document-duplicate.json",
    );
    validateContract(
      DocumentLimitReachedErrorSchema,
      errorDocumentLimitReachedFixture,
      "error-document-limit-reached.json",
    );
    validateContract(
      DocumentNotReadyErrorSchema,
      errorDocumentNotReadyFixture,
      "error-document-not-ready.json",
    );
    validateContract(
      EmbeddingsNotConfiguredErrorSchema,
      errorEmbeddingsNotConfiguredFixture,
      "error-embeddings-not-configured.json",
    );
    validateContract(
      EmbeddingModelChangedErrorSchema,
      errorEmbeddingModelChangedFixture,
      "error-embedding-model-changed.json",
    );
  });

  it("validates Phase 10 insights and goal probability fixtures", () => {
    const sipHealth = validateContract(
      SipHealthResponseSchema,
      sipHealthFixture,
      "sip-health.json",
    );
    expect(sipHealth.summary.total_sips).toBe(1);
    expect(sipHealth.what_if?.continuing_corpus).toBe("128093.28");

    const bench = validateContract(
      BenchmarkComparisonResponseSchema,
      benchmarkComparisonFixture,
      "benchmark-comparison.json",
    );
    expect(bench.benchmark_value).toBe("3750.00");

    const costs = validateContract(
      FundCostListResponseSchema,
      fundCostsFixture,
      "fund-costs.json",
    );
    expect(costs.items.length).toBe(1);

    const drag = validateContract(
      PortfolioCostDragResponseSchema,
      costDragFixture,
      "cost-drag.json",
    );
    expect(drag.total_projected_drag_inr).toBe("2190.00");

    const prob = validateContract(
      GoalProbabilityResponseSchema,
      goalProbabilityFixture,
      "goal-probability.json",
    );
    expect(prob.paths).toBe(1000);
    expect(prob.assumptions.note).toContain("Illustrative");

    validateContract(
      BenchmarkNotTrackedErrorSchema,
      errorBenchmarkNotTrackedFixture,
      "error-benchmark-not-tracked.json",
    );
    validateContract(
      BenchmarkNoHistoryErrorSchema,
      errorBenchmarkNoHistoryFixture,
      "error-benchmark-no-history.json",
    );
    validateContract(
      CostInputInvalidErrorSchema,
      errorCostInputInvalidFixture,
      "error-cost-input-invalid.json",
    );
    validateContract(
      ProbabilityInputInvalidErrorSchema,
      errorProbabilityInputInvalidFixture,
      "error-probability-input-invalid.json",
    );
  });

  it("validates Phase 11 alerts, notifications, channels, and error fixtures", () => {
    const rules = validateContract(
      AlertRulesListResponseSchema,
      alertRulesListFixture,
      "alert-rules-list.json",
    );
    expect(rules.items.length).toBeGreaterThanOrEqual(1);

    validateContract(
      NotificationsListResponseSchema,
      alertNotificationsListFixture,
      "alert-notifications-list.json",
    );
    validateContract(
      UnreadCountResponseSchema,
      alertUnreadCountFixture,
      "alert-unread-count.json",
    );
    validateContract(
      AlertChannelsListResponseSchema,
      alertChannelsListFixture,
      "alert-channels-list.json",
    );
    const createdCh = validateContract(
      CreateAlertChannelResponseSchema,
      alertChannelCreatedFixture,
      "alert-channel-created.json",
    );
    expect(createdCh.signing_secret).toBeTruthy();

    validateContract(
      RotateSecretResponseSchema,
      alertSecretRotatedFixture,
      "alert-secret-rotated.json",
    );
    validateContract(
      TestChannelResponseSchema,
      alertChannelTestFixture,
      "alert-channel-test.json",
    );
    validateContract(
      AlertsStatusResponseSchema,
      alertStatusFixture,
      "alert-status.json",
    );
    validateContract(
      EvaluateAlertsResponseSchema,
      alertEvaluateFixture,
      "alert-evaluate.json",
    );

    validateContract(
      AlertRuleNotFoundErrorSchema,
      errorAlertRuleNotFoundFixture,
      "error-alert-rule-not-found.json",
    );
    validateContract(
      AlertRuleLimitReachedErrorSchema,
      errorAlertRuleLimitFixture,
      "error-alert-rule-limit.json",
    );
    validateContract(
      AlertRuleDuplicateErrorSchema,
      errorAlertRuleDuplicateFixture,
      "error-alert-rule-duplicate.json",
    );
    validateContract(
      AlertRuleInvalidErrorSchema,
      errorAlertRuleInvalidFixture,
      "error-alert-rule-invalid.json",
    );
    validateContract(
      ChannelNotFoundErrorSchema,
      errorChannelNotFoundFixture,
      "error-channel-not-found.json",
    );
    validateContract(
      ChannelLimitReachedErrorSchema,
      errorChannelLimitFixture,
      "error-channel-limit.json",
    );
    validateContract(
      WebhookUrlInvalidErrorSchema,
      errorWebhookUrlInvalidFixture,
      "error-webhook-url-invalid.json",
    );
    validateContract(
      EmailNotConfiguredErrorSchema,
      errorEmailNotConfiguredFixture,
      "error-email-not-configured.json",
    );
    validateContract(
      NotificationNotFoundErrorSchema,
      errorNotificationNotFoundFixture,
      "error-notification-not-found.json",
    );
  });
});



