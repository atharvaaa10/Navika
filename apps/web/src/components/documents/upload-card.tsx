"use client";

import React, { useEffect, useRef, useState } from "react";
import { Upload, FileText, X, Info } from "lucide-react";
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
import { fundsApi } from "@/lib/funds-api";
import { getPlanBadge, getOptionBadge } from "@/lib/format";
import { useDebounce } from "@/hooks/use-debounce";
import { FundSearchItem } from "@/lib/schemas/contract";
import { UploadDocumentPayload } from "@/lib/documents-api";

const MAX_UPLOAD_BYTES = 10 * 1024 * 1024;

interface UploadCardProps {
  initialSchemeCode?: number;
  uploading: boolean;
  error: string | null;
  onClearError: () => void;
  onUpload: (payload: UploadDocumentPayload) => Promise<void>;
}

export function UploadCard({
  initialSchemeCode,
  uploading,
  error,
  onClearError,
  onUpload,
}: UploadCardProps) {
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [docType, setDocType] = useState<"factsheet" | "scheme_document" | "other">(
    "factsheet"
  );
  const [asOfDate, setAsOfDate] = useState("");
  const [fundQuery, setFundQuery] = useState(initialSchemeCode?.toString() ?? "");
  const [fundResults, setFundResults] = useState<FundSearchItem[]>([]);
  const [selectedFund, setSelectedFund] = useState<FundSearchItem | null>(null);
  const [searchingFunds, setSearchingFunds] = useState(false);
  const [isDragging, setIsDragging] = useState(false);
  const [clientError, setClientError] = useState<string | null>(null);

  const debouncedFundQuery = useDebounce(fundQuery.trim(), 300);

  useEffect(() => {
    let active = true;
    if (!debouncedFundQuery || selectedFund) {
      setFundResults([]);
      return;
    }

    const fetchFunds = async () => {
      setSearchingFunds(true);
      try {
        const params = new URLSearchParams({ q: debouncedFundQuery, limit: "6" });
        const res = await fundsApi.searchFunds(params);
        if (active) {
          setFundResults(res.items);
        }
      } catch {
        if (active) setFundResults([]);
      } finally {
        if (active) setSearchingFunds(false);
      }
    };

    fetchFunds();
    return () => {
      active = false;
    };
  }, [debouncedFundQuery, selectedFund]);

  const validateAndSetFile = (candidate: File | null) => {
    setClientError(null);
    onClearError();
    if (!candidate) {
      setFile(null);
      return;
    }
    const lowerName = candidate.name.toLowerCase();
    const isPdfExt = lowerName.endsWith(".pdf");
    const isPdfMime =
      !candidate.type || candidate.type === "application/pdf";
    if (!isPdfExt || !isPdfMime) {
      setClientError("Please choose a valid .pdf file.");
      setFile(null);
      return;
    }
    if (candidate.size <= 0) {
      setClientError("Selected PDF file is empty.");
      setFile(null);
      return;
    }
    if (candidate.size > MAX_UPLOAD_BYTES) {
      setClientError("PDF file exceeds the 10 MB maximum upload limit.");
      setFile(null);
      return;
    }
    setFile(candidate);
  };

  const handleDrop = (e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setIsDragging(false);
    const dropped = e.dataTransfer.files?.[0] ?? null;
    validateAndSetFile(dropped);
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setClientError(null);
    onClearError();
    if (!file) {
      setClientError("Please select a PDF file to upload.");
      return;
    }
    if (initialSchemeCode && !selectedFund) {
      setClientError("Select the matching fund for this factsheet.");
      return;
    }
    try {
      await onUpload({
        file,
        title: title.trim() || undefined,
        doc_type: docType,
        scheme_code: selectedFund?.scheme_code,
        as_of_date: asOfDate.trim() || undefined,
      });
      setFile(null);
      setTitle("");
      setAsOfDate("");
      setSelectedFund(null);
      setFundQuery("");
      setFundResults([]);
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
    } catch {
      // Parent handles API error state
    }
  };

  const activeError = clientError || error;

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-lg">
          <Upload className="h-5 w-5" />
          Upload Fund Document (PDF)
        </CardTitle>
        <CardDescription>
          Upload mutual fund factsheets or scheme information documents (up to 10 MB) for grounded Q&amp;A and citation lookup.
        </CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={handleSubmit} className="space-y-4">
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setIsDragging(true);
            }}
            onDragLeave={() => setIsDragging(false)}
            onDrop={handleDrop}
            className={`rounded-lg border-2 border-dashed p-5 text-center transition-colors ${
              isDragging
                ? "border-primary bg-primary/5"
                : "border-border bg-muted/20 hover:bg-muted/40"
            }`}
          >
            <input
              ref={fileInputRef}
              id="document-file-input"
              type="file"
              accept=".pdf,application/pdf"
              onChange={(e) => validateAndSetFile(e.target.files?.[0] ?? null)}
              className="sr-only"
            />
            {file ? (
              <div className="flex flex-wrap items-center justify-center gap-2 text-sm">
                <FileText className="h-4 w-4 text-primary" />
                <span className="font-medium">{file.name}</span>
                <span className="text-xs text-muted-foreground">
                  ({(file.size / 1024).toFixed(1)} KB)
                </span>
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => validateAndSetFile(null)}
                >
                  <X className="h-4 w-4" />
                  <span className="sr-only">Remove selected file</span>
                </Button>
              </div>
            ) : (
              <div className="space-y-2">
                <p className="text-sm text-muted-foreground">
                  Drag and drop a text-based PDF here, or{" "}
                  <label
                    htmlFor="document-file-input"
                    className="cursor-pointer font-medium text-primary hover:underline"
                  >
                    browse your files
                  </label>
                  .
                </p>
                <p className="text-xs text-muted-foreground">
                  PDF only • Max 10 MB • Scanned image PDFs without extractable text are rejected
                </p>
              </div>
            )}
          </div>

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div className="space-y-1.5">
              <Label htmlFor="doc-title">Document Title (optional)</Label>
              <Input
                id="doc-title"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Defaults to filename"
                maxLength={200}
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="doc-type">Document Type</Label>
              <Select
                value={docType}
                onValueChange={(v) =>
                  setDocType(v as "factsheet" | "scheme_document" | "other")
                }
              >
                <SelectTrigger id="doc-type">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="factsheet">Factsheet</SelectItem>
                  <SelectItem value="scheme_document">Scheme Document (SID)</SelectItem>
                  <SelectItem value="other">Other</SelectItem>
                </SelectContent>
              </Select>
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="doc-as-of-date">As-of Date (optional)</Label>
              <Input
                id="doc-as-of-date"
                type="date"
                value={asOfDate}
                onChange={(e) => setAsOfDate(e.target.value)}
              />
            </div>

            <div className="relative space-y-1.5">
              <Label htmlFor="doc-fund-search">Link to Mutual Fund (optional)</Label>
              {selectedFund ? (
                <div className="flex items-center justify-between gap-2 rounded-md border bg-muted/40 px-2.5 py-1.5 text-xs">
                  <div className="min-w-0 truncate">
                    <div className="truncate font-medium">{selectedFund.name}</div>
                    <div className="text-[10px] text-muted-foreground">
                      Code {selectedFund.scheme_code}
                    </div>
                  </div>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="h-6 px-1.5"
                    onClick={() => {
                      setSelectedFund(null);
                      setFundQuery("");
                    }}
                  >
                    <X className="h-3.5 w-3.5" />
                  </Button>
                </div>
              ) : (
                <>
                  <Input
                    id="doc-fund-search"
                    value={fundQuery}
                    onChange={(e) => setFundQuery(e.target.value)}
                    placeholder="Search fund name or scheme code..."
                  />
                  {(searchingFunds || fundResults.length > 0) && (
                    <div className="absolute left-0 right-0 top-full z-20 mt-1 max-h-56 overflow-y-auto rounded-md border bg-popover p-1 shadow-md">
                      {searchingFunds ? (
                        <div className="px-2 py-2 text-xs text-muted-foreground">
                          Searching funds...
                        </div>
                      ) : (
                        fundResults.map((fund) => {
                          const plan = getPlanBadge(fund.plan_type);
                          const opt = getOptionBadge(fund.option_type);
                          return (
                            <button
                              key={fund.scheme_code}
                              type="button"
                              onClick={() => {
                                setSelectedFund(fund);
                                setFundQuery(fund.name);
                                setFundResults([]);
                              }}
                              className="flex w-full flex-col items-start gap-1 rounded px-2 py-1.5 text-left text-xs hover:bg-accent"
                            >
                              <span className="font-medium line-clamp-1">
                                {fund.name}
                              </span>
                              <div className="flex items-center gap-1.5 text-[10px]">
                                <span className="text-muted-foreground">
                                  #{fund.scheme_code}
                                </span>
                                <Badge variant="outline" className={plan.className}>
                                  {plan.label}
                                </Badge>
                                <Badge variant="outline" className={opt.className}>
                                  {opt.label}
                                </Badge>
                              </div>
                            </button>
                          );
                        })
                      )}
                    </div>
                  )}
                </>
              )}
            </div>
          </div>

          <Alert className="bg-muted/40">
            <Info className="h-4 w-4" />
            <AlertDescription className="text-xs text-muted-foreground">
              Privacy note: Uploaded documents are private to your account. Upload public scheme factsheets and SIDs rather than personal financial statements; when an external embedding or AI model provider is configured, relevant extracted excerpts are sent to that provider during indexing and Q&amp;A.
            </AlertDescription>
          </Alert>

          {activeError && (
            <Alert variant="destructive" data-testid="upload-error-alert">
              <AlertDescription>{activeError}</AlertDescription>
            </Alert>
          )}

          <div className="flex justify-end">
            <Button type="submit" disabled={uploading || !file}>
              {uploading ? "Uploading..." : "Upload & Index PDF"}
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
