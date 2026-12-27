"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, RefreshCw } from "lucide-react";

import { ChannelsTab } from "@/components/alerts/channels-tab";
import { NotificationsTab } from "@/components/alerts/notifications-tab";
import { RulesTab } from "@/components/alerts/rules-tab";
import { NavikaArtwork } from "@/components/navika-artwork";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { LocalTime } from "@/components/ui/local-time";
import { alertsApi } from "@/lib/alerts-api";

type AlertTab = "notifications" | "rules" | "channels";

export default function AlertsPage() {
  const queryClient = useQueryClient();
  const [activeTab, setActiveTab] = React.useState<AlertTab>("notifications");
  const [evalMessage, setEvalMessage] = React.useState<string | null>(null);
  const [evalError, setEvalError] = React.useState<string | null>(null);

  const { data: statusData } = useQuery({
    queryKey: ["alerts-status"],
    queryFn: () => alertsApi.getStatus(),
  });

  const evaluateMutation = useMutation({
    mutationFn: () => alertsApi.evaluateNow(),
    onSuccess: (res) => {
      setEvalError(null);
      setEvalMessage(
        `Evaluated ${res.evaluated_rules} rule(s): ${res.opened_events} opened, ${res.renotified_events} re-notified, ${res.resolved_events} resolved.`,
      );
      void queryClient.invalidateQueries({
        queryKey: ["alerts-notifications"],
      });
      void queryClient.invalidateQueries({
        queryKey: ["alerts-notifications-dropdown"],
      });
      void queryClient.invalidateQueries({ queryKey: ["alerts-unread-count"] });
      void queryClient.invalidateQueries({ queryKey: ["alerts-rules"] });
      void queryClient.invalidateQueries({ queryKey: ["alerts-status"] });
    },
    onError: (err: Error) => {
      setEvalError(err.message);
    },
  });

  return (
    <div className="workspace-page space-y-6">
      <div className="workspace-panel navika-mist flex flex-col gap-4 overflow-hidden p-5 sm:flex-row sm:items-center sm:justify-between sm:p-7">
        <div className="min-w-0">
          <h1 className="workspace-title">Alerts &amp; Attention</h1>
          <div className="text-sm text-muted-foreground mt-0.5">
            Rule-driven alerts evaluated over your portfolios, SIPs, and goals.
            {statusData?.last_evaluated_at && (
              <>
                {" "}
                Last checked:{" "}
                <LocalTime
                  timestamp={statusData.last_evaluated_at}
                  formatOptions={{
                    month: "short",
                    day: "numeric",
                    hour: "2-digit",
                    minute: "2-digit",
                  }}
                />
              </>
            )}
          </div>
        </div>

        <div className="flex shrink-0 items-center justify-between gap-3 sm:gap-5">
          <NavikaArtwork
            scene="signal"
            className="order-last h-16 w-24 sm:order-none lg:h-28 lg:w-40"
          />
          <Button
            type="button"
            onClick={() => evaluateMutation.mutate()}
            disabled={evaluateMutation.isPending}
          >
            {evaluateMutation.isPending ? (
              <>
                <Loader2 className="h-4 w-4 mr-2 animate-spin" /> Checking...
              </>
            ) : (
              <>
                <RefreshCw className="h-4 w-4 mr-2" /> Check now
              </>
            )}
          </Button>
        </div>
      </div>

      {evalMessage && (
        <Alert>
          <AlertDescription className="text-xs">{evalMessage}</AlertDescription>
        </Alert>
      )}
      {evalError && (
        <Alert variant="destructive">
          <AlertDescription className="text-xs">{evalError}</AlertDescription>
        </Alert>
      )}

      {/* Tab Switcher */}
      <div
        className="flex flex-wrap gap-2 border-b pb-3"
        role="tablist"
        aria-label="Alert sections"
      >
        <Button
          type="button"
          role="tab"
          aria-selected={activeTab === "notifications"}
          variant={activeTab === "notifications" ? "default" : "outline"}
          size="sm"
          onClick={() => setActiveTab("notifications")}
        >
          Notifications ({statusData?.unread_count ?? 0} unread)
        </Button>
        <Button
          type="button"
          role="tab"
          aria-selected={activeTab === "rules"}
          variant={activeTab === "rules" ? "default" : "outline"}
          size="sm"
          onClick={() => setActiveTab("rules")}
        >
          Rules ({statusData?.rules_count ?? 0})
        </Button>
        <Button
          type="button"
          role="tab"
          aria-selected={activeTab === "channels"}
          variant={activeTab === "channels" ? "default" : "outline"}
          size="sm"
          onClick={() => setActiveTab("channels")}
        >
          Channels ({statusData?.webhooks_count ?? 0} webhooks)
        </Button>
      </div>

      {activeTab === "notifications" && <NotificationsTab />}
      {activeTab === "rules" && <RulesTab />}
      {activeTab === "channels" && <ChannelsTab />}
    </div>
  );
}
