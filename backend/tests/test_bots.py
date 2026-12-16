import hashlib
import hmac
import json
from contextlib import nullcontext

from fastapi.testclient import TestClient

from app import bots
from app.main import app

client = TestClient(app)


def test_telegram_webhook_rejects_wrong_secret(monkeypatch):
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "expected")
    response = client.post("/webhooks/telegram", headers={"X-Telegram-Bot-Api-Secret-Token": "wrong"}, json={})
    assert response.status_code == 403


def test_telegram_webhook_queues_only_private_updates(monkeypatch):
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "expected")
    queued = []
    monkeypatch.setattr(bots, "_enqueue", lambda channel, payload: queued.append((channel, payload)))
    headers = {"X-Telegram-Bot-Api-Secret-Token": "expected"}
    response = client.post("/webhooks/telegram", headers=headers, json={
        "update_id": 42,
        "message": {"message_id": 7, "text": "/help", "chat": {"id": 8, "type": "private"}},
    })
    assert response.status_code == 200
    assert queued == [("telegram", {"update_id": 42, "message": {"message_id": 7, "text": "/help", "chat": {"id": 8, "type": "private"}}})]

    group = client.post("/webhooks/telegram", headers=headers, json={
        "update_id": 43,
        "message": {"message_id": 8, "text": "/help", "chat": {"id": -1, "type": "group"}},
    })
    assert group.status_code == 200
    assert len(queued) == 1


def test_whatsapp_verifies_raw_body_and_queues_message(monkeypatch):
    secret = "app-secret"
    monkeypatch.setenv("WHATSAPP_APP_SECRET", secret)
    queued = []
    monkeypatch.setattr(bots, "_enqueue", lambda channel, payload: queued.append((channel, payload)))
    payload = {"entry": [{"changes": [{"value": {"messages": [
        {"id": "wamid-1", "from": "15551234567", "text": {"body": "help"}}
    ]}}]}]}
    body = json.dumps(payload).encode()
    signature = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    response = client.post("/webhooks/whatsapp", content=body, headers={"X-Hub-Signature-256": signature})
    assert response.status_code == 200
    assert len(queued) == 1
    assert queued[0][0] == "whatsapp"
    assert bots._whatsapp_messages(queued[0][1]) == [("15551234567", "wamid-1", "help")]


def test_whatsapp_rejects_invalid_signature(monkeypatch):
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "app-secret")
    response = client.post("/webhooks/whatsapp", content=b"{}", headers={"X-Hub-Signature-256": "sha256=bad"})
    assert response.status_code == 403


def test_whatsapp_webhook_splits_batched_messages(monkeypatch):
    secret = "app-secret"
    monkeypatch.setenv("WHATSAPP_APP_SECRET", secret)
    queued = []
    monkeypatch.setattr(bots, "_enqueue", lambda channel, payload: queued.append((channel, payload)))
    payload = {"entry": [{"changes": [{"value": {"messages": [
        {"id": "wamid-1", "from": "15551234567", "text": {"body": "help"}},
        {"id": "wamid-2", "from": "15551234567", "text": {"body": "tasks"}},
    ]}}]}]}
    body = json.dumps(payload).encode()
    signature = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    response = client.post("/webhooks/whatsapp", content=body, headers={"X-Hub-Signature-256": signature})
    assert response.status_code == 200
    assert len(queued) == 2
    assert [bots._whatsapp_messages(item[1])[0][1] for item in queued] == ["wamid-1", "wamid-2"]


def test_whatsapp_delivery_builds_usable_button_replies(monkeypatch):
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN", "test-token")
    monkeypatch.setenv("WHATSAPP_PHONE_NUMBER_ID", "phone-id")
    requests = []
    monkeypatch.setattr(bots.urllib.request, "urlopen", lambda request, timeout: (requests.append(request), nullcontext())[1])
    bots._send("whatsapp", "15551234567", "GridShift commands are ready.")
    payload = json.loads(requests[0].data)
    buttons = payload["interactive"]["action"]["buttons"]
    assert [button["reply"]["id"] for button in buttons] == ["tasks", "optimize", "schedule"]


def test_common_read_command_matches_across_channels(monkeypatch):
    workspace = {"workflow": {"tasks": [{"id": "t1", "title": "Pack", "duration_minutes": 30}]}}
    monkeypatch.setattr(bots, "_workspace", lambda *_: workspace)
    assert bots.handle_message("telegram", "tg-user", "tasks") == bots.handle_message("whatsapp", "wa-user", "tasks")


def test_csv_import_only_changes_historical_context(monkeypatch):
    start = "2026-12-16T08:00:00+05:30"
    workspace = {"workflow": {"horizon_start": start, "horizon_hours": 8, "tasks": [], "outages": [], "historical_hourly_risk": {}}, "schedule": None, "version": 1}
    saved = []
    monkeypatch.setattr(bots, "_workspace", lambda *_: workspace)
    monkeypatch.setattr(bots, "_save", lambda _channel, _user, value: saved.append(value.copy()))
    content = b"Date,Outage_Start_Time,Outage_End_Time\n16-12-2026,10:00,11:00\n"
    reply = bots._import_csv("telegram", "user", content, "reports.csv")
    assert "Imported 1 historical report rows" in reply
    assert workspace["workflow"]["outages"] == []
    assert workspace["imported_report_count"] == 1
    assert workspace["workflow"]["historical_hourly_risk"][10] == 100
    assert saved


def test_guided_task_entry_persists_draft_and_requires_confirmation(monkeypatch):
    workspace = {"workflow": bots._demo_workflow(), "schedule": None, "version": 1}
    monkeypatch.setattr(bots, "_workspace", lambda *_: workspace)
    monkeypatch.setattr(bots, "_save", lambda *_: None)
    first = bots.handle_message("telegram", "user", "task add")
    assert first == "What is the task called?"
    answers = ["Ship customer orders", "45", "4", "2026-12-16T17:00:00+05:30", "prep", "Asha", "no", "15"]
    for answer in answers:
        reply = bots.handle_message("telegram", "user", answer)
    assert "Reply yes or no" in reply
    assert len(workspace["workflow"]["tasks"]) == 5
    bots.handle_message("telegram", "user", "yes")
    assert len(workspace["workflow"]["tasks"]) == 6
    assert workspace["workflow"]["tasks"][-1]["title"] == "Ship customer orders"
    assert workspace["schedule"] is None


def test_start_creates_an_empty_private_workspace(monkeypatch):
    saved = []
    monkeypatch.setattr(bots, "_workspace", lambda *_: None)
    monkeypatch.setattr(bots, "_save", lambda _channel, _user, value: saved.append(value))
    response = bots.handle_message("telegram", "user", "/start")
    assert "private workspace is ready" in response
    assert saved[0]["workflow"]["tasks"] == []
    assert saved[0]["workflow"]["horizon_hours"] == 12


def test_empty_workspace_cannot_be_optimized(monkeypatch):
    workspace = bots._empty_workspace()
    monkeypatch.setattr(bots, "_workspace", lambda *_: workspace)
    assert "Add at least one task" in bots.handle_message("whatsapp", "user", "optimize")


def test_export_omits_server_identity_and_internal_draft(monkeypatch):
    workspace = {**bots._empty_workspace(), "storage_key": "identity:private-user",
                 "draft": {"secret": "unfinished"}, "version": 5}
    monkeypatch.setattr(bots, "_workspace", lambda *_: workspace)
    exported = bots.handle_message("telegram", "user", "export")
    payload = json.loads(exported.removeprefix("__EXPORT__"))
    assert payload["schema_version"] == 1
    assert "storage_key" not in payload
    assert "draft" not in payload


def test_cancel_guided_outage_draft_keeps_workspace_unchanged(monkeypatch):
    workspace = {"workflow": bots._demo_workflow(), "schedule": None, "version": 1}
    original_outages = list(workspace["workflow"]["outages"])
    monkeypatch.setattr(bots, "_workspace", lambda *_: workspace)
    monkeypatch.setattr(bots, "_save", lambda *_: None)
    assert "When does the outage start" in bots.handle_message("telegram", "user", "outage add")
    assert "When does it end" in bots.handle_message("telegram", "user", "2026-12-16T10:00:00+05:30")
    assert bots.handle_message("telegram", "user", "cancel") == "Entry cancelled."
    assert workspace["workflow"]["outages"] == original_outages
