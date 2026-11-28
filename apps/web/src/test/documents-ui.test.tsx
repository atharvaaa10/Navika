import * as React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, fireEvent, waitFor, act } from "@testing-library/react";

import DocumentsPage from "@/app/(authenticated)/documents/page";
import { UploadCard } from "@/components/documents/upload-card";
import { DocumentsTable } from "@/components/documents/documents-table";
import { DocumentSearch } from "@/components/documents/document-search";
import { documentsApi, mapDocumentErrorMessage } from "@/lib/documents-api";
import { ApiError } from "@/lib/api";
import { DocumentSummary } from "@/lib/schemas/contract";

describe("Documents UI & Helpers", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("maps every document API error code to a readable message", () => {
    const codes = [
      "DOCUMENT_NOT_FOUND",
      "DOCUMENT_FILE_INVALID",
      "DOCUMENT_TOO_LARGE",
      "DOCUMENT_DUPLICATE",
      "DOCUMENT_LIMIT_REACHED",
      "DOCUMENT_NOT_READY",
      "EMBEDDINGS_NOT_CONFIGURED",
      "EMBEDDING_MODEL_CHANGED",
    ];
    for (const code of codes) {
      const msg = mapDocumentErrorMessage(new ApiError(code, "raw", 400));
      expect(msg).not.toBe("raw");
      expect(msg.length).toBeGreaterThan(10);
    }
  });

  it("enforces client-side PDF extension and 10 MB size hints before upload", async () => {
    const onUpload = vi.fn().mockResolvedValue(undefined);
    const { container } = render(
      <UploadCard
        uploading={false}
        error={null}
        onClearError={() => {}}
        onUpload={onUpload}
      />
    );

    const fileInput = container.querySelector("#document-file-input") as HTMLInputElement;
    expect(fileInput).toBeTruthy();

    // Non-PDF rejected client-side
    const txtFile = new File(["hello"], "notes.txt", { type: "text/plain" });
    fireEvent.change(fileInput, { target: { files: [txtFile] } });
    expect(screen.getByTestId("upload-error-alert")).toHaveTextContent(/valid \.pdf file/i);
    expect(onUpload).not.toHaveBeenCalled();

    // Oversized (> 10 MB) rejected client-side
    const bigFile = new File(["%PDF-1.4"], "huge.pdf", { type: "application/pdf" });
    Object.defineProperty(bigFile, "size", { value: 11 * 1024 * 1024 });
    fireEvent.change(fileInput, { target: { files: [bigFile] } });
    expect(screen.getByTestId("upload-error-alert")).toHaveTextContent(/10 MB/i);
    expect(onUpload).not.toHaveBeenCalled();
  });

  it("renders hostile filenames, titles, and snippets strictly as plain text", () => {
    const xssTitle = '<script>alert("xss")</script><b>Bold</b>';
    const doc: DocumentSummary = {
      id: "11111111-1111-1111-1111-111111111111",
      title: xssTitle,
      doc_type: "factsheet",
      fund: null,
      as_of_date: "2026-10-31",
      filename: '<img src=x onerror="alert(1)">.pdf',
      file_size: 2048,
      page_count: 2,
      status: "failed",
      failure_code: "NO_EXTRACTABLE_TEXT",
      chunk_count: 0,
      embedding_status: "none",
      embedding_model: null,
      created_at: "2026-11-28T00:00:00Z",
    };

    const { container } = render(
      <DocumentsTable
        documents={[doc]}
        embeddingConfigured={false}
        retryingId={null}
        deletingId={null}
        onInspectChunks={() => {}}
        onRetryEmbeddings={async () => {}}
        onDeleteDocument={async () => {}}
      />
    );

    expect(container.querySelector("script")).toBeNull();
    expect(container.querySelector("img")).toBeNull();
    expect(screen.getByText(xssTitle)).toBeInTheDocument();
    expect(screen.getByText(/Failed/i)).toBeInTheDocument();
    expect(screen.getByText(/scanned images/i)).toBeInTheDocument();
  });

  it("renders retry embeddings button when embedding is configured and document failed embedding", async () => {
    const onRetry = vi.fn().mockResolvedValue(undefined);
    const doc: DocumentSummary = {
      id: "11111111-1111-1111-1111-111111111112",
      title: "Debt Factsheet",
      doc_type: "factsheet",
      fund: { scheme_code: 999102, name: "Synthetic Debt" },
      as_of_date: null,
      filename: "debt.pdf",
      file_size: 2681,
      page_count: 2,
      status: "ready",
      failure_code: null,
      chunk_count: 3,
      embedding_status: "failed",
      embedding_model: null,
      created_at: "2026-11-28T00:00:00Z",
    };

    render(
      <DocumentsTable
        documents={[doc]}
        embeddingConfigured={true}
        retryingId={null}
        deletingId={null}
        onInspectChunks={() => {}}
        onRetryEmbeddings={onRetry}
        onDeleteDocument={async () => {}}
      />
    );

    const retryBtn = screen.getByRole("button", { name: /Retry embeddings/i });
    fireEvent.click(retryBtn);
    await waitFor(() => expect(onRetry).toHaveBeenCalledWith(doc.id));
  });

  it("polls while queued/processing and stops when settled", async () => {
    vi.useFakeTimers();

    vi.spyOn(documentsApi, "getStatus").mockResolvedValue({
      embedding_provider: "none",
      embedding_model: null,
      retrieval_mode: "keyword_only",
      documents_ready: 1,
      chunks_total: 3,
      chunks_embedded: 0,
      limits: {
        max_bytes: 10485760,
        max_pages: 50,
        max_chunks: 400,
        max_documents_per_user: 50,
        max_chunks_per_user: 5000,
        uploads_per_hour: 15,
      },
    });

    const queuedDoc: DocumentSummary = {
      id: "11111111-1111-1111-1111-111111111113",
      title: "Growth Factsheet",
      doc_type: "factsheet",
      fund: null,
      as_of_date: null,
      filename: "growth.pdf",
      file_size: 2765,
      page_count: null,
      status: "queued",
      failure_code: null,
      chunk_count: 0,
      embedding_status: "none",
      embedding_model: null,
      created_at: "2026-11-28T00:00:00Z",
    };
    const readyDoc: DocumentSummary = {
      ...queuedDoc,
      page_count: 2,
      status: "ready",
      chunk_count: 3,
    };

    const listSpy = vi
      .spyOn(documentsApi, "listDocuments")
      .mockResolvedValueOnce({ items: [queuedDoc], has_more: false })
      .mockResolvedValue({ items: [readyDoc], has_more: false });

    render(<DocumentsPage />);

    await act(async () => {
      await Promise.resolve();
      await Promise.resolve();
    });

    expect(screen.getByTestId("retrieval-mode-badge")).toHaveTextContent(
      /Keyword search only \(no embedding model configured\)/i
    );
    expect(screen.getByText("Queued")).toBeInTheDocument();
    expect(listSpy).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(2100);
    });
    expect(listSpy).toHaveBeenCalledTimes(2);
    expect(screen.getByText("Ready")).toBeInTheDocument();

    // Subsequent intervals should NOT poll since all docs are settled
    await act(async () => {
      await vi.advanceTimersByTimeAsync(6000);
    });
    expect(listSpy).toHaveBeenCalledTimes(2);
  });

  it("shows readable NO_RELEVANT_DOCUMENTS refusal state and passages in DocumentSearch", async () => {
    const searchSpy = vi
      .spyOn(documentsApi, "searchDocuments")
      .mockResolvedValueOnce({
        retrieval_mode: "hybrid",
        reason: "NO_RELEVANT_DOCUMENTS",
        flags: { embedding_unavailable: false },
        passages: [],
      })
      .mockResolvedValueOnce({
        retrieval_mode: "keyword_only",
        reason: null,
        flags: { embedding_unavailable: true },
        passages: [
          {
            chunk_id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            document_id: "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
            title: "Synthetic Growth Factsheet",
            doc_type: "factsheet",
            scheme_code: 999101,
            fund_name: "Synthetic Equity Growth",
            as_of_date: "2026-10-31",
            page: 1,
            section: "Key Scheme Details",
            chunk_type: "text",
            text: "Exit Load: 1% if redeemed within 12 months. <script>alert(1)</script>",
            scores: { rrf: "0.032787", cosine: null, keyword_overlap: "0.67" },
          },
        ],
      });

    const { container } = render(<DocumentSearch />);
    const input = screen.getByLabelText(/Search Query/i);

    fireEvent.change(input, { target: { value: "Tesla" } });
    fireEvent.click(screen.getByRole("button", { name: /^Search$/i }));

    await waitFor(() => {
      expect(screen.getByTestId("document-search-results")).toHaveTextContent(
        /No relevant passages found/i
      );
    });

    fireEvent.change(input, { target: { value: "exit load" } });
    fireEvent.click(screen.getByRole("button", { name: /^Search$/i }));

    await waitFor(() => {
      expect(screen.getByText(/Exit Load: 1% if redeemed within 12 months/i)).toBeInTheDocument();
      expect(screen.getByText(/fell back to keyword search only/i)).toBeInTheDocument();
    });
    expect(container.querySelector("script")).toBeNull();
    expect(searchSpy).toHaveBeenCalledTimes(2);
  });
});
