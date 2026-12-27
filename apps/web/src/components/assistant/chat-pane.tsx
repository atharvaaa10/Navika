"use client";

import React, { useEffect, useRef, useState } from "react";
import { LocalTime } from "@/components/ui/local-time";
import { Button } from "@/components/ui/button";
import { AssistantMessage } from "@/lib/schemas/contract";
import { CitationsList } from "@/components/assistant/citations-list";

const ASSISTANT_MAX_CHARS = 2000;
const ASSISTANT_DISCLAIMER =
  "Navika Assistant provides educational and analytical information only.";

function formatToolLabel(name: string): string {
  switch (name) {
    case "search_documents":
      return "Searched uploaded documents";
    case "list_documents":
      return "Listed uploaded documents";
    default:
      return name;
  }
}

function formatStreamingToolLabel(name: string): string {
  switch (name) {
    case "search_documents":
      return "Searching uploaded documents";
    case "list_documents":
      return "Listing uploaded documents";
    default:
      return `Running tool ${name}`;
  }
}

interface ChatPaneProps {
  conversationId: string | null;
  messages: AssistantMessage[];
  isStreaming: boolean;
  streamingText: string;
  streamingTool: { name: string; args: Record<string, unknown> } | null;
  onSendMessage: (content: string) => Promise<void>;
  onStopStreaming: () => void;
  loading?: boolean;
  onNewChat?: () => void;
}

export function ChatPane({
  conversationId,
  messages,
  isStreaming,
  streamingText,
  streamingTool,
  onSendMessage,
  onStopStreaming,
  loading = false,
  onNewChat,
}: ChatPaneProps) {
  const [input, setInput] = useState("");
  const [expandedTools, setExpandedTools] = useState<Record<string, boolean>>({});
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const container = scrollRef.current;
    if (container) container.scrollTop = container.scrollHeight;
  }, [messages, streamingText, streamingTool]);

  const toggleTool = (toolKey: string) => {
    setExpandedTools((prev) => ({ ...prev, [toolKey]: !prev[toolKey] }));
  };

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = input.trim();
    if (!trimmed || isStreaming || loading || trimmed.length > ASSISTANT_MAX_CHARS) {
      return;
    }
    setInput("");
    await onSendMessage(trimmed);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      handleSubmit(e);
    }
  };

  if (!conversationId) {
    return (
      <div className="flex h-full flex-col items-center justify-center p-8 text-center text-muted-foreground">
        <div className="max-w-md space-y-2">
          <h3 className="font-display text-3xl font-medium text-foreground">Welcome to Navika Assistant</h3>
          <p className="text-sm">
            Ask about your holdings, portfolio returns, goals, or uploaded factsheets.
          </p>
          {onNewChat && <Button type="button" onClick={onNewChat} disabled={loading} className="mt-3">Start a conversation</Button>}
        </div>
      </div>
    );
  }

  const charsLeft = ASSISTANT_MAX_CHARS - input.length;

  return (
    <div className="flex h-full min-h-0 flex-col bg-card">
      {/* Scrollable messages container */}
      <div ref={scrollRef} className="min-h-0 flex-1 space-y-4 overflow-y-auto overscroll-contain p-4">
        {messages.length === 0 && !loading && !isStreaming && (
          <div className="space-y-3 p-2 text-sm text-muted-foreground">
            <p>Try asking about your own portfolio or an uploaded document.</p>
            <div className="flex flex-wrap gap-2">
              {["What is my portfolio worth?", "What is driving my allocation?", "What does my factsheet say about exit load?"].map((prompt) => (
                <Button key={prompt} type="button" variant="outline" size="sm" onClick={() => setInput(prompt)} className="h-auto min-h-8 whitespace-normal py-1 text-left">{prompt}</Button>
              ))}
            </div>
          </div>
        )}
        {messages.map((msg, idx) => {
          const isUser = msg.role === "user";
          return (
            <div
              key={msg.id || idx}
              className={`flex flex-col ${isUser ? "items-end" : "items-start"}`}
            >
              <div
                className={`max-w-[90%] break-words rounded-lg px-4 py-2.5 text-sm ${
                  isUser
                    ? "bg-secondary text-foreground"
                    : "bg-muted border border-border text-foreground"
                }`}
              >
                {/* STRICT REQUIREMENT: Plain-text rendering preserving whitespace, NO innerHTML */}
                <div className="whitespace-pre-wrap font-sans">{msg.content}</div>

                {/* Tool trace badges for assistant messages */}
                {!isUser && msg.tool_trace && msg.tool_trace.length > 0 && (
                  <div className="mt-2.5 pt-2 border-t border-border/50 space-y-1.5">
                    <div className="text-[11px] font-medium text-muted-foreground">
                      Tools invoked:
                    </div>
                    {msg.tool_trace.map((t, tIdx) => {
                      const tKey = `${msg.id}-t-${tIdx}`;
                      const isExpanded = !!expandedTools[tKey];
                      return (
                        <div
                          key={tKey}
                          className="rounded border border-border/80 bg-background/50 text-[11px] overflow-hidden"
                        >
                          <button
                            type="button"
                            onClick={() => toggleTool(tKey)}
                            className="flex w-full items-center justify-between px-2 py-1 text-left hover:bg-accent/50"
                          >
                            <span className="font-mono font-medium text-primary">
                              🛠️ {formatToolLabel(String(t.name || "tool"))}
                            </span>
                            <span className="text-[10px] text-muted-foreground">
                              {Number(t.duration_ms || 0)}ms {isExpanded ? "▲" : "▼"}
                            </span>
                          </button>
                          {isExpanded && (
                            <div className="border-t border-border/50 p-2 bg-muted/40 font-mono text-[10px] space-y-1 overflow-x-auto">
                              <div>
                                <span className="font-semibold text-muted-foreground">Input: </span>
                                <span>{JSON.stringify(t.args)}</span>
                              </div>
                              <div>
                                <span className="font-semibold text-muted-foreground">Output: </span>
                                <span>{JSON.stringify(t.output)}</span>
                              </div>
                            </div>
                          )}
                        </div>
                      );
                    })}
                  </div>
                )}

                {/* Citations & citation issues */}
                {!isUser && (
                  <CitationsList
                    citations={msg.citations}
                    citationIssues={msg.citation_issues}
                  />
                )}

                {/* Advisory grounding check warning banner */}
                {!isUser && msg.ungrounded_numbers && msg.ungrounded_numbers.length > 0 && (
                  <div className="mt-2 rounded bg-amber-500/10 border border-amber-500/30 p-1.5 text-[10px] text-amber-700 dark:text-amber-400">
                    ⚠️ Advisory: The following numbers were not found directly in tool results:{" "}
                    <span className="font-mono">
                      {msg.ungrounded_numbers.map((u) => String(u.raw || u.value)).join(", ")}
                    </span>
                  </div>
                )}
              </div>
              <span className="mt-1 px-1 text-[10px] text-muted-foreground">
                {isUser ? "You" : "Assistant"} • <LocalTime timestamp={msg.created_at} formatOptions={{ hour: "2-digit", minute: "2-digit" }} />
              </span>
            </div>
          );
        })}

        {/* Live streaming bubble */}
        {isStreaming && (
          <div className="flex flex-col items-start space-y-1">
            <div className="max-w-[85%] rounded-lg bg-muted border border-border px-4 py-2.5 shadow-sm text-sm text-foreground">
              {streamingTool && (
                <div className="mb-2 flex items-center space-x-2 rounded bg-accent/60 px-2 py-1 text-xs font-mono text-primary animate-pulse">
                  <span>⚙️ {formatStreamingToolLabel(streamingTool.name)}...</span>
                </div>
              )}
              {streamingText ? (
                <div className="whitespace-pre-wrap font-sans">{streamingText}</div>
              ) : (
                <div className="flex items-center space-x-1.5 text-xs text-muted-foreground">
                  <span className="h-1.5 w-1.5 rounded-full bg-primary animate-bounce" />
                  <span className="h-1.5 w-1.5 rounded-full bg-primary animate-bounce [animation-delay:0.2s]" />
                  <span className="h-1.5 w-1.5 rounded-full bg-primary animate-bounce [animation-delay:0.4s]" />
                  <span className="ml-1">Thinking...</span>
                </div>
              )}
            </div>
            <span className="px-1 text-[10px] text-muted-foreground">Assistant • typing...</span>
          </div>
        )}

      </div>

      {/* Persistent Disclaimer */}
      <div className="border-t bg-muted/30 px-4 py-1.5 text-center text-[10px] text-muted-foreground">
        {ASSISTANT_DISCLAIMER}
      </div>

      {/* Input box */}
      <div className="border-t p-3 bg-background">
        <form onSubmit={handleSubmit} className="space-y-2">
          <div className="relative">
            <textarea
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={handleKeyDown}
              disabled={isStreaming || loading}
              aria-label="Message Navika Assistant"
              placeholder="Ask about your holdings, XIRR, goals, or factsheets?"
              rows={2}
              maxLength={ASSISTANT_MAX_CHARS}
              className="w-full resize-none rounded-md border border-input bg-background px-3 py-2 text-sm ring-offset-background placeholder:text-muted-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50"
            />
          </div>

          <div className="flex items-center justify-between">
            <div
              className={`text-[11px] ${
                charsLeft < 100 ? "text-amber-500 font-medium" : "text-muted-foreground"
              }`}
            >
              {input.length}/{ASSISTANT_MAX_CHARS}
            </div>

            <div className="flex items-center space-x-2">
              {isStreaming ? (
                <Button
                  type="button"
                  variant="destructive"
                  size="sm"
                  onClick={onStopStreaming}
                  className="h-8 text-xs font-medium"
                >
                  ■ Stop
                </Button>
              ) : (
                <Button
                  type="submit"
                  size="sm"
                  disabled={!input.trim() || isStreaming || loading || input.length > ASSISTANT_MAX_CHARS}
                  className="h-8 text-xs font-medium"
                >
                  Send
                </Button>
              )}
            </div>
          </div>
        </form>
      </div>
    </div>
  );
}
