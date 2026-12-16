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


def test_reply_is_durable_write_in_bot_transaction(monkeypatch):
    monkeypatch.setenv("BOT_WORKSPACES_TABLE", "workspaces")
    token = bots._begin_bot_transaction()
    try:
        bots._enqueue_reply("telegram", "chat-1", "done", "event-1")
        operation, request = bots._BOT_TX.get()[0]
        assert operation == "Put"
        assert request["TableName"] == "workspaces"
        reply = json.loads(request["Item"]["reply_json"])
        assert reply["reply_id"] == hashlib.sha256(b"telegram:event-1").hexdigest()
        assert reply["text"] == "done"
    finally:
        bots._end_bot_transaction(token)


def test_link_voice_stores_only_digest_and_scoped_workspace(monkeypatch):
    class Table:
        def put_item(self, **kwargs):
            self.request = kwargs
    table = Table()
    monkeypatch.setattr(bots, "_workspace", lambda *_: {"workflow": {}, "storage_key": "opaque-workspace"})
    monkeypatch.setattr(bots, "_table", lambda: table)
    reply = bots.handle_message("telegram", "owner-7", "link voice")
    item = table.request["Item"]
    assert item["workspace_key"].startswith("voice_claim:")
    assert len(item["workspace_key"].split(":", 1)[1]) == 64
    assert item["owner_identity"] == "telegram:owner-7"
    assert item["target_workspace_key"] == "opaque-workspace"
    assert item["event_expires_at"] > 0
    assert "One-time" in reply
    assert reply.split(": ", 1)[1].split(".", 1)[0] not in item["workspace_key"]


def test_whatsapp_delivery_holds_expired_reply_and_pending_command_retrieves_it(monkeypatch):
    class Table:
        def __init__(self):
            self.items = {}
        def get_item(self, Key, **_kwargs):
            return {"Item": self.items[Key["workspace_key"]]} if Key["workspace_key"] in self.items else {}
        def update_item(self, Key, UpdateExpression, ExpressionAttributeValues, **_kwargs):
            key = Key["workspace_key"]
            item = self.items.setdefault(key, {"workspace_key": key})
            if "list_append" in UpdateExpression:
                rid = ExpressionAttributeValues[":new"][0]
                item["reply_ids"] = [*item.get("reply_ids", []), rid]
                item["event_expires_at"] = ExpressionAttributeValues[":expires"]
            else:
                item["reply_ids"] = ExpressionAttributeValues[":remaining"]
        def delete_item(self, Key, **_kwargs):
            self.items.pop(Key["workspace_key"], None)
    table = Table()
    reply = {"reply_id": "r-1", "channel": "whatsapp", "user_id": "wa-user", "text": "late result"}
    table.items["reply:r-1"] = {"reply_json": json.dumps(reply), "workspace_key": "reply:r-1"}
    monkeypatch.setattr(bots, "_table", lambda: table)
    monkeypatch.setattr(bots.time, "time", lambda: 2_000_000)
    sent = []
    monkeypatch.setattr(bots, "_send", lambda channel, user, text: sent.append((channel, user, text)))
    bots._deliver_reply(reply)
    assert not sent
    assert table.items["pending:whatsapp:wa-user"]["reply_ids"] == ["r-1"]
    assert bots.handle_message("whatsapp", "wa-user", "pending") == "__PENDING__" + json.dumps(reply, separators=(",", ":"))
    table.items["inbound:whatsapp:wa-user"] = {"last_inbound_at": 2_000_000}
    bots._deliver_reply({"reply_id": "r-2", "channel": "whatsapp", "user_id": "wa-user",
                         "text": bots.handle_message("whatsapp", "wa-user", "pending")})
    assert sent == [("whatsapp", "wa-user", "late result")]
    assert "pending:whatsapp:wa-user" not in table.items


def test_ordinary_whatsapp_replies_do_not_replace_pending_pointer(monkeypatch):
    class Table:
        def __init__(self):
            self.items = {"inbound:whatsapp:u": {"last_inbound_at": 3_000}}
        def get_item(self, Key, **_kwargs):
            item = self.items.get(Key["workspace_key"])
            return {"Item": item} if item else {}
        def put_item(self, Item, **_kwargs):
            self.items[Item["workspace_key"]] = Item
        def update_item(self, Key, **_kwargs):
            self.items[Key["workspace_key"]] = {"reply_ids": ["new"]}
    table = Table()
    monkeypatch.setattr(bots, "_table", lambda: table)
    monkeypatch.setattr(bots.time, "time", lambda: 3_001)
    sent = []
    monkeypatch.setattr(bots, "_send", lambda *args: sent.append(args))
    bots._deliver_reply({"reply_id": "new", "channel": "whatsapp", "user_id": "u", "text": "normal"})
    assert sent == [("whatsapp", "u", "normal")]
    assert "pending:whatsapp:u" not in table.items


def test_multiple_withheld_replies_are_fifo_and_consumed_one_at_a_time(monkeypatch):
    class Table:
        def __init__(self):
            self.items = {}
        def get_item(self, Key, **_kwargs):
            item = self.items.get(Key["workspace_key"])
            return {"Item": item} if item else {}
        def update_item(self, Key, ExpressionAttributeValues, UpdateExpression, **_kwargs):
            key = Key["workspace_key"]
            item = self.items.setdefault(key, {"workspace_key": key})
            if "list_append" in UpdateExpression:
                item["reply_ids"] = [*item.get("reply_ids", []), *ExpressionAttributeValues[":new"]]
                item["event_expires_at"] = ExpressionAttributeValues[":expires"]
            else:
                item["reply_ids"] = ExpressionAttributeValues[":remaining"]
        def delete_item(self, Key, **_kwargs):
            self.items.pop(Key["workspace_key"], None)
    table = Table()
    monkeypatch.setattr(bots, "_table", lambda: table)
    monkeypatch.setattr(bots.time, "time", lambda: 50_000)
    for reply_id, text in (("first", "older"), ("second", "newer")):
        reply = {"reply_id": reply_id, "channel": "whatsapp", "user_id": "u", "text": text}
        table.items[f"reply:{reply_id}"] = {"reply_json": json.dumps(reply)}
        bots._append_pending_reply(reply)
    assert bots._pending_chat_reply("whatsapp", "u")["reply_id"] == "first"
    bots._consume_pending_reply("whatsapp", "u", "first")
    assert bots._pending_chat_reply("whatsapp", "u")["reply_id"] == "second"
    bots._consume_pending_reply("whatsapp", "u", "second")
    assert bots._pending_chat_reply("whatsapp", "u") is None


def test_event_completion_is_fenced_by_current_lease_token(monkeypatch):
    monkeypatch.setenv("BOT_WORKSPACES_TABLE", "workspaces")
    token = bots._begin_bot_transaction()
    try:
        bots._finish_event("telegram", "evt-1", "lease-current")
        operation, request = bots._BOT_TX.get()[0]
        assert operation == "Update"
        assert request["ConditionExpression"] == "lease_token = :lease"
        assert request["ExpressionAttributeValues"][":lease"] == "lease-current"
    finally:
        bots._end_bot_transaction(token)


def test_link_approval_stages_alias_and_approval_as_one_transaction(monkeypatch):
    class Table:
        def get_item(self, Key, **_kwargs):
            if Key["workspace_key"] == "link:code":
                return {"Item": {"workspace_key": "link:code", "source_identity": "telegram:owner",
                                 "source_workspace_key": "telegram:owner", "target_identity": "whatsapp:dest",
                                 "status": "awaiting_approval", "event_expires_at": 9_999_999_999}}
            return {}
    monkeypatch.setenv("BOT_WORKSPACES_TABLE", "workspaces")
    monkeypatch.setattr(bots, "_workspace", lambda *_: {"workflow": {}, "storage_key": "telegram:owner"})
    monkeypatch.setattr(bots, "_table", lambda: Table())
    token = bots._begin_bot_transaction()
    try:
        answer = bots.handle_message("telegram", "owner", "link approve code")
        writes = bots._BOT_TX.get()
        assert "now linked" in answer
        assert [operation for operation, _request in writes] == ["Put", "ConditionCheck", "Update"]
        assert writes[0][1]["Item"]["workspace_key"] == "identity:whatsapp:dest"
        assert writes[0][1]["ConditionExpression"] == "attribute_not_exists(workspace_key)"
        assert writes[1][1]["Key"]["workspace_key"] == "whatsapp:dest"
        assert writes[2][1]["ConditionExpression"] == "#status = :waiting"
    finally:
        bots._end_bot_transaction(token)


def test_link_approval_rejects_new_standalone_destination_workspace(monkeypatch):
    class Table:
        def get_item(self, Key, **_kwargs):
            if Key["workspace_key"] == "link:code":
                return {"Item": {"source_identity": "telegram:owner", "source_workspace_key": "telegram:owner",
                                 "target_identity": "whatsapp:dest", "status": "awaiting_approval",
                                 "event_expires_at": 9_999_999_999}}
            if Key["workspace_key"] == "whatsapp:dest":
                return {"Item": {"workspace_key": "whatsapp:dest", "workflow_json": "{}"}}
            return {}
    monkeypatch.setattr(bots, "_workspace", lambda *_: {"workflow": {}})
    monkeypatch.setattr(bots, "_table", lambda: Table())
    token = bots._begin_bot_transaction()
    try:
        assert "now has its own workspace" in bots.handle_message("telegram", "owner", "link approve code")
        assert not bots._BOT_TX.get()
    finally:
        bots._end_bot_transaction(token)


def test_search_overview_and_draft_commands_preserve_draft(monkeypatch):
    workspace = {"workflow": {"tasks": [{"id": "prep", "title": "Prepare dough", "duration_minutes": 20,
                                           "dependencies": [], "deadline": "2026-12-17T12:00:00+05:30",
                                           "priority": 2, "resources": [], "requires_electricity": False,
                                           "checkpoint_minutes": 0}], "outages": [], "historical_hourly_risk": {},
                           "horizon_start": "2026-12-17T08:00:00+05:30", "horizon_hours": 8},
                 "schedule": None, "version": 1, "draft": {"kind": "task", "values": ["Existing draft"]}}
    monkeypatch.setattr(bots, "_workspace", lambda *_: workspace)
    monkeypatch.setattr(bots, "_save", lambda *_: None)
    assert "1 match" in bots.handle_message("telegram", "u", "task search dough")
    assert "Workspace overview" in bots.handle_message("telegram", "u", "workspace")
    assert workspace["draft"]["values"] == ["Existing draft"]
    assert "Finish the current draft" in bots.handle_message("telegram", "u", "task add")


def test_demo_can_follow_empty_start_but_not_replace_existing_data(monkeypatch):
    empty = {**bots._empty_workspace(), "version": 1, "storage_key": "telegram:u"}
    saved = []
    monkeypatch.setattr(bots, "_workspace", lambda *_: empty)
    monkeypatch.setattr(bots, "_save", lambda _channel, _user, value: saved.append(value.copy()))
    assert "Demo workflow loaded" in bots.handle_message("telegram", "u", "demo")
    assert len(saved[-1]["workflow"]["tasks"]) > 0
    empty["workflow"]["tasks"] = [{"id": "personal"}]
    assert "already has a workspace" in bots.handle_message("telegram", "u", "demo")


def test_task_search_paginates_twenty_results(monkeypatch):
    tasks = [{"id": f"prep-{index}", "title": f"Prepare item {index}", "duration_minutes": 10,
              "dependencies": []} for index in range(25)]
    monkeypatch.setattr(bots, "_workspace", lambda *_: {"workflow": {"tasks": tasks, "outages": []}})
    page = bots.handle_message("telegram", "u", "task search prepare 2")
    assert "25 match(es) · page 2" in page
    assert "prep-20" in page and "prep-24" in page
    assert "prep-19" not in page
    first = bots.handle_message("telegram", "u", "task search prepare 1")
    assert "task search prepare 2" in first


def test_simulate_reports_replanned_progress_deltas_without_saving(monkeypatch):
    from datetime import datetime, timezone
    from types import SimpleNamespace
    before_task = SimpleNamespace(id="t1", title="Bake", completed_minutes=15, requires_electricity=True, checkpoint_minutes=15)
    revised_task = SimpleNamespace(id="t1", title="Bake", completed_minutes=45)
    workflow = SimpleNamespace(tasks=[before_task], outages=[], horizon_start=datetime(2026, 12, 16, tzinfo=timezone.utc),
                               model_copy=lambda **_kwargs: SimpleNamespace(tasks=[before_task], outages=[]))
    revised = SimpleNamespace(tasks=[revised_task])
    workspace = {"workflow": {}, "schedule": {"placements": [{"task_id": "t1", "start": "old"}]}}
    monkeypatch.setattr(bots, "_workspace", lambda *_: workspace)
    monkeypatch.setattr(bots, "validate_workflow", lambda _workflow: workflow)
    monkeypatch.setattr(bots.ScheduleResult, "model_validate", lambda _schedule: object())
    monkeypatch.setattr(bots, "reschedule_for_outage", lambda *_: (revised, SimpleNamespace(placements=[])))
    reply = bots.handle_message("telegram", "u", "simulate")
    assert "Bake +30 min" in reply
    assert "No workspace changes were saved" in reply
    assert workspace["schedule"]["placements"][0]["start"] == "old"


def test_bot_worker_fifo_failure_does_not_acknowledge_later_records():
    from app.bot_worker import handler
    result = handler({"Records": [
        {"messageId": "failed", "body": "not-json"},
        {"messageId": "later", "body": json.dumps({"channel": "telegram", "payload": {}})},
    ]}, None)
    assert result["batchItemFailures"] == [{"itemIdentifier": "failed"}, {"itemIdentifier": "later"}]


def test_inbox_enqueue_sets_fifo_group_and_stable_dedup(monkeypatch):
    import sys
    from types import SimpleNamespace
    monkeypatch.setenv("BOT_INBOX_QUEUE_URL", "https://sqs/queue.fifo")
    calls = []
    class SQS:
        def send_message(self, **kwargs):
            calls.append(kwargs)
    monkeypatch.setitem(sys.modules, "boto3", SimpleNamespace(client=lambda _service: SQS()))
    payload = {"update_id": 991, "message": {"message_id": 17, "text": "help", "chat": {"id": 42, "type": "private"}}}
    bots._enqueue("telegram", payload)
    assert calls[0]["MessageGroupId"] == "telegram:42"
    assert calls[0]["MessageDeduplicationId"] == hashlib.sha256(b"telegram:991").hexdigest()


def test_owner_workspace_delete_stages_alias_and_workspace_together(monkeypatch):
    class Table:
        def get_item(self, Key, **_kwargs):
            if Key["workspace_key"] == "identity:telegram:u":
                return {"Item": {"target_workspace_key": "workspace:old", "binding_type": "owner"}}
            if Key["workspace_key"] == "workspace:old":
                return {"Item": {"version": 4}}
            return {}
    monkeypatch.setenv("BOT_WORKSPACES_TABLE", "workspaces")
    monkeypatch.setattr(bots, "_table", lambda: Table())
    token = bots._begin_bot_transaction()
    try:
        assert bots._delete("telegram", "u") is False
        writes = bots._BOT_TX.get()
        assert [operation for operation, _request in writes] == ["Delete", "Delete"]
        assert writes[0][1]["Key"]["workspace_key"] == "identity:telegram:u"
        assert writes[1][1]["Key"]["workspace_key"] == "workspace:old"
        assert writes[1][1]["ExpressionAttributeValues"][":version"] == 4
    finally:
        bots._end_bot_transaction(token)


def test_new_workspace_uses_opaque_key_with_owner_alias_transactionally(monkeypatch):
    class Table:
        def get_item(self, Key, **_kwargs):
            return {}
    monkeypatch.setenv("BOT_WORKSPACES_TABLE", "workspaces")
    monkeypatch.setattr(bots, "_table", lambda: Table())
    workspace = {"workflow": {"tasks": [], "outages": []}, "schedule": None, "version": 0}
    token = bots._begin_bot_transaction()
    try:
        bots._save("telegram", "u", workspace)
        writes = bots._BOT_TX.get()
        assert [operation for operation, _request in writes] == ["Put", "Put"]
        keys = {request["Item"]["workspace_key"] for _operation, request in writes}
        assert workspace["storage_key"].startswith("workspace:")
        assert workspace["storage_key"] in keys
        alias = next(request["Item"] for _operation, request in writes if request["Item"]["workspace_key"].startswith("identity:"))
        assert alias["target_workspace_key"] == workspace["storage_key"]
        assert alias["binding_type"] == "owner"
    finally:
        bots._end_bot_transaction(token)


def test_linked_alias_delete_only_detaches_binding(monkeypatch):
    class Table:
        def get_item(self, Key, **_kwargs):
            if Key["workspace_key"] == "identity:whatsapp:u":
                return {"Item": {"target_workspace_key": "workspace:owner"}}
            return {}
    monkeypatch.setenv("BOT_WORKSPACES_TABLE", "workspaces")
    monkeypatch.setattr(bots, "_table", lambda: Table())
    token = bots._begin_bot_transaction()
    try:
        assert bots._delete("whatsapp", "u") is True
        writes = bots._BOT_TX.get()
        assert len(writes) == 1
        assert writes[0][1]["Key"]["workspace_key"] == "identity:whatsapp:u"
    finally:
        bots._end_bot_transaction(token)


def test_bad_attachment_metadata_returns_reply_without_retrying(monkeypatch):
    from app import bot_worker
    handler = bot_worker.handler
    class Table:
        def put_item(self, **_kwargs): pass
        def update_item(self, **_kwargs): pass
        def get_item(self, **_kwargs): return {}
    monkeypatch.setattr(bot_worker, "_claim_event", lambda *_: "lease")
    monkeypatch.setattr(bot_worker, "_begin_bot_transaction", lambda: None)
    monkeypatch.setattr(bot_worker, "_end_bot_transaction", lambda *_: [])
    monkeypatch.setattr(bot_worker, "_commit_bot_writes", lambda: None)
    replies = []
    monkeypatch.setattr(bot_worker, "_enqueue_reply", lambda _c, _u, text, _e: replies.append(text))
    monkeypatch.setattr(bot_worker, "_finish_event", lambda *_: None)
    monkeypatch.setattr(bot_worker, "_release_event", lambda *_: None)
    monkeypatch.setattr(bot_worker, "_dispatch_reply", lambda *_: None)
    monkeypatch.setattr(bot_worker, "_pending_reply", lambda *_: None)
    monkeypatch.setattr(bot_worker, "_telegram_messages", lambda _p: [("u", "m", "__FILE__{broken")])
    monkeypatch.setattr(bots, "_table", lambda: Table())
    result = handler({"Records": [{"messageId": "m", "body": json.dumps({"channel": "telegram", "payload": {}})}]}, None)
    assert result["batchItemFailures"] == []
    assert "metadata is invalid" in replies[0]


def test_schedule_chart_command_returns_downloadable_png(monkeypatch):
    workspace = {"workflow": {"tasks": []}, "schedule": {"placements": []}}
    monkeypatch.setattr(bots, "_workspace", lambda *_: workspace)
    from app import bot_charts
    monkeypatch.setattr(bot_charts, "render_schedule_chart", lambda *_: (b"png-bytes", "Page 1 summary"))
    reply = bots.handle_message("telegram", "chat", "schedule chart 1")
    chart = json.loads(reply.removeprefix("__CHART__"))
    assert chart["caption"] == "Page 1 summary"
    assert bots.base64.b64decode(chart["image"]) == b"png-bytes"


def test_chart_send_uses_telegram_photo_api(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "token")
    requests = []
    monkeypatch.setattr(bots.urllib.request, "urlopen", lambda request, timeout: (requests.append(request), nullcontext())[1])
    bots._send("telegram", "chat-1", "__CHART__" + json.dumps({"image": bots.base64.b64encode(b"png").decode(), "caption": "chart"}))
    assert requests[0].full_url.endswith("/sendPhoto")
    assert b"Content-Type: image/png" in requests[0].data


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
    assert "1 accepted, 0 rejected" in reply
    assert workspace["workflow"]["outages"] == []
    assert workspace["draft"]["preview"]["workspace"]["imported_report_count"] == 1
    assert workspace["draft"]["preview"]["workspace"]["workflow"]["historical_hourly_risk"][10] == 100
    assert "Reply yes to import" in reply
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
