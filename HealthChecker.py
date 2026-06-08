import os
import json
import time
import threading
import smtplib
from email.message import EmailMessage
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

def load_servers(config_path: str = "servers.json") -> list[str]:
    env_value = os.environ.get("SERVERS")
    if env_value:
        servers = [url.strip() for url in env_value.split(",") if url.strip()]
        print(f"Loaded {len(servers)} server(s) from environment variable.")
        return servers

    if os.path.exists(config_path):
        with open(config_path) as f:
            data = json.load(f)
        servers = data.get("servers", [])
        print(f"Loaded {len(servers)} server(s) from {config_path}.")
        return servers

    raise FileNotFoundError(
        "No server list found. "
        "Set the SERVERS environment variable or provide a servers.json file."
    )

SLOW_THRESHOLD_MS = 500
TIMEOUT_SECONDS   = 10
MAX_RETRIES       = 2


def check_server(url: str) -> dict:
    last_error = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            start = time.monotonic()
            response = requests.get(url, timeout=TIMEOUT_SECONDS)
            elapsed_ms = (time.monotonic() - start) * 1000

            healthy = 200 <= response.status_code < 300

            json_ok = False
            if healthy:
                try:
                    body = response.json()
                    if isinstance(body, dict) and body.get("status") == "ok":
                        json_ok = True
                except (ValueError, AttributeError):
                    pass

            slow = elapsed_ms > SLOW_THRESHOLD_MS

            return {
                "url":         url,
                "status_code": response.status_code,
                "response_ms": round(elapsed_ms),
                "healthy":     healthy,
                "slow":        slow,
                "json_ok":     json_ok,
            }

        except requests.Timeout:
            last_error = "TIMEOUT"
        except requests.RequestException as exc:
            last_error = str(exc)

        if attempt < MAX_RETRIES:
            time.sleep(0.5)

    return {
        "url":         url,
        "status_code": None,
        "response_ms": None,
        "healthy":     False,
        "slow":        False,
        "json_ok":     False,
        "error":       last_error,
    }

def format_result(result: dict) -> str:
    url   = result["url"]
    error = result.get("error")

    if error == "TIMEOUT":
        return f"{url:<45} — TIMEOUT"

    if error:
        return f"{url:<45} — ERROR: {error}"

    code = result["status_code"]
    ms   = result["response_ms"]

    status_label = "OK" if result["healthy"] else "DOWN"
    line = f"{url:<45} — {status_label} ({code}) — {ms}ms"

    tags = []
    if result["slow"]:
        tags.append("slow")
    if result["json_ok"]:
        tags.append("json_ok")
    if tags:
        line += f"  [{', '.join(tags)}]"

    return line

failed_services: list[str] = []
_lock = threading.Lock()


def _record_if_failed(result: dict) -> None:
    if not result["healthy"]:
        with _lock:
            failed_services.append(result["url"])

def check_all_servers(servers: list[str]) -> list[dict]:
    results = []
    with ThreadPoolExecutor(max_workers=10) as executor:
        future_to_url = {executor.submit(check_server, url): url for url in servers}
        for future in as_completed(future_to_url):
            result = future.result()
            results.append(result)
    return results

def send_alert(failed: list[str]) -> None:
    sender = os.environ.get("ALERT_FROM")
    recipient = os.environ.get("ALERT_TO")

    if not sender or not recipient:
        print(
            "\n[Alert] Email alerts skipped — "
            "set ALERT_FROM and ALERT_TO to enable them."
        )
        return

    smtp_host = os.environ.get("ALERT_SMTP", "localhost")
    smtp_port = int(os.environ.get("ALERT_PORT", 587))
    username  = os.environ.get("ALERT_USER")
    password  = os.environ.get("ALERT_PASS")

    body = "The following services failed their health check:\n\n"
    body += "\n".join(f"  • {url}" for url in failed)
    body += "\n\nPlease investigate immediately."

    msg = EmailMessage()
    msg["Subject"] = f"[Health Checker] {len(failed)} service(s) down"
    msg["From"]    = sender
    msg["To"]      = recipient
    msg.set_content(body)

    try:
        with smtplib.SMTP(smtp_host, smtp_port) as server:
            server.ehlo()
            server.starttls()
            if username and password:
                server.login(username, password)
            server.send_message(msg)
        print(f"\n[Alert] Email sent to {recipient}.")
    except Exception as exc:
        print(f"\n[Alert] Failed to send email: {exc}")

def main():
    servers = load_servers()
    print(f"\nChecking {len(servers)} server(s)...\n")
    results = check_all_servers(servers)

    for result in results:
        print(format_result(result))
        _record_if_failed(result)

    print()
    if failed_services:
        print("Failed services: " + ", ".join(failed_services))
        send_alert(failed_services)
    else:
        print("All services are healthy.")


if __name__ == "__main__":
    main()