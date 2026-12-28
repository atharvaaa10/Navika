"use client";

import * as React from "react";
import { useMutation, useQuery } from "@tanstack/react-query";

import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useDebounce } from "@/hooks/use-debounce";
import { documentsApi, mapDocumentErrorMessage } from "@/lib/documents-api";
import { fundsApi } from "@/lib/funds-api";
import type { DocumentSummary } from "@/lib/schemas/contract";

export function LinkFactsheetDialog({ document, onClose, onSaved }: {
  document: DocumentSummary;
  onClose: () => void;
  onSaved: (updated: DocumentSummary) => void;
}) {
  const [code, setCode] = React.useState(document.fund?.scheme_code.toString() ?? "");
  const schemeCode = /^\d+$/.test(code.trim()) ? Number(code) : 0;
  const requestedCode = useDebounce(schemeCode, 300);
  const lookup = useQuery({
    queryKey: ["factsheet-link-fund", requestedCode],
    queryFn: () => fundsApi.getDetail(requestedCode),
    enabled: requestedCode > 0 && requestedCode <= 2_147_483_647,
    retry: false,
  });
  const matched = lookup.data?.scheme_code === schemeCode ? lookup.data : undefined;
  const mutation = useMutation({
    mutationFn: (confirmedCode: number) => documentsApi.linkFactsheetFund(document.id, confirmedCode),
    onSuccess: onSaved,
  });

  return (
    <Dialog open onOpenChange={(open) => { if (!open && !mutation.isPending) onClose(); }}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Link factsheet to a fund</DialogTitle>
          <DialogDescription>Use the AMFI scheme code on the factsheet. Verify the matched plan and option before saving.</DialogDescription>
        </DialogHeader>
        <form className="space-y-4" onSubmit={(event) => {
          event.preventDefault();
          if (matched && !mutation.isPending) mutation.mutate(matched.scheme_code);
        }}>
          <div className="space-y-1.5">
            <Label htmlFor="factsheet-scheme-code">AMFI scheme code</Label>
            <Input id="factsheet-scheme-code" inputMode="numeric" value={code} onChange={(event) => setCode(event.target.value)} disabled={mutation.isPending} />
          </div>
          {matched && (
            <div className="rounded-lg border bg-muted/30 p-3 text-sm">
              <p className="font-medium">{matched.name}</p>
              <p className="text-xs capitalize text-muted-foreground">{matched.plan_type} · {matched.option_type}</p>
            </div>
          )}
          {lookup.isFetching && <p role="status" className="text-xs text-muted-foreground">Looking up the scheme…</p>}
          {lookup.isError && requestedCode === schemeCode && <p role="status" className="text-xs text-destructive">This scheme could not be found. Check the code and try again.</p>}
          {mutation.isError && <Alert variant="destructive"><AlertDescription>{mapDocumentErrorMessage(mutation.error)}</AlertDescription></Alert>}
          <DialogFooter>
            <Button type="button" variant="outline" disabled={mutation.isPending} onClick={onClose}>Cancel</Button>
            <Button type="submit" disabled={!matched || mutation.isPending || matched.scheme_code === document.fund?.scheme_code}>Save fund link</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
