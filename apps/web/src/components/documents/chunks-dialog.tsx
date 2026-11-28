"use client";

import React, { useCallback, useEffect, useState } from "react";
import { DocumentChunk, DocumentSummary } from "@/lib/schemas/contract";
import { documentsApi, mapDocumentErrorMessage } from "@/lib/documents-api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";

interface ChunksDialogProps {
  document: DocumentSummary | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

const PAGE_LIMIT = 20;

export function ChunksDialog({ document, open, onOpenChange }: ChunksDialogProps) {
  const [chunks, setChunks] = useState<DocumentChunk[]>([]);
  const [hasMore, setHasMore] = useState(false);
  const [pageFilter, setPageFilter] = useState("");
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadChunks = useCallback(
    async (reset: boolean, offsetOverride = 0) => {
      if (!document) return;
      if (reset) {
        setLoading(true);
      } else {
        setLoadingMore(true);
      }
      setError(null);
      try {
        const parsedPage = pageFilter.trim()
          ? Number.parseInt(pageFilter.trim(), 10)
          : undefined;
        const validPage =
          parsedPage !== undefined && !Number.isNaN(parsedPage) && parsedPage >= 1
            ? parsedPage
            : undefined;
        const res = await documentsApi.listChunks(document.id, {
          page: validPage,
          limit: PAGE_LIMIT,
          offset: offsetOverride,
        });
        setChunks((prev) => (reset ? res.items : [...prev, ...res.items]));
        setHasMore(res.has_more);
      } catch (err) {
        setError(mapDocumentErrorMessage(err));
      } finally {
        setLoading(false);
        setLoadingMore(false);
      }
    },
    [document, pageFilter]
  );

  useEffect(() => {
    if (open && document) {
      setChunks([]);
      loadChunks(true, 0);
    }
  }, [open, document, loadChunks]);

  const handleFilterSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    loadChunks(true, 0);
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-3xl max-h-[85vh] flex flex-col">
        <DialogHeader>
          <DialogTitle>{document?.title || "Document Chunks"}</DialogTitle>
          <DialogDescription>
            {document
              ? `${document.page_count ?? "?"} pages • ${document.chunk_count} chunks extracted`
              : ""}
          </DialogDescription>
        </DialogHeader>

        <form onSubmit={handleFilterSubmit} className="flex items-end gap-2">
          <div className="space-y-1">
            <Label htmlFor="chunk-page-filter" className="text-xs">
              Filter by page number
            </Label>
            <Input
              id="chunk-page-filter"
              type="number"
              min={1}
              value={pageFilter}
              onChange={(e) => setPageFilter(e.target.value)}
              placeholder="All pages"
              className="w-32 h-8 text-xs"
            />
          </div>
          <Button type="submit" size="sm" variant="secondary">
            Apply
          </Button>
          {pageFilter && (
            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={() => setPageFilter("")}
            >
              Clear
            </Button>
          )}
        </form>

        {error && (
          <div className="rounded-md border border-destructive/40 bg-destructive/10 p-2 text-xs text-destructive">
            {error}
          </div>
        )}

        <div className="flex-1 overflow-y-auto space-y-3 pr-1">
          {loading ? (
            <div className="py-8 text-center text-sm text-muted-foreground">
              Loading chunks...
            </div>
          ) : chunks.length === 0 ? (
            <div className="py-8 text-center text-sm text-muted-foreground">
              No chunks matched this filter.
            </div>
          ) : (
            chunks.map((chunk) => (
              <div
                key={chunk.chunk_index}
                className="rounded-md border bg-muted/20 p-3 space-y-1.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge variant="outline" className="font-mono text-[10px]">
                      #{chunk.chunk_index}
                    </Badge>
                    <Badge variant="secondary" className="text-[10px]">
                      Page {chunk.page_number}
                    </Badge>
                    <Badge variant="outline" className="text-[10px]">
                      {chunk.chunk_type === "table" ? "Table" : "Text"}
                    </Badge>
                    {chunk.section && (
                      <span className="font-medium text-muted-foreground">
                        {chunk.section}
                      </span>
                    )}
                  </div>
                  <div className="flex items-center gap-2 text-[10px] text-muted-foreground">
                    <span>{chunk.char_count} chars</span>
                    <span>•</span>
                    <span>{chunk.has_embedding ? "Vectorized" : "Keyword only"}</span>
                  </div>
                </div>
                <pre className="whitespace-pre-wrap break-words font-sans text-xs leading-relaxed text-foreground">
                  {chunk.text}
                </pre>
              </div>
            ))
          )}
        </div>

        {hasMore && (
          <div className="flex justify-center pt-2 border-t">
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={loadingMore}
              onClick={() => loadChunks(false, chunks.length)}
            >
              {loadingMore ? "Loading..." : "Load more chunks"}
            </Button>
          </div>
        )}
      </DialogContent>
    </Dialog>
  );
}
