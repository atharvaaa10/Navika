"use client";

import * as React from "react";
import { useEffect, useRef, useState } from "react";
import { History, Plus } from "lucide-react";
import { ChatPane } from "@/components/assistant/chat-pane";
import { ConversationList } from "@/components/assistant/conversation-list";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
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
import type {
  AssistantMessage,
  CitationIssue,
  CitationItem,
  ConversationSummary,
} from "@/lib/schemas/contract";

function errorText(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}

function makeMessage(
  conversationId: string,
  role: "user" | "assistant",
  content: string,
): AssistantMessage {
  return {
    id: generateTempId(role),
    conversation_id: conversationId,
    content,
    role,
    status: "complete",
    tool_trace: [],
    ungrounded_numbers: [],
    citations: [],
    citation_issues: [],
    created_at: getNowIso(),
  };
}

export function AssistantWorkspace({ compact }: { compact: boolean }) {
  const [configured, setConfigured] = useState(false);
  const [loading, setLoading] = useState(true);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [messages, setMessages] = useState<AssistantMessage[]>([]);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [mutating, setMutating] = useState(false);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [isStreaming, setIsStreaming] = useState(false);
  const [streamingText, setStreamingText] = useState("");
  const [streamingTool, setStreamingTool] = useState<{
    name: string;
    args: Record<string, unknown>;
  } | null>(null);
  const streamController = useRef<AbortController | null>(null);

  useEffect(() => {
    let ignore = false;
    async function initialize() {
      try {
        const nextStatus = await getAssistantStatus();
        if (ignore) return;
        if (nextStatus.configured) {
          const response = await listConversations();
          if (ignore) return;
          setConversations(response.items);
          setLoadingMessages(Boolean(response.items[0]));
          setActiveId(response.items[0]?.id ?? null);
        }
        setConfigured(nextStatus.configured);
      } catch (e) {
        if (!ignore) setError(errorText(e, "Could not open the assistant."));
      } finally {
        if (!ignore) setLoading(false);
      }
    }
    void initialize();
    return () => {
      ignore = true;
      streamController.current?.abort();
      streamController.current = null;
    };
  }, [retry]);

  useEffect(() => {
    if (!activeId) return;
    const conversationId = activeId;
    let ignore = false;
    getConversation(conversationId)
      .then(
        (detail) => {
          if (!ignore) setMessages(detail.messages);
        },
        (e) => {
          if (!ignore)
            setError(errorText(e, "Could not load this conversation."));
        },
      )
      .finally(() => {
        if (!ignore) setLoadingMessages(false);
      });
    return () => {
      ignore = true;
    };
  }, [activeId]);

  function stopStream() {
    streamController.current?.abort();
    streamController.current = null;
    setIsStreaming(false);
    setStreamingText("");
    setStreamingTool(null);
  }

  function selectConversation(id: string | null) {
    setHistoryOpen(false);
    if (id === activeId) return;
    if (isStreaming) stopStream();
    setMessages([]);
    setLoadingMessages(Boolean(id));
    setActiveId(id);
  }

  async function changeHistory(operation: () => Promise<void>) {
    setError("");
    setMutating(true);
    try {
      await operation();
    } catch (e) {
      setError(errorText(e, "Could not update the conversation list."));
    } finally {
      setMutating(false);
    }
  }

  function newChat() {
    void changeHistory(async () => {
      const created = await createConversation();
      setConversations((items) => [created, ...items]);
      selectConversation(created.id);
    });
  }

  async function send(content: string) {
    if (!activeId || streamController.current || loadingMessages) return;
    const id = activeId;
    setMessages((current) => [...current, makeMessage(id, "user", content)]);
    setError("");
    setIsStreaming(true);
    const controller = new AbortController();
    streamController.current = controller;
    let text = "";
    let replyId: string | undefined;
    let completed = false;
    let failure: string | undefined;
    let citations: CitationItem[] = [];
    let citationIssues: CitationIssue[] = [];
    let ungroundedNumbers: Record<string, unknown>[] = [];
    const toolTrace: Record<string, unknown>[] = [];

    try {
      await streamMessage(
        id,
        content,
        (event) => {
          if (streamController.current !== controller) return;
          switch (event.event) {
            case "message_start":
              replyId = event.data.message_id;
              break;
            case "text_delta":
              text += event.data.text;
              setStreamingText(text);
              break;
            case "tool_start":
              setStreamingTool({
                name: event.data.tool_name,
                args: event.data.args,
              });
              break;
            case "tool_result":
              setStreamingTool(null);
              toolTrace.push({
                id: event.data.tool_call_id,
                name: event.data.tool_name,
                output: event.data.output,
                duration_ms: event.data.duration_ms,
              });
              break;
            case "message_complete":
              completed = true;
              ungroundedNumbers = event.data.ungrounded_numbers;
              citations = event.data.citations ?? [];
              citationIssues = event.data.citation_issues ?? [];
              break;
            case "error":
              failure = event.data.message;
              break;
          }
        },
        controller.signal,
      );
      if (streamController.current !== controller) return;
      if (completed) {
        const reply = makeMessage(id, "assistant", text);
        setMessages((items) => [
          ...items,
          {
            ...reply,
            id: replyId ?? reply.id,
            tool_trace: toolTrace,
            ungrounded_numbers: ungroundedNumbers,
            citations,
            citation_issues: citationIssues,
          },
        ]);
      } else {
        setError(
          failure ??
            "The reply was interrupted. You can try sending your question again.",
        );
      }
      setConversations((items) =>
        items.map((item) =>
          item.id === id
            ? {
                ...item,
                title: item.title || content.slice(0, 70),
                message_count: item.message_count + (completed ? 2 : 1),
              }
            : item,
        ),
      );
    } catch (e) {
      if (streamController.current === controller)
        setError(errorText(e, "Could not send your message."));
    } finally {
      if (streamController.current === controller) {
        streamController.current = null;
        setIsStreaming(false);
        setStreamingText("");
        setStreamingTool(null);
      }
    }
  }

  if (loading) {
    return (
      <div
        aria-busy="true"
        className="grid flex-1 place-items-center text-sm text-muted-foreground"
      >
        <p className="animate-pulse">Loading Assistant service…</p>
      </div>
    );
  }
  if (!configured) {
    return (
      <div className="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center">
        <h2 className="text-lg font-semibold">
          {error ? "Assistant unavailable" : "AI Assistant Not Configured"}
        </h2>
        <p className="max-w-sm text-sm text-muted-foreground">
          {error || "The AI assistant is disabled for this deployment."}
        </p>
        {error && (
          <Button
            variant="outline"
            onClick={() => {
              setError("");
              setLoading(true);
              setRetry(retry + 1);
            }}
          >
            Try again
          </Button>
        )}
      </div>
    );
  }

  const history = (
    <ConversationList
      conversations={conversations}
      activeId={activeId}
      onSelect={selectConversation}
      onNew={newChat}
      onDelete={(id) =>
        void changeHistory(async () => {
          await deleteConversation(id);
          const remaining = conversations.filter((item) => item.id !== id);
          setConversations(remaining);
          if (id === activeId) selectConversation(remaining[0]?.id ?? null);
        })
      }
      onClearAll={() =>
        void changeHistory(async () => {
          await deleteAllConversations();
          setConversations([]);
          selectConversation(null);
        })
      }
      loading={mutating || isStreaming}
    />
  );

  return (
    <div className="flex min-h-0 flex-1 bg-card">
      {!compact && (
        <div className="hidden w-56 shrink-0 md:block lg:w-64">{history}</div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <div
          className={
            "flex items-center justify-between gap-2 border-b bg-background/50 px-3 py-2 " +
            (compact ? "" : "md:hidden")
          }
        >
          <Dialog open={historyOpen} onOpenChange={setHistoryOpen}>
            <DialogTrigger asChild>
              <Button variant="outline" size="sm">
                <History aria-hidden="true" className="size-4" /> Chats
              </Button>
            </DialogTrigger>
            <DialogContent>
              <DialogTitle>Conversation history</DialogTitle>
              <div className="h-[min(55dvh,26rem)]">{history}</div>
            </DialogContent>
          </Dialog>
          <Button
            size="sm"
            onClick={newChat}
            disabled={mutating || isStreaming}
          >
            <Plus className="size-4" /> New chat
          </Button>
        </div>
        {error && (
          <div
            role="alert"
            className="border-b border-destructive/20 bg-destructive/5 px-4 py-2 text-sm text-destructive"
          >
            {error}
          </div>
        )}
        <div className="min-h-0 flex-1">
          <ChatPane
            conversationId={activeId}
            messages={messages}
            isStreaming={isStreaming}
            streamingText={streamingText}
            streamingTool={streamingTool}
            onSendMessage={send}
            onStopStreaming={stopStream}
            onNewChat={newChat}
            loading={loadingMessages || mutating}
          />
        </div>
      </div>
    </div>
  );
}
