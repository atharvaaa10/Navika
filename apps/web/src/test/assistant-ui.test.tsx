import * as React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ChatPane } from "@/components/assistant/chat-pane";
import { ConversationList } from "@/components/assistant/conversation-list";
import { AssistantWorkspace } from "@/components/assistant/assistant-workspace";
import { AssistantMessage, ConversationSummary } from "@/lib/schemas/contract";

vi.mock("@/lib/assistant-api", () => ({
  getAssistantStatus: vi.fn().mockResolvedValue({
    configured: true,
    provider: "fake",
    daily_used_tokens: 60,
    daily_budget_tokens: 200000,
    daily_remaining_tokens: 199940,
  }),
  listConversations: vi.fn().mockResolvedValue({ items: [] }),
}));

describe("Assistant UI Components", () => {
  it("renders empty state in ChatPane when no conversation is selected", () => {
    render(
      <ChatPane
        conversationId={null}
        messages={[]}
        isStreaming={false}
        streamingText=""
        streamingTool={null}
        onSendMessage={async () => {}}
        onStopStreaming={() => {}}
      />,
    );
    expect(screen.getByText(/Welcome to Navika Assistant/i)).toBeInTheDocument();
  });

  it("renders messages, tool trace badge, and disclaimer in ChatPane", () => {
    const mockMessages: AssistantMessage[] = [
      {
        id: "11111111-1111-1111-1111-111111111111" as any,
        conversation_id: "22222222-2222-2222-2222-222222222222" as any,
        role: "user",
        content: "What is my portfolio worth?",
        status: "complete",
        tool_trace: [],
        ungrounded_numbers: [],
        citations: [],
        citation_issues: [],
        created_at: "2026-11-24T10:00:00Z",
      },
      {
        id: "33333333-3333-3333-3333-333333333333" as any,
        conversation_id: "22222222-2222-2222-2222-222222222222" as any,
        role: "assistant",
        content: "Your portfolio is worth ₹1,25,000.00.",
        status: "complete",
        tool_trace: [
          {
            name: "get_valuation",
            duration_ms: 120,
            args: { portfolio_id: "all" },
            output: { total_value: "125000.00" },
          },
        ],
        ungrounded_numbers: [],
        citations: [],
        citation_issues: [],
        created_at: "2026-11-24T10:00:05Z",
      },
    ];

    render(
      <ChatPane
        conversationId="22222222-2222-2222-2222-222222222222"
        messages={mockMessages}
        isStreaming={false}
        streamingText=""
        streamingTool={null}
        onSendMessage={async () => {}}
        onStopStreaming={() => {}}
      />,
    );

    // Verify messages text
    expect(screen.getByText("What is my portfolio worth?")).toBeInTheDocument();
    expect(screen.getByText("Your portfolio is worth ₹1,25,000.00.")).toBeInTheDocument();

    // Verify tool chip
    expect(screen.getByText(/get_valuation/i)).toBeInTheDocument();
    expect(screen.getByText(/120ms/i)).toBeInTheDocument();

    // Verify educational disclaimer
    expect(
      screen.getByText(/Navika Assistant provides educational and analytical information only/i),
    ).toBeInTheDocument();
  });

  it("renders ConversationList with items and trigger callbacks", () => {
    const mockConversations: ConversationSummary[] = [
      {
        id: "conv-1" as any,
        title: "Retirement Goal",
        message_count: 4,
        created_at: "2026-11-24T10:00:00Z",
      },
    ];

    const onSelect = vi.fn();
    const onNew = vi.fn();
    const onDelete = vi.fn();
    const onClearAll = vi.fn();

    render(
      <ConversationList
        conversations={mockConversations}
        activeId="conv-1"
        onSelect={onSelect}
        onNew={onNew}
        onDelete={onDelete}
        onClearAll={onClearAll}
      />,
    );

    expect(screen.getByText("Retirement Goal")).toBeInTheDocument();
    expect(screen.getByText("4 msgs")).toBeInTheDocument();

    fireEvent.click(screen.getByText("+ New Chat"));
    expect(onNew).toHaveBeenCalled();

    fireEvent.click(screen.getByText("Retirement Goal"));
    expect(onSelect).toHaveBeenCalledWith("conv-1");
  });

  it("opens the full assistant without the usage and budget panel", async () => {
    render(<AssistantWorkspace compact={false} />);

    expect(
      await screen.findByRole("button", { name: "Start a conversation" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("Assistant Usage & Budget")).not.toBeInTheDocument();
    expect(screen.queryByText("Today's Token Budget")).not.toBeInTheDocument();
  });

  it("renders search_documents readable tool chip, Sources list, snippet dialog, and citation issues", () => {
    const mockMessages: AssistantMessage[] = [
      {
        id: "44444444-4444-4444-4444-444444444444" as any,
        conversation_id: "22222222-2222-2222-2222-222222222222" as any,
        role: "assistant",
        content: "The exit load is 1% within 12 months [1], unrelated [9].",
        status: "complete",
        tool_trace: [
          {
            name: "search_documents",
            duration_ms: 42,
            args: { query: "exit load" },
            output: { reason: null, passage_count: 1 },
          },
        ],
        ungrounded_numbers: [],
        citations: [
          {
            n: 1,
            document_id: null,
            title: "Deleted Growth Factsheet",
            page: 2,
            section: "Exit Load",
            chunk_id: "55555555-5555-5555-5555-555555555555" as any,
            snippet: "Exit load: 1% if redeemed within 12 months from allotment.",
            as_of_date: "2026-10-31",
          },
        ],
        citation_issues: [
          {
            code: "INVALID_MARKER",
            marker: 9,
            message: "Citation marker [9] does not match any retrieved passage.",
          },
        ],
        created_at: "2026-11-28T10:00:05Z",
      },
    ];

    render(
      <ChatPane
        conversationId="22222222-2222-2222-2222-222222222222"
        messages={mockMessages}
        isStreaming={false}
        streamingText=""
        streamingTool={null}
        onSendMessage={async () => {}}
        onStopStreaming={() => {}}
      />,
    );

    expect(screen.getByText(/Searched uploaded documents/i)).toBeInTheDocument();
    expect(screen.getByTestId("assistant-citations")).toHaveTextContent(
      /Deleted Growth Factsheet/i
    );
    expect(screen.getByTestId("assistant-citation-issues")).toHaveTextContent(
      /a source reference could not be matched/i
    );

    // Clicking citation opens dialog with stored snippet even when document_id is null
    fireEvent.click(screen.getByText(/Deleted Growth Factsheet/i));
    expect(
      screen.getByText(/Exit load: 1% if redeemed within 12 months from allotment\./i)
    ).toBeInTheDocument();
    expect(screen.queryByText(/View in Documents/i)).toBeNull();
  });
});
