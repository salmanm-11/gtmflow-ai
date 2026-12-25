import json
import time
from uuid import UUID

import httpx
import pytest
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.errors import IntegrationError
from app.core.security import hubspot_signature_v3, sign_payload
from app.integrations import slack
from app.models import BuyingSignal, DeadLetter, ErrorLog, Lead, Notification, WebhookEvent

LEAD = {"first_name": "Ada", "last_name": "Okafor", "email": "ada@aster.example.com", "company": "Aster", "job_title": "CEO"}


def send(api, payload, event="evt-1", *, secret=None, ts=None, workspace=None):
    details, body, ts = api.ok("GET", "/settings/webhook"), json.dumps(payload).encode(), ts or str(int(time.time()))
    return api.client.post("/api/v1/webhooks/leads", content=body, headers={
        "X-Workspace": workspace or details["workspace"], "X-Timestamp": ts, "X-Event-Id": event, "X-Signature": sign_payload(secret or details["secret"], ts, body)})


def test_lead_webhook_creates_lead_and_signal_once(api, db):
    payload = LEAD | {"signal_type": "demo_request", "signal_description": "Asked for a demo"}
    assert send(api, payload).json() == {"status": "accepted"}
    assert send(api, payload).json() == {"status": "duplicate"}
    assert db.scalar(select(func.count()).select_from(Lead)) == 1 and db.scalar(select(func.count()).select_from(BuyingSignal)) == 1
    assert db.scalar(select(WebhookEvent.status)) == "processed" and db.scalar(select(Lead.source)) == "webhook"
    send(api, payload, "evt-2")  # a new event for a known person adds a signal, not a lead
    assert db.scalar(select(func.count()).select_from(Lead)) == 1 and db.scalar(select(func.count()).select_from(BuyingSignal)) == 2


@pytest.mark.parametrize("kw", [{"secret": "wrong"}, {"ts": "1000"}, {"ts": "abc"}, {"workspace": "missing"}])
def test_bad_signatures_are_rejected(api, db, kw):
    assert send(api, LEAD, **kw).status_code == 401
    assert db.scalar(select(func.count()).select_from(WebhookEvent)) == 0


def test_invalid_payloads(api, db):
    assert send(api, [1]).status_code == 422 and send(api, LEAD, event="").status_code == 422
    assert send(api, {"first_name": "x"}).status_code == 202
    event = db.scalar(select(WebhookEvent))
    assert event.status == "failed" and "Email is missing" in event.error


def hubspot_event(live, events, **headers):
    body, ts = json.dumps(events).encode(), str(int(time.time() * 1000))
    uri = f"{get_settings().public_api_url}/api/v1/webhooks/hubspot"
    signature = hubspot_signature_v3("test-client-secret", "POST", uri, body, ts)
    return live.client.post("/api/v1/webhooks/hubspot", content=body, headers={"X-HubSpot-Signature-v3": signature, "X-HubSpot-Request-Timestamp": ts} | headers)


def test_hubspot_signature_matches_documented_scheme():
    import base64
    import hashlib
    import hmac

    raw = 'POSThttps://a.example.com/hook?x=a:b[{"a":1}]1700000000000'
    want = base64.b64encode(hmac.new(b"s", raw.encode(), hashlib.sha256).digest()).decode()
    assert hubspot_signature_v3("s", "post", "https://a.example.com/hook?x=a%3Ab", b'[{"a":1}]', "1700000000000") == want


def test_hubspot_webhook_fetches_record_and_ignores_repeats(live, monkeypatch, db):
    from app.integrations.crm import HubSpotAdapter
    from tests.test_crm_sync import HubSpot

    server = HubSpot()
    monkeypatch.setattr("app.services.crm.HubSpotAdapter", lambda: HubSpotAdapter(server.transport))
    rid = server.add("contacts", {"email": "mei@lumen.example.com", "firstname": "Mei"})
    event = {"eventId": 1, "subscriptionType": "contact.creation", "objectId": int(rid), "occurredAt": 1}
    assert hubspot_event(live, [event, event]).json() == {"accepted": 1, "duplicates": 1}
    assert live.ok("GET", "/contacts?q=mei")["total"] == 1
    assert hubspot_event(live, [event], **{"X-HubSpot-Signature-v3": "bad"}).status_code == 401
    hubspot_event(live, [event | {"eventId": 2, "subscriptionType": "contact.deletion"}])
    assert set(db.scalars(select(WebhookEvent.status))) == {"processed"}


def test_hubspot_webhook_is_closed_without_secret(api):
    assert api.client.post("/api/v1/webhooks/hubspot", content=b"[]").status_code == 401


# --- Slack ---
def enable(api, events=("buying_signal", "automation")):
    api.ok("PUT", "/settings/notifications", json={"slack_enabled": True, "slack_events": list(events)})


def test_slack_is_off_by_default_and_simulated_in_demo(api, db):
    assert "off" in api.ok("POST", "/settings/notifications/test")["message"]
    enable(api)
    time.sleep(1)  # the test alert key has one-second precision
    assert "simulated" in api.ok("POST", "/settings/notifications/test")["message"]
    assert set(db.scalars(select(Notification.slack_status))) == {"disabled", "simulated"}


def test_slack_message_is_sent_and_escaped(live, db, monkeypatch):
    sent = []
    real = slack.send
    transport = httpx.MockTransport(lambda r: sent.append(json.loads(r.content)) or httpx.Response(200))
    monkeypatch.setattr(slack, "send", lambda n: real(n, transport))
    enable(live)
    lead = live.lead(company="Aster Cloud", industry="SaaS")
    live.ok("POST", "/signals", json={"account_id": lead["account_id"], "lead_id": lead["id"], "signal_type": "demo_request", "description": "<!channel> demo", "confidence": "high"})
    text = sent[0]["blocks"][0]["text"]["text"]
    assert "Aster Cloud" in text and "*Lead Score:*" in text and f"/leads/{lead['id']}" in text and "<!channel>" not in text
    assert db.scalar(select(Notification.slack_status).where(Notification.event == "buying_signal")) == "sent"
    # Gemini is offline in tests, which also proves that an AI outage does not hide the alert.
    assert db.scalar(select(ErrorLog.message)) == "Tests must not call Gemini"


def test_slack_failure_goes_to_dead_letters_and_can_be_replayed(live, db, monkeypatch):
    def fail(_):
        raise IntegrationError("Slack returned HTTP 500", retryable=True)

    monkeypatch.setattr(slack, "send", fail)
    enable(live)
    live.ok("POST", "/settings/notifications/test")
    letter = db.scalar(select(DeadLetter))
    assert letter.task == "send_slack" and letter.attempts == 4
    monkeypatch.setattr(slack, "send", lambda n: None)
    live.ok("POST", f"/monitoring/dead-letters/{letter.id}/retry")
    assert db.scalar(select(Notification.slack_status).where(Notification.id == UUID(letter.payload["notification_id"]))) == "sent"
    assert live("POST", f"/monitoring/dead-letters/{letter.id}/retry").status_code == 422


@pytest.mark.parametrize("status,retryable", [(429, True), (500, True), (404, False)])
def test_slack_errors(live, status, retryable):
    n = Notification(title="T", body="", fields={}, link=None)
    with pytest.raises(IntegrationError) as caught:
        slack.send(n, httpx.MockTransport(lambda r: httpx.Response(status)))
    assert caught.value.retryable is retryable
