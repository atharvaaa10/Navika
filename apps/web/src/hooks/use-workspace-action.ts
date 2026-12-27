"use client";

import { useEffect } from "react";
import { useSearchParams } from "next/navigation";

/** Consume a link-triggered action once so reload and Back do not reopen a form. */
export function useWorkspaceAction(onAction: (action: string) => boolean) {
  const action = useSearchParams()?.get("action");
  useEffect(() => {
    if (!action) return;
    const url = new URL(window.location.href);
    if (url.searchParams.get("action") !== action || !onAction(action)) return;
    url.searchParams.delete("action");
    window.history.replaceState(null, "", url);
  }, [action, onAction]);
}
