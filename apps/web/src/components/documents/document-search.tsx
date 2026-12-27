"use client";

import React, { useState } from "react";
import { Search, AlertTriangle } from "lucide-react";
import { DocumentSearchResponse } from "@/lib/schemas/contract";
import { documentsApi, mapDocumentErrorMessage, type BrowserQueryEmbedding } from "@/lib/documents-api";
import { formatDate } from "@/lib/format";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Badge } from "@/components/ui/badge";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Alert, AlertDescription } from "@/components/ui/alert";

export function DocumentSearch({ embedQuery }: { embedQuery?: (query: string) => Promise<BrowserQueryEmbedding> } = {}) {
  const [query, setQuery] = useState("");
  const [docType, setDocType] = useState<string>("all");
  const [schemeCode, setSchemeCode] = useState("");
  const [searching, setSearching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<DocumentSearchResponse | null>(null);
  const [browserFallback, setBrowserFallback] = useState(false);

  const handleSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = query.trim();
    if (!trimmed) {
      setError("Enter a keyword or question to search your uploaded documents.");
      return;
    }
    setError(null);
    setResult(null);
    setBrowserFallback(false);
    setSearching(true);
    try {
      const parsedCode = schemeCode.trim()
        ? Number(schemeCode.trim())
        : undefined;
      if (
        schemeCode.trim() &&
        (parsedCode === undefined || !Number.isSafeInteger(parsedCode) || parsedCode <= 0)
      ) {
        setError("Scheme code must be a positive number.");
        setSearching(false);
        return;
      }
      let browserEmbedding: BrowserQueryEmbedding | undefined;
      if (embedQuery) {
        try {
          browserEmbedding = await embedQuery(trimmed);
        } catch {
          setBrowserFallback(true);
        }
      }
      const res = await documentsApi.searchDocuments({
        query: trimmed,
        doc_type:
          docType !== "all"
            ? (docType as "factsheet" | "scheme_document" | "other")
            : undefined,
        scheme_code: parsedCode,
        browser_embedding: browserEmbedding,
      });
      setResult(res);
    } catch (err) {
      setError(mapDocumentErrorMessage(err));
    } finally {
      setSearching(false);
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-lg">
          <Search className="h-5 w-5" />
          Search Uploaded Documents
        </CardTitle>
        <CardDescription>
          Try a scheme name, a term like exit load, or a question about your documents.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <form onSubmit={handleSearch} className="grid items-end gap-3 sm:grid-cols-2">
          <div className="space-y-1.5 sm:col-span-2">
            <Label htmlFor="doc-search-query">Search Query</Label>
            <Input
              id="doc-search-query"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="e.g., exit load, TER, Macaulay duration, HDFC..."
              maxLength={300}
            />
          </div>
          <div className="min-w-0 space-y-1.5">
            <Label htmlFor="doc-search-type">Type Filter</Label>
            <Select value={docType} onValueChange={setDocType}>
              <SelectTrigger id="doc-search-type">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">All types</SelectItem>
                <SelectItem value="factsheet">Factsheet</SelectItem>
                <SelectItem value="scheme_document">Scheme Doc</SelectItem>
                <SelectItem value="other">Other</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div className="min-w-0 space-y-1.5">
            <Label htmlFor="doc-search-scheme">Scheme Code</Label>
            <Input
              id="doc-search-scheme"
              value={schemeCode}
              onChange={(e) => setSchemeCode(e.target.value)}
              placeholder="Optional"
            />
          </div>
          <div className="sm:col-span-2 sm:justify-self-end">
            <Button type="submit" className="w-full" disabled={searching}>
              {searching ? "Searching…" : "Search"}
            </Button>
          </div>
        </form>

        {error && (
          <Alert variant="destructive">
            <AlertDescription>{error}</AlertDescription>
          </Alert>
        )}

        {result && (
          <div className="space-y-3" data-testid="document-search-results">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <Badge variant="outline">
                {result.retrieval_mode === "hybrid"
                  ? "Hybrid search"
                  : "Keyword search only"}
              </Badge>
              <span className="text-muted-foreground">
                {result.passages.length} passage
                {result.passages.length === 1 ? "" : "s"} returned
              </span>
            </div>

            {(result.flags.embedding_unavailable || (browserFallback && result.retrieval_mode === "keyword_only")) && (
              <Alert className="border-amber-500/30 bg-amber-500/10">
                <AlertTriangle className="h-4 w-4 text-amber-600 dark:text-amber-400" />
                <AlertDescription className="text-xs text-amber-700 dark:text-amber-300">
                  This search used keywords because semantic matching was unavailable.
                </AlertDescription>
              </Alert>
            )}

            {result.reason === "NO_DOCUMENTS" && (
              <div className="rounded-md border border-dashed p-4 text-sm text-muted-foreground">
                You have no ready documents in your library yet. Upload a PDF above and wait for indexing to finish.
              </div>
            )}

            {result.reason === "NO_RELEVANT_DOCUMENTS" && (
              <div className="rounded-md border border-dashed p-4 text-sm text-muted-foreground">
                No relevant passages found in your uploaded documents for that query.
              </div>
            )}

            {result.passages.length > 0 && (
              <div className="space-y-2.5">
                {result.passages.map((p, idx) => (
                  <div
                    key={`${p.chunk_id}-${idx}`}
                    className="rounded-md border bg-muted/20 p-3 space-y-2"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <Badge variant="outline" className="font-mono text-[10px]">
                          [{idx + 1}]
                        </Badge>
                        <span className="font-medium">{p.title}</span>
                        <Badge variant="secondary" className="text-[10px]">
                          Page {p.page}
                        </Badge>
                        <Badge variant="outline" className="text-[10px]">
                          {p.chunk_type === "table" ? "Table" : "Text"}
                        </Badge>
                        {p.section && (
                          <span className="text-muted-foreground">• {p.section}</span>
                        )}
                        {p.as_of_date && (
                          <span className="text-muted-foreground">
                            • As of {formatDate(p.as_of_date)}
                          </span>
                        )}
                      </div>
                      <div className="flex flex-wrap items-center gap-2 font-mono text-[10px] text-muted-foreground">
                        <span>RRF: {p.scores.rrf}</span>
                        {p.scores.cosine !== null && (
                          <span>Cosine: {p.scores.cosine}</span>
                        )}
                        <span>Overlap: {p.scores.keyword_overlap}</span>
                      </div>
                    </div>
                    <pre className="whitespace-pre-wrap break-words font-sans text-xs leading-relaxed text-foreground">
                      {p.text}
                    </pre>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
