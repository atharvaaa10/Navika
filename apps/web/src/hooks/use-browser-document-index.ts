"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { BROWSER_DOCUMENT_MODEL, BrowserDocumentEmbeddings, focusedDocumentPassages } from "@/lib/browser-document-embeddings";
import { documentsApi } from "@/lib/documents-api";
import type { DocumentSummary } from "@/lib/schemas/contract";

type ModelState = "idle" | "loading" | "ready" | "unavailable";

export function useBrowserDocumentIndex(
  enabled: boolean,
  documents: DocumentSummary[],
  onProgress: (documentId: string, count: number) => void,
) {
  const workerRef = useRef<BrowserDocumentEmbeddings | null>(null);
  const [state, setState] = useState<ModelState>("idle");
  const [indexPaused, setIndexPaused] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const nextId = documents.find((document) => document.status === "ready" &&
    (document.browser_chunks_embedded ?? 0) < document.chunk_count)?.id;

  useEffect(() => {
    if (!enabled) {
      setState("idle");
      return;
    }

    let worker: BrowserDocumentEmbeddings;
    try {
      worker = new BrowserDocumentEmbeddings();
    } catch {
      setState("unavailable");
      return;
    }
    workerRef.current = worker;
    setState("loading");
    void worker.embed([]).then(() => {
      if (workerRef.current === worker) setState("ready");
    }).catch(() => {
      if (workerRef.current === worker) setState("unavailable");
    });

    return () => {
      workerRef.current = null;
      worker.close();
    };
  }, [enabled, attempt]);

  useEffect(() => {
    const worker = workerRef.current;
    if (!enabled || state !== "ready" || indexPaused || !worker || !nextId) return;
    const controller = new AbortController();
    const { signal } = controller;

    async function indexDocument(documentId: string, engine: BrowserDocumentEmbeddings) {
      while (!signal.aborted) {
        const { items } = await documentsApi.getBrowserIndexBatch(documentId, signal);
        if (signal.aborted) return;
        if (!items.length) {
          // A different tab may have completed this document while this tab was loading.
          const document = await documentsApi.getDocument(documentId);
          if (!signal.aborted) onProgress(documentId, document.browser_chunks_embedded ?? 0);
          return;
        }
        const batch = [];
        for (const item of items) {
          const whole = item.section ? `${item.section}\n${item.text}` : item.text;
          const focused = item.chunk_type === "text" ? focusedDocumentPassages(item.text) : [];
          const [vector, ...passages] = await engine.embed([whole, ...focused]);
          if (signal.aborted) return;
          if (!vector) throw new Error("Embedding model returned a missing vector");
          batch.push({ chunk_id: item.id, vector, passages });
        }
        const progress = await documentsApi.saveBrowserIndexBatch(documentId, BROWSER_DOCUMENT_MODEL, batch, signal);
        if (!signal.aborted) onProgress(documentId, progress.chunks_embedded);
      }
    }

    void indexDocument(nextId, worker).catch(() => {
      if (!signal.aborted) setIndexPaused(true);
    });
    return () => controller.abort();
  }, [enabled, state, indexPaused, nextId, onProgress]);

  const embedQuery = useCallback(async (query: string) => {
    try {
      const vectors = await workerRef.current?.embed([query]);
      const vector = vectors?.[0];
      if (!vector) throw new Error("Missing query embedding");
      return { model: BROWSER_DOCUMENT_MODEL, vector };
    } catch (error) {
      setState("unavailable");
      throw error;
    }
  }, []);

  const retry = () => {
    setIndexPaused(false);
    setState("loading");
    setAttempt((previous) => previous + 1);
  };

  return {
    state,
    indexPaused,
    indexingId: state === "ready" && !indexPaused ? nextId : undefined,
    embedQuery,
    retry,
  };
}
