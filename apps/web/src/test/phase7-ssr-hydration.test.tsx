import * as React from "react";
import { describe, expect, it } from "vitest";
import { renderToString } from "react-dom/server";

import { ChatPane } from "@/components/assistant/chat-pane";
import { ConversationList } from "@/components/assistant/conversation-list";

describe("Phase 7 Assistant SSR Hydration Safety", () => {
  it("renders ChatPane to string without throwing", () => {
    const html = renderToString(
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
    expect(html).toContain("Welcome to FolioPilot Assistant");
  });

  it("renders ConversationList to string without throwing", () => {
    const html = renderToString(
      <ConversationList
        conversations={[]}
        activeId={null}
        onSelect={() => {}}
        onNew={() => {}}
        onDelete={() => {}}
        onClearAll={() => {}}
      />,
    );
    expect(html).toContain("Chats");
  });
});
