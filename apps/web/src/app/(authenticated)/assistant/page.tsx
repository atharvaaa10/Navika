"use client";

import { useEffect, useRef, useState } from "react";
import { ChatPane } from "@/components/assistant/chat-pane";
import { ConversationList } from "@/components/assistant/conversation-list";
import { UsageCard } from "@/components/assistant/usage-card";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  createConversation,
  deleteAllConversations,
  deleteConversation,
  generateTempId,
  getAssistantStatus,
  getConversation,
  getNowIso,
  listConversations,
  streamMessage,
} from "@/lib/assistant-api";
import {
  AssistantMessage,
  AssistantStatusResponse,
  CitationIssue,
  CitationItem,
  ConversationSummary,
  SSEResult,
} from "@/lib/schemas/contract";

export default function AssistantPage() {
  const [status, setStatus] = useState<AssistantStatusResponse | null>(null);
  const [loadingStatus, setLoadingStatus] = useState(true);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<AssistantMessage[]>([]);
  const [loadingMessages, setLoadingMessages] = useState(false);

  // Streaming state
  const [isStreaming, setIsStreaming] = useState(false);
  const [streamingText, setStreamingText] = useState("");
  const [streamingTool, setStreamingTool] = useState<{
    name: string;
    args: Record<string, unknown>;
  } | null>(null);
  const [usageRefreshKey, setUsageRefreshKey] = useState(0);

  const abortControllerRef = useRef<AbortController | null>(null);

  // Load status and conversations on mount
  useEffect(() => {
    let mounted = true;
    getAssistantStatus()
      .then((stat) => {
        if (!mounted) return;
        setStatus(stat);
        setLoadingStatus(false);
        if (stat.configured) {
          listConversations().then((res) => {
            if (!mounted) return;
            setConversations(res.items);
            if (res.items.length > 0 && res.items[0]) {
              setActiveId(res.items[0].id);
            }
          });
        }
      })
      .catch(() => {
        if (mounted) setLoadingStatus(false);
      });

    return () => {
      mounted = false;
      if (abortControllerRef.current) {
        abortControllerRef.current.abort();
      }
    };
  }, []);

  // Load messages when activeId changes
  useEffect(() => {
    if (!activeId) {
      setMessages([]);
      return;
    }
    let mounted = true;
    setLoadingMessages(true);
    getConversation(activeId)
      .then((detail) => {
        if (!mounted) return;
        setMessages(detail.messages || []);
        setLoadingMessages(false);
      })
      .catch(() => {
        if (mounted) setLoadingMessages(false);
      });

    return () => {
      mounted = false;
    };
  }, [activeId]);

  const handleSelectConversation = (id: string) => {
    if (isStreaming && abortControllerRef.current) {
      abortControllerRef.current.abort();
      setIsStreaming(false);
    }
    setActiveId(id);
    setStreamingText("");
    setStreamingTool(null);
  };

  const handleNewConversation = async () => {
    try {
      const conv = await createConversation();
      setConversations((prev) => [conv, ...prev]);
      setActiveId(conv.id);
      setMessages([]);
      setStreamingText("");
      setStreamingTool(null);
    } catch (e) {
      console.error("Failed to create conversation:", e);
    }
  };

  const handleDeleteConversation = async (id: string) => {
    try {
      await deleteConversation(id);
      const remaining = conversations.filter((c) => c.id !== id);
      setConversations(remaining);
      if (activeId === id) {
        setActiveId(remaining.length > 0 && remaining[0] ? remaining[0].id : null);
      }
    } catch (e) {
      console.error("Failed to delete conversation:", e);
    }
  };

  const handleClearAll = async () => {
    try {
      await deleteAllConversations();
      setConversations([]);
      setActiveId(null);
      setMessages([]);
    } catch (e) {
      console.error("Failed to delete all conversations:", e);
    }
  };

  const handleSendMessage = async (content: string) => {
    if (!activeId || isStreaming) return;

    // Optimistic user message
    const tempUserMsg: AssistantMessage = {
      id: generateTempId("temp") as any,
      conversation_id: activeId as any,
      role: "user",
      content,
      status: "complete",
      tool_trace: [],
      ungrounded_numbers: [],
      citations: [],
      citation_issues: [],
      created_at: getNowIso(),
    };
    setMessages((prev) => [...prev, tempUserMsg]);
    setIsStreaming(true);
    setStreamingText("");
    setStreamingTool(null);

    const controller = new AbortController();
    abortControllerRef.current = controller;

    let accumulatedText = "";
    let capturedToolTraces: Record<string, unknown>[] = [];
    let assistantMsgId: string | null = null;
    let ungroundedNums: Record<string, unknown>[] = [];
    let capturedCitations: CitationItem[] = [];
    let capturedCitationIssues: CitationIssue[] = [];

    try {
      await streamMessage(
        activeId,
        content,
        (event: SSEResult) => {
          if (event.event === "message_start") {
            assistantMsgId = event.data.message_id;
          } else if (event.event === "text_delta") {
            accumulatedText += event.data.text;
            setStreamingText(accumulatedText);
          } else if (event.event === "tool_start") {
            setStreamingTool({
              name: event.data.tool_name,
              args: event.data.args,
            });
          } else if (event.event === "tool_result") {
            setStreamingTool(null);
            capturedToolTraces.push({
              id: event.data.tool_call_id,
              name: event.data.tool_name,
              output: event.data.output,
              duration_ms: event.data.duration_ms,
            });
          } else if (event.event === "message_complete") {
            ungroundedNums = event.data.ungrounded_numbers;
            capturedCitations = event.data.citations ?? [];
            capturedCitationIssues = event.data.citation_issues ?? [];
            if (event.data.usage) {
              setStatus((prev) =>
                prev
                  ? {
                      ...prev,
                      daily_used_tokens:
                        prev.daily_used_tokens +
                        (event.data.usage.input_tokens + event.data.usage.output_tokens),
                      daily_remaining_tokens: Math.max(
                        0,
                        prev.daily_remaining_tokens -
                          (event.data.usage.input_tokens + event.data.usage.output_tokens),
                      ),
                    }
                  : null,
              );
            }
          } else if (event.event === "error") {
            console.error("Stream error event:", event.data);
          }
        },
        controller.signal,
      );

      // Successfully finished streaming
      if (assistantMsgId || accumulatedText) {
        const finalAsstMsg: AssistantMessage = {
          id: (assistantMsgId || generateTempId("asst")) as any,
          conversation_id: activeId as any,
          role: "assistant",
          content: accumulatedText,
          status: "complete",
          tool_trace: capturedToolTraces,
          ungrounded_numbers: ungroundedNums,
          citations: capturedCitations,
          citation_issues: capturedCitationIssues,
          created_at: getNowIso(),
        };
        setMessages((prev) => [...prev, finalAsstMsg]);
      }
    } catch (err: any) {
      if (err.name !== "AbortError") {
        console.error("Assistant chat error:", err);
        const errorMsg: AssistantMessage = {
          id: generateTempId("err") as any,
          conversation_id: activeId as any,
          role: "assistant",
          content: `Error: ${err.message || "Failed to communicate with AI Assistant."}`,
          status: "error",
          tool_trace: [],
          ungrounded_numbers: [],
          citations: [],
          citation_issues: [],
          created_at: getNowIso(),
        };
        setMessages((prev) => [...prev, errorMsg]);
      }
    } finally {
      setIsStreaming(false);
      setStreamingText("");
      setStreamingTool(null);
      abortControllerRef.current = null;
      setUsageRefreshKey((k) => k + 1);
    }
  };

  const handleStopStreaming = () => {
    if (abortControllerRef.current) {
      abortControllerRef.current.abort();
      setIsStreaming(false);
      setStreamingText("");
      setStreamingTool(null);
    }
  };

  if (loadingStatus) {
    return (
      <div className="flex h-[calc(100vh-3.5rem)] items-center justify-center">
        <div className="text-sm text-muted-foreground animate-pulse">
          Loading Assistant service...
        </div>
      </div>
    );
  }

  if (!status?.configured) {
    return (
      <div className="container mx-auto max-w-2xl px-4 py-16">
        <Card className="border-border">
          <CardHeader>
            <CardTitle>AI Assistant Not Configured</CardTitle>
            <CardDescription>
              The FolioPilot AI Assistant is currently disabled or has no LLM provider configured.
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4 text-sm text-muted-foreground">
            <p>
              To enable the AI Assistant, configure an LLM provider such as{" "}
              <code className="rounded bg-muted px-1 py-0.5 font-mono text-xs text-foreground">
                fake
              </code>{" "}
              (for testing and local dev) or{" "}
              <code className="rounded bg-muted px-1 py-0.5 font-mono text-xs text-foreground">
                openai_compat
              </code>{" "}
              in your environment configuration.
            </p>
          </CardContent>
        </Card>
      </div>
    );
  }

  return (
    <div className="flex h-[calc(100vh-3.5rem)] w-full overflow-hidden">
      {/* Sidebar: Conversation history */}
      <div className="w-64 flex-shrink-0">
        <ConversationList
          conversations={conversations}
          activeId={activeId}
          onSelect={handleSelectConversation}
          onNew={handleNewConversation}
          onDelete={handleDeleteConversation}
          onClearAll={handleClearAll}
          loading={loadingMessages}
        />
      </div>

      {/* Main chat center pane */}
      <div className="flex-1 flex flex-col min-w-0">
        <ChatPane
          conversationId={activeId}
          messages={messages}
          isStreaming={isStreaming}
          streamingText={streamingText}
          streamingTool={streamingTool}
          onSendMessage={handleSendMessage}
          onStopStreaming={handleStopStreaming}
          loading={loadingMessages}
        />
      </div>

      {/* Right panel: Usage and Token Budget */}
      <div className="w-72 flex-shrink-0 border-l p-3 bg-muted/10 hidden lg:block overflow-y-auto">
        <UsageCard
          dailyUsedTokens={status.daily_used_tokens}
          dailyBudgetTokens={status.daily_budget_tokens}
          refreshTrigger={usageRefreshKey}
        />
      </div>
    </div>
  );
}
