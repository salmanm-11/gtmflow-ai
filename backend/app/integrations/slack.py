"""Slack incoming-webhook sender."""

import httpx

from app.core.config import get_settings
from app.core.errors import IntegrationError, IntegrationNotConfigured
from app.models import Notification


def escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_message(n: Notification) -> dict:
    lines = [f"*{escape(n.title)}*"]
    lines += [f"*{escape(str(k))}:* {escape(str(v))}" for k, v in n.fields.items()]
    if n.body:
        lines.append(escape(n.body))
    if n.link:
        lines.append(f"<{get_settings().frontend_url.rstrip('/')}{n.link}|Open in GTMFlow AI>")
    return {"text": n.title, "blocks": [
        {"type": "section", "text": {"type": "mrkdwn", "text": "\n".join(lines)[:2900]}}]}


def send(n: Notification, transport: httpx.BaseTransport | None = None) -> None:
    url = get_settings().slack_webhook_url
    if not url:
        raise IntegrationNotConfigured("SLACK_WEBHOOK_URL is not set", provider="slack")
    try:
        with httpx.Client(timeout=10, transport=transport) as http:
            response = http.post(url, json=build_message(n))
    except httpx.HTTPError as exc:
        raise IntegrationError(f"Slack is unreachable ({type(exc).__name__})", retryable=True, provider="slack") from exc
    if response.status_code != 200:
        after = response.headers.get("retry-after", "")
        raise IntegrationError(f"Slack returned HTTP {response.status_code}", provider="slack",
                               retryable=response.status_code == 429 or response.status_code >= 500,
                               retry_after=float(after) if after.isdigit() else None)
