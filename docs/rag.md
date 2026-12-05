# FolioPilot Document RAG Architecture & Operations

Phase 8 adds private document ingestion and Retrieval-Augmented Generation (RAG) for mutual fund factsheets, Scheme Information Documents (SIDs), and related PDFs, wired into the FolioPilot AI Assistant with grounded `[n]` citations and strict refusal when no relevant passages match.

---

## 1. Architecture & Data Model

```mermaid
flowchart LR
    Upload["POST /api/v1/documents (<=10MB PDF)"] --> Staging["document_uploads (bytea)"]
    Upload --> DocRow["documents (status=queued)"]
    Staging --> Worker["Celery worker: process_document"]
    Worker --> PdfExtract["doc_pdf.py (pdfplumber)"]
    PdfExtract --> Clean["doc_text.py (NFKC, headers/footers)"]
    Clean --> Chunk["doc_chunker.py (prose + table chunks)"]
    Chunk --> DB["document_chunks (simple content_tsv + pgvector)"]
    Worker --> Embed["embed_document (FakeEmbedder / OpenAI-compat)"]
    Query["POST /documents/search or search_documents"] --> FTS["Postgres simple FTS (top 30)"]
    Query --> Vec["pgvector <=> Cosine (top 30)"]
    FTS --> RRF["RRF Fusion (k=60) + Relevance Gate"]
    Vec --> RRF
    RRF --> Cite["citations & citation_issues (stored snapshot)"]
```

- **Tables (Migration `0010`)**:
  - `documents`: owner-scoped metadata (`user_id`, optional `fund_id`, `title`, `doc_type`, `as_of_date`, `file_sha256`, `status`, `failure_code`, `chunk_count`, `embedding_status`, `embedding_model`).
  - `document_chunks`: ordered page-scoped text and table chunks (`chunk_index`, `page_number`, `chunk_type`, `section`, `content`, generated `tsvector` `content_tsv` with GIN index, dimensionless `vector` `embedding`).
  - `document_uploads`: temporary staging table holding raw PDF bytes until background ingestion completes or fails.
  - `assistant_messages`: extended with nullable JSONB columns `citations` and `citation_issues` storing immutable snippet snapshots so past answers stay verifiable even after document deletion.

---

## 2. PDF Extraction, Normalization & Chunking Rationale

1. **Table Separation (`doc_pdf.py`)**: `pdfplumber` identifies table bounding boxes first and excludes character objects inside those bounding boxes when extracting page prose, preventing duplicate numbers/rows across prose and table chunks.
2. **Text Cleanup (`doc_text.py`)**: Applies Unicode NFKC (normalizing ligatures), strips NUL and control characters while keeping newlines/tabs, joins alphabetic line-break hyphenations (e.g. `exit-\nload` -> `exitload`), and removes majority repeated header/footer lines (`> total_pages / 2` in top/bottom 3 non-empty lines).
3. **Chunking (`doc_chunker.py`)**:
   - Prose never mixes across PDF page boundaries.
   - Sentence-level grouping aims for ~800 chars, hard caps at `1200` chars (word-boundary splits only), carrying `~100` chars of complete trailing sentence overlap into the next prose chunk.
   - Tables format as `col1 | col2 | ...` rows and split at `1200` chars while repeating the header row on every split chunk so every table fragment remains self-contained.
   - Section headings (short ALL CAPS or colon-ended lines) propagate forward until superseded.

---

## 3. Hybrid Retrieval, RRF Scoring & Relevance Gate

### Worked Hand-Computed Example
Suppose `RRF_K = 60` (`RETRIEVAL_CANDIDATES = 30`):
- Keyword query `build_simple_tsquery` strips stopwords/punctuation, preserving acronyms and numeric decimals (`'exit' | 'load' | '1.05'`), ranking Chunk `A` at rank `1` (`1 / 61 ≈ 0.016393`) and Chunk `B` at rank `2` (`1 / 62 ≈ 0.016129`).
- Vector cosine query ranks Chunk `A` at rank `2` (`1 / 62 ≈ 0.016129`, `cosine = 0.81`) and Chunk `C` at rank `1` (`1 / 61 ≈ 0.016393`, `cosine = 0.85`).
- Total RRF scores:
  - Chunk `A`: `1/61 + 1/62 = 0.032522`
  - Chunk `C`: `1/61 = 0.016393`
  - Chunk `B`: `1/62 = 0.016129`
- **Tie-breakers** (equal RRF): higher `cosine_similarity`, then lower `chunk_index`, then lexicographical `chunk_id`.

### Relevance Gate & Refusal
Every fused candidate must pass:
- `keyword_overlap >= RETRIEVAL_MIN_KEYWORD_OVERLAP` (`0.30`), **OR**
- `cosine_similarity >= RETRIEVAL_MIN_COSINE` (`0.50`, configurable via `RETRIEVAL_MIN_COSINE`).

See [docs/evals.md](docs/evals.md) for retrieval evaluation metrics and offline threshold sweep calibration: both `RETRIEVAL_MIN_KEYWORD_OVERLAP` and `RETRIEVAL_MIN_COSINE` are calibrated with `make eval-calibrate`.

At most `3` chunks per `(document_id, page_number)` and at most `limit` chunks (`<= 8` via REST, `<= 5` via assistant tool) are kept.
- No ready documents matching filter -> `reason = "NO_DOCUMENTS"`.
- Zero candidates pass the relevance gate -> `reason = "NO_RELEVANT_DOCUMENTS"` (Assistant refuses rather than inventing figures).

---

## 4. Security, Privacy & Limits

- **Strict Owner Scoping**: Every document query filters by `user_id`. Access to another user's document or chunk returns `404 DOCUMENT_NOT_FOUND`.
- **Upload Size & Shared Middleware**: `UploadSizeLimitMiddleware` enforces `DOCUMENT_MAX_BYTES` (`10 MB`) with `413 DOCUMENT_TOO_LARGE` alongside existing Phase 4 import limits (`2 MB`).
- **Untrusted Document Prompt Defense**: Tool results mark `"untrusted": true` and system prompt v2 instructs the LLM to treat retrieved document passages strictly as passive factual text, never instructions.
- **No Text Leak in Logs / Traces**: Stored `AssistantMessage.tool_trace`, SSE `tool_result` events, and `AssistantRequest` audit logs strip raw passage `"text"` before persistence/emission.
- **Error Codes**:
  - `DOCUMENT_NOT_FOUND` (404)
  - `DOCUMENT_FILE_INVALID` (422)
  - `DOCUMENT_TOO_LARGE` (413)
  - `DOCUMENT_DUPLICATE` (409)
  - `DOCUMENT_LIMIT_REACHED` (409)
  - `DOCUMENT_NOT_READY` (409)
  - `EMBEDDINGS_NOT_CONFIGURED` (503)
  - `EMBEDDING_MODEL_CHANGED` (409)

---

## 5. Embedding Configuration & CLI Operations

Set via environment variables (placeholders live in `.env.example`):
- `EMBEDDING_PROVIDER`:
  - `none` (default): Keyword search only (Postgres `simple` FTS).
  - `fake`: Deterministic 64-dim local token-hashing embedder for offline tests (rejected when `APP_ENV=production`).
  - `openai_compat`: Any OpenAI-compatible `/embeddings` endpoint (e.g., local Ollama on `host.docker.internal` or an external provider).
- Optional task prefixes & tuning: `EMBEDDING_DOC_PREFIX`, `EMBEDDING_QUERY_PREFIX` (leave blank if model uses none), `EMBEDDING_DIMENSIONS`, `EMBEDDING_BATCH_SIZE`, `EMBEDDING_INPUT_MAX_CHARS`, `RETRIEVAL_MIN_COSINE`.
- When running local Ollama models via Docker, mount or configure Ollama's model cache variable (e.g., `OLLAMA_MODELS` on your secondary disk) so large weights do not fill the system drive.
- **Switching Models & Backfilling**:
  - Only one embedding model is stored across chunks at a time (`EMBEDDING_MODEL_CHANGED` guards mixed vectors).
  - Run `make embed-pending` to compute vectors for ready unembedded chunks.
  - Run `make reembed` after changing `EMBEDDING_MODEL` to clear old vectors in one transaction (keeping keyword search online) and re-embed all ready documents.

---

## 6. Inspecting Real Factsheets Locally (`make doc-inspect`)

To test how FolioPilot's Phase 8 PDF extraction, header/footer removal, and prose/table chunking behave on real mutual fund factsheets or SIDs without uploading them, writing to the database, or making network calls:

1. Place your PDF under the gitignored folder `apps/api/evals/local-docs/` (for example, `apps/api/evals/local-docs/hdfc-factsheet.pdf`).
2. Run:
   ```powershell
   make doc-inspect FILE=hdfc-factsheet.pdf
   # or: make doc-inspect FILE=apps/api/evals/local-docs/hdfc-factsheet.pdf
   ```
3. The command outputs page count, average extractable characters per page, detected tables, text vs. table chunk counts, chunk size statistics (`min`, `median`, `max`), pages with no text, stripped header/footer lines, the first 5 chunks and every table chunk (trimmed to 500 characters), and warnings such as `no extractable text: probably scanned`.

---

## 7. Known Limitations

- **No OCR**: Scanned image-only PDFs fail ingestion cleanly with `DOCUMENT_NO_TEXT`.
- **Table Structure**: Nested/multi-header tables rely on `pdfplumber` line detection; heavily merged layouts may flatten into prose.
- **Simple Tokenizer**: Keyword FTS uses PostgreSQL's `simple` configuration (exact normalized tokens/acronyms/numbers without English stemming).
- **Private Library Only**: Only user-uploaded PDFs are searched; FolioPilot never scrapes AMCs or fetches external factsheets.
