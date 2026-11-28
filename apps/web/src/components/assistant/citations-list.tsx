"use client";

import React, { useState } from "react";
import Link from "next/link";
import { FileText, AlertTriangle, ExternalLink } from "lucide-react";
import { CitationIssue, CitationItem } from "@/lib/schemas/contract";
import { formatDate } from "@/lib/format";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Badge } from "@/components/ui/badge";

interface CitationsListProps {
  citations?: CitationItem[];
  citationIssues?: CitationIssue[];
}

function formatIssueText(issue: CitationIssue): string {
  if (issue.code === "INVALID_MARKER") {
    return "Note: a source reference could not be matched.";
  }
  if (issue.code === "NO_CITATIONS") {
    return "Note: answer does not cite the documents it used.";
  }
  return issue.message;
}

export function CitationsList({
  citations = [],
  citationIssues = [],
}: CitationsListProps) {
  const [selected, setSelected] = useState<CitationItem | null>(null);

  if (citations.length === 0 && citationIssues.length === 0) {
    return null;
  }

  return (
    <div className="mt-2 space-y-1.5">
      {citations.length > 0 && (
        <div
          className="rounded border border-border/70 bg-background/60 p-2 text-xs"
          data-testid="assistant-citations"
        >
          <div className="mb-1.5 flex items-center gap-1.5 font-medium text-muted-foreground">
            <FileText className="h-3.5 w-3.5" />
            <span>Sources</span>
          </div>
          <ul className="space-y-1">
            {citations.map((cit) => (
              <li key={`${cit.n}-${cit.chunk_id ?? "deleted"}`}>
                <button
                  type="button"
                  onClick={() => setSelected(cit)}
                  className="flex w-full flex-wrap items-center gap-1.5 rounded px-1.5 py-1 text-left text-[11px] hover:bg-accent/60 transition-colors"
                >
                  <Badge variant="outline" className="px-1 py-0 font-mono text-[10px]">
                    [{cit.n}]
                  </Badge>
                  <span className="font-medium text-foreground">
                    {cit.title || "Uploaded document (deleted)"}
                  </span>
                  {cit.page != null && (
                    <span className="text-muted-foreground">p. {cit.page}</span>
                  )}
                  {cit.section && (
                    <span className="text-muted-foreground">• {cit.section}</span>
                  )}
                  {cit.as_of_date && (
                    <span className="text-muted-foreground">
                      • As of {formatDate(cit.as_of_date)}
                    </span>
                  )}
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      {citationIssues.length > 0 && (
        <div
          className="rounded border border-amber-500/30 bg-amber-500/10 p-1.5 text-[11px] text-amber-700 dark:text-amber-400"
          data-testid="assistant-citation-issues"
        >
          <div className="flex items-start gap-1.5">
            <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0" />
            <div className="space-y-0.5">
              {citationIssues.map((issue, idx) => (
                <div key={`${issue.code}-${idx}`}>{formatIssueText(issue)}</div>
              ))}
            </div>
          </div>
        </div>
      )}

      <Dialog open={selected !== null} onOpenChange={(open) => !open && setSelected(null)}>
        <DialogContent className="max-w-lg">
          <DialogHeader>
            <DialogTitle className="flex items-center gap-2 text-base">
              {selected && (
                <>
                  <Badge variant="outline" className="font-mono text-xs">
                    [{selected.n}]
                  </Badge>
                  <span>{selected.title || "Stored citation excerpt"}</span>
                </>
              )}
            </DialogTitle>
            {selected && (
              <DialogDescription className="flex flex-wrap items-center gap-2 text-xs">
                {selected.page != null && <span>Page {selected.page}</span>}
                {selected.section && <span>• Section: {selected.section}</span>}
                {selected.as_of_date && (
                  <span>• As of {formatDate(selected.as_of_date)}</span>
                )}
              </DialogDescription>
            )}
          </DialogHeader>

          {selected && (
            <div className="space-y-3">
              <div className="max-h-64 overflow-y-auto whitespace-pre-wrap rounded-md border bg-muted/40 p-3 text-xs leading-relaxed text-foreground">
                {selected.snippet}
              </div>
              <div className="flex items-center justify-between text-xs text-muted-foreground">
                {selected.document_id ? (
                  <Link
                    href={`/documents?highlight=${encodeURIComponent(selected.document_id)}`}
                    className="inline-flex items-center gap-1 font-medium text-primary hover:underline"
                    onClick={() => setSelected(null)}
                  >
                    <span>View in Documents</span>
                    <ExternalLink className="h-3 w-3" />
                  </Link>
                ) : (
                  <span>Original document was removed; showing stored snippet.</span>
                )}
              </div>
            </div>
          )}
        </DialogContent>
      </Dialog>
    </div>
  );
}
