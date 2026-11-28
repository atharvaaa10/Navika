import { describe, expect, it } from "vitest";
import { parseSSEBlock } from "@/lib/assistant-api";

describe("Assistant SSE Block Parser", () => {
  it("ignores comments and empty lines (heartbeats)", () => {
    expect(parseSSEBlock(": heartbeat\n\n")).toBeNull();
    expect(parseSSEBlock(": ping\n\n")).toBeNull();
    expect(parseSSEBlock("   \n\n")).toBeNull();
  });

  it("parses message_start event", () => {
    const raw =
      'event: message_start\ndata: {"message_id":"11111111-1111-1111-1111-111111111111","role":"assistant"}\n\n';
    const result = parseSSEBlock(raw);
    expect(result).not.toBeNull();
    expect(result?.event).toBe("message_start");
    if (result?.event === "message_start") {
      expect(result.data.message_id).toBe("11111111-1111-1111-1111-111111111111");
      expect(result.data.role).toBe("assistant");
    }
  });

  it("parses text_delta event", () => {
    const raw = 'event: text_delta\ndata: {"text":"Your portfolio is worth ₹1,25,000.00."}\n\n';
    const result = parseSSEBlock(raw);
    expect(result).not.toBeNull();
    expect(result?.event).toBe("text_delta");
    if (result?.event === "text_delta") {
      expect(result.data.text).toBe("Your portfolio is worth ₹1,25,000.00.");
    }
  });

  it("parses tool_start event", () => {
    const raw =
      'event: tool_start\ndata: {"tool_call_id":"call_123","tool_name":"get_valuation","args":{"portfolio_id":"all"}}\n\n';
    const result = parseSSEBlock(raw);
    expect(result).not.toBeNull();
    expect(result?.event).toBe("tool_start");
    if (result?.event === "tool_start") {
      expect(result.data.tool_name).toBe("get_valuation");
      expect(result.data.args).toEqual({ portfolio_id: "all" });
    }
  });

  it("parses tool_result event", () => {
    const raw =
      'event: tool_result\ndata: {"tool_call_id":"call_123","tool_name":"get_valuation","output":{"total_value":"125000.00"},"duration_ms":120,"is_error":false}\n\n';
    const result = parseSSEBlock(raw);
    expect(result).not.toBeNull();
    expect(result?.event).toBe("tool_result");
    if (result?.event === "tool_result") {
      expect(result.data.duration_ms).toBe(120);
      expect(result.data.is_error).toBe(false);
    }
  });

  it("parses message_complete event", () => {
    const raw =
      'event: message_complete\ndata: {"message_id":"11111111-1111-1111-1111-111111111111","status":"complete","finish_reason":"stop","ungrounded_numbers":[],"citations":[{"n":1,"document_id":"22222222-2222-2222-2222-222222222222","title":"Growth Factsheet","page":1,"section":"Exit Load","chunk_id":"33333333-3333-3333-3333-333333333333","snippet":"Exit load: 1% if redeemed within 12 months.","as_of_date":"2026-10-31"}],"citation_issues":[{"code":"INVALID_MARKER","marker":9,"message":"Marker [9] has no matching retrieved source."}],"usage":{"input_tokens":120,"output_tokens":30,"latency_ms":450,"ttft_ms":110}}\n\n';
    const result = parseSSEBlock(raw);
    expect(result).not.toBeNull();
    expect(result?.event).toBe("message_complete");
    if (result?.event === "message_complete") {
      expect(result.data.status).toBe("complete");
      expect(result.data.usage.latency_ms).toBe(450);
      expect(result.data.citations).toHaveLength(1);
      expect(result.data.citations[0]?.n).toBe(1);
      expect(result.data.citations[0]?.snippet).toContain("12 months");
      expect(result.data.citation_issues).toHaveLength(1);
      expect(result.data.citation_issues[0]?.code).toBe("INVALID_MARKER");
    }
  });

  it("parses error event", () => {
    const raw =
      'event: error\ndata: {"code":"RATE_LIMIT_EXCEEDED","message":"Too many requests"}\n\n';
    const result = parseSSEBlock(raw);
    expect(result).not.toBeNull();
    expect(result?.event).toBe("error");
    if (result?.event === "error") {
      expect(result.data.code).toBe("RATE_LIMIT_EXCEEDED");
    }
  });
});
