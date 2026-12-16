"""Chat channel adapters for the shared GridShift scheduling domain."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
from contextvars import ContextVar
import csv
import base64
import io
import json
import os
import secrets
import time
import urllib.request
import urllib.error
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import ValidationError

from .evaluation import evaluate_scenario
from .bot_secrets import get_secret
from .models import OutageWindow, ScheduleResult
from .reschedule import reschedule_for_outage
from .scheduler import optimize_schedule
from .validation import validate_workflow

router = APIRouter(prefix="/webhooks", tags=["bots"])


class PermanentAttachmentError(ValueError):
    """A user attachment cannot become valid by retrying provider delivery."""
_BOT_TX: ContextVar[list[tuple[str, dict[str, Any]]] | None] = ContextVar("bot_tx", default=None)


def _stage_write(operation: str, request: dict[str, Any]) -> bool:
    pending = _BOT_TX.get()
    if pending is None:
        return False
    if operation == "Put" and "Item" in request:
        key = request["Item"].get("workspace_key")
        for index, (old_operation, old_request) in enumerate(pending):
            if old_operation == "Put" and old_request.get("TableName") == request.get("TableName") and old_request.get("Item", {}).get("workspace_key") == key:
                # Keep the original optimistic condition while committing the
                # final state only once (DynamoDB forbids duplicate item ops).
                request.setdefault("ConditionExpression", old_request.get("ConditionExpression"))
                request.setdefault("ExpressionAttributeValues", old_request.get("ExpressionAttributeValues", {}))
                pending[index] = (operation, request)
                return True
    pending.append((operation, request))
    return True


def _commit_bot_writes(writes: list[tuple[str, dict[str, Any]]] | None = None) -> None:
    pending = writes if writes is not None else _BOT_TX.get()
    if not pending:
        return
    import boto3
    from boto3.dynamodb.types import TypeSerializer
    serializer = TypeSerializer()
    actions = []
    for operation, request in pending:
        action = {"TableName": request["TableName"]}
        for key, value in request.items():
            if key == "TableName":
                continue
            if key in {"Item", "Key", "ExpressionAttributeValues"}:
                action[key] = {name: serializer.serialize(val) for name, val in value.items()}
            elif key == "ConditionExpression":
                action["ConditionExpression"] = value
            elif key == "ExpressionAttributeNames":
                action[key] = value
            elif key == "UpdateExpression":
                action[key] = value
        actions.append({operation: action})
    boto3.client("dynamodb").transact_write_items(TransactItems=actions)


def _dispatch_reply(reply: dict[str, Any]) -> None:
    queue_url = os.getenv("BOT_OUTBOX_QUEUE_URL")
    if not queue_url:
        raise RuntimeError("Bot reply queue is not configured")
    import boto3
    boto3.client("sqs").send_message(QueueUrl=queue_url, MessageBody=json.dumps(reply),
                                     MessageGroupId=f"{reply['channel']}:{reply['user_id']}",
                                     MessageDeduplicationId=reply["reply_id"])
    # If this write is lost after enqueue, FIFO SQS deduplication still makes
    # immediate recovery safe; after it succeeds, duplicate webhooks do not
    # enqueue an already-dispatched reply again.
    _table().update_item(Key={"workspace_key": f"reply:{reply['reply_id']}"},
                         UpdateExpression="SET dispatch_state = :queued, dispatched_at = :now",
                         ExpressionAttributeValues={":queued": "queued", ":now": int(time.time())})


def _is_conditional_failure(error: Exception) -> bool:
    response = getattr(error, "response", {})
    return (error.__class__.__name__ == "ConditionalCheckFailedException"
            or response.get("Error", {}).get("Code") == "ConditionalCheckFailedException")


def _table():
    name = os.getenv("BOT_WORKSPACES_TABLE")
    if not name:
        raise HTTPException(status_code=503, detail="Bot workspace storage is not configured")
    try:
        import boto3
        return boto3.resource("dynamodb").Table(name)
    except Exception as error:
        raise HTTPException(status_code=503, detail="Bot workspace storage is unavailable") from error


def _workspace(channel: str, user_id: str) -> dict[str, Any] | None:
    identity = f"{channel}:{user_id}"
    table = _table()
    alias = table.get_item(Key={"workspace_key": f"identity:{identity}"}, ConsistentRead=True).get("Item")
    storage_key = alias.get("target_workspace_key") if alias else identity
    result = table.get_item(Key={"workspace_key": storage_key}, ConsistentRead=True)
    item = result.get("Item")
    if not item:
        return None
    return {"workflow": json.loads(item["workflow_json"]),
            "schedule": json.loads(item["schedule_json"]) if item.get("schedule_json") else None,
            "draft": json.loads(item["draft_json"]) if item.get("draft_json") else None,
            "delete_pending": bool(item.get("delete_pending", False)),
            "storage_key": storage_key,
            "imported_report_count": int(item.get("imported_report_count", 0)),
            "version": int(item.get("version", 0))}


def _save(channel: str, user_id: str, workspace: dict[str, Any]) -> None:
    expected_version = int(workspace.get("version", 0))
    identity_key = f"identity:{channel}:{user_id}"
    storage_key = workspace.get("storage_key")
    new_owner_binding = expected_version == 0 and (not storage_key or storage_key == f"{channel}:{user_id}")
    if new_owner_binding:
        storage_key = f"workspace:{secrets.token_hex(16)}"
    item = {
        "workspace_key": storage_key,
        "workflow_json": json.dumps(workspace["workflow"], separators=(",", ":")),
        "schedule_json": json.dumps(workspace["schedule"], separators=(",", ":")) if workspace.get("schedule") else "",
        "draft_json": json.dumps(workspace["draft"], separators=(",", ":")) if workspace.get("draft") else "",
        "delete_pending": bool(workspace.get("delete_pending", False)),
        "imported_report_count": int(workspace.get("imported_report_count", 0)),
        "version": expected_version + 1,
        "updated_at": datetime.now(timezone.utc).isoformat(),
    }
    request = {"TableName": os.environ["BOT_WORKSPACES_TABLE"], "Item": item,
               "ConditionExpression": "attribute_not_exists(workspace_key)" if expected_version == 0 else "version = :expected"}
    if expected_version != 0:
        request["ExpressionAttributeValues"] = {":expected": expected_version}
    own_transaction = _BOT_TX.get() is None and new_owner_binding
    transaction_token = _BOT_TX.set([]) if own_transaction else None
    staged = _stage_write("Put", request)
    if new_owner_binding:
        prior_alias = _table().get_item(Key={"workspace_key": identity_key}, ConsistentRead=True).get("Item")
        alias_request = {"TableName": os.environ["BOT_WORKSPACES_TABLE"],
                         "Item": {"workspace_key": identity_key, "target_workspace_key": storage_key,
                                  "binding_type": "owner"},
                         "ConditionExpression": "attribute_not_exists(workspace_key)"}
        if prior_alias:
            prior_target = prior_alias.get("target_workspace_key")
            old_workspace = _table().get_item(Key={"workspace_key": prior_target}, ConsistentRead=True).get("Item") if prior_target else None
            if old_workspace:
                if own_transaction:
                    _BOT_TX.reset(transaction_token)
                raise HTTPException(status_code=409, detail="This chat still has a linked workspace. Unlink it before creating another.")
            alias_request["ConditionExpression"] = "target_workspace_key = :old"
            alias_request["ExpressionAttributeValues"] = {":old": prior_target}
            _stage_write("ConditionCheck", {"TableName": os.environ["BOT_WORKSPACES_TABLE"],
                                              "Key": {"workspace_key": prior_target},
                                              "ConditionExpression": "attribute_not_exists(workspace_key)"})
        staged = _stage_write("Put", alias_request) and staged
    if staged:
        if own_transaction:
            try:
                _commit_bot_writes()
            finally:
                _BOT_TX.reset(transaction_token)
        workspace["version"] = expected_version + 1
        workspace["storage_key"] = storage_key
        return
    try:
        if expected_version == 0:
            _table().put_item(Item=item, ConditionExpression="attribute_not_exists(workspace_key)")
        else:
            _table().put_item(Item=item, ConditionExpression="version = :expected", ExpressionAttributeValues={":expected": expected_version})
    except Exception as error:
        if _is_conditional_failure(error):
            raise HTTPException(status_code=409, detail="Workspace changed while this command was running. Send the command again.") from error
        raise
    workspace["version"] = expected_version + 1
    workspace["storage_key"] = storage_key


def _delete(channel: str, user_id: str) -> bool:
    table = _table()
    identity = f"{channel}:{user_id}"
    identity_key = f"identity:{channel}:{user_id}"
    alias = table.get_item(Key={"workspace_key": identity_key}, ConsistentRead=True).get("Item")
    if alias:
        workspace_key = alias.get("target_workspace_key")
        is_owner = alias.get("binding_type") == "owner"
        if is_owner and workspace_key:
            workspace = table.get_item(Key={"workspace_key": workspace_key}, ConsistentRead=True).get("Item")
            requests = [
                ("Delete", {"TableName": os.environ["BOT_WORKSPACES_TABLE"], "Key": {"workspace_key": identity_key},
                            "ConditionExpression": "target_workspace_key = :target",
                            "ExpressionAttributeValues": {":target": workspace_key}}),
            ]
            if workspace:
                requests.append(("Delete", {"TableName": os.environ["BOT_WORKSPACES_TABLE"], "Key": {"workspace_key": workspace_key},
                                             "ConditionExpression": "version = :version",
                                             "ExpressionAttributeValues": {":version": int(workspace.get("version", 0))}}))
            detached = False
        else:
            requests = [("Delete", {"TableName": os.environ["BOT_WORKSPACES_TABLE"], "Key": {"workspace_key": identity_key},
                                     "ConditionExpression": "target_workspace_key = :target",
                                     "ExpressionAttributeValues": {":target": workspace_key}})]
            detached = True
    else:
        workspace = table.get_item(Key={"workspace_key": identity}, ConsistentRead=True).get("Item") or {}
        requests = [("Delete", {"TableName": os.environ["BOT_WORKSPACES_TABLE"], "Key": {"workspace_key": identity},
                                 "ConditionExpression": "version = :version",
                                 "ExpressionAttributeValues": {":version": int(workspace.get("version", 0))}})]
        detached = False
    own_transaction = _BOT_TX.get() is None
    token = _BOT_TX.set([]) if own_transaction else None
    try:
        for operation, request in requests:
            _stage_write(operation, request)
        if own_transaction:
            _commit_bot_writes()
    finally:
        if own_transaction:
            _BOT_TX.reset(token)
    return detached


def _claim_event(channel: str, event_id: str) -> str | None:
    if not event_id:
        return "no-event-id"
    now = int(time.time())
    lease_token = secrets.token_hex(16)
    try:
        _table().put_item(Item={"workspace_key": f"event:{channel}:{event_id}", "status": "processing",
                                "lease_until": now + 60, "lease_token": lease_token,
                                "event_expires_at": now + 7 * 86400},
                          ConditionExpression="attribute_not_exists(workspace_key) OR lease_until < :now",
                          ExpressionAttributeValues={":now": now})
        return lease_token
    except Exception as error:
        if _is_conditional_failure(error):
            return None
        raise


def _finish_event(channel: str, event_id: str, lease_token: str) -> None:
    if event_id:
        if _stage_write("Update", {"TableName": os.environ["BOT_WORKSPACES_TABLE"],
                                    "Key": {"workspace_key": f"event:{channel}:{event_id}"},
                                    "UpdateExpression": "SET #status = :done REMOVE lease_until, lease_token",
                                    "ConditionExpression": "lease_token = :lease",
                                    "ExpressionAttributeNames": {"#status": "status"},
                                    "ExpressionAttributeValues": {":done": "complete", ":lease": lease_token}}):
            return
        _table().update_item(Key={"workspace_key": f"event:{channel}:{event_id}"},
                             UpdateExpression="SET #status = :done REMOVE lease_until, lease_token",
                             ConditionExpression="lease_token = :lease",
                             ExpressionAttributeNames={"#status": "status"},
                             ExpressionAttributeValues={":done": "complete", ":lease": lease_token})


def _release_event(channel: str, event_id: str, lease_token: str) -> None:
    if event_id:
        _table().update_item(Key={"workspace_key": f"event:{channel}:{event_id}"},
                             UpdateExpression="SET lease_until = :now",
                             ConditionExpression="lease_token = :lease",
                             ExpressionAttributeValues={":now": 0, ":lease": lease_token})


def _enqueue(channel: str, payload: dict[str, Any]) -> None:
    queue_url = os.getenv("BOT_INBOX_QUEUE_URL")
    if not queue_url:
        raise HTTPException(status_code=503, detail="Bot message queue is not configured")
    try:
        import boto3
        messages = _telegram_messages(payload) if channel == "telegram" else _whatsapp_messages(payload)
        if not messages:
            return
        user_id, message_id, _text = messages[0]
        event_id = str(payload.get("update_id", message_id)) if channel == "telegram" else message_id
        boto3.client("sqs").send_message(
            QueueUrl=queue_url, MessageBody=json.dumps({"channel": channel, "payload": payload}),
            MessageGroupId=f"{channel}:{user_id}",
            MessageDeduplicationId=hashlib.sha256(f"{channel}:{event_id}".encode()).hexdigest())
    except Exception as error:
        raise HTTPException(status_code=503, detail="Bot message could not be queued") from error


def _enqueue_reply(channel: str, user_id: str, text: str, event_id: str) -> None:
    reply_id = hashlib.sha256(f"{channel}:{event_id}".encode()).hexdigest()
    reply = {"reply_id": reply_id, "channel": channel, "user_id": user_id, "text": text}
    if _stage_write("Put", {"TableName": os.environ["BOT_WORKSPACES_TABLE"],
                            "Item": {"workspace_key": f"reply:{reply_id}", "reply_json": json.dumps(reply),
                                     "event_expires_at": int(time.time()) + 7 * 86400}}):
        return
    _dispatch_reply(reply)


def _pending_reply(channel: str, event_id: str) -> dict[str, Any] | None:
    reply_id = hashlib.sha256(f"{channel}:{event_id}".encode()).hexdigest()
    item = _table().get_item(Key={"workspace_key": f"reply:{reply_id}"}, ConsistentRead=True).get("Item")
    if not item or item.get("dispatch_state") == "queued":
        return None
    return json.loads(item["reply_json"])


def _pending_chat_reply(channel: str, user_id: str) -> dict[str, Any] | None:
    table = _table()
    pointer = table.get_item(Key={"workspace_key": f"pending:{channel}:{user_id}"}, ConsistentRead=True).get("Item")
    if not pointer or int(pointer.get("event_expires_at", 0)) <= int(time.time()):
        return None
    reply_ids = pointer.get("reply_ids", [])
    if not reply_ids:
        return None
    reply_id = reply_ids[0]
    item = table.get_item(Key={"workspace_key": f"reply:{reply_id}"}, ConsistentRead=True).get("Item")
    if not item:
        return None
    reply = json.loads(item["reply_json"])
    reply["reply_id"] = reply_id
    return reply


def _append_pending_reply(reply: dict[str, Any]) -> None:
    table = _table()
    key = f"pending:{reply['channel']}:{reply['user_id']}"
    now = int(time.time())
    try:
        table.update_item(
            Key={"workspace_key": key},
            UpdateExpression="SET reply_ids = list_append(if_not_exists(reply_ids, :empty), :new), event_expires_at = :expires",
            ConditionExpression="(attribute_not_exists(reply_ids) OR size(reply_ids) < :limit) AND (attribute_not_exists(reply_ids) OR NOT contains(reply_ids, :reply_id))",
            ExpressionAttributeValues={":empty": [], ":new": [reply["reply_id"]], ":expires": now + 7 * 86400,
                                       ":limit": 50, ":reply_id": reply["reply_id"]})
    except Exception as error:
        # A duplicate delivery already indexed this reply; all other failures
        # remain retryable so the durable outbox item is not acknowledged.
        if _is_conditional_failure(error):
            current = table.get_item(Key={"workspace_key": key}, ConsistentRead=True).get("Item", {})
            if reply["reply_id"] in current.get("reply_ids", []):
                return
        raise


def _consume_pending_reply(channel: str, user_id: str, reply_id: str) -> None:
    table = _table()
    key = f"pending:{channel}:{user_id}"
    item = table.get_item(Key={"workspace_key": key}, ConsistentRead=True).get("Item")
    ids = list(item.get("reply_ids", [])) if item else []
    if not ids or ids[0] != reply_id:
        raise RuntimeError("Pending reply order changed; retry delivery")
    remaining = ids[1:]
    if remaining:
        table.update_item(Key={"workspace_key": key}, UpdateExpression="SET reply_ids = :remaining",
                          ConditionExpression="reply_ids = :expected",
                          ExpressionAttributeValues={":remaining": remaining, ":expected": ids})
    else:
        table.delete_item(Key={"workspace_key": key}, ConditionExpression="reply_ids = :expected",
                          ExpressionAttributeValues={":expected": ids})


def _record_whatsapp_inbound(user_id: str, received_at: int | None = None) -> None:
    now = int(received_at or time.time())
    _table().update_item(
        Key={"workspace_key": f"inbound:whatsapp:{user_id}"},
        UpdateExpression="SET last_inbound_at = :now, event_expires_at = :expires",
        ConditionExpression="attribute_not_exists(last_inbound_at) OR last_inbound_at <= :now",
        ExpressionAttributeValues={":now": now, ":expires": now + 8 * 86400})


def _provider_received_at(channel: str, payload: dict[str, Any], message_id: str) -> int | None:
    try:
        if channel == "telegram":
            message = payload.get("message") or payload.get("edited_message") or {}
            return int(message.get("date")) if str(message.get("message_id", "")) == message_id else None
        for entry in payload.get("entry", []):
            for change in entry.get("changes", []):
                for message in change.get("value", {}).get("messages", []):
                    if str(message.get("id", "")) == message_id:
                        return int(message["timestamp"])
    except (KeyError, TypeError, ValueError):
        return None
    return None


def _deliver_reply(reply: dict[str, Any]) -> None:
    channel, user_id = reply["channel"], reply["user_id"]
    if channel == "whatsapp":
        inbound = _table().get_item(Key={"workspace_key": f"inbound:whatsapp:{user_id}"}, ConsistentRead=True).get("Item")
        last_inbound = int(inbound.get("last_inbound_at", 0)) if inbound else 0
        if int(time.time()) - last_inbound >= 24 * 60 * 60:
            # Keep a bounded FIFO of genuinely withheld replies; ordinary
            # delivered messages never replace it.
            _append_pending_reply(reply)
            return
    text = reply["text"]
    if text.startswith("__PENDING__"):
        pending = json.loads(text[len("__PENDING__"):])
        text = pending["text"]
        _send(channel, user_id, text)
        _consume_pending_reply(channel, user_id, pending["reply_id"])
        return
    _send(channel, user_id, text)


def _begin_bot_transaction():
    return _BOT_TX.set([])


def _end_bot_transaction(token) -> list[tuple[str, dict[str, Any]]]:
    writes = _BOT_TX.get() or []
    _BOT_TX.reset(token)
    return writes


def _demo_workflow() -> dict[str, Any]:
    start = datetime.now(ZoneInfo("Asia/Kolkata")).replace(hour=8, minute=0, second=0, microsecond=0)
    def deadline(hours: int) -> str:
        return (start + timedelta(hours=hours)).isoformat()
    tasks = [
        ("prep", "Prep dough & ingredients", 45, [], 3, 4, ["Asha"], False, 15),
        ("charge", "Charge POS & phone", 30, [], 4, 3, ["Charger"], True, 15),
        ("bake", "Bake morning batch", 90, ["prep"], 5, 5, ["Asha", "Oven"], True, 30),
        ("pack", "Pack online orders", 60, ["bake"], 7, 5, ["Asha"], False, 15),
        ("invoice", "Update supplier ledger", 45, [], 8, 2, ["Asha"], False, 15),
    ]
    return {"horizon_start": start.isoformat(), "horizon_hours": 10,
            "historical_hourly_risk": {}, "outages": [], "tasks": [
                {"id": task_id, "title": title, "duration_minutes": duration,
                 "dependencies": dependencies, "deadline": deadline(deadline_hours),
                 "priority": priority, "resources": resources, "requires_electricity": electric,
                 "checkpoint_minutes": checkpoint, "completed_minutes": 0}
                for task_id, title, duration, dependencies, deadline_hours, priority, resources, electric, checkpoint in tasks]}


def _empty_workspace() -> dict[str, Any]:
    start = datetime.now(ZoneInfo("Asia/Kolkata")).replace(second=0, microsecond=0)
    return {"workflow": {"horizon_start": start.isoformat(), "horizon_hours": 12,
                         "historical_hourly_risk": {}, "outages": [], "tasks": []},
            "schedule": None, "version": 0}


def _prompt_for_draft(draft: dict[str, Any]) -> str:
    prompts = {
        "task": ["What is the task called?", "How many minutes will it take?", "Priority from 1 (low) to 5 (urgent)?",
                 "Deadline as a timezone-aware ISO datetime, for example 2026-12-16T17:00:00+05:30?",
                 "Task IDs it depends on, comma separated, or none?", "People or equipment needed, comma separated, or none?",
                 "Does it need electricity? Answer yes or no.", "Checkpoint interval in minutes?"],
        "outage": ["When does the outage start? Give a timezone-aware ISO datetime.",
                   "When does it end? Give a timezone-aware ISO datetime.",
                   "Is it planned or confirmed?", "Which area or connection does it affect?"],
    }
    index = len(draft["values"])
    return prompts[draft["kind"]][index]


def _finish_draft(channel: str, user_id: str, workspace: dict[str, Any]) -> str:
    draft = workspace["draft"]
    values = draft["values"]
    try:
        if draft["kind"] == "task":
            title, duration, priority, deadline, dependencies, resources, electricity, checkpoint = values
            task = {"id": f"task-{secrets.token_hex(6)}", "title": title, "duration_minutes": int(duration),
                    "priority": int(priority), "deadline": datetime.fromisoformat(deadline).isoformat(),
                    "dependencies": [part.strip() for part in dependencies.split(",") if part.strip().lower() not in {"", "none", "-"}],
                    "resources": [part.strip() for part in resources.split(",") if part.strip().lower() not in {"", "none", "-"}],
                    "requires_electricity": electricity.strip().lower() in {"yes", "y"},
                    "checkpoint_minutes": int(checkpoint), "completed_minutes": 0}
            candidate = {**workspace["workflow"], "tasks": [*workspace["workflow"]["tasks"], task]}
            validate_workflow(candidate)
            draft["preview"] = {"workflow": candidate, "task": task}
            preview = f"Add {title}, {duration} minutes, priority {priority}, deadline {deadline}. Save? Reply yes or no."
        else:
            start, end, status, scope = values
            outage = {"id": f"outage-{secrets.token_hex(6)}", "start": datetime.fromisoformat(start).isoformat(),
                      "end": datetime.fromisoformat(end).isoformat(), "status": status.strip().lower(),
                      "scope": scope.strip() or "Local supply", "source": "Chat entry"}
            candidate = {**workspace["workflow"], "outages": [*workspace["workflow"]["outages"], outage]}
            validate_workflow(candidate)
            draft["preview"] = {"workflow": candidate, "outage": outage}
            preview = f"Save {status} outage from {start} to {end} for {outage['scope']}? Reply yes or no."
    except (ValueError, ValidationError, KeyError) as error:
        workspace.pop("draft", None)
        _save(channel, user_id, workspace)
        return f"That entry is invalid: {error}. Start again with task add or outage add."
    draft["confirm"] = True
    _save(channel, user_id, workspace)
    return preview


def _import_csv(channel: str, user_id: str, content: bytes, filename: str) -> str:
    if len(content) > 5 * 1024 * 1024:
        return "CSV not imported. The file exceeds the 5 MB limit."
    try:
        text = content.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(text))
        rows = []
        total_rows = 0
        rejected_rows = 0
        for row in reader:
            total_rows += 1
            normalized = {str(key or "").strip(): str(value or "").strip() for key, value in row.items()}
            date = normalized.get("Date", "")
            start_text = normalized.get("Outage_Start_Time") or normalized.get("Start_Time") or normalized.get("From_Time")
            end_text = normalized.get("Outage_End_Time") or normalized.get("End_Time") or normalized.get("To_Time")
            if not (date and start_text and end_text):
                rejected_rows += 1
                continue
            try:
                started = datetime.strptime(f"{date} {start_text}", "%d-%m-%Y %H:%M").replace(tzinfo=ZoneInfo("Asia/Kolkata"))
                ended = datetime.strptime(f"{date} {end_text}", "%d-%m-%Y %H:%M").replace(tzinfo=ZoneInfo("Asia/Kolkata"))
            except ValueError:
                rejected_rows += 1
                continue
            if ended <= started:
                ended += timedelta(days=1)
            rows.append(started)
    except (UnicodeDecodeError, csv.Error):
        return "CSV not imported. Use a UTF-8 CSV with Date, start time and end time columns."
    if not rows:
        return "No valid report rows found. Use Date, Outage_Start_Time and Outage_End_Time columns."
    workspace = _workspace(channel, user_id)
    if workspace is None:
        workspace = _empty_workspace()
    counts = [0] * 24
    for started in rows:
        counts[started.hour] += 1
    maximum = max(max(counts), 1)
    prior = workspace["workflow"].get("historical_hourly_risk", {})
    workflow = {**workspace["workflow"], "historical_hourly_risk": {
        hour: round((float(prior.get(hour, prior.get(str(hour), 0))) + round(count / maximum * 100)) / 2)
        if hour in prior or str(hour) in prior else round(count / maximum * 100)
        for hour, count in enumerate(counts)}}
    candidate = {**workspace, "workflow": workflow, "schedule": None,
                 "imported_report_count": int(workspace.get("imported_report_count", 0)) + len(rows),
                 "import_filename": filename[:120]}
    workspace["draft"] = {"kind": "import", "confirm": True,
                           "preview": {"workspace": candidate},
                           "summary": f"CSV {filename[:80]}: {len(rows)} accepted, {rejected_rows} rejected of {total_rows} rows. India-time start-hour buckets: {', '.join(str(i) for i, n in enumerate(counts) if n) or 'none'}."}
    _save(channel, user_id, workspace)
    return workspace["draft"]["summary"] + " Reply yes to import or no to cancel."


def handle_message(channel: str, user_id: str, text: str) -> str:
    clean_text = text.strip()
    parts = clean_text.split(maxsplit=1)
    command = parts[0].lower().lstrip("/") if parts else "help"
    argument = parts[1] if len(parts) > 1 else ""
    workspace = _workspace(channel, user_id)
    if command in {"schedule", "tasks"} and argument.lower().startswith(("chart", "graph")):
        mode, _, page_text = argument.partition(" ")
        try:
            page = max(0, int(page_text.strip() or "1") - 1)
        except ValueError:
            return "Page must be a positive number. Try schedule chart 1 or tasks graph 1."
        if workspace is None:
            return "No workspace is set up yet. Send start or demo first."
        if mode.lower() == "chart":
            if not workspace.get("schedule"):
                return "There is no saved schedule to chart. Run optimize first."
            from .bot_charts import render_schedule_chart
            image_data, summary = render_schedule_chart(workspace, page)
        else:
            from .bot_charts import render_dependency_chart
            image_data, summary = render_dependency_chart(workspace, page)
        if len(image_data) > 250_000:
            return "This chart is too large to send. Try a later page with fewer tasks."
        chart = {"image": base64.b64encode(image_data).decode("ascii"), "caption": summary[:1000]}
        return "__CHART__" + json.dumps(chart, separators=(",", ":"))
    if command == "pending":
        reply = _pending_chat_reply(channel, user_id)
        return "__PENDING__" + json.dumps(reply, separators=(",", ":")) if reply else "There are no pending replies for this chat."
    if command in {"start", "help"}:
        if command == "start" and workspace is None:
            workspace = _empty_workspace()
            _save(channel, user_id, workspace)
            return "Welcome to GridShift. Your private workspace is ready. Send task add to create your first task, or demo to try a sample workflow."
        return "GridShift commands: demo, workspace, link create, link redeem <code>, link approve <code>, tasks, task search <words>, task show <id>, task add, task update <id> <JSON>, task remove <id>, horizon <ISO datetime> <hours>, outage list, outage add, outage remove <id>, optimize, schedule, simulate, evaluate, data, export, import <JSON>, delete workspace, confirm delete. Use private chat only."
    if command == "link" and argument.lower().startswith("redeem "):
        if workspace:
            return "This chat already has a workspace. Export it before linking to a different one."
        code = argument.split(maxsplit=1)[1].strip()
        table = _table()
        key = f"link:{code}"
        link = table.get_item(Key={"workspace_key": key}, ConsistentRead=True).get("Item")
        if not link or int(link.get("event_expires_at", 0)) <= int(time.time()):
            return "That link code is invalid or expired. Ask the other chat to create a new code."
        if link.get("source_identity") == f"{channel}:{user_id}":
            return "Redeem the code from the other channel's private chat."
        update_request = {"TableName": os.environ.get("BOT_WORKSPACES_TABLE", ""), "Key": {"workspace_key": key},
                          "UpdateExpression": "SET #status = :waiting, target_identity = :target",
                          "ConditionExpression": "#status = :ready AND event_expires_at > :now",
                          "ExpressionAttributeNames": {"#status": "status"},
                          "ExpressionAttributeValues": {":waiting": "awaiting_approval", ":ready": "ready",
                                                        ":target": f"{channel}:{user_id}", ":now": int(time.time())}}
        try:
            if not _stage_write("Update", update_request):
                table.update_item(Key={"workspace_key": key},
                                  UpdateExpression=update_request["UpdateExpression"],
                                  ConditionExpression=update_request["ConditionExpression"],
                                  ExpressionAttributeNames=update_request["ExpressionAttributeNames"],
                                  ExpressionAttributeValues=update_request["ExpressionAttributeValues"])
        except Exception as error:
            if _is_conditional_failure(error):
                return "That link code has already been used or expired."
            raise
        return "Link request sent. The source chat must approve it with link approve <code>."
    if command == "link" and argument.lower() == "voice":
        if workspace is None:
            return "Create or import a workspace before linking the phone agent."
        identity = f"{channel}:{user_id}"
        storage_key = workspace.get("storage_key", identity)
        code = secrets.token_urlsafe(24)
        digest = hashlib.sha256(code.encode("utf-8")).hexdigest()
        voice_claim = {"workspace_key": f"voice_claim:{digest}", "owner_identity": identity,
                       "target_workspace_key": storage_key, "event_expires_at": int(time.time()) + 600}
        if not _stage_write("Put", {"TableName": os.environ.get("BOT_WORKSPACES_TABLE", ""), "Item": voice_claim,
                                    "ConditionExpression": "attribute_not_exists(workspace_key)"}):
            _table().put_item(Item=voice_claim, ConditionExpression="attribute_not_exists(workspace_key)")
        return f"One-time phone-agent link code (valid 10 minutes): {code}. Enter it only in your authenticated voice session."
    if command == "link" and argument.lower().startswith("approve "):
        code = argument.split(maxsplit=1)[1].strip()
        table = _table()
        key = f"link:{code}"
        link = table.get_item(Key={"workspace_key": key}, ConsistentRead=True).get("Item")
        if not link or link.get("source_identity") != f"{channel}:{user_id}":
            return "No link request from this chat matches that code."
        if link.get("status") != "awaiting_approval" or int(link.get("event_expires_at", 0)) <= int(time.time()):
            return "That link request is not awaiting approval or has expired."
        identity_key = f"identity:{link['target_identity']}"
        # Redemption does not reserve the destination forever: the user may
        # have created a standalone workspace before source approval.
        if table.get_item(Key={"workspace_key": link["target_identity"]}, ConsistentRead=True).get("Item"):
            return "The destination now has its own workspace. Export it before linking."
        try:
            alias_put = {"TableName": os.environ.get("BOT_WORKSPACES_TABLE", ""),
                         "Item": {"workspace_key": identity_key, "target_workspace_key": link["source_workspace_key"]},
                         "ConditionExpression": "attribute_not_exists(workspace_key)"}
            approved_update = {"TableName": os.environ.get("BOT_WORKSPACES_TABLE", ""),
                               "Key": {"workspace_key": key}, "UpdateExpression": "SET #status = :approved",
                               "ConditionExpression": "#status = :waiting",
                               "ExpressionAttributeNames": {"#status": "status"},
                               "ExpressionAttributeValues": {":approved": "approved", ":waiting": "awaiting_approval"}}
            destination_check = {"TableName": os.environ.get("BOT_WORKSPACES_TABLE", ""),
                                 "Key": {"workspace_key": link["target_identity"]},
                                 "ConditionExpression": "attribute_not_exists(workspace_key)"}
            if _stage_write("Put", alias_put):
                _stage_write("ConditionCheck", destination_check)
                _stage_write("Update", approved_update)
            else:
                table.put_item(Item=alias_put["Item"], ConditionExpression=alias_put["ConditionExpression"])
                table.update_item(Key=approved_update["Key"], UpdateExpression=approved_update["UpdateExpression"],
                                  ConditionExpression=approved_update["ConditionExpression"],
                                  ExpressionAttributeNames=approved_update["ExpressionAttributeNames"],
                                  ExpressionAttributeValues=approved_update["ExpressionAttributeValues"])
        except Exception as error:
            if _is_conditional_failure(error):
                return "The destination already has a workspace or this request was already approved."
            raise
        return "The other private chat is now linked to this workspace."
    if command == "demo":
        if workspace is not None and (workspace["workflow"].get("tasks") or workspace["workflow"].get("outages")
                                      or workspace.get("schedule") or workspace.get("imported_report_count")
                                      or workspace.get("draft")):
            return "This chat already has a workspace. Export it before replacing anything, or use task and outage commands to edit it."
        demo = _demo_workflow()
        try:
            from .main import _historical_summary
            summary = _historical_summary()
            reports = summary.get("discoms", {}).values()
            counts = [sum(int(discom.get("reports_by_start_hour", {}).get(str(hour), 0)) for discom in reports) for hour in range(24)]
            maximum = max(max(counts), 1)
            demo["historical_hourly_risk"] = {hour: round(count / maximum * 100) for hour, count in enumerate(counts)}
        except (HTTPException, ValueError, TypeError):
            pass
        workspace = {"workflow": demo, "schedule": None,
                     "version": int(workspace.get("version", 0)) if workspace else 0,
                     "storage_key": workspace.get("storage_key", f"{channel}:{user_id}") if workspace else f"{channel}:{user_id}"}
        _save(channel, user_id, workspace)
        return "Demo workflow loaded. Use optimize to create a schedule."
    if workspace is None:
        return "No workflow is set up yet. Send start to create a private workspace or demo to load the sample workflow."
    if command == "link" and argument.lower() == "create":
        code = secrets.token_urlsafe(8)
        link_item = {"workspace_key": f"link:{code}", "source_identity": f"{channel}:{user_id}",
                     "source_workspace_key": workspace.get("storage_key", f"{channel}:{user_id}"),
                     "status": "ready", "event_expires_at": int(time.time()) + 10 * 60}
        link_put = {"TableName": os.environ.get("BOT_WORKSPACES_TABLE", ""), "Item": link_item,
                    "ConditionExpression": "attribute_not_exists(workspace_key)"}
        if not _stage_write("Put", link_put):
            _table().put_item(Item=link_item, ConditionExpression="attribute_not_exists(workspace_key)")
        return f"Share this code with your own other channel account. It expires in 10 minutes. That chat must redeem it, then you must approve it here. Code: {code}"
    if command == "export":
        export = {"schema_version": 1, "workflow": workspace["workflow"],
                  "schedule": workspace.get("schedule"),
                  "imported_report_count": workspace.get("imported_report_count", 0)}
        return "__EXPORT__" + json.dumps(export, ensure_ascii=False, separators=(",", ":"))
    draft = workspace.get("draft")
    if draft and command == "cancel":
        workspace.pop("draft", None)
        _save(channel, user_id, workspace)
        return "Entry cancelled."
    command_names = {"start", "help", "demo", "workspace", "overview", "tasks", "task", "outage", "horizon",
                     "optimize", "schedule", "simulate", "evaluate", "data", "export", "import", "delete",
                     "confirm", "link", "cancel", "pending"}
    if draft and draft.get("confirm") and command not in command_names:
        if clean_answer := text.strip().lower():
            if clean_answer in {"no", "n", "cancel"}:
                workspace.pop("draft", None)
                _save(channel, user_id, workspace)
                return "Entry cancelled."
            if clean_answer in {"yes", "y"}:
                preview = draft["preview"]
                if draft["kind"] == "import":
                    imported_workspace = preview["workspace"]
                    imported_workspace["draft"] = None
                    imported_workspace["version"] = workspace["version"]
                    imported_workspace["storage_key"] = workspace.get("storage_key", f"{channel}:{user_id}")
                    workspace = imported_workspace
                    message = "Import confirmed. The imported workspace is saved; historical report rows remain separate from confirmed outages."
                elif draft["kind"] == "task":
                    workspace["workflow"] = preview["workflow"]
                    workspace["schedule"] = None
                    message = "Task saved. Send optimize to build a new schedule."
                else:
                    outage = preview["outage"]
                    candidate = preview["workflow"]
                    workflow = validate_workflow(candidate)
                    if outage["status"] == "confirmed":
                        if workspace.get("schedule"):
                            revised, schedule = reschedule_for_outage(workflow, ScheduleResult.model_validate(workspace["schedule"]), OutageWindow.model_validate(outage))
                            workspace["workflow"] = revised.model_dump(mode="json")
                            workspace["schedule"] = schedule.model_dump(mode="json")
                        else:
                            workspace["workflow"] = candidate
                            workspace["schedule"] = optimize_schedule(workflow).model_dump(mode="json")
                    else:
                        workspace["workflow"] = candidate
                        workspace["schedule"] = None
                    message = "Outage saved. The schedule has been updated." if outage["status"] == "confirmed" else "Planned outage saved as advisory context."
                workspace.pop("draft", None)
                _save(channel, user_id, workspace)
                return message
        return "Please reply yes to save this entry or no to cancel it."
    if draft and command not in command_names:
        draft["values"].append(clean_text)
        prompt_count = 8 if draft["kind"] == "task" else 4
        if len(draft["values"]) < prompt_count:
            _save(channel, user_id, workspace)
            return _prompt_for_draft(draft)
        return _finish_draft(channel, user_id, workspace)
    read_during_draft = ((command == "task" and argument.lower().startswith(("search ", "show ")))
                         or (command == "outage" and argument.lower().startswith("list")))
    if draft and command in {"demo", "start", "task", "outage", "import", "delete", "confirm", "link"} and not read_during_draft:
        return "Finish the current draft with yes or cancel it before starting another change."
    if command == "delete" and argument.lower() == "workspace":
        workspace["delete_pending"] = True
        _save(channel, user_id, workspace)
        return "This will permanently delete this chat's saved workflow and schedule. Send confirm delete within this chat to continue."
    if command == "confirm" and argument.lower() == "delete":
        if not workspace.get("delete_pending"):
            return "There is no pending workspace deletion."
        detached = _delete(channel, user_id)
        if detached:
            return "This chat is unlinked from the shared workspace. The other linked chat keeps its copy."
        return "Workspace and saved schedule deleted. Send demo to create a fresh sample workspace."
    if command == "task" and argument.lower().startswith("search "):
        search_parts = argument.split()
        page = 0
        if len(search_parts) > 2 and search_parts[-1].isdigit():
            page = max(0, int(search_parts.pop()) - 1)
        query = " ".join(search_parts[1:]).strip().casefold()
        matches = [task for task in workspace["workflow"].get("tasks", [])
                   if query in task.get("title", "").casefold() or query in task.get("id", "").casefold()
                   or any(query in dependency.casefold() for dependency in task.get("dependencies", []))]
        rows = matches[page * 20:(page + 1) * 20]
        suffix = f"\nMore matches: task search {query} {page + 2}" if (page + 1) * 20 < len(matches) else ""
        return f"Task search · {len(matches)} match(es) · page {page + 1}\n" + ("\n".join(f"{task['id']} · {task['title']} · {task['duration_minutes']} min" for task in rows) or "No matching tasks.") + suffix
    if command == "tasks":
        tasks = workspace["workflow"]["tasks"]
        try:
            offset = max(0, int(argument or 0))
        except ValueError:
            offset = 0
        page = tasks[offset:offset + 20]
        suffix = f"\nMore tasks: tasks {offset + 20}" if offset + 20 < len(tasks) else ""
        return f"Tasks {offset + 1}–{offset + len(page)} of {len(tasks)}\n" + "\n".join(f"{task['id']} · {task['title']} · {task['duration_minutes']} min" for task in page) + suffix
    if command in {"workspace", "overview"}:
        workflow = workspace["workflow"]
        total_tasks = len(workflow.get("tasks", []))
        total_outages = len(workflow.get("outages", []))
        confirmed = sum(item.get("status") == "confirmed" for item in workflow.get("outages", []))
        planned = sum(item.get("status") == "planned" for item in workflow.get("outages", []))
        schedule = workspace.get("schedule") or {}
        placements = schedule.get("placements", [])
        placed = sum(item.get("status") == "scheduled" for item in placements)
        evidence = "historical context only" if workflow.get("historical_hourly_risk") else "no historical report imported"
        return (f"Workspace overview · version {workspace.get('version', 0)}\nTasks: {total_tasks} · scheduled: {placed}\n"
                f"Outages: {total_outages} ({confirmed} confirmed, {planned} planned)\n"
                f"Schedule: {'saved' if schedule else 'not optimized'} · evidence: {evidence}\n"
                f"Historical report rows: {workspace.get('imported_report_count', 0)}")
    if command == "task" and argument.lower().startswith("remove "):
        task_id = argument.split(maxsplit=1)[1]
        tasks = workspace["workflow"]["tasks"]
        if not any(task["id"] == task_id for task in tasks):
            return "Task ID not found. Use tasks to list task IDs."
        workspace["workflow"]["tasks"] = [task for task in tasks if task["id"] != task_id]
        for task in workspace["workflow"]["tasks"]:
            task["dependencies"] = [dep for dep in task["dependencies"] if dep != task_id]
        workspace["schedule"] = None
        _save(channel, user_id, workspace)
        return f"Task {task_id} removed. Send optimize to rebuild the schedule."
    if command == "task" and argument.lower().startswith("show "):
        task_id = argument.split(maxsplit=1)[1]
        tasks = workspace["workflow"]["tasks"]
        task = next((item for item in tasks if item["id"] == task_id), None)
        if not task:
            return "Task ID not found. Use tasks to list task IDs."
        unlocks = [item["title"] for item in tasks if task_id in item["dependencies"]]
        return (f"{task['title']} · {task['duration_minutes']} min · priority {task['priority']}\n"
                f"Deadline: {task['deadline']}\nDepends on: {', '.join(task['dependencies']) or 'nothing'}\n"
                f"Unlocks: {', '.join(unlocks) or 'nothing'}\nResources: {', '.join(task['resources']) or 'none'}\n"
                f"Electricity: {'required' if task['requires_electricity'] else 'not required'} · checkpoint {task['checkpoint_minutes']} min")
    if command == "task" and argument.lower().startswith("update "):
        try:
            _, task_id, patch_text = argument.split(maxsplit=2)
            patch = json.loads(patch_text)
            tasks = workspace["workflow"]["tasks"]
            if not any(task["id"] == task_id for task in tasks):
                return "Task ID not found. Use tasks to list task IDs."
            candidate_tasks = [{**task, **patch} if task["id"] == task_id else task for task in tasks]
            candidate = {**workspace["workflow"], "tasks": candidate_tasks}
            validate_workflow(candidate)
        except (ValueError, json.JSONDecodeError, ValidationError) as error:
            return f"Task not updated. Use task update <id> followed by a JSON object of changed fields. Details: {error}"
        workspace["workflow"] = candidate
        workspace["schedule"] = None
        _save(channel, user_id, workspace)
        return f"Task {task_id} updated. Send optimize to rebuild the schedule."
    if command == "task" and argument.lower().startswith("add "):
        try:
            task = json.loads(argument[4:])
            candidate = {**workspace["workflow"], "tasks": [*workspace["workflow"]["tasks"], task]}
            validate_workflow(candidate)
        except (json.JSONDecodeError, ValidationError, ValueError) as error:
            return f"Task not added. Send task add followed by a JSON task object with all required fields. Details: {error}"
        workspace["workflow"] = candidate
        workspace["schedule"] = None
        _save(channel, user_id, workspace)
        return f"Task {task['id']} added. Send optimize to build a new schedule."
    if command == "task" and argument.lower() == "add":
        workspace["draft"] = {"kind": "task", "values": []}
        _save(channel, user_id, workspace)
        return _prompt_for_draft(workspace["draft"])
    if command == "outage" and argument.lower().startswith("add "):
        try:
            outage = json.loads(argument[4:])
            candidate = {**workspace["workflow"], "outages": [*workspace["workflow"]["outages"], outage]}
            workflow = validate_workflow(candidate)
            if outage["status"] == "confirmed":
                if workspace.get("schedule"):
                    revised, schedule = reschedule_for_outage(workflow, ScheduleResult.model_validate(workspace["schedule"]), OutageWindow.model_validate(outage))
                    workspace["workflow"] = revised.model_dump(mode="json")
                    workspace["schedule"] = schedule.model_dump(mode="json")
                else:
                    workspace["workflow"] = candidate
                    workspace["schedule"] = optimize_schedule(workflow).model_dump(mode="json")
            else:
                workspace["workflow"] = candidate
                workspace["schedule"] = None
        except (json.JSONDecodeError, ValidationError, ValueError, KeyError) as error:
            return f"Outage not added. Send outage add followed by an outage JSON object. Details: {error}"
        _save(channel, user_id, workspace)
        return "Outage saved. The schedule is ready." if outage["status"] == "confirmed" else "Planned outage saved as advisory context. Send optimize to rebuild the schedule."
    if command == "outage" and argument.lower() == "add":
        workspace["draft"] = {"kind": "outage", "values": []}
        _save(channel, user_id, workspace)
        return _prompt_for_draft(workspace["draft"])
    if command == "horizon":
        try:
            start, hours = argument.rsplit(maxsplit=1)
            parsed_start = datetime.fromisoformat(start)
            if parsed_start.tzinfo is None:
                raise ValueError("include a timezone offset in the start datetime")
            candidate = {**workspace["workflow"], "horizon_start": parsed_start.isoformat(), "horizon_hours": int(hours)}
            validate_workflow(candidate)
        except (ValueError, ValidationError) as error:
            return f"Horizon not changed. Use horizon <timezone-aware ISO datetime> <hours from 1 to 72>. Details: {error}"
        workspace["workflow"] = candidate
        workspace["schedule"] = None
        _save(channel, user_id, workspace)
        return "Planning horizon updated. Send optimize to build a new schedule."
    if command == "outage" and argument.lower().startswith("list"):
        try:
            page = max(0, int(argument.split(maxsplit=2)[2]) - 1)
        except (ValueError, IndexError):
            page = 0
        from .bot_charts import outage_page
        return outage_page(workspace, page)
    if command == "outage" and argument.lower().startswith("remove "):
        outage_id = argument.split(maxsplit=1)[1]
        outages = workspace["workflow"].get("outages", [])
        if not any(item["id"] == outage_id for item in outages):
            return "Outage ID not found. Use outage list to see saved windows."
        workspace["workflow"]["outages"] = [item for item in outages if item["id"] != outage_id]
        workspace["schedule"] = None
        _save(channel, user_id, workspace)
        return f"Outage {outage_id} removed. Send optimize to rebuild the schedule."
    if command == "optimize":
        if not workspace["workflow"].get("tasks"):
            return "Add at least one task with task add before optimizing."
        workflow = validate_workflow(workspace["workflow"])
        result = optimize_schedule(workflow).model_dump(mode="json")
        workspace["schedule"] = result
        _save(channel, user_id, workspace)
        count = sum(p["status"] == "scheduled" for p in result["placements"])
        return f"Schedule ready: {count} of {len(result['placements'])} tasks placed. Use schedule to view it."
    if command == "schedule":
        schedule = workspace.get("schedule")
        if not schedule:
            return "No schedule yet. Send optimize first."
        try:
            offset = max(0, int(argument or 0))
        except ValueError:
            offset = 0
        placements = schedule["placements"]
        rows = []
        for placement in placements[offset:offset + 15]:
            task = next((t for t in workspace["workflow"]["tasks"] if t["id"] == placement["task_id"]), None)
            title = task["title"] if task else placement["task_id"]
            rows.append(f"{title}: {placement.get('start', 'Unscheduled')}" if placement["status"] == "scheduled" else f"{title}: not placed ({placement.get('reason') or 'no slot'})")
        suffix = f"\nMore placements: schedule {offset + 15}" if offset + 15 < len(placements) else ""
        return f"Schedule {offset + 1}–{offset + len(rows)} of {len(placements)}\n" + "\n".join(rows) + suffix
    if command == "simulate":
        workflow = validate_workflow(workspace["workflow"])
        outage_start = workflow.horizon_start + timedelta(minutes=75)
        outage = OutageWindow(id=f"simulation-{int(datetime.now(timezone.utc).timestamp())}",
                              start=outage_start, end=outage_start + timedelta(minutes=120),
                              status="confirmed", scope="Simulation", source="GridShift simulation")
        simulated = workflow.model_copy(update={"outages": [*workflow.outages, outage]})
        if workspace.get("schedule"):
            revised, result = reschedule_for_outage(simulated, ScheduleResult.model_validate(workspace["schedule"]), outage)
        else:
            revised = simulated
            result = optimize_schedule(simulated)
        changed = []
        previous = {item["task_id"]: item for item in (workspace.get("schedule") or {}).get("placements", [])}
        for placement in result.placements:
            prior = previous.get(placement.task_id)
            if not prior or prior.get("start") != placement.start.isoformat():
                title = next(task.title for task in workflow.tasks if task.id == placement.task_id)
                changed.append(f"{title}: {placement.start.isoformat() if placement.status == 'scheduled' else 'not placed'}")
        old_progress = {task.id: task.completed_minutes for task in workflow.tasks}
        progress_deltas = [(task.title, task.completed_minutes - old_progress.get(task.id, 0))
                           for task in revised.tasks if task.completed_minutes != old_progress.get(task.id, 0)]
        progress_summary = ("Recovered progress: " + "; ".join(f"{title} +{delta} min" for title, delta in progress_deltas)
                            if progress_deltas else "Recovered progress: no additional task progress was recorded by this scenario.")
        return ("Illustrative simulation only. No workspace changes were saved.\n"
                f"{progress_summary}\n"
                + ("\n".join(changed) if changed else "No task start times changed."))
    if command == "evaluate":
        result = evaluate_scenario(validate_workflow(workspace["workflow"]))
        return f"Evaluation · {result.get('label', 'simulation')}\n" + "\n".join(
            f"{p['policy']}: {p['completed_rate_pct']}% complete ({p['completed_tasks']} tasks), "
            f"{p['lost_work_minutes']} min lost, {p['idle_minutes']} min idle, "
            f"{p['deadline_violations']} deadline misses"
            for p in result.get("policies", []))
    if command == "data":
        try:
            from .main import _historical_summary
            summary = _historical_summary()
            rows = int(summary.get("rows", 0))
            sample = summary.get("esmi_sample", {})
            sample_rows = sample.get("total_minutes", sample.get("records", "unknown"))
            sources = summary.get("discoms", {})
            source_names = ", ".join(sorted(sources)) or "Delhi utility reports"
            report_url = summary.get("source_url", "source URL unavailable")
            revision = summary.get("source_revision", "revision unavailable")
            source_url = sample.get("source_url", "source URL unavailable")
            period = f"{sample.get('period_start_local', 'unknown')} to {sample.get('period_end_local', 'unknown')}"
            return (f"Historical evidence sources: {source_names} ({rows:,} report rows); "
                    f"ESMI sample {sample.get('location', 'Aundh')}, {period}, {sample_rows} minutes. "
                    f"TrustBridge provenance: {report_url} ({revision}); ESMI provenance: {source_url}. "
                    "These are historical context only; there is no live outage feed, "
                    "so current supply remains unknown.")
        except HTTPException:
            return "Historical summaries are unavailable. GridShift has no live outage feed, so current supply remains unknown."
    if command == "import" and argument:
        try:
            if len(argument.encode("utf-8")) > 250_000:
                return "Workspace import is too large for a safe preview. Export a smaller workspace or use the offline PWA."
            imported = json.loads(argument)
            workflow = validate_workflow(imported.get("workflow", imported))
            schedule = imported.get("schedule")
            if schedule:
                try:
                    parsed_schedule = ScheduleResult.model_validate(schedule)
                    if {placement.task_id for placement in parsed_schedule.placements} != {task.id for task in workflow.tasks}:
                        schedule = None
                except ValidationError:
                    schedule = None
            candidate = {"workflow": workflow.model_dump(mode="json"), "schedule": schedule,
                         "imported_report_count": int(imported.get("imported_report_count", 0)),
                         "storage_key": workspace.get("storage_key", f"{channel}:{user_id}"), "version": workspace["version"]}
            tasks = len(workflow.tasks)
            outages = len(workflow.outages)
            workspace["draft"] = {"kind": "import", "confirm": True,
                                   "preview": {"workspace": candidate},
                                   "summary": f"Workspace JSON preview: {tasks} tasks, {outages} outage records, {candidate['imported_report_count']} historical report rows, {'compatible saved schedule' if schedule else 'schedule will be recomputed'}."}
            _save(channel, user_id, workspace)
        except (json.JSONDecodeError, ValidationError, ValueError, AttributeError) as error:
            return f"Workspace not imported. Check the versioned GridShift JSON export. Details: {error}"
        return workspace["draft"]["summary"] + " Reply yes to replace this workspace or no to cancel."
    if command in {"schedule", "optimize", "simulate", "evaluate"} and not workspace["workflow"].get("tasks"):
        return "This workspace has no tasks yet. Add a task first, or send demo to load the sample workflow."
    return "Unknown command. Send help to see available commands."


def _telegram_messages(payload: dict[str, Any]) -> list[tuple[str, str, str]]:
    message = payload.get("message") or payload.get("edited_message")
    if not message:
        return []
    chat = message.get("chat", {})
    if chat.get("type") != "private":
        return []
    body = message.get("text")
    document = message.get("document")
    if document:
        body = "__FILE__" + json.dumps({"channel": "telegram", "file_id": document["file_id"],
                                        "filename": document.get("file_name", "upload"), "size": document.get("file_size", 0)})
    if not body:
        return []
    return [(str(chat["id"]), str(message.get("message_id", "")), body)]


def _whatsapp_messages(payload: dict[str, Any]) -> list[tuple[str, str, str]]:
    records = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            for message in value.get("messages", []):
                sender = message.get("from_user_id") or message.get("from")
                text = message.get("text", {}).get("body")
                button_reply = message.get("interactive", {}).get("button_reply")
                if button_reply:
                    text = button_reply.get("id")
                document = message.get("document")
                if document:
                    text = "__FILE__" + json.dumps({"channel": "whatsapp", "file_id": document["id"],
                                                     "filename": document.get("filename", "upload"),
                                                     "mime_type": document.get("mime_type", "")})
                if sender and text:
                    records.append((str(sender), str(message.get("id", "")), text))
    return records


def _whatsapp_single_message_events(payload: dict[str, Any]) -> list[dict[str, Any]]:
    events = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            for message in change.get("value", {}).get("messages", []):
                events.append({"entry": [{"changes": [{"value": {"messages": [message]}}]}]})
    return events


def _send(channel: str, user_id: str, text: str) -> None:
    if text.startswith("__CHART__"):
        chart = json.loads(text[len("__CHART__"):])
        content = base64.b64decode(chart["image"], validate=True)
        caption = str(chart.get("caption", ""))[:1000]
        token = get_secret("TELEGRAM_BOT_TOKEN") if channel == "telegram" else get_secret("WHATSAPP_ACCESS_TOKEN")
        if not token:
            raise RuntimeError(f"{channel.title()} sending is not configured")
        boundary = "GridShiftChartBoundary"
        if channel == "telegram":
            body = _multipart(boundary, {"chat_id": user_id, "caption": caption}, "photo", "gridshift-chart.png", content, "image/png")
            request = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendPhoto", data=body,
                                             headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        else:
            version = os.getenv("WHATSAPP_GRAPH_VERSION", "v27.0")
            phone_id = os.getenv("WHATSAPP_PHONE_NUMBER_ID")
            if not phone_id:
                raise RuntimeError("WhatsApp sending is not configured")
            media = _multipart(boundary, {"messaging_product": "whatsapp"}, "file", "gridshift-chart.png", content, "image/png")
            upload = urllib.request.Request(f"https://graph.facebook.com/{version}/{phone_id}/media", data=media,
                                            headers={"Authorization": f"Bearer {token}", "Content-Type": f"multipart/form-data; boundary={boundary}"})
            with urllib.request.urlopen(upload, timeout=15) as response:
                media_id = json.loads(response.read())["id"]
            payload = {"messaging_product": "whatsapp", "to": user_id, "type": "image",
                       "image": {"id": media_id, "caption": caption}}
            request = urllib.request.Request(f"https://graph.facebook.com/{version}/{phone_id}/messages", data=json.dumps(payload).encode(),
                                             headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=15):
            pass
        return
    if text.startswith("__EXPORT__"):
        content = text[len("__EXPORT__"):].encode("utf-8")
        token = get_secret("TELEGRAM_BOT_TOKEN") if channel == "telegram" else get_secret("WHATSAPP_ACCESS_TOKEN")
        boundary = "GridShiftBoundary"
        if not token:
            raise RuntimeError(f"{channel.title()} sending is not configured")
        if channel == "telegram":
            body = _multipart(boundary, {"chat_id": user_id}, "document", "gridshift-workspace.json", content)
            request = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendDocument", data=body,
                                             headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        else:
            version = os.getenv("WHATSAPP_GRAPH_VERSION", "v27.0")
            phone_id = os.getenv("WHATSAPP_PHONE_NUMBER_ID")
            if not phone_id:
                raise RuntimeError("WhatsApp sending is not configured")
            body = _multipart(boundary, {"messaging_product": "whatsapp"}, "file", "gridshift-workspace.json", content)
            upload = urllib.request.Request(f"https://graph.facebook.com/{version}/{phone_id}/media", data=body,
                                            headers={"Authorization": f"Bearer {token}", "Content-Type": f"multipart/form-data; boundary={boundary}"})
            with urllib.request.urlopen(upload, timeout=15) as response:
                media_id = json.loads(response.read())["id"]
            payload = {"messaging_product": "whatsapp", "to": user_id, "type": "document",
                       "document": {"id": media_id, "filename": "gridshift-workspace.json"}}
            endpoint = f"https://graph.facebook.com/{version}/{phone_id}/messages"
            request = urllib.request.Request(endpoint, data=json.dumps(payload).encode(), headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=15):
            pass
        return
    # Provider APIs impose per-message limits. Preserve the full reply by
    # sending bounded chunks in order instead of truncating a schedule/report.
    limit = 4096
    if len(text) > limit:
        remaining = text
        while remaining:
            boundary = min(limit, len(remaining))
            if boundary < len(remaining):
                newline = remaining.rfind("\n", 0, boundary)
                if newline > boundary // 2:
                    boundary = newline + 1
            _send(channel, user_id, remaining[:boundary])
            remaining = remaining[boundary:]
        return
    if channel == "telegram":
        token = get_secret("TELEGRAM_BOT_TOKEN")
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        body = {"chat_id": user_id, "text": text,
                "reply_markup": {"keyboard": [["tasks", "optimize"], ["schedule", "evaluate"], ["outage list", "help"]], "resize_keyboard": True}}
    else:
        token = get_secret("WHATSAPP_ACCESS_TOKEN")
        phone_id = os.getenv("WHATSAPP_PHONE_NUMBER_ID")
        version = os.getenv("WHATSAPP_GRAPH_VERSION", "v27.0")
        url = f"https://graph.facebook.com/{version}/{phone_id}/messages"
        if len(text) <= 900:
            body = {"messaging_product": "whatsapp", "to": user_id, "type": "interactive",
                    "interactive": {"type": "button", "body": {"text": text},
                                    "action": {"buttons": [{"type": "reply", "reply": {"id": command, "title": label}}
                                                              for command, label in (("tasks", "Tasks"), ("optimize", "Optimize"), ("schedule", "Schedule"))]}}}
        else:
            body = {"messaging_product": "whatsapp", "to": user_id, "type": "text", "text": {"body": text}}
    if not token or (channel == "whatsapp" and not os.getenv("WHATSAPP_PHONE_NUMBER_ID")):
        raise HTTPException(status_code=503, detail=f"{channel.title()} sending is not configured")
    try:
        request = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=8):
            pass
    except Exception as error:
        raise HTTPException(status_code=502, detail=f"{channel.title()} send failed") from error


def _multipart(boundary: str, fields: dict[str, str], file_field: str, filename: str, content: bytes,
               mime_type: str = "application/json") -> bytes:
    sections = []
    for name, value in fields.items():
        sections.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode())
    sections.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{file_field}\"; filename=\"{filename}\"\r\nContent-Type: {mime_type}\r\n\r\n".encode())
    sections.append(content)
    sections.append(f"\r\n--{boundary}--\r\n".encode())
    return b"".join(sections)


def _download_document(document: dict[str, Any]) -> bytes:
    channel = document["channel"]
    if channel == "telegram":
        token = get_secret("TELEGRAM_BOT_TOKEN")
        if not token:
            raise ValueError("Telegram file download is not configured")
        base = f"https://api.telegram.org/bot{token}"
        try:
            with urllib.request.urlopen(f"{base}/getFile?file_id={document['file_id']}", timeout=8) as response:
                metadata = json.loads(response.read())
            path = metadata["result"]["file_path"]
        except urllib.error.HTTPError as error:
            if 400 <= error.code < 500 and error.code not in {408, 429}:
                raise PermanentAttachmentError("The provider rejected this file.") from error
            raise
        except (json.JSONDecodeError, KeyError, TypeError) as error:
            raise PermanentAttachmentError("The provider returned invalid file metadata.") from error
        url = f"https://api.telegram.org/file/bot{token}/{path}"
        declared_size = int(document.get("size", 0))
    else:
        token = get_secret("WHATSAPP_ACCESS_TOKEN")
        version = os.getenv("WHATSAPP_GRAPH_VERSION", "v27.0")
        if not token:
            raise ValueError("WhatsApp file download is not configured")
        request = urllib.request.Request(f"https://graph.facebook.com/{version}/{document['file_id']}", headers={"Authorization": f"Bearer {token}"})
        try:
            with urllib.request.urlopen(request, timeout=8) as response:
                metadata = json.loads(response.read())
            url = metadata["url"]
        except urllib.error.HTTPError as error:
            if 400 <= error.code < 500 and error.code not in {408, 429}:
                raise PermanentAttachmentError("The provider rejected this file.") from error
            raise
        except (json.JSONDecodeError, KeyError, TypeError) as error:
            raise PermanentAttachmentError("The provider returned invalid file metadata.") from error
        if urlparse(url).hostname != "lookaside.fbsbx.com":
            raise PermanentAttachmentError("Unexpected WhatsApp media host")
        declared_size = int(metadata.get("file_size", 0))
    if declared_size > 5 * 1024 * 1024:
        raise PermanentAttachmentError("File exceeds 5 MB limit")
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"} if channel == "whatsapp" else {})
    try:
        with urllib.request.urlopen(request, timeout=15) as response:
            content = response.read(5 * 1024 * 1024 + 1)
    except urllib.error.HTTPError as error:
        if 400 <= error.code < 500 and error.code not in {408, 429}:
            raise PermanentAttachmentError("The provider rejected this file.") from error
        raise
    if len(content) > 5 * 1024 * 1024:
        raise PermanentAttachmentError("File exceeds 5 MB limit")
    return content


@router.post("/telegram")
async def telegram_webhook(request: Request, x_telegram_bot_api_secret_token: str | None = Header(default=None)):
    expected = get_secret("TELEGRAM_WEBHOOK_SECRET")
    if not expected or not hmac.compare_digest(expected, x_telegram_bot_api_secret_token or ""):
        raise HTTPException(status_code=403, detail="Invalid Telegram webhook secret")
    body = await request.body()
    if len(body) > 1024 * 1024:
        raise HTTPException(status_code=413, detail="Telegram update is too large")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as error:
        raise HTTPException(status_code=400, detail="Invalid Telegram update") from error
    if _telegram_messages(payload):
        _enqueue("telegram", payload)
    return {"ok": True}


@router.get("/whatsapp", response_class=PlainTextResponse)
def whatsapp_verify(mode: str | None = Query(default=None, alias="hub.mode"), token: str | None = Query(default=None, alias="hub.verify_token"), challenge: str | None = Query(default=None, alias="hub.challenge")):
    expected = get_secret("WHATSAPP_VERIFY_TOKEN")
    if mode != "subscribe" or not expected or not hmac.compare_digest(token or "", expected):
        raise HTTPException(status_code=403, detail="Webhook verification failed")
    return challenge or ""


@router.post("/whatsapp")
async def whatsapp_webhook(request: Request, x_hub_signature_256: str | None = Header(default=None)):
    secret = get_secret("WHATSAPP_APP_SECRET")
    body = await request.body()
    if len(body) > 3 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="WhatsApp update is too large")
    signature = "sha256=" + hmac.new((secret or "").encode(), body, hashlib.sha256).hexdigest()
    if not secret or not hmac.compare_digest(signature, x_hub_signature_256 or ""):
        raise HTTPException(status_code=403, detail="Invalid WhatsApp webhook signature")
    try:
        payload = json.loads(body)
    except json.JSONDecodeError as error:
        raise HTTPException(status_code=400, detail="Invalid WhatsApp update") from error
    for message_event in _whatsapp_single_message_events(payload):
        _enqueue("whatsapp", message_event)
    return {"ok": True}
