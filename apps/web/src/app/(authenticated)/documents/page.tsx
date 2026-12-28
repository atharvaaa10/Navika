"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { RefreshCw, Upload } from "lucide-react";
import {
  DocumentStatusResponse,
  DocumentSummary,
} from "@/lib/schemas/contract";
import {
  documentsApi,
  mapDocumentErrorMessage,
  UploadDocumentPayload,
} from "@/lib/documents-api";
import { NavikaArtwork } from "@/components/navika-artwork";
import { UploadCard } from "@/components/documents/upload-card";
import { DocumentsTable } from "@/components/documents/documents-table";
import { ChunksDialog } from "@/components/documents/chunks-dialog";
import { LinkFactsheetDialog } from "@/components/documents/link-factsheet-dialog";
import { DocumentSearch } from "@/components/documents/document-search";
import { useBrowserDocumentIndex } from "@/hooks/use-browser-document-index";
import { BROWSER_DOCUMENT_MODEL } from "@/lib/browser-document-embeddings";
import { Badge } from "@/components/ui/badge";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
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
  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploadSchemeCode, setUploadSchemeCode] = useState<number>();
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [pageError, setPageError] = useState<string | null>(null);
  const [pollTimedOut, setPollTimedOut] = useState(false);
  const [inspectDoc, setInspectDoc] = useState<DocumentSummary | null>(null);
  const [linkDoc, setLinkDoc] = useState<DocumentSummary | null>(null);
  const [retryingId, setRetryingId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [highlightedId, setHighlightedId] = useState<string | null>(null);

  const pollTicksRef = useRef(0);
  const browserEnabled = status?.browser_embedding?.model === BROWSER_DOCUMENT_MODEL;
  const browserIndexed = documents.some((doc) => (doc.browser_chunks_embedded ?? 0) > 0);
  const recordBrowserProgress = useCallback((documentId: string, count: number) => {
    setDocuments((previous) => previous.map((document) => document.id === documentId
      ? { ...document, browser_chunks_embedded: count }
      : document));
  }, []);
  const browserIndex = useBrowserDocumentIndex(
    browserEnabled && documents.some((doc) => doc.status === "ready" && doc.chunk_count > 0),
    documents,
    recordBrowserProgress,
  );

  useEffect(() => {
    if (typeof window !== "undefined") {
      const qs = new URLSearchParams(window.location.search);
      const h = qs.get("highlight");
      if (h) setHighlightedId(h);
      const code = Number(qs.get("uploadFor"));
      if (Number.isSafeInteger(code) && code > 0) {
        setUploadSchemeCode(code);
        setUploadOpen(true);
      }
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
      d.embedding_status === "pending",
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
      setUploadOpen(false);
      setUploadSchemeCode(undefined);
      void refreshAll();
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
        prev.map((d) => (d.id === documentId ? updated : d)),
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
  const browserSearchReady = browserIndex.state === "ready" && browserIndexed;

  return (
    <div className="workspace-page space-y-4">
      <div className="workspace-panel navika-mist relative isolate flex flex-wrap items-center justify-between gap-4 overflow-hidden p-5 sm:min-h-44 sm:p-7">
        <div>
          <h1 className="workspace-title">Fund Documents &amp; Factsheets</h1>
          <p className="text-sm text-muted-foreground">
            Search mutual fund PDFs by keyword or meaning and see the source page for each match.
          </p>
        </div>

        <NavikaArtwork
          scene="archive"
          className="ml-auto hidden h-28 w-40 shrink-0 lg:block xl:h-36 xl:w-52"
        />
        <div className="flex max-w-[28rem] flex-wrap items-center gap-2 lg:justify-end">
          {status && (
            <Badge
              variant="outline"
              data-testid="retrieval-mode-badge"
              className={
                browserSearchReady || status.retrieval_mode === "hybrid"
                  ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-400"
                  : "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300"
              }
            >
              {browserSearchReady ? "Keyword + semantic search"
                : status.retrieval_mode === "hybrid" ? "Hybrid search"
                : "Keyword search ready"}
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
          <Dialog
            open={uploadOpen}
            onOpenChange={(open) => {
              if (!uploading) setUploadOpen(open);
            }}
          >
            <DialogTrigger asChild>
              <Button type="button">
                <Upload className="size-4" /> Upload PDF factsheet
              </Button>
            </DialogTrigger>
            <DialogContent className="max-w-2xl">
              <DialogTitle>Upload PDF factsheet</DialogTitle>
              <DialogDescription>
                Choose a PDF of up to 10 MB and 60 pages.
              </DialogDescription>
              <UploadCard
                initialSchemeCode={uploadSchemeCode}
                uploading={uploading}
                error={uploadError}
                onClearError={() => setUploadError(null)}
                onUpload={handleUpload}
              />
            </DialogContent>
          </Dialog>
        </div>
      </div>

      {pageError && (
        <Alert variant="destructive">
          <AlertDescription>{pageError}</AlertDescription>
        </Alert>
      )}

      {(browserIndex.state === "loading" || browserIndex.indexingId) && (
        <p className="rounded-lg border bg-muted/30 px-4 py-2 text-sm text-muted-foreground" role="status">
          {browserIndex.state === "loading"
            ? "Loading the search model in your browser. Keyword search is available now."
            : "Preparing PDFs for semantic search in this tab. You can keep searching while it works."}
        </p>
      )}

      {(browserIndex.state === "unavailable" || browserIndex.indexPaused) && (
        <Alert>
          <AlertDescription className="flex flex-wrap items-center justify-between gap-3 text-sm">
            <span>{browserIndex.state === "unavailable"
              ? "The browser search model couldn't load. You can still search by keyword."
              : "Semantic indexing paused. Saved progress is kept and you can still search."}</span>
            <Button type="button" variant="outline" size="sm" onClick={browserIndex.retry}>
              Retry semantic search setup
            </Button>
          </AlertDescription>
        </Alert>
      )}

      {pollTimedOut && hasInFlight && (
        <Alert>
          <AlertDescription className="flex items-center justify-between gap-4 text-xs">
            <span>
              Background document processing is taking longer than expected.
              Click Refresh to check status manually.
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

      <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <Card>
          <CardHeader>
            <CardTitle className="text-lg">Uploaded Documents</CardTitle>
            <CardDescription>
              {status
                ? `${status.documents_ready} ready · ${status.chunks_total} searchable passages · Up to ${status.limits.max_documents_per_user} documents`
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
                browserIndexingId={browserIndex.indexingId}
                retryingId={retryingId}
                deletingId={deletingId}
                highlightedId={highlightedId}
                onInspectChunks={(doc) => setInspectDoc(doc)}
                onLinkFund={setLinkDoc}
                onRetryEmbeddings={handleRetryEmbeddings}
                onDeleteDocument={handleDeleteDocument}
              />
            )}
          </CardContent>
        </Card>

        <DocumentSearch embedQuery={browserSearchReady ? browserIndex.embedQuery : undefined} />
      </div>

      <ChunksDialog
        document={inspectDoc}
        open={inspectDoc !== null}
        onOpenChange={(open) => !open && setInspectDoc(null)}
      />
      {linkDoc && <LinkFactsheetDialog
        key={linkDoc.id}
        document={linkDoc}
        onClose={() => setLinkDoc(null)}
        onSaved={(updated) => {
          setDocuments((previous) => previous.map((item) => item.id === updated.id ? updated : item));
          setLinkDoc(null);
        }}
      />}
    </div>
  );
}
