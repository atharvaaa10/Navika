"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { RefreshCw, FileText } from "lucide-react";
import {
  DocumentStatusResponse,
  DocumentSummary,
} from "@/lib/schemas/contract";
import {
  documentsApi,
  mapDocumentErrorMessage,
  UploadDocumentPayload,
} from "@/lib/documents-api";
import { UploadCard } from "@/components/documents/upload-card";
import { DocumentsTable } from "@/components/documents/documents-table";
import { ChunksDialog } from "@/components/documents/chunks-dialog";
import { DocumentSearch } from "@/components/documents/document-search";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Alert, AlertDescription } from "@/components/ui/alert";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";

const POLL_INTERVAL_MS = 2000;
const MAX_POLL_TICKS = 90; // 90 * 2s = 3 minutes

export default function DocumentsPage() {
  const [status, setStatus] = useState<DocumentStatusResponse | null>(null);
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [pageError, setPageError] = useState<string | null>(null);
  const [pollTimedOut, setPollTimedOut] = useState(false);
  const [inspectDoc, setInspectDoc] = useState<DocumentSummary | null>(null);
  const [retryingId, setRetryingId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [highlightedId, setHighlightedId] = useState<string | null>(null);

  const pollTicksRef = useRef(0);

  useEffect(() => {
    if (typeof window !== "undefined") {
      const qs = new URLSearchParams(window.location.search);
      const h = qs.get("highlight");
      if (h) setHighlightedId(h);
    }
  }, []);

  const refreshAll = useCallback(async () => {
    try {
      const [statusRes, listRes] = await Promise.all([
        documentsApi.getStatus(),
        documentsApi.listDocuments({ limit: 50 }),
      ]);
      setStatus(statusRes);
      setDocuments(listRes.items);
      setPageError(null);
    } catch (err) {
      setPageError(mapDocumentErrorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshAll();
  }, [refreshAll]);

  const hasInFlight = documents.some(
    (d) =>
      d.status === "queued" ||
      d.status === "processing" ||
      d.embedding_status === "pending"
  );

  useEffect(() => {
    if (!hasInFlight) {
      pollTicksRef.current = 0;
      setPollTimedOut(false);
      return;
    }
    if (pollTimedOut) {
      return;
    }

    const timer = setInterval(() => {
      pollTicksRef.current += 1;
      if (pollTicksRef.current >= MAX_POLL_TICKS) {
        setPollTimedOut(true);
        return;
      }
      refreshAll();
    }, POLL_INTERVAL_MS);

    return () => clearInterval(timer);
  }, [hasInFlight, pollTimedOut, refreshAll]);

  const handleUpload = async (payload: UploadDocumentPayload) => {
    setUploading(true);
    setUploadError(null);
    setPollTimedOut(false);
    pollTicksRef.current = 0;
    try {
      const created = await documentsApi.uploadDocument(payload);
      setDocuments((prev) => [created, ...prev]);
      const statusRes = await documentsApi.getStatus();
      setStatus(statusRes);
    } catch (err) {
      const msg = mapDocumentErrorMessage(err);
      setUploadError(msg);
      throw err;
    } finally {
      setUploading(false);
    }
  };

  const handleRetryEmbeddings = async (documentId: string) => {
    setRetryingId(documentId);
    setPageError(null);
    setPollTimedOut(false);
    pollTicksRef.current = 0;
    try {
      const updated = await documentsApi.retryEmbeddings(documentId);
      setDocuments((prev) =>
        prev.map((d) => (d.id === documentId ? updated : d))
      );
    } catch (err) {
      setPageError(mapDocumentErrorMessage(err));
    } finally {
      setRetryingId(null);
    }
  };

  const handleDeleteDocument = async (documentId: string) => {
    setDeletingId(documentId);
    setPageError(null);
    try {
      await documentsApi.deleteDocument(documentId);
      setDocuments((prev) => prev.filter((d) => d.id !== documentId));
      const statusRes = await documentsApi.getStatus();
      setStatus(statusRes);
    } catch (err) {
      setPageError(mapDocumentErrorMessage(err));
    } finally {
      setDeletingId(null);
    }
  };

  const embeddingConfigured =
    status !== null && status.embedding_provider !== "none";

  return (
    <div className="container mx-auto max-w-6xl space-y-6 py-6 px-4">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-bold tracking-tight">
            <FileText className="h-6 w-6" />
            Fund Documents &amp; Factsheets
          </h1>
          <p className="text-sm text-muted-foreground">
            Upload mutual fund PDFs for keyword and semantic search with page-level AI citations.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {status && (
            <Badge
              variant="outline"
              data-testid="retrieval-mode-badge"
              className={
                status.retrieval_mode === "hybrid"
                  ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400"
                  : "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300"
              }
            >
              {status.retrieval_mode === "hybrid"
                ? `Hybrid search (${status.embedding_model || status.embedding_provider})`
                : "Keyword search only (no embedding model configured)"}
            </Badge>
          )}
          <Button
            type="button"
            variant="outline"
            size="sm"
            onClick={() => {
              setPollTimedOut(false);
              pollTicksRef.current = 0;
              refreshAll();
            }}
          >
            <RefreshCw className="mr-1.5 h-3.5 w-3.5" />
            Refresh
          </Button>
        </div>
      </div>

      {pageError && (
        <Alert variant="destructive">
          <AlertDescription>{pageError}</AlertDescription>
        </Alert>
      )}

      {pollTimedOut && hasInFlight && (
        <Alert>
          <AlertDescription className="flex items-center justify-between gap-4 text-xs">
            <span>
              Background document processing is taking longer than expected. Click Refresh to check status manually.
            </span>
            <Button
              type="button"
              size="sm"
              variant="outline"
              onClick={() => {
                setPollTimedOut(false);
                pollTicksRef.current = 0;
                refreshAll();
              }}
            >
              Check now
            </Button>
          </AlertDescription>
        </Alert>
      )}

      <UploadCard
        uploading={uploading}
        error={uploadError}
        onClearError={() => setUploadError(null)}
        onUpload={handleUpload}
      />

      <Card>
        <CardHeader>
          <CardTitle className="text-lg">Uploaded Documents</CardTitle>
          <CardDescription>
            {status
              ? `${status.documents_ready} ready • ${status.chunks_total} chunks indexed (${status.chunks_embedded} with vectors) • Max ${status.limits.max_documents_per_user} documents / ${status.limits.max_chunks_per_user} chunks`
              : "Loading library summary..."}
          </CardDescription>
        </CardHeader>
        <CardContent>
          {loading ? (
            <div className="py-8 text-center text-sm text-muted-foreground">
              Loading uploaded documents...
            </div>
          ) : (
            <DocumentsTable
              documents={documents}
              embeddingConfigured={embeddingConfigured}
              retryingId={retryingId}
              deletingId={deletingId}
              highlightedId={highlightedId}
              onInspectChunks={(doc) => setInspectDoc(doc)}
              onRetryEmbeddings={handleRetryEmbeddings}
              onDeleteDocument={handleDeleteDocument}
            />
          )}
        </CardContent>
      </Card>

      <DocumentSearch />

      <ChunksDialog
        document={inspectDoc}
        open={inspectDoc !== null}
        onOpenChange={(open) => !open && setInspectDoc(null)}
      />
    </div>
  );
}
