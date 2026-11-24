"use client";

import * as React from "react";
import { AlertCircle, Check, Info, Loader2 } from "lucide-react";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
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
import { formatInr } from "@/lib/format";
import { getDefaultTargetDate, parseGoalDescription } from "@/lib/assistant-api";
import { createGoal, previewGoal, updateGoal, type GoalPayload } from "@/lib/goals-api";
import { portfoliosApi, type PortfolioSummary } from "@/lib/portfolios-api";
import type { GoalResponse, SipDetail } from "@/lib/schemas/contract";
import { sipsApi } from "@/lib/sips-api";

interface GoalDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  goalToEdit?: GoalResponse | null;
  onSuccess: () => void;
}

export function GoalDialog({
  open,
  onOpenChange,
  goalToEdit,
  onSuccess,
}: GoalDialogProps) {
  const isEditing = Boolean(goalToEdit);

  const [name, setName] = React.useState("");
  const [targetAmount, setTargetAmount] = React.useState("");
  const [targetDate, setTargetDate] = React.useState("");
  const [manualCurrentValue, setManualCurrentValue] = React.useState("0");
  const [manualMonthlySip, setManualMonthlySip] = React.useState("0");
  const [selectedPortfolios, setSelectedPortfolios] = React.useState<string[]>([]);
  const [selectedSips, setSelectedSips] = React.useState<string[]>([]);

  const [availablePortfolios, setAvailablePortfolios] = React.useState<PortfolioSummary[]>([]);
  const [availableSips, setAvailableSips] = React.useState<SipDetail[]>([]);

  const [preview, setPreview] = React.useState<GoalResponse | null>(null);
  const [previewLoading, setPreviewLoading] = React.useState(false);
  const [submitting, setSubmitting] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);

  // Natural-language AI goal setup
  const [aiPrompt, setAiPrompt] = React.useState("");
  const [aiParsing, setAiParsing] = React.useState(false);
  const [aiError, setAiError] = React.useState<string | null>(null);

  const handleExtractWithAi = async () => {
    if (!aiPrompt.trim()) return;
    setAiParsing(true);
    setAiError(null);
    try {
      const draft = await parseGoalDescription(aiPrompt.trim());
      if (draft.name) setName(draft.name);
      if (draft.target_amount) setTargetAmount(draft.target_amount);
      if (draft.target_date) setTargetDate(draft.target_date);
    } catch (err: any) {
      setAiError(err?.message || "Failed to extract goal parameters.");
    } finally {
      setAiParsing(false);
    }
  };

  // Initialize form
  React.useEffect(() => {
    if (goalToEdit) {
      setName(goalToEdit.name);
      setTargetAmount(goalToEdit.target_amount);
      setTargetDate(goalToEdit.target_date);
      setManualCurrentValue(goalToEdit.inputs.manual_current_value);
      setManualMonthlySip(goalToEdit.inputs.manual_monthly_sip);
      setSelectedPortfolios(goalToEdit.linked_portfolios.map((p) => p.id));
      setSelectedSips(goalToEdit.linked_sips.map((s) => s.id));
    } else {
      setName("");
      setTargetAmount("250000");
      // Default to 1 year ahead
      setTargetDate(getDefaultTargetDate());
      setManualCurrentValue("0");
      setManualMonthlySip("0");
      setSelectedPortfolios([]);
      setSelectedSips([]);
    }
    setError(null);
  }, [goalToEdit, open]);

  // Load available portfolios and their SIPs
  React.useEffect(() => {
    if (!open) return;
    async function loadResources() {
      try {
        const ports = await portfoliosApi.list();
        setAvailablePortfolios(ports);
        const sipsPromises = ports.map((p) => sipsApi.list(p.id).catch(() => ({ items: [] })));
        const sipsResults = await Promise.all(sipsPromises);
        const allSips = sipsResults.flatMap((r) => r.items);
        setAvailableSips(allSips);
      } catch (err) {
        console.error("Failed to load portfolios or SIPs for goal dialog", err);
      }
    }
    loadResources();
  }, [open]);

  // Live Debounced Preview
  React.useEffect(() => {
    if (!open) return;
    const numAmount = parseFloat(targetAmount);
    if (!name.trim() || isNaN(numAmount) || numAmount <= 0 || !targetDate) {
      setPreview(null);
      return;
    }

    const timer = setTimeout(async () => {
      setPreviewLoading(true);
      try {
        const payload: GoalPayload = {
          name: name.trim(),
          target_amount: targetAmount,
          target_date: targetDate,
          manual_current_value: manualCurrentValue || "0",
          manual_monthly_sip: manualMonthlySip || "0",
          portfolio_ids: selectedPortfolios,
          sip_ids: selectedSips,
        };
        const prevRes = await previewGoal(payload);
        setPreview(prevRes);
      } catch {
        // Validation error on preview is ignored silently until submit
      } finally {
        setPreviewLoading(false);
      }
    }, 350);

    return () => clearTimeout(timer);
  }, [
    name,
    targetAmount,
    targetDate,
    manualCurrentValue,
    manualMonthlySip,
    selectedPortfolios,
    selectedSips,
    open,
  ]);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setSubmitting(true);
    setError(null);

    const payload: GoalPayload = {
      name: name.trim(),
      target_amount: targetAmount,
      target_date: targetDate,
      manual_current_value: manualCurrentValue || "0",
      manual_monthly_sip: manualMonthlySip || "0",
      portfolio_ids: selectedPortfolios,
      sip_ids: selectedSips,
    };

    try {
      if (isEditing && goalToEdit?.id) {
        await updateGoal(goalToEdit.id, payload);
      } else {
        await createGoal(payload);
      }
      onSuccess();
      onOpenChange(false);
    } catch (err: any) {
      setError(err?.message || "Failed to save financial goal.");
    } finally {
      setSubmitting(false);
    }
  };

  const togglePortfolio = (id: string) => {
    setSelectedPortfolios((prev) =>
      prev.includes(id) ? prev.filter((p) => p !== id) : [...prev, id],
    );
  };

  const toggleSip = (id: string) => {
    setSelectedSips((prev) =>
      prev.includes(id) ? prev.filter((s) => s !== id) : [...prev, id],
    );
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-2xl max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{isEditing ? "Edit Financial Goal" : "Create New Financial Goal"}</DialogTitle>
          <DialogDescription>
            Define target amount and date. Link portfolios and SIPs for real-time progress tracking.
          </DialogDescription>
        </DialogHeader>

        {error && (
          <Alert variant="destructive">
            <AlertCircle className="h-4 w-4" />
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        <form onSubmit={handleSubmit} className="space-y-5">
          {!isEditing && (
            <div className="rounded-lg border border-primary/20 bg-primary/5 p-3 space-y-2">
              <div className="flex items-center justify-between">
                <Label htmlFor="ai-goal-input" className="text-xs font-semibold text-primary flex items-center gap-1.5">
                  ✨ Describe your goal with AI
                </Label>
              </div>
              <div className="flex gap-2">
                <Input
                  id="ai-goal-input"
                  placeholder="e.g. Save 25 lakhs for house down payment in 5 years"
                  value={aiPrompt}
                  onChange={(e) => setAiPrompt(e.target.value)}
                  disabled={aiParsing}
                  className="h-8 text-xs bg-background"
                />
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  onClick={handleExtractWithAi}
                  disabled={!aiPrompt.trim() || aiParsing}
                  className="h-8 text-xs whitespace-nowrap"
                >
                  {aiParsing ? <Loader2 className="h-3 w-3 animate-spin mr-1" /> : null}
                  Extract Goal
                </Button>
              </div>
              {aiError && (
                <div className="text-[11px] text-destructive">{aiError}</div>
              )}
            </div>
          )}

          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5 sm:col-span-2">
              <Label htmlFor="goal-name">Goal Name</Label>
              <Input
                id="goal-name"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder="e.g. Retirement 2040, House Down Payment"
                required
                maxLength={100}
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="goal-target">Target Amount (₹)</Label>
              <Input
                id="goal-target"
                type="number"
                step="0.01"
                min="1"
                max="1000000000"
                value={targetAmount}
                onChange={(e) => setTargetAmount(e.target.value)}
                placeholder="250000"
                required
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="goal-date">Target Date</Label>
              <Input
                id="goal-date"
                type="date"
                value={targetDate}
                onChange={(e) => setTargetDate(e.target.value)}
                required
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="goal-manual-val">Manual Current Value (₹)</Label>
              <Input
                id="goal-manual-val"
                type="number"
                step="0.01"
                min="0"
                value={manualCurrentValue}
                onChange={(e) => setManualCurrentValue(e.target.value)}
                placeholder="0.00"
              />
              <span className="text-[11px] text-muted-foreground">
                External assets or cash earmarked for this goal
              </span>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="goal-manual-sip">Manual Monthly SIP (₹)</Label>
              <Input
                id="goal-manual-sip"
                type="number"
                step="0.01"
                min="0"
                value={manualMonthlySip}
                onChange={(e) => setManualMonthlySip(e.target.value)}
                placeholder="0.00"
              />
              <span className="text-[11px] text-muted-foreground">
                External recurring contributions outside FolioPilot
              </span>
            </div>
          </div>

          {/* Linked Portfolios Multi-select */}
          <div className="space-y-2 border-t pt-3">
            <Label className="text-sm font-semibold">Link Portfolios</Label>
            <p className="text-xs text-muted-foreground">
              Select portfolios whose entire current valuation will count toward this goal.
            </p>
            {availablePortfolios.length === 0 ? (
              <p className="text-xs text-muted-foreground italic">No portfolios available.</p>
            ) : (
              <div className="grid gap-2 sm:grid-cols-2 max-h-36 overflow-y-auto p-1 border rounded-md">
                {availablePortfolios.map((p) => {
                  const isChecked = selectedPortfolios.includes(p.id);
                  return (
                    <button
                      type="button"
                      key={p.id}
                      onClick={() => togglePortfolio(p.id)}
                      className={`flex items-center justify-between p-2 rounded text-xs border text-left transition-colors ${
                        isChecked
                          ? "bg-primary/10 border-primary text-primary font-medium"
                          : "hover:bg-muted"
                      }`}
                    >
                      <span className="truncate">{p.name}</span>
                      {isChecked && <Check className="h-4 w-4" />}
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          {/* Linked SIPs Multi-select */}
          <div className="space-y-2 border-t pt-3">
            <Label className="text-sm font-semibold">Link Recurring SIPs</Label>
            <p className="text-xs text-muted-foreground">
              Select SIPs whose monthly installment amount will count toward monthly contributions.
            </p>
            {availableSips.length === 0 ? (
              <p className="text-xs text-muted-foreground italic">No SIPs available.</p>
            ) : (
              <div className="grid gap-2 sm:grid-cols-2 max-h-36 overflow-y-auto p-1 border rounded-md">
                {availableSips.map((sip) => {
                  const isChecked = selectedSips.includes(sip.id);
                  return (
                    <button
                      type="button"
                      key={sip.id}
                      onClick={() => toggleSip(sip.id)}
                      className={`flex items-center justify-between p-2 rounded text-xs border text-left transition-colors ${
                        isChecked
                          ? "bg-primary/10 border-primary text-primary font-medium"
                          : "hover:bg-muted"
                      }`}
                    >
                      <div className="truncate mr-2">
                        <div className="font-medium truncate">{sip.fund.name}</div>
                        <div className="text-[10px] text-muted-foreground">
                          {formatInr(sip.amount)}/mo • Day {sip.day_of_month}
                        </div>
                      </div>
                      {isChecked && <Check className="h-4 w-4 flex-shrink-0" />}
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          {/* Live Projection Preview Box */}
          <div className="rounded-lg border bg-muted/40 p-3 space-y-2">
            <div className="flex items-center justify-between text-xs font-semibold">
              <span className="flex items-center gap-1.5">
                <Info className="h-3.5 w-3.5 text-muted-foreground" />
                Live Projection Preview (Fixed 12% annual compounding)
              </span>
              {previewLoading && <Loader2 className="h-3 w-3 animate-spin text-muted-foreground" />}
            </div>

            {preview ? (
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs pt-1">
                <div>
                  <span className="text-muted-foreground">Total Current:</span>
                  <div className="font-mono font-medium">{formatInr(preview.inputs.current_value)}</div>
                </div>
                <div>
                  <span className="text-muted-foreground">Monthly SIP:</span>
                  <div className="font-mono font-medium">{formatInr(preview.inputs.monthly_sip)}</div>
                </div>
                <div>
                  <span className="text-muted-foreground">Projected Value:</span>
                  <div className="font-mono font-semibold text-primary">
                    {formatInr(preview.projection.projected_value)}
                  </div>
                </div>
                <div>
                  <span className="text-muted-foreground">Required SIP:</span>
                  <div className="font-mono font-semibold">
                    {preview.projection.required_sip
                      ? formatInr(preview.projection.required_sip)
                      : "—"}
                  </div>
                </div>
              </div>
            ) : (
              <p className="text-xs text-muted-foreground">
                Enter valid target amount and future date to preview projection.
              </p>
            )}
          </div>

          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => onOpenChange(false)}
              disabled={submitting}
            >
              Cancel
            </Button>
            <Button type="submit" disabled={submitting}>
              {submitting ? "Saving..." : isEditing ? "Save Changes" : "Create Goal"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
