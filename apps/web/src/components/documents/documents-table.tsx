"use client";

import React, { useState } from "react";
import {
  CheckCircle2,
  Clock,
  AlertCircle,
  Loader2,
  Trash2,
  Eye,
  RefreshCw,
} from "lucide-react";
import { DocumentSummary } from "@/lib/schemas/contract";
import { formatDate } from "@/lib/format";
import { getDocumentFailureMessage } from "@/lib/documents-api";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";

interface DocumentsTableProps {
  documents: DocumentSummary[];
  embeddingConfigured: boolean;
  browserIndexingId?: string;
  retryingId: string | null;
  deletingId: string | null;
  highlightedId?: string | null;
  onInspectChunks: (doc: DocumentSummary) => void;
  onLinkFund?: (doc: DocumentSummary) => void;
  onRetryEmbeddings: (documentId: string) => Promise<void>;
  onDeleteDocument: (documentId: string) => Promise<void>;
}

function docTypeLabel(docType: DocumentSummary["doc_type"]): string {
  switch (docType) {
    case "factsheet":
      return "Factsheet";
    case "scheme_document":
      return "Scheme Doc";
    default:
      return "Other";
  }
}

function StatusBadge({ status }: { status: DocumentSummary["status"] }) {
  switch (status) {
    case "ready":
      return (
        <Badge
          variant="outline"
          className="gap-1 border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400"
        >
          <CheckCircle2 className="h-3 w-3" />
          <span>Ready</span>
        </Badge>
      );
    case "processing":
      return (
        <Badge
          variant="outline"
          className="gap-1 border-blue-500/30 bg-blue-500/10 text-blue-700 dark:text-blue-400"
        >
          <Loader2 className="h-3 w-3 animate-spin" />
          <span>Processing</span>
        </Badge>
      );
    case "queued":
      return (
        <Badge
          variant="outline"
          className="gap-1 border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-400"
        >
          <Clock className="h-3 w-3" />
          <span>Queued</span>
        </Badge>
      );
    case "failed":
      return (
        <Badge
          variant="outline"
          className="gap-1 border-destructive/40 bg-destructive/10 text-destructive"
        >
          <AlertCircle className="h-3 w-3" />
          <span>Failed</span>
        </Badge>
      );
  }
}

function EmbeddingBadge({
  embeddingStatus,
}: {
  embeddingStatus: DocumentSummary["embedding_status"];
}) {
  switch (embeddingStatus) {
    case "done":
      return (
        <Badge variant="outline" className="text-[11px]">
          Embedded
        </Badge>
      );
    case "pending":
      return (
        <Badge variant="outline" className="text-[11px] text-amber-700 dark:text-amber-400">
          Embedding pending
        </Badge>
      );
    case "failed":
      return (
        <Badge variant="outline" className="text-[11px] text-destructive">
          Embed failed
        </Badge>
      );
    default:
      return (
        <Badge variant="outline" className="text-[11px] text-muted-foreground">
          Keyword only
        </Badge>
      );
  }
}

export function DocumentsTable({
  documents,
  embeddingConfigured,
  browserIndexingId,
  retryingId,
  deletingId,
  highlightedId,
  onInspectChunks,
  onLinkFund,
  onRetryEmbeddings,
  onDeleteDocument,
}: DocumentsTableProps) {
  const [confirmDeleteDoc, setConfirmDeleteDoc] = useState<DocumentSummary | null>(null);

  if (documents.length === 0) {
    return (
      <div className="rounded-lg border border-dashed p-8 text-center text-sm text-muted-foreground">
        No uploaded documents yet. Upload a mutual fund factsheet PDF above to get started.
      </div>
    );
  }

  return (
    <>
      <div className="rounded-md border overflow-x-auto">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Document</TableHead>
              <TableHead>Type</TableHead>
              <TableHead>Linked Fund</TableHead>
              <TableHead>As of</TableHead>
              <TableHead className="text-right">Pages / Chunks</TableHead>
              <TableHead>Status</TableHead>
              <TableHead>Semantic search</TableHead>
              <TableHead className="text-right">Actions</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {documents.map((doc) => {
              const failureText = getDocumentFailureMessage(doc.failure_code);
              const canRetryEmbed =
                embeddingConfigured &&
                doc.status === "ready" &&
                (doc.embedding_status === "failed" || doc.embedding_status === "pending");

              return (
                <TableRow
                  key={doc.id}
                  className={
                    highlightedId === doc.id ? "bg-primary/5" : undefined
                  }
                >
                  <TableCell className="max-w-[240px]">
                    <div className="font-medium truncate" title={doc.title}>
                      {doc.title}
                    </div>
                    <div className="text-xs text-muted-foreground truncate" title={doc.filename}>
                      {doc.filename}
                    </div>
                    {failureText && (
                      <div className="mt-1 text-xs text-destructive">
                        {failureText}
                      </div>
                    )}
                  </TableCell>
                  <TableCell>
                    <Badge variant="secondary">{docTypeLabel(doc.doc_type)}</Badge>
                  </TableCell>
                  <TableCell className="max-w-[200px] text-xs">
                    {doc.fund ? (
                      <div>
                        <div className="font-medium truncate">{doc.fund.name}</div>
                        <div className="text-muted-foreground">
                          #{doc.fund.scheme_code}
                        </div>
                      </div>
                    ) : (
                      <span className="text-muted-foreground">Unlinked</span>
                    )}
                      {doc.doc_type === "factsheet" && onLinkFund && (
                        <Button type="button" variant="link" size="sm" className="h-auto px-0 py-1" onClick={() => onLinkFund(doc)}>
                          {doc.fund ? "Change fund" : "Link fund"}
                        </Button>
                      )}
                  </TableCell>
                  <TableCell className="whitespace-nowrap text-xs">
                    {doc.as_of_date ? formatDate(doc.as_of_date) : "—"}
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs">
                    {doc.page_count ?? "—"}p / {doc.chunk_count}c
                  </TableCell>
                  <TableCell>
                    <StatusBadge status={doc.status} />
                  </TableCell>
                  <TableCell>
                    {browserIndexingId === doc.id ? (
                      <Badge variant="outline" className="gap-1 whitespace-nowrap">
                        <Loader2 className="size-3 animate-spin motion-reduce:animate-none" />
                        {doc.browser_chunks_embedded ?? 0}/{doc.chunk_count} passages
                      </Badge>
                    ) : doc.browser_chunks_embedded ? (
                      <Badge variant="secondary" className="whitespace-nowrap">
                        {doc.browser_chunks_embedded >= doc.chunk_count ? "Indexed" : "Partially indexed"}
                      </Badge>
                    ) : <EmbeddingBadge embeddingStatus={doc.embedding_status} />}
                  </TableCell>
                  <TableCell className="text-right">
                    <div className="flex items-center justify-end gap-1.5">
                      {doc.status === "ready" && (
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => onInspectChunks(doc)}
                        >
                          <Eye className="mr-1 h-3.5 w-3.5" />
                          Chunks
                        </Button>
                      )}
                      {canRetryEmbed && (
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          disabled={retryingId === doc.id}
                          onClick={() => onRetryEmbeddings(doc.id)}
                        >
                          <RefreshCw
                            className={`mr-1 h-3.5 w-3.5 ${
                              retryingId === doc.id ? "animate-spin" : ""
                            }`}
                          />
                          Retry embeddings
                        </Button>
                      )}
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        className="text-destructive hover:text-destructive"
                        disabled={deletingId === doc.id}
                        onClick={() => setConfirmDeleteDoc(doc)}
                      >
                        <Trash2 className="h-4 w-4" />
                        <span className="sr-only">Delete {doc.title}</span>
                      </Button>
                    </div>
                  </TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      </div>

      <Dialog
        open={confirmDeleteDoc !== null}
        onOpenChange={(open) => !open && setConfirmDeleteDoc(null)}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Delete document?</DialogTitle>
            <DialogDescription>
              This permanently removes{" "}
              <span className="font-medium text-foreground">
                {confirmDeleteDoc?.title}
              </span>{" "}
              and all indexed chunks from your library. Past assistant citations keep their stored snippet.
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => setConfirmDeleteDoc(null)}
            >
              Cancel
            </Button>
            <Button
              type="button"
              variant="destructive"
              disabled={!confirmDeleteDoc || deletingId === confirmDeleteDoc.id}
              onClick={async () => {
                if (!confirmDeleteDoc) return;
                const targetId = confirmDeleteDoc.id;
                await onDeleteDocument(targetId);
                setConfirmDeleteDoc(null);
              }}
            >
              Delete document
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
