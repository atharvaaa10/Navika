# FolioPilot Phase 7: AI Assistant Architecture

The FolioPilot AI Assistant provides contextual, conversational assistance for Indian mutual fund investors. It allows investors to query their portfolios, inspect valuations and XIRR, analyze asset allocation drift, check 4-factor risk scores, and track or configure financial goals through natural language.

---

## 1. Core Principles & Safety Invariants

1. **Read-Only Engine Access**:
   - The assistant has **zero write tools**. It cannot create transactions, modify targets, alter goals, or execute trades.
   - All tools are strictly marked `read_only = True`. A test suite enforces that no tool in the registry can have `read_only = False`.
2. **User Context Isolation**:
   - The LLM never sees or provides a `user_id`. The authenticated `user_id` is supplied directly from the HTTP JWT security context (`ToolContext.user_id`).
   - Cross-user data access is architecturally impossible.
3. **Privacy Boundary**:
   - Transaction `notes` are strictly scrubbed and excluded from tool return payloads to prevent accidental leakage of sensitive investor notes into prompt context.
4. **Provider Neutrality**:
   - The system is completely decoupled from any single proprietary SDK. It defines an abstract `LLMClient` protocol in `apps/api/app/ai/llm.py`.
   - The primary network implementation is `OpenAICompatClient` (`apps/api/app/ai/openai_compat.py`), which communicates over standard HTTP/SSE using `httpx`.
   - It supports local inference engines (such as Ollama or vLLM) with zero code changes, as well as test execution via the deterministic `FakeClient`.
5. **Deterministic Calculation vs. Explanation**:
   - The LLM does not perform math. All numerical metrics (gains, XIRR, risk scores, rebalancing recommendations, goal compounding) are calculated by the pure engines developed in Phases 0–6.
   - The LLM's sole responsibility is formatting, explaining, and synthesizing engine outputs.
6. **Numeric Grounding Guardrail**:
   - System outputs are scanned post-generation by `find_ungrounded_numbers` (`apps/api/app/ai/grounding.py`).
   - Any financial number (currency, percentage, lakh/crore) present in the assistant response that does not appear in the tool execution results or user message triggers an advisory warning chip in the UI.
7. **Plain-Text Frontend Presentation**:
   - Assistant responses are rendered strictly as plain text preserving whitespace (`whitespace-pre-wrap`).
   - Absolutely no `dangerouslySetInnerHTML`, markdown raw HTML rendering, or unescaped injection vectors exist.
8. **Permanent Educational Disclaimer**:
   - A persistent regulatory disclaimer is displayed in the chat interface and included in responses:
     *"FolioPilot Assistant provides educational and analytical summaries based on your recorded mutual fund data. It is not a SEBI-registered investment advisor and does not provide financial or investment advice."*

---

## 2. System Architecture

```
                    +-----------------------------+
                    |    Next.js Web Frontend     |
                    |   (/assistant, GoalDialog)   |
                    +--------------+--------------+
                                   | HTTP / SSE Stream
                                   v
                    +-----------------------------+
                    | FastAPI HTTP Layer          |
                    | (apps/api/app/api/v1/       |
                    |  assistant.py)              |
                    +--------------+--------------+
                                   |
                     +-------------+-------------+
                     | AssistantService          |
                     | - Rate limits (10/min)    |
                     | - Daily token budget      |
                     | - Conversation management |
                     +-------------+-------------+
                                   |
                     +-------------+-------------+
                     | Assistant Loop            |
                     | (assistant_loop.py)       |
                     +------+---------------+----+
                            |               |
             Tool Calls (1..6)       Streaming Events (SSE)
                            v               v
            +-------------------+   +--------------------+
            | Tool Registry     |   | Response Formatter |
            | (14 Read-Only)    |   | - Tokens / Heartbeat
            +---------+---------+   | - Grounding Check  |
                      |             +--------------------+
                      v
            +-------------------+
            | Pure Services     |
            | - Valuation/XIRR  |
            | - Rebalance       |
            | - Risk Score      |
            | - Goals & SIPs    |
            | - Funds & Search  |
            +-------------------+
```

---

## 3. Read-Only Tool Catalog

The assistant has access to 14 discrete, read-only tools registered in `apps/api/app/ai/tools/`:

| Tool Name | Engine / Service Delegate | Description & Parameters |
|---|---|---|
| `list_portfolios` | `PortfolioRepository` | Lists all active portfolios belonging to the authenticated user. |
| `get_portfolio_detail` | `PortfolioRepository` | Retrieves portfolio metadata and target asset allocation percentages (`portfolio_id`). |
| `get_portfolio_holdings` | `TransactionsRepository` | Returns open positions, units, and average cost basis (`portfolio_id`). |
| `get_portfolio_valuation` | `ValuationService` | Computes current value, total cost, realized/unrealized gains, and XIRR (`portfolio_id`). |
| `get_overall_valuation` | `ValuationService` | Computes aggregated valuation and net worth across all user portfolios. |
| `get_rebalance_plan` | `RebalanceService` | Computes asset-class drift and buy/sell recommendations against target allocations (`portfolio_id`). |
| `get_portfolio_risk` | `RiskService` | Evaluates 4-factor risk score (equity, small-cap, concentration, volatility) for a portfolio (`portfolio_id`). |
| `get_overall_risk` | `RiskService` | Returns net worth-weighted risk summary across all user portfolios. |
| `list_goals` | `GoalService` | Lists all financial goals configured by the user. |
| `get_goal_detail` | `GoalService` | Retrieves goal projections, target date, shortfall, required SIP, and tracking status (`goal_id`). |
| `list_sips` | `SipService` | Lists all active and paused SIP schedules in a portfolio (`portfolio_id`). |
| `list_transactions` | `TransactionsRepository` | Returns chronological ledger transactions without notes (`portfolio_id`, `limit`). |
| `search_funds` | `FundsRepository` | Searches mutual fund database by scheme name or code (`query`, `limit`). |
| `get_fund_detail` | `FundsRepository` | Retrieves mutual fund metadata, latest NAV, category, and historical values (`scheme_code`). |

---

## 4. Streaming Protocol (SSE)

Assistant streaming uses Server-Sent Events (`text/event-stream`) with `Cache-Control: no-store` and `X-Accel-Buffering: no`.

### Event Types:
- `heartbeat`: Emitted every 15 seconds during long engine processing to prevent proxy disconnects (`{"type": "heartbeat"}`).
- `token`: Text delta chunk from the LLM completion stream (`{"type": "token", "content": "..."}`).
- `tool_call`: Emitted when the LLM requests execution of a pure engine tool (`{"type": "tool_call", "tool": "get_portfolio_valuation", "arguments": {...}}`).
- `tool_result`: Emitted when the engine finishes calculation (`{"type": "tool_result", "tool": "get_portfolio_valuation", "success": true, "result": {...}}`).
- `warning`: Emitted if the post-generation grounding check detects unverified financial numbers (`{"type": "warning", "message": "...", "ungrounded_numbers": [...]}`).
- `done`: Emitted on stream completion with audit metadata (`{"type": "done", "message_id": "...", "prompt_tokens": 120, "completion_tokens": 85, "cost": "0.00010"}`).
- `error`: Emitted if an unhandled exception or quota exhaustion terminates the stream (`{"type": "error", "code": "...", "message": "..."}`).

---

## 5. Token Budgets, Rate Limits & Quotas

- **Message Rate Limit**: 10 messages per minute per user (`ASSISTANT_MESSAGES_PER_MIN = 10`).
- **Goal Parsing Rate Limit**: 5 requests per minute per user (`GOAL_PARSE_PER_MIN = 5`).
- **Daily Token Budget**: 200,000 total tokens per day per user (`ASSISTANT_DAILY_TOKEN_BUDGET = 200000`).
- **Max Tool Iterations**: 6 tool calls per conversational turn (`ASSISTANT_MAX_TOOL_ITERATIONS = 6`).
- **Tool Result Truncation**: Tool outputs exceeding 12,000 characters are safely truncated to protect prompt window limits (`TOOL_RESULT_MAX_CHARS = 12000`).
- **Max Input Characters**: 2,000 characters per user message (`ASSISTANT_MAX_MESSAGE_CHARS = 2000`).
- **Conversation Ceilings**: Maximum 100 conversations per user (`ASSISTANT_MAX_CONVERSATIONS_PER_USER = 100`), maximum 200 messages per conversation (`MAX_MESSAGES_PER_CONVERSATION = 200`).

---

## 6. Usage Tracking & Percentile Auditing

Every assistant turn and goal parse logs an audit record in the `assistant_requests` table:
- `user_id`, `conversation_id`, `message_id`
- `prompt_tokens`, `completion_tokens`, `total_tokens`
- `latency_ms` (end-to-end request latency)
- `estimated_cost` (calculated using `LLM_PRICE_INPUT_PER_MTOK` and `LLM_PRICE_OUTPUT_PER_MTOK`)
- `model`, `prompt_version` (pinned at `1`)
- `tools_called` (JSON array of tool names invoked)

Summary metrics at `GET /api/v1/assistant/usage` aggregate 30-day token consumption, total cost, and calculate p50 and p95 latency percentiles using PostgreSQL's continuous distribution function:
```sql
SELECT
    percentile_cont(0.50) WITHIN GROUP (ORDER BY latency_ms) AS p50_latency_ms,
    percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95_latency_ms
FROM assistant_requests
WHERE user_id = :user_id;
```

---

## 7. Natural-Language Goal Setup

The assistant supports zero-shot goal specification via `POST /api/v1/assistant/parse-goal`:
- Parses user descriptions (e.g. *"I want to accumulate 25 lakhs for buying an electric car in 5 years"*).
- Converts Indian currency idioms (`lakh`, `lac`, `crore`, `cr`, `k`) to exact `Decimal` amounts.
- Calculates target dates relative to the injected clock, clamping month boundaries accurately.
- Formats structured draft proposals (`name`, `target_amount`, `target_date`, `category`) that prefill the frontend goal creation dialog.

---

## 8. Local Inference & Offline Development

FolioPilot requires no proprietary third-party API accounts for local development or testing:

1. **Deterministic Testing**:
   - Set `LLM_PROVIDER=fake` in `.env`.
   - The scripted `FakeClient` deterministically responds to valuation queries, rebalancing questions, and goal parsing without network access.
2. **Local LLM with Ollama**:
   - Start Ollama locally: `ollama run llama3.1`
   - In `.env`:
     ```bash
     LLM_PROVIDER=openai
     LLM_BASE_URL=http://host.docker.internal:11434/v1
     LLM_API_KEY=ollama
     LLM_MODEL=llama3.1
     ```
   - Docker Compose includes `host.docker.internal:host-gateway` to allow seamless container-to-host networking.


---

## 9. Phase 8 Document RAG Integration & Citations

See [docs/rag.md](docs/rag.md) for the complete RAG architecture. Within the Assistant loop:
- `PROMPT_VERSION = 2` adds untrusted-data boundaries and mandatory `[n]` citation and refusal instructions.
- `search_documents` and `list_documents` tools are registered alongside the 14 Phase 7 tools (16 read-only tools total).
- Numeric grounding (`find_ungrounded_numbers`) includes retrieved `search_documents` passage texts so numbers cited accurately from uploaded factsheets do not trigger false warnings.
- Post-loop `parse_citations` extracts `[n]` markers, stores immutable snippets in `assistant_messages.citations`, flags `INVALID_MARKER` / `NO_CITATIONS` in `citation_issues`, and emits both in `message_complete`.
- `tool_trace` and SSE `tool_result` strip raw passage `"text"` before persistence or transmission.

---

## 10. Evaluation Harness & Threshold Calibration

See [docs/evals.md](docs/evals.md) for the Phase 9 evaluation architecture, deterministic CI gate (`make eval-ci`), scripted failure-catching self-test (`make eval-selftest`), and live evaluation controls. Retrieval cutoff thresholds (`RETRIEVAL_MIN_KEYWORD_OVERLAP` and `RETRIEVAL_MIN_COSINE`) are calibrated offline via `make eval-calibrate`.
