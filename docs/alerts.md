# Phase 11: Alerts, Notifications, Webhooks & Email

FolioPilot evaluates portfolio, SIP, and goal alert rules on a schedule (`07:15` and `23:15` IST) or on demand via **Check now**, deduplicates ongoing breaches into single open incidents with hysteresis and a 7-day re-notify cooldown, and dispatches alerts in-app and optionally over signed webhooks or account-only SMTP email.

---

## 1. Rule Semantics

All rule evaluators live cleanly in `apps/api/app/services/alert_eval.py` and consume existing Phase 6 and Phase 10 engines without duplicating math:

| Rule Type | Target | Breach Condition | Clear Condition | Skipped Cases |
| --- | --- | --- | --- | --- |
| `DRIFT_ABOVE` | Portfolio + `threshold_pct` (`1.00%` – `50.00%`) | `drift_score >= threshold_pct` | `drift_score < threshold_pct - 0.50` | Rebalance reason is `NO_TARGETS` or `NO_HOLDINGS` |
| `SIP_DELAYED` | Portfolio | Any installment `pending` older than `SIP_PENDING_GRACE_DAYS` (7 days) | `pending_delayed == 0` across all SIPs | User-`skipped` installments **never** trigger |
| `GOAL_OFF_TRACK` | Goal | Goal status is `off_track` or `past_due` | Goal status is `on_track` or `achieved` | Goal missing / skipped |

Each user may configure up to `MAX_ALERT_RULES_PER_USER` (`30`) rules, with uniqueness enforced across `(user_id, rule_type, portfolio_id, goal_id)` using PostgreSQL `UNIQUE NULLS NOT DISTINCT`.

---

## 2. Deduplication State Machine & Timelines

The pure transition engine (`apps/api/app/services/alert_state.py`) tracks at most one open `alert_events` row (`resolved_at IS NULL`) per rule:

1. **No open event + breached** -> **OPEN**: inserts one open incident (enforced concurrently via partial unique index + `ON CONFLICT DO NOTHING`) and creates an unread in-app notification + delivery jobs.
2. **Open event + still breached**:
   - Within `7` days of `last_notified_at` -> **NOOP** (updates `last_value` silently).
   - At least `7` days (`>= 168h`) after `last_notified_at` -> **RE-NOTIFY** (atomic compare-and-set on `last_notified_at`, creates one notification).
3. **Open event + cleared** -> **RESOLVE**: sets `resolved_at` silently without sending a notification.
4. **Skipped** (`None`) -> **SKIP**: leaves open/closed state unchanged.

Example `DRIFT_ABOVE` timeline (`threshold = 5.00%`, hysteresis `0.50%`, cooldown `7d`):
- Day 1 `5.20%` (`>= 5.00%`) -> **OPEN** + notification
- Day 2 `4.80%` (`>= 4.50%` hysteresis floor) -> **NOOP** (incident stays open)
- Day 4 `4.40%` (`< 4.50%`) -> **RESOLVE** silently
- Day 5 `5.10%` (`>= 5.00%`) -> **OPEN** new incident + notification (regardless of cooldown since previous incident closed)
- Day 6..11 `5.50%` -> **NOOP**; Day 12 (`5 + 7 = 12`) `5.50%` -> **RE-NOTIFY**

---

## 3. Celery Beat Schedule & Fault Isolation

- `evaluate-alerts-morning`: `01:45 UTC` (`07:15 IST`), task `evaluate_alerts`
- `evaluate-alerts-evening`: `17:45 UTC` (`23:15 IST`), task `evaluate_alerts`

Evaluation holds a distributed Redis lock (`lock:evaluate_alerts`), iterates enabled-rule users in batches of 50 with bounded SQL queries per user, and isolates per-user exceptions so one failing user never halts remaining users.

---

## 4. Webhook Delivery, Retries & HMAC Signing

Up to `MAX_WEBHOOKS_PER_USER` (`3`) webhook channels can be added per user. Secrets are derived deterministically via `HMAC-SHA256(WEBHOOK_SIGNING_KEY, f"{channel_id}:v{secret_version}")` (`signing_secret` is returned only on `POST /alerts/channels` and `POST /alerts/channels/{id}/rotate-secret`).

### Retry Policy
- Worker task `deliver_notification_delivery`: up to `3` attempts (`ALERT_DELIVERY_MAX_ATTEMPTS = 3`), backoff `[60s, 300s, 1800s]` on timeouts, transport errors, `429`, or `5xx`.
- Any `3xx` redirect (`follow_redirects=False`) or non-`429` `4xx` response fails immediately on attempt `1`.
- Responses are streamed without reading response bodies.
- Logs record channel ID, destination host, status code, and reason code — **never** full URL paths/tokens, signing secrets, or notification message text.

### Webhook JSON Payload & `X-FolioPilot-Signature` Verification

Every request sends `X-FolioPilot-Signature: t=<unix_ts>,v1=<hex_hmac_sha256>` where the signed string is `f"{unix_ts}.{raw_utf8_body}"`. Reject stale timestamps (`|now - t| > 300s`) and compare digests in constant time.

#### Python Verification Example

```python
import hashlib
import hmac
import time


def verify_foliopilot_signature(secret: str, header: str, raw_body: bytes, max_age_s: int = 300) -> bool:
    parts = dict(item.split("=", 1) for item in header.split(",") if "=" in item)
    ts_str = parts.get("t", "")
    sig_hex = parts.get("v1", "")
    if not ts_str.isdigit() or not sig_hex:
        return False
    ts = int(ts_str)
    if abs(int(time.time()) - ts) > max_age_s:
        return False
    signed_payload = f"{ts}.".encode() + raw_body
    expected = hmac.new(secret.encode(), signed_payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig_hex, expected)
```

#### JavaScript / Node Verification Example

```js
import crypto from "node:crypto";

export function verifyFolioPilotSignature(secret, header, rawBodyBuffer, maxAgeSec = 300) {
  const parts = Object.fromEntries(
    String(header || "")
      .split(",")
      .map((kv) => kv.split("=", 2))
      .filter((p) => p.length === 2),
  );
  const ts = Number(parts.t);
  if (!Number.isInteger(ts) || !parts.v1) return false;
  if (Math.abs(Math.floor(Date.now() / 1000) - ts) > maxAgeSec) return false;

  const expected = crypto
    .createHmac("sha256", secret)
    .update(`${ts}.`)
    .update(rawBodyBuffer)
    .digest("hex");

  const a = Buffer.from(parts.v1, "hex");
  const b = Buffer.from(expected, "hex");
  return a.length === b.length && crypto.timingSafeEqual(a, b);
}
```

### SSRF Defenses & Residual Risk
- Outside `ENVIRONMENT=development`: strictly `https://` and port `443` only (`http://` allowed in `development`).
- Blocks credentials (`user:pass@`), URL fragments, `.localhost`/`.local` suffixes, literal private/loopback/link-local/unspecified/multicast IPs, cloud metadata IPs (`169.254.169.254`, `100.100.100.200`, `fd00:ec2::254`), and IPv4-mapped IPv6 addresses (`::ffff:127.0.0.1`).
- Resolves **every** A/AAAA DNS record both on channel creation and immediately pre-send; if any resolved IP is non-global, the send aborts before connecting (`ssrf:*`).
- **Residual risk**: Without OS-level packet filtering or connecting directly to the pinned resolved IP while overriding SNI/Host, a narrow TOCTOU window remains between the pre-send `getaddrinfo` check and `httpx` opening the TCP socket against an adversarial sub-second TTL DNS server. `follow_redirects=False` blocks redirect pivots cleanly.

---

## 5. Account-Only Email Delivery (`EMAIL_PROVIDER=smtp`)

- Disabled by default (`EMAIL_PROVIDER=none`, returning `503 EMAIL_NOT_CONFIGURED` on creation/test and showing a status notice in UI).
- When `EMAIL_PROVIDER=smtp`, requires `SMTP_HOST`, `SMTP_PORT`, and `EMAIL_FROM` (`SMTP_USE_TLS=true` uses STARTTLS on non-465 ports and implicit SSL on port 465).
- Always sends strictly to the signed-in user's account email address (`users.email`), enforcing `ALERT_EMAILS_PER_USER_PER_DAY` (`5`) per UTC/IST day (`suppressed` once reached).
- **Operational caveat**: Current user registration does not enforce email ownership verification yet, so operators enabling SMTP in multi-tenant environments should ensure registered emails are verified or add SMTP bounce handling before public exposure.

---

## 6. Limits, Rate Limits & Local Testing

- Rules cap: `30` per user (`409 ALERT_RULE_LIMIT_REACHED`); notifications retained: newest `500` per user; webhooks cap: `3` per user (`409 CHANNEL_LIMIT_REACHED`).
- Manual evaluation (`POST /api/v1/alerts/evaluate`): `3/hour` per user (`429 RATE_LIMITED` + `Retry-After`).
- Channel test (`POST /api/v1/alerts/channels/{id}/test`): `5/hour` per user (`429 RATE_LIMITED` + `Retry-After`).
- General alerts API routes: `120/min` per user, all returning `Cache-Control: no-store`.
- Automated backend tests use `httpx.MockTransport`, injectable DNS resolvers, and `FakeEmailSender` with zero network calls or real SMTP traffic.
