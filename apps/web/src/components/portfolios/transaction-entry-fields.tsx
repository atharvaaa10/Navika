"use client";

import { useQuery } from "@tanstack/react-query";
import { Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { fundsApi } from "@/lib/funds-api";
import { deriveTransactionValues } from "@/lib/transaction-hint";

export type TransactionDraft = {
  id: number;
  type: "buy" | "sell";
  date: string;
  units: string;
  nav: string;
  amount: string;
  notes: string;
  usedSuggestedNav: boolean;
};

interface Props {
  entry: TransactionDraft;
  number: number;
  today: string;
  schemeCode: number | undefined;
  latestNav: string | null;
  onChange: (changes: Partial<TransactionDraft>) => void;
  onRemove?: () => void;
}

export function TransactionEntryFields({
  entry, number, today, schemeCode, latestNav, onChange, onRemove,
}: Props) {
  const hasDate = Boolean(entry.date && entry.date <= today);
  const { data, isFetching, isError } = useQuery({
    queryKey: ["transaction-nav", schemeCode, entry.date],
    queryFn: () => fundsApi.getNavHistory(schemeCode!, entry.date),
    enabled: Boolean(schemeCode && hasDate && latestNav === null),
    retry: false,
  });
  const point = data?.points.find((item) => item.date === entry.date);
  const suggestedNav = latestNav ?? (point ? String(point.nav) : null);
  const hint = deriveTransactionValues(entry);
  const suffix = entry.id === 0 ? "" : `-${entry.id}`;

  return (
    <fieldset className="min-w-0 space-y-3 rounded-lg border bg-muted/20 p-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-sm font-semibold">Transaction {number}</h3>
        {onRemove && (
          <Button type="button" size="sm" variant="ghost" onClick={onRemove}>
            <Trash2 className="mr-1 h-3.5 w-3.5" /> Remove
          </Button>
        )}
      </div>

      <div className="grid grid-cols-2 gap-3">
        <div className="space-y-1">
          <Label htmlFor={`txn-type${suffix}`}>Transaction Type</Label>
          <Select value={entry.type} onValueChange={(type: TransactionDraft["type"]) => onChange({ type })}>
            <SelectTrigger id={`txn-type${suffix}`}><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="buy">BUY</SelectItem>
              <SelectItem value="sell">SELL</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <div className="space-y-1">
          <Label htmlFor={`txn-date${suffix}`}>Date</Label>
          <Input
            id={`txn-date${suffix}`}
            type="date"
            value={entry.date}
            max={today}
            required
            onChange={(event) => onChange({
              date: event.target.value,
              nav: entry.usedSuggestedNav ? "" : entry.nav,
              usedSuggestedNav: false,
            })}
          />
        </div>
      </div>

      <div className="grid grid-cols-3 gap-2 sm:gap-3">
        <div className="space-y-1">
          <Label htmlFor={`txn-units${suffix}`} className="text-xs">Units</Label>
          <Input id={`txn-units${suffix}`} type="number" step="0.0001" placeholder="0.0000"
            value={entry.units} onChange={(event) => onChange({ units: event.target.value })} />
        </div>
        <div className="space-y-1">
          <Label htmlFor={`txn-nav${suffix}`} className="text-xs">NAV (₹)</Label>
          <Input id={`txn-nav${suffix}`} type="number" step="0.00000001" placeholder="0.0000"
            value={entry.nav} onChange={(event) => onChange({ nav: event.target.value, usedSuggestedNav: false })} />
        </div>
        <div className="space-y-1">
          <Label htmlFor={`txn-amount${suffix}`} className="text-xs">Amount (₹)</Label>
          <Input id={`txn-amount${suffix}`} type="number" step="0.01" placeholder="0.00"
            value={entry.amount} onChange={(event) => onChange({ amount: event.target.value })} />
        </div>
      </div>

      {schemeCode && hasDate && !entry.nav && (
        suggestedNav ? (
          <Button type="button" size="sm" variant="outline"
            onClick={() => onChange({ nav: suggestedNav, usedSuggestedNav: true })}>
            Use NAV ₹{suggestedNav} for this date
          </Button>
        ) : (
          <p className="text-xs text-muted-foreground" role="status">
            {isFetching ? "Looking up NAV for this date…" : isError
              ? "NAV lookup is unavailable. Enter the NAV or the units from your statement."
              : "No NAV on file for this date. Enter the NAV or the units from your statement."}
          </p>
        )
      )}
      {entry.usedSuggestedNav && <p className="text-xs text-muted-foreground">Using the published NAV for this date.</p>}
      {(hint.error || hint.hintMessage) && (
        <p className={hint.isValid ? "text-xs text-muted-foreground" : "text-xs text-destructive"}>
          {hint.error || hint.hintMessage}
        </p>
      )}

      <div className="space-y-1">
        <Label htmlFor={`txn-notes${suffix}`} className="text-xs">Notes (optional)</Label>
        <Input id={`txn-notes${suffix}`} value={entry.notes}
          onChange={(event) => onChange({ notes: event.target.value })} />
      </div>
    </fieldset>
  );
}
