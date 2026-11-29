"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BellOff, Check, CheckCheck, Loader2, Trash2 } from "lucide-react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { LocalTime } from "@/components/ui/local-time";
import { alertsApi } from "@/lib/alerts-api";

export function NotificationsTab() {
  const queryClient = useQueryClient();
  const [unreadOnly, setUnreadOnly] = React.useState(false);

  const { data, isLoading, error } = useQuery({
    queryKey: ["alerts-notifications", unreadOnly],
    queryFn: () => alertsApi.listNotifications({ limit: 50, unread_only: unreadOnly }),
  });

  const invalidateAll = () => {
    void queryClient.invalidateQueries({ queryKey: ["alerts-notifications"] });
    void queryClient.invalidateQueries({ queryKey: ["alerts-notifications-dropdown"] });
    void queryClient.invalidateQueries({ queryKey: ["alerts-unread-count"] });
    void queryClient.invalidateQueries({ queryKey: ["alerts-status"] });
  };

  const markReadMutation = useMutation({
    mutationFn: (id: string) => alertsApi.markRead(id),
    onSuccess: invalidateAll,
  });

  const markAllReadMutation = useMutation({
    mutationFn: () => alertsApi.markAllRead(),
    onSuccess: invalidateAll,
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => alertsApi.deleteNotification(id),
    onSuccess: invalidateAll,
  });

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div>
            <CardTitle>Notifications</CardTitle>
            <CardDescription>
              In-app alert history (newest first; up to 500 notifications retained).
            </CardDescription>
          </div>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              size="sm"
              variant={unreadOnly ? "default" : "outline"}
              onClick={() => setUnreadOnly((prev) => !prev)}
            >
              {unreadOnly ? "Showing Unread Only" : "Filter Unread"}
            </Button>
            <Button
              type="button"
              size="sm"
              variant="outline"
              disabled={markAllReadMutation.isPending}
              onClick={() => markAllReadMutation.mutate()}
            >
              <CheckCheck className="h-4 w-4 mr-1.5" />
              Mark all read
            </Button>
          </div>
        </div>
      </CardHeader>

      <CardContent>
        {isLoading ? (
          <div className="flex h-28 items-center justify-center">
            <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
          </div>
        ) : error ? (
          <Alert variant="destructive">
            <AlertTitle>Error Loading Notifications</AlertTitle>
            <AlertDescription>
              {error instanceof Error ? error.message : "Failed to load notifications"}
            </AlertDescription>
          </Alert>
        ) : !data || data.items.length === 0 ? (
          <div className="py-10 text-center text-sm text-muted-foreground border rounded-md bg-muted/20 flex flex-col items-center gap-2">
            <BellOff className="h-6 w-6 text-muted-foreground" />
            <span>
              {unreadOnly ? "No unread notifications." : "No notifications have fired yet."}
            </span>
          </div>
        ) : (
          <div className="divide-y rounded-md border">
            {data.items.map((n) => (
              <div
                key={n.id}
                className={`p-4 flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3 ${
                  !n.read_at ? "bg-muted/30" : ""
                }`}
              >
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-semibold text-sm text-foreground">{n.title}</span>
                    <Badge
                      variant="outline"
                      className={
                        n.severity === "warning"
                          ? "bg-amber-500/10 text-amber-800 border-amber-500/30 text-xs"
                          : "text-xs"
                      }
                    >
                      {n.severity === "warning" ? "Warning" : "Info"}
                    </Badge>
                    <Badge variant={n.read_at ? "secondary" : "default"} className="text-xs">
                      {n.read_at ? "Read" : "Unread"}
                    </Badge>
                  </div>
                  <div className="text-sm text-muted-foreground">{n.body}</div>
                  <div className="text-xs text-muted-foreground">
                    Triggered{" "}
                    <LocalTime
                      timestamp={n.created_at}
                      formatOptions={{ month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }}
                    />
                    {n.read_at && (
                      <>
                        {" "}
                        • Read{" "}
                        <LocalTime
                          timestamp={n.read_at}
                          formatOptions={{ month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }}
                        />
                      </>
                    )}
                  </div>
                </div>

                <div className="flex items-center gap-1.5 shrink-0">
                  {!n.read_at && (
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={markReadMutation.isPending}
                      onClick={() => markReadMutation.mutate(n.id)}
                    >
                      <Check className="h-3.5 w-3.5 mr-1" /> Mark read
                    </Button>
                  )}
                  <Button
                    type="button"
                    size="sm"
                    variant="ghost"
                    className="text-destructive"
                    disabled={deleteMutation.isPending}
                    onClick={() => deleteMutation.mutate(n.id)}
                    aria-label="Delete notification"
                  >
                    <Trash2 className="h-4 w-4" />
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
