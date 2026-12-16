"""Chat channel adapters for the shared GridShift scheduling domain."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import csv
import io
import json
import os
import secrets
import time
import urllib.request
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Header, HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from pydantic import ValidationError

from .evaluation import evaluate_scenario
from .models import OutageWindow, ScheduleResult
from .reschedule import reschedule_for_outage
from .scheduler import optimize_schedule
from .validation import validate_workflow

router = APIRouter(prefix="/webhooks", tags=["bots"])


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
    storage_key = workspace.get("storage_key", f"{channel}:{user_id}")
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
    identity_key = f"identity:{channel}:{user_id}"
    alias = table.get_item(Key={"workspace_key": identity_key}, ConsistentRead=True).get("Item")
    table.delete_item(Key={"workspace_key": identity_key} if alias else {"workspace_key": f"{channel}:{user_id}"})
    return bool(alias)


def _claim_event(channel: str, event_id: str) -> bool:
    if not event_id:
        return True
    now = int(time.time())
    try:
        _table().put_item(Item={"workspace_key": f"event:{channel}:{event_id}", "status": "processing",
                                "lease_until": now + 60, "event_expires_at": now + 7 * 86400},
                          ConditionExpression="attribute_not_exists(workspace_key) OR lease_until < :now",
                          ExpressionAttributeValues={":now": now})
        return True
    except Exception as error:
        if _is_conditional_failure(error):
            return False
        raise


def _finish_event(channel: str, event_id: str) -> None:
    if event_id:
        _table().update_item(Key={"workspace_key": f"event:{channel}:{event_id}"},
                             UpdateExpression="SET #status = :done REMOVE lease_until",
                             ExpressionAttributeNames={"#status": "status"},
                             ExpressionAttributeValues={":done": "complete"})


def _release_event(channel: str, event_id: str) -> None:
    if event_id:
        _table().update_item(Key={"workspace_key": f"event:{channel}:{event_id}"},
                             UpdateExpression="SET lease_until = :now",
                             ExpressionAttributeValues={":now": 0})


def _enqueue(channel: str, payload: dict[str, Any]) -> None:
    queue_url = os.getenv("BOT_INBOX_QUEUE_URL")
    if not queue_url:
        raise HTTPException(status_code=503, detail="Bot message queue is not configured")
    try:
        import boto3
        boto3.client("sqs").send_message(QueueUrl=queue_url, MessageBody=json.dumps({"channel": channel, "payload": payload}))
    except Exception as error:
        raise HTTPException(status_code=503, detail="Bot message could not be queued") from error


def _enqueue_reply(channel: str, user_id: str, text: str, event_id: str) -> None:
    queue_url = os.getenv("BOT_OUTBOX_QUEUE_URL")
    if not queue_url:
        raise RuntimeError("Bot reply queue is not configured")
    import boto3
    boto3.client("sqs").send_message(QueueUrl=queue_url,
                                     MessageBody=json.dumps({"channel": channel, "user_id": user_id, "text": text}),
                                     MessageGroupId=f"{channel}:{user_id}",
                                     MessageDeduplicationId=hashlib.sha256(f"{channel}:{event_id}".encode()).hexdigest())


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
        for row in reader:
            normalized = {str(key or "").strip(): str(value or "").strip() for key, value in row.items()}
            date = normalized.get("Date", "")
            start_text = normalized.get("Outage_Start_Time") or normalized.get("Start_Time") or normalized.get("From_Time")
            end_text = normalized.get("Outage_End_Time") or normalized.get("End_Time") or normalized.get("To_Time")
            if not (date and start_text and end_text):
                continue
            try:
                started = datetime.strptime(f"{date} {start_text}", "%d-%m-%Y %H:%M").replace(tzinfo=ZoneInfo("Asia/Kolkata"))
                ended = datetime.strptime(f"{date} {end_text}", "%d-%m-%Y %H:%M").replace(tzinfo=ZoneInfo("Asia/Kolkata"))
            except ValueError:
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
        return "No workflow is set up yet. Send demo before importing outage data."
    counts = [0] * 24
    for started in rows:
        counts[started.hour] += 1
    maximum = max(max(counts), 1)
    prior = workspace["workflow"].get("historical_hourly_risk", {})
    workspace["workflow"]["historical_hourly_risk"] = {
        hour: round((float(prior.get(hour, prior.get(str(hour), 0))) + round(count / maximum * 100)) / 2)
        if hour in prior or str(hour) in prior else round(count / maximum * 100)
        for hour, count in enumerate(counts)}
    workspace["imported_report_count"] = int(workspace.get("imported_report_count", 0)) + len(rows)
    workspace["import_filename"] = filename[:120]
    workspace["schedule"] = None
    _save(channel, user_id, workspace)
    return f"Imported {len(rows)} historical report rows from {filename}. They affect hour-of-day context only and are not confirmed outages."


def handle_message(channel: str, user_id: str, text: str) -> str:
    clean_text = text.strip()
    parts = clean_text.split(maxsplit=1)
    command = parts[0].lower().lstrip("/") if parts else "help"
    argument = parts[1] if len(parts) > 1 else ""
    workspace = _workspace(channel, user_id)
    if command in {"start", "help"}:
        if command == "start" and workspace is None:
            workspace = _empty_workspace()
            _save(channel, user_id, workspace)
            return "Welcome to GridShift. Your private workspace is ready. Send task add to create your first task, or demo to try a sample workflow."
        return "GridShift commands: demo, link create, link redeem <code>, link approve <code>, tasks, task show <id>, task add, task update <id> <JSON>, task remove <id>, horizon <ISO datetime> <hours>, outage list, outage add, outage remove <id>, optimize, schedule, simulate, evaluate, data, export, import <JSON>, delete workspace, confirm delete. Use private chat only."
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
        try:
            table.update_item(Key={"workspace_key": key},
                              UpdateExpression="SET #status = :waiting, target_identity = :target",
                              ConditionExpression="#status = :ready AND event_expires_at > :now",
                              ExpressionAttributeNames={"#status": "status"},
                              ExpressionAttributeValues={":waiting": "awaiting_approval", ":ready": "ready",
                                                        ":target": f"{channel}:{user_id}", ":now": int(time.time())})
        except Exception as error:
            if _is_conditional_failure(error):
                return "That link code has already been used or expired."
            raise
        return "Link request sent. The source chat must approve it with link approve <code>."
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
        try:
            table.put_item(Item={"workspace_key": identity_key, "target_workspace_key": link["source_workspace_key"]},
                           ConditionExpression="attribute_not_exists(workspace_key)")
            table.update_item(Key={"workspace_key": key}, UpdateExpression="SET #status = :approved",
                              ConditionExpression="#status = :waiting",
                              ExpressionAttributeNames={"#status": "status"},
                              ExpressionAttributeValues={":approved": "approved", ":waiting": "awaiting_approval"})
        except Exception as error:
            if _is_conditional_failure(error):
                return "The destination already has a workspace or this request was already approved."
            raise
        return "The other private chat is now linked to this workspace."
    if command == "demo":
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
        workspace = {"workflow": demo, "schedule": None, "version": 0}
        _save(channel, user_id, workspace)
        return "Demo workflow loaded. Use optimize to create a schedule."
    if workspace is None:
        return "No workflow is set up yet. Send start to create a private workspace or demo to load the sample workflow."
    if command == "link" and argument.lower() == "create":
        code = secrets.token_urlsafe(8)
        table = _table()
        table.put_item(Item={"workspace_key": f"link:{code}", "source_identity": f"{channel}:{user_id}",
                             "source_workspace_key": workspace.get("storage_key", f"{channel}:{user_id}"),
                             "status": "ready", "event_expires_at": int(time.time()) + 10 * 60},
                       ConditionExpression="attribute_not_exists(workspace_key)")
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
    if draft and draft.get("confirm"):
        if clean_answer := text.strip().lower():
            if clean_answer in {"no", "n", "cancel"}:
                workspace.pop("draft", None)
                _save(channel, user_id, workspace)
                return "Entry cancelled."
            if clean_answer in {"yes", "y"}:
                preview = draft["preview"]
                if draft["kind"] == "task":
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
    if draft:
        draft["values"].append(clean_text)
        prompt_count = 8 if draft["kind"] == "task" else 4
        if len(draft["values"]) < prompt_count:
            _save(channel, user_id, workspace)
            return _prompt_for_draft(draft)
        return _finish_draft(channel, user_id, workspace)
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
    if command == "tasks":
        tasks = workspace["workflow"]["tasks"]
        try:
            offset = max(0, int(argument or 0))
        except ValueError:
            offset = 0
        page = tasks[offset:offset + 20]
        suffix = f"\nMore tasks: tasks {offset + 20}" if offset + 20 < len(tasks) else ""
        return f"Tasks {offset + 1}–{offset + len(page)} of {len(tasks)}\n" + "\n".join(f"{task['id']} · {task['title']} · {task['duration_minutes']} min" for task in page) + suffix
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
    if command == "outage" and argument.lower() == "list":
        outages = workspace["workflow"].get("outages", [])
        return "Outages\n" + ("\n".join(f"{item['id']} · {item['status']} · {item['start']} to {item['end']}" for item in outages) if outages else "No outage windows saved.")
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
            _revised, result = reschedule_for_outage(simulated, ScheduleResult.model_validate(workspace["schedule"]), outage)
        else:
            result = optimize_schedule(simulated)
        changed = []
        previous = {item["task_id"]: item for item in (workspace.get("schedule") or {}).get("placements", [])}
        for placement in result.placements:
            prior = previous.get(placement.task_id)
            if not prior or prior.get("start") != placement.start.isoformat():
                title = next(task.title for task in workflow.tasks if task.id == placement.task_id)
                changed.append(f"{title}: {placement.start.isoformat() if placement.status == 'scheduled' else 'not placed'}")
        return "Illustrative simulation only. No workspace changes were saved.\n" + ("\n".join(changed) if changed else "No task start times changed.")
    if command == "evaluate":
        result = evaluate_scenario(validate_workflow(workspace["workflow"]))
        return f"Evaluation · {result.get('label', 'simulation')}\n" + "\n".join(
            f"{p['policy']}: {p['completed_rate_pct']}% complete, {p['lost_work_minutes']} min lost"
            for p in result.get("policies", []))
    if command == "data":
        try:
            from .main import _historical_summary
            summary = _historical_summary()
            rows = int(summary.get("rows", 0))
            sample = summary.get("esmi_sample", {})
            sample_rows = sample.get("total_minutes", sample.get("records", "unknown"))
            return f"Historical reports: {rows:,} Delhi utility rows. ESMI sample: {sample_rows} minutes. These are historical context only. GridShift has no live outage feed, so current supply remains unknown."
        except HTTPException:
            return "Historical summaries are unavailable. GridShift has no live outage feed, so current supply remains unknown."
    if command == "import" and argument:
        try:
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
            workspace = {"workflow": workflow.model_dump(mode="json"), "schedule": schedule,
                         "imported_report_count": int(imported.get("imported_report_count", 0)),
                         "storage_key": workspace.get("storage_key", f"{channel}:{user_id}"), "version": workspace["version"]}
            _save(channel, user_id, workspace)
        except (json.JSONDecodeError, ValidationError, ValueError, AttributeError) as error:
            return f"Workspace not imported. Check the versioned GridShift JSON export. Details: {error}"
        return "Workspace imported and validated."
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
    if text.startswith("__EXPORT__"):
        content = text[len("__EXPORT__"):].encode("utf-8")
        token = os.getenv("TELEGRAM_BOT_TOKEN") if channel == "telegram" else os.getenv("WHATSAPP_ACCESS_TOKEN")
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
    if channel == "telegram":
        token = os.getenv("TELEGRAM_BOT_TOKEN")
        url = f"https://api.telegram.org/bot{token}/sendMessage"
        body = {"chat_id": user_id, "text": text,
                "reply_markup": {"keyboard": [["tasks", "optimize"], ["schedule", "evaluate"], ["outage list", "help"]], "resize_keyboard": True}}
    else:
        token = os.getenv("WHATSAPP_ACCESS_TOKEN")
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
        import urllib.request
        request = urllib.request.Request(url, data=json.dumps(body).encode(), headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=8):
            pass
    except Exception as error:
        raise HTTPException(status_code=502, detail=f"{channel.title()} send failed") from error


def _multipart(boundary: str, fields: dict[str, str], file_field: str, filename: str, content: bytes) -> bytes:
    sections = []
    for name, value in fields.items():
        sections.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name}\"\r\n\r\n{value}\r\n".encode())
    sections.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{file_field}\"; filename=\"{filename}\"\r\nContent-Type: application/json\r\n\r\n".encode())
    sections.append(content)
    sections.append(f"\r\n--{boundary}--\r\n".encode())
    return b"".join(sections)


def _download_document(document: dict[str, Any]) -> bytes:
    import urllib.request
    channel = document["channel"]
    if channel == "telegram":
        token = os.getenv("TELEGRAM_BOT_TOKEN")
        if not token:
            raise ValueError("Telegram file download is not configured")
        base = f"https://api.telegram.org/bot{token}"
        with urllib.request.urlopen(f"{base}/getFile?file_id={document['file_id']}", timeout=8) as response:
            metadata = json.loads(response.read())
        path = metadata["result"]["file_path"]
        url = f"https://api.telegram.org/file/bot{token}/{path}"
        declared_size = int(document.get("size", 0))
    else:
        token = os.getenv("WHATSAPP_ACCESS_TOKEN")
        version = os.getenv("WHATSAPP_GRAPH_VERSION", "v27.0")
        if not token:
            raise ValueError("WhatsApp file download is not configured")
        request = urllib.request.Request(f"https://graph.facebook.com/{version}/{document['file_id']}", headers={"Authorization": f"Bearer {token}"})
        with urllib.request.urlopen(request, timeout=8) as response:
            metadata = json.loads(response.read())
        url = metadata["url"]
        if urlparse(url).hostname != "lookaside.fbsbx.com":
            raise ValueError("Unexpected WhatsApp media host")
        declared_size = int(metadata.get("file_size", 0))
    if declared_size > 5 * 1024 * 1024:
        raise ValueError("File exceeds 5 MB limit")
    request = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"} if channel == "whatsapp" else {})
    with urllib.request.urlopen(request, timeout=15) as response:
        content = response.read(5 * 1024 * 1024 + 1)
    if len(content) > 5 * 1024 * 1024:
        raise ValueError("File exceeds 5 MB limit")
    return content


@router.post("/telegram")
async def telegram_webhook(request: Request, x_telegram_bot_api_secret_token: str | None = Header(default=None)):
    expected = os.getenv("TELEGRAM_WEBHOOK_SECRET")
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
    expected = os.getenv("WHATSAPP_VERIFY_TOKEN")
    if mode != "subscribe" or not expected or not hmac.compare_digest(token or "", expected):
        raise HTTPException(status_code=403, detail="Webhook verification failed")
    return challenge or ""


@router.post("/whatsapp")
async def whatsapp_webhook(request: Request, x_hub_signature_256: str | None = Header(default=None)):
    secret = os.getenv("WHATSAPP_APP_SECRET")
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
