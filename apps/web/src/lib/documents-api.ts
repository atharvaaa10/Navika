import { apiClient, ApiError } from "@/lib/api";
import {
  BrowserIndexBatchSchema,
  BrowserIndexProgressSchema,
  DocumentChunkListResponse,
  DocumentChunkListResponseSchema,
  DocumentListResponse,
  DocumentListResponseSchema,
  DocumentSearchResponse,
  DocumentSearchResponseSchema,
  DocumentStatusResponse,
  DocumentStatusResponseSchema,
  DocumentSummary,
  DocumentSummarySchema,
  validateContract,
} from "@/lib/schemas/contract";

export const DOCUMENT_ERROR_MESSAGES: Record<string, string> = {
  DOCUMENT_NOT_FOUND: "Document not found or you do not have access to it.",
  DOCUMENT_FILE_INVALID:
    "Invalid or unreadable PDF file. Please upload a searchable, non-encrypted PDF under the page limit.",
  DOCUMENT_TOO_LARGE: "File is larger than the 10 MB upload limit.",
  DOCUMENT_DUPLICATE:
    "This exact PDF has already been uploaded to your library.",
  DOCUMENT_LIMIT_REACHED:
    "Document upload or storage limit reached. Delete an unused document and try again.",
  DOCUMENT_NOT_READY:
    "Document is still processing and is not ready yet.",
  EMBEDDINGS_NOT_CONFIGURED:
    "Semantic search embeddings are not configured on this server. Keyword search remains active.",
  EMBEDDING_MODEL_CHANGED:
    "The configured embedding model changed. Run re-embedding before retrying semantic vectors.",
};

export function mapDocumentErrorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    const mapped = err.code ? DOCUMENT_ERROR_MESSAGES[err.code] : undefined;
    if (mapped) {
      return mapped;
    }
    return err.message || "Request failed";
  }
  if (err instanceof Error) {
    return err.message;
  }
  return "Unexpected error";
}

export function getDocumentFailureMessage(failureCode: string | null): string | null {
  if (!failureCode) return null;
  const mapped = DOCUMENT_ERROR_MESSAGES[failureCode];
  if (mapped) {
    return mapped;
  }
  switch (failureCode) {
    case "ENCRYPTED_PDF":
      return "This PDF is password-protected or encrypted.";
    case "DOCUMENT_NO_TEXT":
    case "NO_EXTRACTABLE_TEXT":
      return "No extractable text was found (the PDF may be scanned images).";
    case "DOCUMENT_PARSE_FAILED":
      return "Could not parse this PDF file. Please verify it is a valid, unencrypted PDF.";
    case "DOCUMENT_TIMED_OUT":
    case "DOCUMENT_PROCESSING_TIMEOUT":
    case "PROCESSING_TIMEOUT":
      return "Document processing timed out.";
    case "TOO_MANY_PAGES":
      return "The PDF exceeds the maximum allowed page count.";
    case "TOO_MANY_CHUNKS":
      return "The PDF produced more chunks than allowed per document.";
    case "DOCUMENT_FILE_INVALID":
      return (
        DOCUMENT_ERROR_MESSAGES.DOCUMENT_FILE_INVALID ??
        "Invalid or unreadable PDF file."
      );
    default:
      return `Processing failed (${failureCode}).`;
  }
}

export interface UploadDocumentPayload {
  file: File;
  title?: string;
  doc_type?: "factsheet" | "scheme_document" | "other";
  scheme_code?: number;
  as_of_date?: string;
}

export interface DocumentSearchPayload {
  query: string;
  scheme_code?: number;
  doc_type?: "factsheet" | "scheme_document" | "other";
  limit?: number;
  browser_embedding?: BrowserQueryEmbedding;
}

export interface BrowserQueryEmbedding {
  model: string;
  vector: number[];
}

export const documentsApi = {
  getStatus: async (): Promise<DocumentStatusResponse> => {
    const data = await apiClient<unknown>("/api/v1/documents/status");
    return validateContract(DocumentStatusResponseSchema, data, "GET /documents/status");
  },

  listDocuments: async (params?: {
    doc_type?: string;
    scheme_code?: number;
    limit?: number;
    offset?: number;
  }): Promise<DocumentListResponse> => {
    const qs = new URLSearchParams();
    if (params?.doc_type) qs.set("doc_type", params.doc_type);
    if (params?.scheme_code !== undefined) qs.set("scheme_code", String(params.scheme_code));
    if (params?.limit !== undefined) qs.set("limit", String(params.limit));
    if (params?.offset !== undefined) qs.set("offset", String(params.offset));
    const query = qs.toString() ? `?${qs.toString()}` : "";
    const data = await apiClient<unknown>(`/api/v1/documents${query}`);
    return validateContract(DocumentListResponseSchema, data, "GET /documents");
  },

  uploadDocument: async (payload: UploadDocumentPayload): Promise<DocumentSummary> => {
    const form = new FormData();
    form.append("file", payload.file);
    if (payload.title && payload.title.trim()) {
      form.append("title", payload.title.trim());
    }
    if (payload.doc_type) {
      form.append("doc_type", payload.doc_type);
    }
    if (payload.scheme_code !== undefined) {
      form.append("scheme_code", String(payload.scheme_code));
    }
    if (payload.as_of_date && payload.as_of_date.trim()) {
      form.append("as_of_date", payload.as_of_date.trim());
    }
    const data = await apiClient<unknown>("/api/v1/documents", {
      method: "POST",
      body: form,
    });
    return validateContract(DocumentSummarySchema, data, "POST /documents");
  },

  getDocument: async (documentId: string): Promise<DocumentSummary> => {
    const data = await apiClient<unknown>(`/api/v1/documents/${encodeURIComponent(documentId)}`);
    return validateContract(DocumentSummarySchema, data, "GET /documents/:id");
  },

  linkFactsheetFund: async (documentId: string, schemeCode: number): Promise<DocumentSummary> => {
    const data = await apiClient<unknown>(`/api/v1/documents/${encodeURIComponent(documentId)}/fund`, {
      method: "PATCH",
      body: JSON.stringify({ scheme_code: schemeCode }),
    });
    return validateContract(DocumentSummarySchema, data, "PATCH /documents/:id/fund");
  },

  deleteDocument: async (documentId: string): Promise<void> => {
    await apiClient<void>(`/api/v1/documents/${encodeURIComponent(documentId)}`, {
      method: "DELETE",
    });
  },

  listChunks: async (
    documentId: string,
    params?: { page?: number; limit?: number; offset?: number }
  ): Promise<DocumentChunkListResponse> => {
    const qs = new URLSearchParams();
    if (params?.page !== undefined) qs.set("page", String(params.page));
    if (params?.limit !== undefined) qs.set("limit", String(params.limit));
    if (params?.offset !== undefined) qs.set("offset", String(params.offset));
    const query = qs.toString() ? `?${qs.toString()}` : "";
    const data = await apiClient<unknown>(
      `/api/v1/documents/${encodeURIComponent(documentId)}/chunks${query}`
    );
    return validateContract(
      DocumentChunkListResponseSchema,
      data,
      "GET /documents/:id/chunks"
    );
  },

  retryEmbeddings: async (documentId: string): Promise<DocumentSummary> => {
    const data = await apiClient<unknown>(
      `/api/v1/documents/${encodeURIComponent(documentId)}/embed`,
      { method: "POST" }
    );
    return validateContract(DocumentSummarySchema, data, "POST /documents/:id/embed");
  },

  getBrowserIndexBatch: async (documentId: string, signal: AbortSignal) => {
    const data = await apiClient<unknown>(`/api/v1/documents/${encodeURIComponent(documentId)}/browser-embeddings`, { signal });
    return validateContract(BrowserIndexBatchSchema, data, "GET /documents/:id/browser-embeddings");
  },

  saveBrowserIndexBatch: async (
    documentId: string,
    model: string,
    items: { chunk_id: string; vector: number[]; passages: number[][] }[],
    signal: AbortSignal,
  ) => {
    const data = await apiClient<unknown>(`/api/v1/documents/${encodeURIComponent(documentId)}/browser-embeddings`, {
      method: "PUT",
      body: JSON.stringify({ model, items }),
      signal,
    });
    return validateContract(BrowserIndexProgressSchema, data, "PUT /documents/:id/browser-embeddings");
  },

  searchDocuments: async (
    payload: DocumentSearchPayload
  ): Promise<DocumentSearchResponse> => {
    const body: Record<string, unknown> = { query: payload.query };
    if (payload.scheme_code !== undefined) body.scheme_code = payload.scheme_code;
    if (payload.doc_type) body.doc_type = payload.doc_type;
    if (payload.limit !== undefined) body.limit = payload.limit;
    if (payload.browser_embedding) body.browser_embedding = payload.browser_embedding;
    const data = await apiClient<unknown>("/api/v1/documents/search", {
      method: "POST",
      body: JSON.stringify(body),
    });
    return validateContract(DocumentSearchResponseSchema, data, "POST /documents/search");
  },
};
