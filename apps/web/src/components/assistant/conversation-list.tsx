"use client";

import * as React from "react";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { ConversationSummary } from "@/lib/schemas/contract";

interface ConversationListProps {
  conversations: ConversationSummary[];
  activeId: string | null;
  onSelect: (id: string) => void;
  onNew: () => void;
  onDelete: (id: string) => void;
  onClearAll: () => void;
  loading?: boolean;
}

export function ConversationList({
  conversations,
  activeId,
  onSelect,
  onNew,
  onDelete,
  onClearAll,
  loading = false,
}: ConversationListProps) {
  const [confirmClear, setConfirmClear] = useState(false);

  return (
    <div className="flex h-full flex-col border-r bg-muted/20">
      <div className="flex items-center justify-between border-b p-3">
        <h2 className="text-sm font-semibold">Chats</h2>
        <Button size="sm" variant="default" onClick={onNew} disabled={loading} className="h-8 text-xs">
          + New Chat
        </Button>
      </div>

      <div className="flex-1 overflow-y-auto p-2 space-y-1">
        {conversations.length === 0 ? (
          <div className="p-4 text-center text-xs text-muted-foreground">
            No conversations yet. Start a new chat!
          </div>
        ) : (
          conversations.map((c) => {
            const isActive = c.id === activeId;
            return (
              <div
                key={c.id}
                className={`group flex items-center justify-between rounded-md p-1 text-xs transition-colors ${
                  isActive
                    ? "bg-primary text-primary-foreground font-medium"
                    : "hover:bg-accent text-foreground"
                }`}
              >
                <button type="button" onClick={() => onSelect(c.id)} aria-pressed={isActive} className="min-w-0 flex-1 rounded p-2 text-left">
                  <div className="truncate">{c.title || "Untitled chat"}</div>
                  <div
                    className={`text-[10px] truncate ${
                      isActive ? "text-primary-foreground/75" : "text-muted-foreground"
                    }`}
                  >
                    {c.message_count} {c.message_count === 1 ? "msg" : "msgs"}
                  </div>
                </button>
                <button
                  type="button"
                  title="Delete chat"
                  aria-label="Delete chat"
                  disabled={loading}
                  onClick={() => onDelete(c.id)}
                  className={`shrink-0 rounded p-2 transition-colors hover:text-destructive disabled:opacity-50 ${
                    isActive ? "text-primary-foreground/90 hover:text-white" : "text-muted-foreground"
                  }`}
                >
                  ✕
                </button>
              </div>
            );
          })
        )}
      </div>

      {conversations.length > 0 && (
        <div className="border-t p-2">
          {confirmClear ? (
            <div className="flex items-center space-x-1">
              <Button
                variant="destructive"
                size="sm"
                className="h-7 flex-1 text-[11px]"
                disabled={loading}
                onClick={() => {
                  onClearAll();
                  setConfirmClear(false);
                }}
              >
                Confirm Delete All
              </Button>
              <Button
                variant="outline"
                size="sm"
                className="h-7 text-[11px]"
                onClick={() => setConfirmClear(false)}
              >
                Cancel
              </Button>
            </div>
          ) : (
            <Button
              variant="ghost"
              size="sm"
              className="h-7 w-full text-[11px] text-muted-foreground hover:text-destructive"
              onClick={() => setConfirmClear(true)}
            >
              Clear All Chats
            </Button>
          )}
        </div>
      )}
    </div>
  );
}
