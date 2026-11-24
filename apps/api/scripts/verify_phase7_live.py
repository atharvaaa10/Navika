"""
scripts/verify_phase7_live.py
FolioPilot Phase 7: Live End-to-End AI Assistant Integration Verification.

Executes live HTTP and SSE requests against the running API container:
1. User registration & authentication
2. Status check (/api/v1/assistant/status)
3. Conversation creation
4. Streaming message dispatch over SSE with FakeClient
5. Conversation detail retrieval & history verification
6. Natural-language goal parsing (/api/v1/assistant/parse-goal)
7. Usage tracking & PostgreSQL latency percentiles (/api/v1/assistant/usage)
8. Security & isolation checks (cross-user access returns 404)
9. Header inspection (Cache-Control: no-store)
"""

import json
import sys
import uuid

import httpx

BASE_URL = "http://localhost:8000"


def print_comparison(label: str, expected: str, actual: str) -> None:
    print(f"[{label}] Expected: {expected} | Actual: {actual}")


def main() -> int:
    # Clear registration rate limit for test verifier
    try:
        import redis

        r = redis.Redis(host="redis", port=6379, db=0)
        for k in r.keys("rl:reg_ip:*"):
            r.delete(k)
    except Exception:
        pass

    client = httpx.Client(base_url=BASE_URL, timeout=30.0)

    # 1. Register Test User & Auth
    print("\n--- 1. Register Test User & Auth ---")
    uid = uuid.uuid4().hex[:8]
    email = f"live_p7_{uid}@example.com"
    reg_resp = client.post(
        "/api/v1/auth/register", json={"email": email, "password": "Password123!"}
    )
    print_comparison("Registration Status", "201", str(reg_resp.status_code))
    token = reg_resp.json()["data"]["access_token"]
    auth_headers = {"Authorization": f"Bearer {token}"}

    # 2. Status Check
    print("\n--- 2. Assistant Status Check ---")
    resp = client.get("/api/v1/assistant/status", headers=auth_headers)
    print_comparison("Status Code", "200", str(resp.status_code))
    status_data = resp.json().get("data", {})
    print_comparison("Configured", "True", str(status_data.get("configured")))
    print_comparison("Provider", "fake", str(status_data.get("provider")))
    status_cache = resp.headers.get("Cache-Control", "")
    print_comparison(
        "Status Cache-Control Contains no-store", "True", str("no-store" in status_cache)
    )

    # 3. Create Conversation
    print("\n--- 3. Create Conversation ---")
    conv_resp = client.post(
        "/api/v1/assistant/conversations",
        headers=auth_headers,
        json={"title": "Test AI Turn"},
    )
    print_comparison("Create Conversation Status", "201", str(conv_resp.status_code))
    conv_id = conv_resp.json()["data"]["id"]
    print_comparison("Conversation ID Generated", "True", str(bool(conv_id)))

    # 4. Stream Message over SSE
    print("\n--- 4. Stream Message via SSE ---")
    stream_events = []
    with client.stream(
        "POST",
        f"/api/v1/assistant/conversations/{conv_id}/messages",
        headers=auth_headers,
        json={"content": "What is my portfolio valuation?"},
    ) as stream_resp:
        print_comparison("Stream Status Code", "200", str(stream_resp.status_code))
        cache_control = stream_resp.headers.get("Cache-Control", "")
        print_comparison(
            "Stream Cache-Control Contains no-store", "True", str("no-store" in cache_control)
        )
        content_type = stream_resp.headers.get("Content-Type", "")
        print_comparison(
            "Content-Type Header", "text/event-stream", content_type.split(";")[0].strip()
        )

        buffer = ""
        current_event_name = "message"
        for chunk in stream_resp.iter_text():
            buffer += chunk
            while "\n\n" in buffer:
                block, buffer = buffer.split("\n\n", 1)
                for line in block.splitlines():
                    if line.startswith("event: "):
                        current_event_name = line[7:].strip()
                    elif line.startswith("data: "):
                        data_str = line[6:].strip()
                        try:
                            parsed_data = json.loads(data_str)
                            stream_events.append({"event": current_event_name, "data": parsed_data})
                        except Exception:
                            pass

    event_names = [ev.get("event") for ev in stream_events]
    print_comparison("Received Events Count > 0", "True", str(len(stream_events) > 0))
    print_comparison("Contains 'text_delta' Event", "True", str("text_delta" in event_names))
    print_comparison(
        "Contains 'message_complete' Event", "True", str("message_complete" in event_names)
    )

    # 5. Conversation Detail & History
    print("\n--- 5. Conversation History Retrieval ---")
    detail_resp = client.get(f"/api/v1/assistant/conversations/{conv_id}", headers=auth_headers)
    print_comparison("Get Conversation Status", "200", str(detail_resp.status_code))
    messages = detail_resp.json()["data"]["messages"]
    print_comparison("Messages Stored Count", "2", str(len(messages)))
    if len(messages) >= 2:
        print_comparison("First Message Role", "user", messages[0]["role"])
        print_comparison("Second Message Role", "assistant", messages[1]["role"])

    # 6. Natural Language Goal Parsing
    print("\n--- 6. Natural-Language Goal Parsing ---")
    goal_resp = client.post(
        "/api/v1/assistant/parse-goal",
        headers=auth_headers,
        json={"text": "I want to accumulate 10 lakhs for buying an electric car in 3 years"},
    )
    print_comparison("Goal Parse Status", "200", str(goal_resp.status_code))
    goal_data = goal_resp.json().get("data", {})
    print_comparison("Parsed Target Amount", "1000000.00", str(goal_data.get("target_amount")))
    print_comparison("Target Date Present", "True", str(bool(goal_data.get("target_date"))))

    # 7. Usage Tracking & Percentile Auditing
    print("\n--- 7. Usage Tracking & Auditing ---")
    usage_resp = client.get("/api/v1/assistant/usage", headers=auth_headers)
    print_comparison("Usage Status Code", "200", str(usage_resp.status_code))
    usage_data = usage_resp.json().get("data", {})
    print_comparison("Total Requests >= 2", "True", str(usage_data.get("total_requests", 0) >= 2))
    print_comparison(
        "P50 Latency Present", "True", str(usage_data.get("p50_latency_ms") is not None)
    )
    print_comparison(
        "P95 Latency Present", "True", str(usage_data.get("p95_latency_ms") is not None)
    )

    # 8. Cross-User Security Check
    print("\n--- 8. Cross-User Isolation (Return 404) ---")
    uid2 = uuid.uuid4().hex[:8]
    other_reg = client.post(
        "/api/v1/auth/register",
        json={"email": f"other_{uid2}@example.com", "password": "Password123!"},
    )
    other_token = other_reg.json()["data"]["access_token"]
    other_headers = {"Authorization": f"Bearer {other_token}"}

    sec_resp = client.get(f"/api/v1/assistant/conversations/{conv_id}", headers=other_headers)
    print_comparison("Cross-User Conversation Access Status", "404", str(sec_resp.status_code))

    print("\nLive Phase 7 verification complete.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
