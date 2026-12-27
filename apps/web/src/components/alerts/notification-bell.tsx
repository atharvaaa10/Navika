"use client";

import * as React from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, Check, ExternalLink, Loader2 } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { LocalTime } from "@/components/ui/local-time";
import { alertsApi } from "@/lib/alerts-api";

const POLL_INTERVAL_MS = 60_000;

export function NotificationBell() {
  const queryClient = useQueryClient();
  const [open, setOpen] = React.useState(false);
  const [isVisible, setIsVisible] = React.useState<boolean>(() =>
    typeof document === "undefined" ? true : document.visibilityState === "visible",
  );
  const containerRef = React.useRef<HTMLDivElement>(null);

  React.useEffect(() => {
    const onVisibility = () => {
      setIsVisible(document.visibilityState === "visible");
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => document.removeEventListener("visibilitychange", onVisibility);
  }, []);

  React.useEffect(() => {
    if (!open) return;
    const handleOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutside);
    return () => document.removeEventListener("mousedown", handleOutside);
  }, [open]);

  const { data: unreadData } = useQuery({
    queryKey: ["alerts-unread-count"],
    queryFn: () => alertsApi.getUnreadCount(),
    refetchInterval: isVisible ? POLL_INTERVAL_MS : false,
    enabled: isVisible,
  });

  const { data: listData, isLoading: isListLoading } = useQuery({
    queryKey: ["alerts-notifications-dropdown"],
    queryFn: () => alertsApi.listNotifications({ limit: 5 }),
    enabled: open,
  });

  const markReadMutation = useMutation({
    mutationFn: (id: string) => alertsApi.markRead(id),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: ["alerts-unread-count"] });
      void queryClient.invalidateQueries({ queryKey: ["alerts-notifications-dropdown"] });
      void queryClient.invalidateQueries({ queryKey: ["alerts-notifications"] });
      void queryClient.invalidateQueries({ queryKey: ["alerts-status"] });
    },
  });

  const unreadCount = unreadData?.unread_count ?? 0;

  return (
    <div ref={containerRef} className="relative">
      <Button
        type="button"
        variant="outline"
        size="icon"
        aria-expanded={open}
        aria-label={
          unreadCount > 0 ? `Notifications, ${unreadCount} unread` : "Notifications, 0 unread"
        }
        data-testid="notification-bell-button"
        className="relative inline-flex items-center"
        onClick={() => setOpen((prev) => !prev)}
        onKeyDown={(event) => { if (event.key === "Escape") setOpen(false); }}
      >
        <Bell className="h-4 w-4" />
        <Badge
          variant="default"
          data-testid="notification-bell-count"
          className={unreadCount === 0 ? "hidden" : "absolute -right-1.5 -top-1.5 h-4 min-w-4 justify-center rounded-full border border-white px-1 text-[9px]"}
        >
          {unreadCount}
        </Badge>
        <span className="sr-only">unread</span>
      </Button>

      {open && (
        <div
          role="region"
          aria-label="Recent notifications"
          className="fixed inset-x-3 top-14 z-50 mt-1 rounded-lg border bg-popover text-popover-foreground shadow-lg sm:absolute sm:inset-x-auto sm:right-0 sm:top-full sm:w-80"
        >
          <div className="flex items-center justify-between border-b px-3 py-2">
            <span className="text-sm font-semibold">Notifications ({unreadCount} unread)</span>
            <Link
              href="/alerts"
              onClick={() => setOpen(false)}
              className="text-xs font-medium text-primary hover:underline inline-flex items-center gap-1"
            >
              View all <ExternalLink className="h-3 w-3" />
            </Link>
          </div>

          <div className="max-h-80 overflow-y-auto divide-y">
            {isListLoading ? (
              <div className="flex items-center justify-center py-6">
                <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />
              </div>
            ) : !listData || listData.items.length === 0 ? (
              <div className="py-6 px-3 text-center text-xs text-muted-foreground">
                No notifications yet.
              </div>
            ) : (
              listData.items.map((n) => (
                <div key={n.id} className="p-3 space-y-1 text-xs">
                  <div className="flex items-start justify-between gap-2">
                    <div className="font-semibold text-foreground">{n.title}</div>
                    <Badge
                      variant="outline"
                      className={
                        n.severity === "warning"
                          ? "bg-amber-500/10 text-amber-800 border-amber-500/30 text-[10px] shrink-0"
                          : "text-[10px] shrink-0"
                      }
                    >
                      {n.severity === "warning" ? "Warning" : "Info"}
                    </Badge>
                  </div>
                  <div className="text-muted-foreground">{n.body}</div>
                  <div className="flex items-center justify-between pt-1">
                    <span className="text-[11px] text-muted-foreground">
                      <LocalTime
                        timestamp={n.created_at}
                        formatOptions={{ month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }}
                      />
                    </span>
                    {!n.read_at ? (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        className="h-6 px-2 text-[11px]"
                        disabled={markReadMutation.isPending}
                        onClick={() => markReadMutation.mutate(n.id)}
                      >
                        <Check className="h-3 w-3 mr-1" /> Mark read
                      </Button>
                    ) : (
                      <span className="text-[11px] text-muted-foreground">Read</span>
                    )}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}
