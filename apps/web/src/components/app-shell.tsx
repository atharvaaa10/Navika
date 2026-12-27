"use client";

import * as React from "react";
import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Maximize2, Sparkles, X } from "lucide-react";
import { AssistantWorkspace } from "@/components/assistant/assistant-workspace";
import { NavHeader } from "@/components/nav-header";
import { useAuth } from "@/components/providers/auth-provider";
import { Button, buttonClassName } from "@/components/ui/button";
import { cn } from "@/lib/utils";

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { status, user } = useAuth();
  const [assistantUser, setAssistantUser] = useState<string | null>(null);
  const [dockOpen, setDockOpen] = useState(false);
  const [mobile, setMobile] = useState(false);
  const closeRef = useRef<HTMLButtonElement>(null);
  const askRef = useRef<HTMLButtonElement>(null);
  const pageRef = useRef<HTMLElement>(null);
  const assistantRef = useRef<HTMLElement>(null);
  const accountId = status === "authenticated" ? user?.id : undefined;
  const fullAssistant = Boolean(accountId) && pathname === "/assistant";
  const hasAssistant =
    Boolean(accountId) && (fullAssistant || accountId === assistantUser);
  const showDock =
    hasAssistant && !fullAssistant && dockOpen && accountId === assistantUser;
  const mobileDock = showDock && mobile;

  useLayoutEffect(() => {
    const content = (fullAssistant ? assistantRef : pageRef).current;
    const reduceMotion = window.matchMedia?.(
      "(prefers-reduced-motion: reduce)",
    );
    if (!content?.animate || reduceMotion?.matches) return;

    let animation: Animation | undefined;
    const enter = () => {
      if (reduceMotion?.matches) return;
      // Keep the existing surface so navigation preserves component state and focus.
      animation = content.animate(
        [
          { opacity: 0.76, translate: "0 8px" },
          { opacity: 1, translate: "0 0" },
        ],
        {
          id: "navika-page-enter",
          duration: 260,
          easing: "cubic-bezier(.22,.75,.3,1)",
        },
      );
    };
    const isLoading = () =>
      Boolean(content.querySelector("[data-workspace-loading]"));
    let fallbackObserver: MutationObserver | undefined;
    if (isLoading()) {
      fallbackObserver = new MutationObserver(() => {
        if (isLoading()) return;
        fallbackObserver?.disconnect();
        enter();
      });
      fallbackObserver.observe(content, { childList: true, subtree: true });
    } else {
      enter();
    }
    const handleMotionPreference = (event: MediaQueryListEvent) => {
      if (event.matches) animation?.cancel();
    };
    reduceMotion?.addEventListener?.("change", handleMotionPreference);
    return () => {
      fallbackObserver?.disconnect();
      reduceMotion?.removeEventListener?.("change", handleMotionPreference);
      animation?.cancel();
    };
  }, [pathname, fullAssistant]);

  useEffect(() => {
    const narrow = window.matchMedia("(max-width: 639px)");
    const update = () => setMobile(narrow.matches);
    update();
    narrow.addEventListener("change", update);
    return () => narrow.removeEventListener("change", update);
  }, []);

  useEffect(() => {
    if (accountId && fullAssistant) setAssistantUser(accountId);
    if (!accountId) {
      setAssistantUser(null);
      setDockOpen(false);
    }
  }, [accountId, fullAssistant]);

  useEffect(() => {
    if (!showDock) return;
    closeRef.current?.focus();
    const onEscape = (event: KeyboardEvent) => {
      if (
        event.key !== "Escape" ||
        event.defaultPrevented ||
        document.querySelector('[role="dialog"][data-state="open"]')
      )
        return;
      setDockOpen(false);
      window.requestAnimationFrame(() => askRef.current?.focus());
    };
    document.addEventListener("keydown", onEscape);
    return () => document.removeEventListener("keydown", onEscape);
  }, [showDock]);

  const openAssistant = () => {
    if (!accountId) return;
    setAssistantUser(accountId);
    setDockOpen((open) => !open || accountId !== assistantUser);
  };

  return (
    <div className="min-h-screen" data-assistant-mobile-open={mobileDock}>
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[70] focus:rounded-md focus:bg-card focus:p-3"
        inert={mobileDock}
      >
        Skip to content
      </a>
      <div className="sticky top-0 z-40" inert={mobileDock}>
        <NavHeader
          pathname={pathname}
          assistantOpen={showDock}
          onAsk={openAssistant}
          askRef={askRef}
        />
      </div>
      <div className={cn("flex items-start", showDock && "sm:justify-between")}>
        <main
          ref={pageRef}
          id={fullAssistant ? undefined : "main-content"}
          hidden={fullAssistant}
          inert={mobileDock}
          className="min-w-0 flex-1"
        >
          {children}
        </main>
        {hasAssistant && (
          <section
            key={accountId}
            ref={assistantRef}
            id={fullAssistant ? "main-content" : undefined}
            role={
              fullAssistant ? "main" : mobileDock ? "dialog" : "complementary"
            }
            aria-modal={mobileDock || undefined}
            aria-label="Ask Navika"
            hidden={!showDock && !fullAssistant}
            className={cn(
              "min-w-0 flex-col bg-card",
              (showDock || fullAssistant) && "flex",
              fullAssistant
                ? "h-[calc(100dvh-var(--navika-header-height))] w-full"
                : "fixed inset-0 z-50 h-dvh sm:sticky sm:inset-auto sm:top-[var(--navika-header-height)] sm:z-10 sm:h-[calc(100dvh-var(--navika-header-height))] sm:w-[min(42vw,26rem)] sm:shrink-0 sm:border-l",
            )}
          >
            <div className="navika-mist flex min-h-16 shrink-0 items-center gap-3 border-b px-4 sm:px-6">
              <Sparkles className="size-4 text-primary" aria-hidden="true" />
              <h1 className="font-display text-2xl font-medium tracking-tight">
                Ask Navika
              </h1>
              {showDock && (
                <div className="ml-auto flex gap-1">
                  <Link
                    href="/assistant"
                    aria-label="Open full assistant"
                    className={buttonClassName({
                      variant: "ghost",
                      size: "icon",
                    })}
                  >
                    <Maximize2 className="size-4" />
                  </Link>
                  <Button
                    ref={closeRef}
                    type="button"
                    variant="ghost"
                    size="icon"
                    aria-label="Close assistant"
                    onClick={() => {
                      setDockOpen(false);
                      window.requestAnimationFrame(() =>
                        askRef.current?.focus(),
                      );
                    }}
                  >
                    <X className="size-5" />
                  </Button>
                </div>
              )}
            </div>
            <AssistantWorkspace compact={!fullAssistant} />
          </section>
        )}
      </div>
    </div>
  );
}
