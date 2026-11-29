"use client";

import * as React from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertCircle,
  AlertTriangle,
  Check,
  Copy,
  KeyRound,
  Loader2,
  Mail,
  Send,
  Trash2,
  Webhook,
} from "lucide-react";

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { LocalTime } from "@/components/ui/local-time";
import { alertsApi } from "@/lib/alerts-api";

export function ChannelsTab() {
  const queryClient = useQueryClient();
  const [webhookUrl, setWebhookUrl] = React.useState("");
  const [channelError, setChannelError] = React.useState<string | null>(null);
  const [oneTimeSecret, setOneTimeSecret] = React.useState<{
    secret: string;
    version: number;
  } | null>(null);
  const [copied, setCopied] = React.useState(false);
  const [testBanner, setTestBanner] = React.useState<string | null>(null);

  const { data, isLoading, error } = useQuery({
    queryKey: ["alerts-channels"],
    queryFn: () => alertsApi.listChannels(),
  });

  const invalidate = () => {
    void queryClient.invalidateQueries({ queryKey: ["alerts-channels"] });
    void queryClient.invalidateQueries({ queryKey: ["alerts-status"] });
  };

  const addWebhookMutation = useMutation({
    mutationFn: (url: string) => alertsApi.createChannel({ kind: "webhook", url, enabled: true }),
    onSuccess: (res) => {
      setChannelError(null);
      setWebhookUrl("");
      if (res.signing_secret) {
        setOneTimeSecret({
          secret: res.signing_secret,
          version: res.channel.secret_version,
        });
      }
      invalidate();
    },
    onError: (err: Error) => {
      setChannelError(err.message);
    },
  });

  const enableEmailMutation = useMutation({
    mutationFn: () => alertsApi.createChannel({ kind: "email", enabled: true }),
    onSuccess: () => {
      setChannelError(null);
      invalidate();
    },
    onError: (err: Error) => {
      setChannelError(err.message);
    },
  });

  const toggleMutation = useMutation({
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) =>
      alertsApi.updateChannel(id, enabled),
    onSuccess: invalidate,
    onError: (err: Error) => setChannelError(err.message),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) => alertsApi.deleteChannel(id),
    onSuccess: invalidate,
  });

  const rotateMutation = useMutation({
    mutationFn: (id: string) => alertsApi.rotateSecret(id),
    onSuccess: (res) => {
      setOneTimeSecret({ secret: res.signing_secret, version: res.secret_version });
      setCopied(false);
      invalidate();
    },
    onError: (err: Error) => setChannelError(err.message),
  });

  const testMutation = useMutation({
    mutationFn: (id: string) => alertsApi.testChannel(id),
    onSuccess: (res) => {
      setTestBanner(
        `Test delivery ${res.status}${res.last_status_code ? ` (HTTP ${res.last_status_code})` : ""}${
          res.last_error ? `: ${res.last_error}` : ""
        }`,
      );
      invalidate();
    },
    onError: (err: Error) => setChannelError(err.message),
  });

  const emailChannel = data?.items.find((c) => c.kind === "email");
  const webhooks = data?.items.filter((c) => c.kind === "webhook") ?? [];

  return (
    <div className="space-y-4">
      {channelError && (
        <Alert variant="destructive">
          <AlertCircle className="h-4 w-4" />
          <AlertTitle>Channel Error</AlertTitle>
          <AlertDescription>{channelError}</AlertDescription>
        </Alert>
      )}

      {testBanner && (
        <Alert>
          <Send className="h-4 w-4" />
          <AlertDescription className="text-xs">{testBanner}</AlertDescription>
        </Alert>
      )}

      {oneTimeSecret && (
        <Alert className="border-amber-500/40 bg-amber-500/10">
          <AlertTriangle className="h-4 w-4 text-amber-700" />
          <AlertTitle className="text-sm font-semibold">
            Save Your Webhook Signing Secret Now (v{oneTimeSecret.version})
          </AlertTitle>
          <AlertDescription className="space-y-2 pt-1 text-xs">
            <div>
              This HMAC-SHA256 signing secret is shown <strong>only once</strong>. Copy it now to
              verify incoming <code>X-FolioPilot-Signature</code> headers.
            </div>
            <div className="flex items-center gap-2">
              <code
                data-testid="one-time-webhook-secret"
                className="flex-1 rounded border bg-background px-2.5 py-1.5 font-mono text-xs break-all"
              >
                {oneTimeSecret.secret}
              </code>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => {
                  void navigator.clipboard?.writeText(oneTimeSecret.secret);
                  setCopied(true);
                }}
              >
                {copied ? <Check className="h-3.5 w-3.5 mr-1" /> : <Copy className="h-3.5 w-3.5 mr-1" />}
                {copied ? "Copied" : "Copy"}
              </Button>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                onClick={() => setOneTimeSecret(null)}
              >
                Dismiss
              </Button>
            </div>
          </AlertDescription>
        </Alert>
      )}

      {/* Email Channel Card */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base flex items-center gap-2">
            <Mail className="h-4 w-4 text-primary" />
            Email Delivery
          </CardTitle>
          <CardDescription>
            Sends alerts strictly to your account email ({data?.account_email ?? "account email"}),
            capped at 5 emails/day.
          </CardDescription>
        </CardHeader>
        <CardContent>
          {isLoading ? (
            <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
          ) : !data?.email_configured ? (
            <div className="rounded-md border bg-muted/30 px-3 py-2.5 text-xs text-muted-foreground">
              Email delivery is not configured on this server.
            </div>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-sm">
                <span>Account Email: {data.account_email}</span>
                <Badge variant={emailChannel?.enabled ? "default" : "secondary"}>
                  {emailChannel?.enabled ? "Enabled" : "Disabled"}
                </Badge>
              </div>
              <div className="flex items-center gap-2">
                {emailChannel ? (
                  <>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={toggleMutation.isPending}
                      onClick={() =>
                        toggleMutation.mutate({
                          id: emailChannel.id,
                          enabled: !emailChannel.enabled,
                        })
                      }
                    >
                      {emailChannel.enabled ? "Disable" : "Enable"}
                    </Button>
                    <Button
                      type="button"
                      size="sm"
                      variant="outline"
                      disabled={testMutation.isPending}
                      onClick={() => testMutation.mutate(emailChannel.id)}
                    >
                      Send Test
                    </Button>
                  </>
                ) : (
                  <Button
                    type="button"
                    size="sm"
                    disabled={enableEmailMutation.isPending}
                    onClick={() => enableEmailMutation.mutate()}
                  >
                    Enable Email Alerts
                  </Button>
                )}
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Webhook Channels Card */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base flex items-center gap-2">
            <Webhook className="h-4 w-4 text-primary" />
            Webhook Channels ({webhooks.length} / {data?.max_webhooks ?? 3})
          </CardTitle>
          <CardDescription>
            Signed HTTPS webhook endpoints with automatic retries and SSRF protections.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <form
            className="flex flex-col sm:flex-row items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              setChannelError(null);
              addWebhookMutation.mutate(webhookUrl.trim());
            }}
          >
            <div className="flex-1 w-full space-y-1">
              <Label htmlFor="webhook-url-input">Webhook URL</Label>
              <Input
                id="webhook-url-input"
                placeholder="https://hooks.example.com/foliopilot"
                value={webhookUrl}
                onChange={(e) => setWebhookUrl(e.target.value)}
              />
            </div>
            <Button
              type="submit"
              size="sm"
              disabled={addWebhookMutation.isPending || webhookUrl.trim() === ""}
            >
              {addWebhookMutation.isPending ? "Adding..." : "Add Webhook"}
            </Button>
          </form>

          {error ? (
            <Alert variant="destructive">
              <AlertDescription>
                {error instanceof Error ? error.message : "Failed to load channels"}
              </AlertDescription>
            </Alert>
          ) : webhooks.length === 0 ? (
            <div className="py-6 text-center text-xs text-muted-foreground border rounded-md bg-muted/20">
              No webhook endpoints configured yet.
            </div>
          ) : (
            <div className="space-y-3">
              {webhooks.map((ch) => (
                <div key={ch.id} className="rounded-md border p-3 space-y-2">
                  <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2">
                    <div>
                      <div className="font-mono text-xs font-semibold break-all">{ch.url}</div>
                      <div className="flex items-center gap-2 text-[11px] text-muted-foreground mt-1">
                        <span>Host: {ch.url_host}</span>
                        <span>• Secret v{ch.secret_version}</span>
                        <Badge variant={ch.enabled ? "default" : "secondary"} className="text-[10px]">
                          {ch.enabled ? "Enabled" : "Disabled"}
                        </Badge>
                      </div>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5">
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={testMutation.isPending}
                        onClick={() => testMutation.mutate(ch.id)}
                      >
                        <Send className="h-3.5 w-3.5 mr-1" /> Send Test
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={rotateMutation.isPending}
                        onClick={() => rotateMutation.mutate(ch.id)}
                      >
                        <KeyRound className="h-3.5 w-3.5 mr-1" /> Rotate Secret
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={toggleMutation.isPending}
                        onClick={() => toggleMutation.mutate({ id: ch.id, enabled: !ch.enabled })}
                      >
                        {ch.enabled ? "Disable" : "Enable"}
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        className="text-destructive"
                        disabled={deleteMutation.isPending}
                        onClick={() => deleteMutation.mutate(ch.id)}
                        aria-label="Delete webhook"
                      >
                        <Trash2 className="h-4 w-4" />
                      </Button>
                    </div>
                  </div>

                  {ch.recent_deliveries.length > 0 && (
                    <div className="border-t pt-2 space-y-1">
                      <div className="text-[11px] font-medium text-muted-foreground">
                        Recent Deliveries
                      </div>
                      <div className="flex flex-wrap gap-2">
                        {ch.recent_deliveries.map((d) => (
                          <Badge key={d.id} variant="outline" className="text-[10px] font-mono">
                            {d.status.toUpperCase()}
                            {d.last_status_code ? ` (${d.last_status_code})` : ""} • {d.attempts}x •{" "}
                            <LocalTime
                              timestamp={d.created_at}
                              formatOptions={{ month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }}
                            />
                          </Badge>
                        ))}
                      </div>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
