"""Tools a phone voice agent calls mid-conversation.

The agent handles speech and language. These endpoints keep the day's jobs and let the
CP-SAT solver decide the plan, so the agent never has to work out times itself.
Every reply carries a short `say` string for the agent to speak in the caller's language.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import functools
import hmac
import json
import math
import os
import re
import threading
import time
from typing import Any, Callable

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, Field, ValidationError, field_validator

from .backup import plan_backup
from .models import BackupSource, OutageWindow, ScheduleResult, Task, Workflow
from .scheduler import FINE_SLOT_MINUTES, optimize_schedule
from .validation import validate_workflow
from .bot_secrets import get_secret
from .voice_inputs import minutes_or_unknown, rate_or_unknown, yes_or_no
from .voice_link import (claim_digest, mint_scoped_token, verify_scoped_token,
                         verify_session_assertion)

IST = timezone(timedelta(hours=5, minutes=30))
STATE_TTL_SECONDS = 48 * 60 * 60
# Median unplanned outage in the 2024-25 Delhi utility reports. A starting guess, not a forecast.
TYPICAL_CUT_MINUTES = 46
CHECKPOINT_MINUTES = 15
CUT_ID = "voice-cut"
MAX_CUT_MINUTES = 12 * 60
# An example diesel cost, always described as one. The caller's own rate replaces it.
EXAMPLE_COST_PER_HOUR = 200
DEFAULT_RUN_LIMIT_MINUTES = 240
# The caller is waiting on the phone: Sarvam gives up after 15 seconds and a cold start uses about 4.5 of them.
BACKUP_BUDGET_SECONDS = 5.0

_memory: dict[str, str] = {}
_memory_lock = threading.Lock()
# Default for `_save`: replace whatever is stored.
_ANY = object()


class _Conflict(Exception):
    """Another call saved the day after this one read it."""


def _retry_on_conflict(tries: int) -> Callable:
    """Phone agents send overlapping tool calls. Redo the whole call from the newer day so neither change is lost."""
    def wrap(handler: Callable) -> Callable:
        @functools.wraps(handler)
        def run(*args, **kwargs):
            for _ in range(tries):
                try:
                    return handler(*args, **kwargs)
                except _Conflict:
                    continue
            return _problem("The plan was changed by another request at the same moment. Nothing was saved for this one. Try again.")
        return run
    return wrap


def _now() -> datetime:
    """Current IST time, rounded up to five minutes so spoken times are easy to follow."""
    now = datetime.now(IST).replace(second=0, microsecond=0)
    return now + timedelta(minutes=-now.minute % 5)


def require_token(authorization: str = Header(default="")) -> None:
    try:
        expected = get_secret("VOICE_TOOL_TOKEN")
    except RuntimeError as error:
        raise HTTPException(status_code=503, detail="Voice tools are unavailable") from error
    if not expected:
        raise HTTPException(status_code=503, detail="Voice tools are not configured")
    if not hmac.compare_digest(authorization.encode(), f"Bearer {expected}".encode()):
        raise HTTPException(status_code=401, detail="Invalid voice tool token")


router = APIRouter(prefix="/api/voice", dependencies=[Depends(require_token)])


class ShopRequest(BaseModel):
    shop_id: str = Field(default="demo-shop", pattern=r"^[A-Za-z0-9_-]{1,40}$")


class Job(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    minutes: int = Field(ge=5, le=12 * 60)
    needs_power: bool
    due: str = Field(description="24-hour HH:MM in IST")
    worker: str = Field(default="you", max_length=40)
    machine: str = Field(default="", max_length=40)
    after: list[str] = Field(default_factory=list)

    @field_validator("after", mode="before")
    @classmethod
    def after_as_list(cls, value: Any) -> Any:
        if value in (None, ""):
            return []
        return [value] if isinstance(value, str) else value


class SaveDayRequest(ShopRequest):
    jobs: list[Job] = Field(min_length=1, max_length=20)

    @field_validator("jobs", mode="before")
    @classmethod
    def jobs_from_json(cls, value: Any) -> Any:
        # Some agent tool builders can only send text fields, so accept the list as JSON text too.
        return json.loads(value) if isinstance(value, str) else value


class PowerCutRequest(ShopRequest):
    # Read by voice_inputs, so an unusable value gets a spoken question instead of an HTTP error.
    expected_minutes: Any = None


class BackupPlanRequest(ShopRequest):
    cost_per_hour: Any = None
    max_minutes: Any = None
    run_it: Any = False


class JobStatusRequest(ShopRequest):
    title: str = Field(min_length=1, max_length=80)
    done: bool


class GeneratorRun(BaseModel):
    """An answer to "should I run the generator?". With `chosen`, the plan may use power inside its window."""
    asked_at: datetime
    start: datetime | None = None
    end: datetime | None = None
    cost_per_hour: float
    example_rate: bool
    max_minutes: int
    whole_cut_minutes: int
    limited: bool = False
    rest_of_cut: bool = False
    saved_task_ids: list[str] = Field(default_factory=list)
    at_risk_task_ids: list[str] = Field(default_factory=list)
    proven: bool = False
    guess: bool = False
    chosen: bool = False

    @property
    def minutes(self) -> int:
        return int((self.end - self.start).total_seconds() // 60) if self.start and self.end else 0

    @property
    def cost(self) -> float:
        return round(self.minutes * self.cost_per_hour / 60, 2)

    @property
    def whole_cut_cost(self) -> float:
        return round(self.whole_cut_minutes * self.cost_per_hour / 60, 2)


class LinkExchangeRequest(BaseModel):
    code: str = Field(min_length=24, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")


class LinkedSaveDayRequest(BaseModel):
    jobs: list[Job] = Field(min_length=1, max_length=20)

    @field_validator("jobs", mode="before")
    @classmethod
    def jobs_from_json(cls, value: Any) -> Any:
        return json.loads(value) if isinstance(value, str) else value


class LinkedJobStatusRequest(BaseModel):
    title: str = Field(min_length=1, max_length=80)
    done: bool


def _table():
    name = os.getenv("SCHEDULE_CACHE_TABLE")
    if not name:
        return None
    import boto3

    return boto3.resource("dynamodb").Table(name)


def _load(shop_id: str) -> dict | None:
    key = f"voice#{shop_id}"
    try:
        table = _table()
        if table is None:
            raw = _memory.get(key)
        else:
            item = table.get_item(Key={"request_hash": key}, ConsistentRead=True).get("Item")
            raw = item["schedule_json"] if item and int(item["expires_at"]) > time.time() else None
    except Exception as error:
        raise HTTPException(status_code=503, detail="Could not read the saved day") from error
    if raw is None:
        return None
    saved = json.loads(raw)
    return {"workflow": Workflow.model_validate(saved["workflow"]),
            "schedule": ScheduleResult.model_validate(saved["schedule"]),
            "generator": GeneratorRun.model_validate(saved["generator"]) if saved.get("generator") else None,
            "answer": GeneratorRun.model_validate(saved["answer"]) if saved.get("answer") else None,
            "action": saved.get("action", "saved"), "revision": saved.get("revision", 0), "raw": raw}


def _save(shop_id: str, workflow: Workflow, schedule: ScheduleResult, action: str = "saved",
          generator: GeneratorRun | None = None, answer: GeneratorRun | None = None, *, loaded: Any = _ANY) -> None:
    """Store the day. `generator` is the run the caller chose; `answer` is the latest one they heard, chosen or not.

    `loaded` is the state this change was worked out from, or None if there was none. If the stored day is no longer
    that one, nothing is written and `_Conflict` is raised.
    """
    key = f"voice#{shop_id}"
    raw = json.dumps({"workflow": workflow.model_dump(mode="json"), "schedule": schedule.model_dump(mode="json"),
                      "generator": generator.model_dump(mode="json") if generator else None,
                      "answer": (answer or generator).model_dump(mode="json") if answer or generator else None,
                      # Milliseconds, so it only moves forward, even across a demo reset.
                      "action": action, "revision": time.time_ns() // 1_000_000})
    try:
        table = _table()
        if table is None:
            with _memory_lock:
                if loaded is not _ANY and _memory.get(key) != (loaded["raw"] if loaded else None):
                    raise _Conflict
                _memory[key] = raw
        else:
            # The stored text holds a millisecond revision, so comparing it also covers days saved before this check existed.
            condition = {} if loaded is _ANY else {
                "ConditionExpression": "schedule_json = :loaded", "ExpressionAttributeValues": {":loaded": loaded["raw"]}} if loaded else {
                "ConditionExpression": "attribute_not_exists(request_hash) OR expires_at <= :now", "ExpressionAttributeValues": {":now": int(time.time())}}
            table.put_item(Item={"request_hash": key, "schedule_json": raw,
                                 "expires_at": int(time.time()) + STATE_TTL_SECONDS}, **condition)
    except _Conflict:
        raise
    except Exception as error:
        if getattr(error, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            raise _Conflict from error
        raise HTTPException(status_code=503, detail="Could not save the day") from error


def _clock(value: datetime) -> str:
    return value.astimezone(IST).strftime("%I:%M %p").lstrip("0")


def _due(text: str, now: datetime) -> datetime:
    match = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", text)
    if not match or int(match[1]) > 23 or int(match[2]) > 59:
        raise ValueError(f"due time {text!r} must be 24-hour HH:MM")
    due = now.replace(hour=int(match[1]), minute=int(match[2]))
    return due if due > now else due + timedelta(days=1)


def _name(text: str) -> str:
    return " ".join(text.casefold().split())


def _find(workflow: Workflow, title: str) -> Task | None:
    wanted = _name(title)
    exact = [task for task in workflow.tasks if _name(task.title) == wanted]
    partial = [task for task in workflow.tasks if wanted in _name(task.title) or _name(task.title) in wanted]
    matches = exact or partial
    return matches[0] if len(matches) == 1 else None


def _finished(task: Task) -> bool:
    return task.completed_minutes >= task.duration_minutes


def _advance(workflow: Workflow, schedule: ScheduleResult, now: datetime, power_lost: bool = False,
             no_power_since: datetime | None = None) -> tuple[Workflow, list[str]]:
    """Move progress forward as if the last plan was followed, and name the jobs assumed finished."""
    placements = {item.task_id: item for item in schedule.placements if item.status == "scheduled"}
    tasks, assumed = [], []
    for task in workflow.tasks:
        placement = placements.get(task.id)
        if _finished(task) or placement is None or placement.start > now:
            tasks.append(task)
            continue
        if no_power_since and task.requires_electricity and placement.start >= no_power_since:
            tasks.append(task)
            continue
        if placement.end <= now:
            tasks.append(task.model_copy(update={"completed_minutes": task.duration_minutes}))
            assumed.append(task.title)
            continue
        progress = task.completed_minutes + int((now - placement.start).total_seconds() // 60)
        if power_lost and task.requires_electricity:
            # Work since the last checkpoint is lost, even if a question just before the cut had already counted it.
            progress = progress // task.checkpoint_minutes * task.checkpoint_minutes
        tasks.append(task.model_copy(update={"completed_minutes": min(task.duration_minutes, progress)}))
    return workflow.model_copy(update={"tasks": tasks, "horizon_start": now}), assumed


def _horizon_hours(tasks: list[Task], now: datetime) -> int:
    """Leave four hours after the last deadline so late work shows as late, not as impossible."""
    latest = max(task.deadline for task in tasks)
    return max(4, min(28, math.ceil((latest - now).total_seconds() / 3600) + 4))


def _active_cut(workflow: Workflow, now: datetime) -> OutageWindow | None:
    return next((item for item in workflow.outages if item.id == CUT_ID and item.end > now), None)


def _reply(workflow: Workflow, schedule: ScheduleResult, now: datetime, notes: list[str] | None = None) -> dict:
    tasks = {task.id: task for task in workflow.tasks}
    rows = sorted((item for item in schedule.placements if item.status == "scheduled" and not _finished(tasks[item.task_id])),
                  key=lambda item: item.start)
    doing = [item for item in rows if item.start <= now]
    later = [item for item in rows if item.start > now]
    late = [item for item in rows if item.end > tasks[item.task_id].deadline]
    unplaced = [tasks[item.task_id] for item in schedule.placements if item.status == "unscheduled"]
    lines = list(notes or [])
    if not rows and not unplaced:
        lines.append("All jobs are done.")
    if doing:
        lines.append("Do now: " + "; ".join(f"{tasks[item.task_id].title} until {_clock(item.end)}" for item in doing) + ".")
    elif later:
        lines.append("Nothing can be done right now.")
    if later:
        lines.append(f"Next: {tasks[later[0].task_id].title} at {_clock(later[0].start)}.")
    if late or unplaced:
        risks = [f"{tasks[item.task_id].title} would finish at {_clock(item.end)}, but is due at {_clock(tasks[item.task_id].deadline)}" for item in late]
        risks += [f"{task.title} does not fit in today's plan" for task in unplaced]
        lines.append("At risk: " + "; ".join(risks) + ".")
    elif rows:
        lines.append("All remaining jobs can finish on time.")
    return {"ok": True, "say": " ".join(lines),
            "jobs_at_risk": [tasks[item.task_id].title for item in late] + [task.title for task in unplaced],
            "plan": [{"title": tasks[item.task_id].title, "start": _clock(item.start), "end": _clock(item.end),
                      "needs_power": tasks[item.task_id].requires_electricity} for item in rows]}


def _problem(message: str) -> dict:
    return {"ok": False, "say": message, "jobs_at_risk": [], "plan": []}


NO_DAY = "No jobs are saved yet. Ask the caller what work they have today."


def _with_generator(workflow: Workflow, run: GeneratorRun | None) -> Workflow:
    """The same day for the solver, with power off only outside the generator window.

    The saved day keeps the cut whole, so the cut can still be updated or ended by its id.
    """
    if run is None or not run.minutes:
        return workflow
    outages = []
    for item in workflow.outages:
        if item.status == "historical" or run.end <= item.start or run.start >= item.end:
            outages.append(item)
            continue
        if item.start < run.start:
            outages.append(item.model_copy(update={"end": run.start}))
        if run.end < item.end:
            outages.append(item.model_copy(update={"id": f"{item.id}-after-generator", "start": run.end}))
    return workflow.model_copy(update={"outages": outages})


def _replan(shop_id: str, workflow: Workflow, now: datetime, notes: list[str], action: str,
            generator: GeneratorRun | None = None, answer: GeneratorRun | None = None, *, loaded: dict | None) -> dict:
    schedule = optimize_schedule(_with_generator(workflow, generator), max_seconds=2.0, slot_minutes=FINE_SLOT_MINUTES)
    _save(shop_id, workflow, schedule, action, generator, answer, loaded=loaded)
    return _reply(workflow, schedule, now, notes)


def _whole_cut(cut: OutageWindow, since: datetime, max_minutes: int) -> dict:
    """How long the generator would run from `since` if nobody worked out a shorter run."""
    minutes = math.ceil((cut.end - since).total_seconds() / 60)
    return {"whole_cut_minutes": min(max_minutes, minutes), "limited": minutes > max_minutes, "rest_of_cut": since > cut.start}


def _unproven(run: GeneratorRun | None) -> GeneratorRun | None:
    """The jobs changed, so a run chosen for the old list can no longer be called the shortest."""
    return run.model_copy(update={"proven": False}) if run else None


def _refit(run: GeneratorRun | None, cut: OutageWindow, now: datetime) -> tuple[GeneratorRun | None, list[str]]:
    """Keep a chosen run when the cut changes, trimmed to the new end of the cut."""
    if run is None or run.end <= now:
        return run, []
    if cut.end <= run.start:
        return None, ["Power should be back before the generator run, so that run is cancelled."]
    run = run.model_copy(update={"end": min(run.end, cut.end), "guess": cut.source == "estimate", "proven": False,
                                 **_whole_cut(cut, max(cut.start, run.asked_at), run.max_minutes)})
    return run, [_run_note(run, now)]


def _run_note(run: GeneratorRun, now: datetime) -> str:
    if run.start > now:
        return f"The generator is planned from {_clock(run.start)} to {_clock(run.end)}."
    if run.end > now:
        return f"The generator is on until {_clock(run.end)}."
    return f"The generator run ended at {_clock(run.end)}."


def _assumed_note(assumed: list[str]) -> list[str]:
    return [f"Assuming these are finished: {', '.join(assumed)}."] if assumed else []


def _bot_table():
    name = os.getenv("BOT_WORKSPACES_TABLE")
    if not name:
        raise HTTPException(status_code=503, detail="Linked bot workspaces are not configured")
    try:
        import boto3
        return boto3.resource("dynamodb").Table(name)
    except Exception as error:
        raise HTTPException(status_code=503, detail="Linked bot workspaces are unavailable") from error


def _linked_context(session_token: str, assertion: str) -> tuple[dict, dict]:
    token = verify_scoped_token(session_token)
    session = verify_session_assertion(assertion)
    if not hmac.compare_digest(str(token["sub"]), str(session["sub"])):
        raise HTTPException(status_code=403, detail="This voice session does not own the linked workspace token")
    table = _bot_table()
    if not _owner_resolves(table, token["owner"], token["workspace"]):
        raise HTTPException(status_code=403, detail="This workspace link is no longer active")
    item = table.get_item(Key={"workspace_key": token["workspace"]}, ConsistentRead=True).get("Item")
    if not item or bool(item.get("delete_pending", False)):
        raise HTTPException(status_code=404, detail="The linked workspace is unavailable")
    try:
        state = {"workflow": Workflow.model_validate(json.loads(item["workflow_json"])),
                 "schedule": ScheduleResult.model_validate(json.loads(item["schedule_json"])) if item.get("schedule_json") else None,
                 "version": int(item.get("version", 0))}
    except Exception as error:
        raise HTTPException(status_code=503, detail="The linked workspace could not be read") from error
    return state, {"table": table, "item": item, "token": token}


def _owner_resolves(table, owner: str, target: str) -> bool:
    """Accept a legacy direct owner key or require a current alias for opaque workspaces."""
    alias = table.get_item(Key={"workspace_key": f"identity:{owner}"}, ConsistentRead=True).get("Item")
    if alias:
        return alias.get("target_workspace_key") == target
    return target == owner


def _save_linked(workflow: Workflow, schedule: ScheduleResult, context: dict) -> None:
    item = context["item"]
    updated = dict(item)
    updated.update({"workflow_json": json.dumps(workflow.model_dump(mode="json"), separators=(",", ":")),
                    "schedule_json": json.dumps(schedule.model_dump(mode="json"), separators=(",", ":")),
                    "version": int(item.get("version", 0)) + 1,
                    "updated_at": datetime.now(timezone.utc).isoformat()})
    try:
        context["table"].put_item(Item=updated, ConditionExpression="version = :expected",
                                   ExpressionAttributeValues={":expected": int(item.get("version", 0))})
    except Exception as error:
        response = getattr(error, "response", {})
        if error.__class__.__name__ == "ConditionalCheckFailedException" or response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            raise HTTPException(status_code=409, detail="Workspace changed during this call; ask again") from error
        raise HTTPException(status_code=503, detail="Could not save the linked workspace") from error


def _linked_replan(workflow: Workflow, now: datetime, notes: list[str], context: dict) -> dict:
    schedule = optimize_schedule(workflow, max_seconds=2.0)
    _save_linked(workflow, schedule, context)
    return _reply(workflow, schedule, now, notes)


@router.post("/link/exchange")
def exchange_link(request: LinkExchangeRequest,
                  assertion: str = Header(default="", alias="X-Voice-Session-Assertion")) -> dict:
    """Consume a bot-owner-approved, short-lived handoff in an authenticated call."""
    session = verify_session_assertion(assertion)
    table = _bot_table()
    key = f"voice_claim:{claim_digest(request.code)}"
    try:
        result = table.get_item(Key={"workspace_key": key}, ConsistentRead=True).get("Item")
        if not result:
            raise HTTPException(status_code=401, detail="Link code is invalid or expired")
        now = int(time.time())
        owner, target = result.get("owner_identity"), result.get("target_workspace_key")
        if not owner or not target or int(result.get("event_expires_at", 0)) <= now:
            raise HTTPException(status_code=401, detail="Link code is invalid or expired")
        # A conditional update guarantees a code can mint at most one session token.
        table.update_item(Key={"workspace_key": key},
                          UpdateExpression="SET consumed_at = :now",
                          ConditionExpression="attribute_not_exists(consumed_at) AND event_expires_at > :now",
                          ExpressionAttributeValues={":now": now})
        if not _owner_resolves(table, owner, target):
            raise HTTPException(status_code=403, detail="The owner no longer has this workspace link")
        workspace = table.get_item(Key={"workspace_key": target}, ConsistentRead=True).get("Item")
        if not workspace or bool(workspace.get("delete_pending", False)):
            raise HTTPException(status_code=404, detail="The linked workspace is unavailable")
        token = mint_scoped_token(workspace_key=target, owner_identity=owner, subject=str(session["sub"]))
    except HTTPException:
        raise
    except Exception as error:
        raise HTTPException(status_code=401, detail="Link code is invalid, expired, or already used") from error
    return {"ok": True, "session_token": token, "expires_in_seconds": 28800,
            "say": "Your GridShift workspace is linked for this call session."}


@router.post("/linked/save-day")
def linked_save_day(request: LinkedSaveDayRequest,
                    session_token: str = Header(default="", alias="X-Voice-Session-Token"),
                    assertion: str = Header(default="", alias="X-Voice-Session-Assertion")) -> dict:
    now = _now()
    context_state, context = _linked_context(session_token, assertion)
    ids = {_name(job.title): f"job-{index + 1}" for index, job in enumerate(request.jobs)}
    if len(ids) != len(request.jobs):
        return _problem("Two jobs have the same name. Ask for different names.")
    try:
        tasks = []
        for job in request.jobs:
            unknown = [title for title in job.after if _name(title) not in ids]
            if unknown:
                return _problem(f"{job.title} waits for {unknown[0]}, which is not in the list.")
            resources = [job.worker.strip() or "you"] + ([job.machine.strip()] if job.machine.strip() else [])
            tasks.append(Task(id=ids[_name(job.title)], title=job.title.strip(), duration_minutes=job.minutes,
                              dependencies=[ids[_name(title)] for title in job.after], deadline=_due(job.due, now),
                              resources=[_name(item) for item in resources], requires_electricity=job.needs_power,
                              checkpoint_minutes=CHECKPOINT_MINUTES))
        old = context_state["workflow"]
        workflow = Workflow(horizon_start=now, horizon_hours=_horizon_hours(tasks, now), tasks=tasks,
                            outages=[item for item in old.outages if item.id == CUT_ID and item.end > now])
        validate_workflow(workflow.model_dump(mode="json"))
    except (ValidationError, ValueError) as error:
        detail = error.errors()[0]["msg"] if isinstance(error, ValidationError) else str(error)
        return _problem(f"That list could not be planned: {detail}.")
    return _linked_replan(workflow, now, [f"Saved {len(tasks)} jobs."], context)


def _linked_current(session_token: str, assertion: str, *, power_lost: bool = False):
    now = _now()
    state, context = _linked_context(session_token, assertion)
    schedule = state["schedule"]
    if not schedule:
        return now, state["workflow"], [], context, None
    workflow, assumed = _advance(state["workflow"], schedule, now, power_lost=power_lost)
    return now, workflow, assumed, context, schedule


@router.post("/linked/plan")
def linked_plan(session_token: str = Header(default="", alias="X-Voice-Session-Token"),
                assertion: str = Header(default="", alias="X-Voice-Session-Assertion")) -> dict:
    now, workflow, assumed, context, schedule = _linked_current(session_token, assertion)
    if schedule is None:
        return _problem(NO_DAY)
    notes = _assumed_note(assumed)
    cut = _active_cut(workflow, now)
    if cut: notes.append(f"Power is marked off until about {_clock(cut.end)}.")
    return _linked_replan(workflow, now, notes, context)


@router.post("/linked/power-cut")
def linked_power_cut(request: PowerCutRequest,
                     session_token: str = Header(default="", alias="X-Voice-Session-Token"),
                     assertion: str = Header(default="", alias="X-Voice-Session-Assertion")) -> dict:
    now, workflow, assumed, context, schedule = _linked_current(session_token, assertion, power_lost=True)
    if schedule is None: return _problem(NO_DAY)
    minutes = request.expected_minutes or TYPICAL_CUT_MINUTES
    cut = OutageWindow(id=CUT_ID, start=now, end=now + timedelta(minutes=minutes), status="confirmed",
                       source="caller" if request.expected_minutes else "estimate", reason="Reported by phone")
    workflow = workflow.model_copy(update={"outages": [item for item in workflow.outages if item.id != CUT_ID] + [cut]})
    note = (f"Planning for power to return at about {_clock(cut.end)}." if request.expected_minutes else
            f"Return time is unknown, so this plan guesses about {minutes} minutes, until {_clock(cut.end)}. That is an estimate, not a forecast.")
    return _linked_replan(workflow, now, _assumed_note(assumed) + [note], context)


@router.post("/linked/power-back")
def linked_power_back(session_token: str = Header(default="", alias="X-Voice-Session-Token"),
                      assertion: str = Header(default="", alias="X-Voice-Session-Assertion")) -> dict:
    now, workflow, assumed, context, schedule = _linked_current(session_token, assertion)
    if schedule is None: return _problem(NO_DAY)
    workflow = workflow.model_copy(update={"outages": [item for item in workflow.outages if item.id != CUT_ID]})
    return _linked_replan(workflow, now, _assumed_note(assumed) + ["Power is back."], context)


@router.post("/linked/job-status")
def linked_job_status(request: LinkedJobStatusRequest,
                      session_token: str = Header(default="", alias="X-Voice-Session-Token"),
                      assertion: str = Header(default="", alias="X-Voice-Session-Assertion")) -> dict:
    now, workflow, assumed, context, schedule = _linked_current(session_token, assertion)
    if schedule is None: return _problem(NO_DAY)
    task = _find(workflow, request.title)
    if task is None:
        return _problem("No single job matches that name. The jobs are: " + ", ".join(item.title for item in workflow.tasks) + ".")
    minutes = task.duration_minutes if request.done else 0
    workflow = workflow.model_copy(update={"tasks": [item.model_copy(update={"completed_minutes": minutes}) if item.id == task.id else item for item in workflow.tasks]})
    note = f"{task.title} is marked {'finished' if request.done else 'not done, so it starts from the beginning'}."
    return _linked_replan(workflow, now, _assumed_note([title for title in assumed if title != task.title]) + [note], context)


@router.post("/save-day")
@_retry_on_conflict(3)
def save_day(request: SaveDayRequest) -> dict:
    """Replace the shop's saved jobs and plan them."""
    now = _now()
    ids = {}
    for index, job in enumerate(request.jobs):
        if _name(job.title) in ids:
            return _problem(f"Two jobs are called {job.title}. Ask for different names.")
        ids[_name(job.title)] = f"job-{index + 1}"
    try:
        tasks = []
        for job in request.jobs:
            unknown = [title for title in job.after if _name(title) not in ids]
            if unknown:
                return _problem(f"{job.title} waits for {unknown[0]}, which is not in the list. Ask about that job.")
            resources = [job.worker.strip() or "you"] + ([job.machine.strip()] if job.machine.strip() else [])
            tasks.append(Task(id=ids[_name(job.title)], title=job.title.strip(), duration_minutes=job.minutes,
                              dependencies=[ids[_name(title)] for title in job.after], deadline=_due(job.due, now),
                              resources=[_name(item) for item in resources], requires_electricity=job.needs_power,
                              checkpoint_minutes=CHECKPOINT_MINUTES))
        previous = _load(request.shop_id)
        cut = _active_cut(previous["workflow"], now) if previous else None
        generator = _unproven(previous["generator"]) if cut else None
        workflow = Workflow(horizon_start=now, horizon_hours=_horizon_hours(tasks, now), tasks=tasks, outages=[cut] if cut else [])
        validate_workflow(workflow.model_dump(mode="json"))
    except (ValidationError, ValueError) as error:
        detail = error.errors()[0]["msg"] if isinstance(error, ValidationError) else str(error)
        return _problem(f"That list could not be planned: {detail}.")
    return _replan(request.shop_id, workflow, now, [f"Saved {len(tasks)} jobs."], "day_saved", generator, loaded=previous)


@router.post("/plan")
@_retry_on_conflict(3)
def get_plan(request: ShopRequest) -> dict:
    """Answer "what's next?" from the current time."""
    now = _now()
    state = _load(request.shop_id)
    if state is None:
        return _problem(NO_DAY)
    workflow, assumed = _advance(state["workflow"], state["schedule"], now)
    notes = _assumed_note(assumed)
    cut = next((item for item in workflow.outages if item.id == CUT_ID), None)
    if cut and _active_cut(workflow, now):
        notes.append(f"Power is marked off until about {_clock(cut.end)}.")
        if state["generator"]:
            notes.append(_run_note(state["generator"], now))
    elif cut and cut.source == "estimate":
        notes.append("The expected end of the power cut has passed. Ask if the power is back.")
    return _replan(request.shop_id, workflow, now, notes, "plan_checked", state["generator"], state["answer"], loaded=state)


@router.post("/power-cut")
@_retry_on_conflict(3)
def power_cut(request: PowerCutRequest) -> dict:
    """Power just went, or the caller has a better idea of when it returns."""
    now = _now()
    try:
        expected = minutes_or_unknown(request.expected_minutes, "length of the power cut", 5, MAX_CUT_MINUTES)
    except ValueError as error:
        return _problem(str(error))
    state = _load(request.shop_id)
    if state is None:
        return _problem(NO_DAY)
    ongoing = _active_cut(state["workflow"], now)
    # A guessed end that passed without "power is back" was a wrong guess: it is the same cut, still going.
    overdue = next((item for item in state["workflow"].outages if item.id == CUT_ID and item.source == "estimate"), None) if ongoing is None else None
    same_cut = ongoing or overdue
    workflow, assumed = _advance(state["workflow"], state["schedule"], now, power_lost=same_cut is None,
                                 no_power_since=overdue.end if overdue else None)
    minutes = expected or TYPICAL_CUT_MINUTES
    cut = OutageWindow(id=CUT_ID, start=same_cut.start if same_cut else now, end=now + timedelta(minutes=minutes), status="confirmed",
                       source="caller" if expected else "estimate", reason="Reported by phone")
    generator, notes = _refit(state["generator"], cut, now) if same_cut else (None, [])
    workflow = workflow.model_copy(update={"outages": [item for item in workflow.outages if item.id != CUT_ID] + [cut]})
    note = (f"Planning for power to return at about {_clock(cut.end)}." if expected else
            f"Return time is unknown, so this plan guesses about {minutes} minutes, until {_clock(cut.end)}. "
            "That is the typical length of an unplanned cut in Delhi records, not a forecast.")
    return _replan(request.shop_id, workflow, now, _assumed_note(assumed) + [note, *notes], "power_cut", generator, loaded=state)


def _rupees(value: float) -> str:
    return f"{value:,.0f} rupees"


def _names(workflow: Workflow, task_ids: list[str]) -> str:
    titles = [task.title for task in workflow.tasks if task.id in task_ids]
    return " and ".join([", ".join(titles[:-1]), titles[-1]] if len(titles) > 1 else titles)


def _generator_advice(workflow: Workflow, run: GeneratorRun, outcome: str, newly_at_risk: list[str], running: bool, saving: bool, now: datetime) -> list[str]:
    """What to tell the caller. Every time, length and cost comes from the solver's answer."""
    risk = f"Still at risk: {_names(workflow, run.at_risk_task_ids)}." if run.at_risk_task_ids else ""
    guess = "This depends on the guess about when power returns. Ask again when the caller knows more." if run.guess else ""
    if not run.minutes:
        reason = ("All remaining jobs can finish on time around the power cut." if outcome == "nothing_at_risk" else
                  f"No single run of up to {run.max_minutes} minutes saves a job." if run.proven else
                  "No run that saves a job was found in the time allowed, but a useful one may exist.")
        stop = ["It can be switched off now."] if running else []
        return [line for line in ("Do not run the generator.", *stop, reason, risk, guess) if line]
    rate = f"at {'an example rate of ' if run.example_rate else ''}{_rupees(run.cost_per_hour)} an hour"
    if running and run.start < now:
        left = int((run.end - now).total_seconds() // 60)
        lines = [f"The generator is already on. Keep it on until {_clock(run.end)}, {left} more minutes.",
                 f"That costs about {_rupees(left * run.cost_per_hour / 60)} more, {rate}."]
    else:
        lines = [f"Run the generator from {_clock(run.start)} to {_clock(run.end)}, {run.minutes} minutes.",
                 f"It costs about {_rupees(run.cost)}, {rate}."]
    lines.append(f"It saves {_names(workflow, run.saved_task_ids)}.")
    if newly_at_risk:
        lines.append(f"To do that, {_names(workflow, newly_at_risk)} would be late.")
    if not saving:  # A saved run is followed by the new plan, which names the jobs at risk itself.
        lines.append(risk or "Nothing else is at risk.")
    if run.whole_cut_minutes > run.minutes:
        lines.append(f"Running it {'to its limit' if run.limited else 'for the rest of the cut' if run.rest_of_cut else 'for the whole cut'}, {run.whole_cut_minutes} minutes, would cost about {_rupees(run.whole_cut_cost)}.")
    lines.append("This is the shortest run that saves this much work." if run.proven else "A shorter run may exist.")
    if guess:
        lines.append(guess)
    lines.append("This run is now part of the plan." if saving else "" if running else "Ask if they want to run it.")
    return [line for line in lines if line]


@router.post("/backup-plan")
@_retry_on_conflict(2)  # Each try may solve for 5 seconds.
def backup_plan(request: BackupPlanRequest) -> dict:
    """Answer "should I run the generator?", and save the run if the caller wants it."""
    now = _now()
    try:
        rate = rate_or_unknown(request.cost_per_hour)
        limit = minutes_or_unknown(request.max_minutes, "longest generator run", 15, 24 * 60)
        run_it = yes_or_no(request.run_it)
    except ValueError as error:
        return _problem(str(error))
    state = _load(request.shop_id)
    if state is None:
        return _problem(NO_DAY)
    cut = _active_cut(state["workflow"], now)
    if cut is None:
        if any(item.id == CUT_ID for item in state["workflow"].outages):
            return _problem("The expected end of the power cut has passed. Ask if the power is back, or how much longer it will be off.")
        return _problem("No power cut is saved, so there is no generator plan. Ask if the power is off and when it may return.")
    chosen: GeneratorRun | None = state["generator"]
    running = chosen is not None and chosen.start <= now < chosen.end
    example_rate = rate is None and (chosen is None or chosen.example_rate)
    rate = rate if rate is not None else chosen.cost_per_hour if chosen else EXAMPLE_COST_PER_HOUR
    limit = limit or (chosen.max_minutes if chosen else DEFAULT_RUN_LIMIT_MINUTES)
    workflow, assumed = _advance(state["workflow"], state["schedule"], now)
    # The solver gets the whole cut, not the part left after an earlier choice, so each answer is worked out afresh.
    result = plan_backup(workflow, BackupSource(label="generator", cost_per_hour_inr=rate, max_runtime_minutes=limit),
                         slot_minutes=FINE_SLOT_MINUTES, budget_seconds=BACKUP_BUDGET_SECONDS)
    window = result.window
    start = chosen.start if window and running and window.start <= now else window.start if window else None
    risk = result.at_risk_with_backup
    already_chosen = chosen is not None and window is not None and (start, window.end, rate) == (chosen.start, chosen.end, chosen.cost_per_hour)
    run = GeneratorRun(asked_at=now, start=start, end=window.end if window else None, cost_per_hour=rate, example_rate=example_rate, max_minutes=limit,
                       **_whole_cut(cut, min(start or now, now), limit), saved_task_ids=result.saved_task_ids,
                       at_risk_task_ids=[*risk.late_task_ids, *risk.unscheduled_task_ids], proven=result.proven_optimal,
                       guess=cut.source == "estimate", chosen=window is not None and (run_it or already_chosen))
    notes = _assumed_note(assumed) + _generator_advice(workflow, run, result.outcome, result.newly_at_risk_task_ids, running, run_it, now)
    if not run_it:
        # Only a question: the plan in use stays as it was.
        _save(request.shop_id, state["workflow"], state["schedule"], "generator_checked", chosen, run, loaded=state)
        reply = {"ok": True, "say": " ".join(notes)}
    else:
        _save(request.shop_id, workflow, result.schedule_with_backup, "generator_saved" if window else "generator_not_needed", run if window else None, run, loaded=state)
        reply = _reply(workflow, result.schedule_with_backup, now, notes)
    titles = {task.id: task.title for task in workflow.tasks}
    return {**reply, "recommended": window is not None, "saved_to_plan": run.chosen, "shortest_proven": run.proven and window is not None,
            "start": _clock(run.start) if window else "", "end": _clock(run.end) if window else "", "minutes": run.minutes, "cost_rupees": run.cost,
            "jobs_saved": [titles[item] for item in run.saved_task_ids], "jobs_at_risk": [titles[item] for item in run.at_risk_task_ids],
            "whole_cut_minutes": run.whole_cut_minutes, "whole_cut_cost_rupees": run.whole_cut_cost}


@router.post("/power-back")
@_retry_on_conflict(3)
def power_back(request: ShopRequest) -> dict:
    now = _now()
    state = _load(request.shop_id)
    if state is None:
        return _problem(NO_DAY)
    workflow, assumed = _advance(state["workflow"], state["schedule"], now)
    workflow = workflow.model_copy(update={"outages": [item for item in workflow.outages if item.id != CUT_ID]})
    generator = state["generator"]
    notes = ["Power is back."] + (["The generator can be switched off."] if generator and generator.start <= now < generator.end else [])
    return _replan(request.shop_id, workflow, now, _assumed_note(assumed) + notes, "power_back", loaded=state)


@router.post("/job-status")
@_retry_on_conflict(3)
def job_status(request: JobStatusRequest) -> dict:
    """Mark a job finished, or correct one the plan assumed was finished."""
    now = _now()
    state = _load(request.shop_id)
    if state is None:
        return _problem(NO_DAY)
    workflow, assumed = _advance(state["workflow"], state["schedule"], now)
    task = _find(workflow, request.title)
    if task is None:
        return _problem("No single job matches that name. The jobs are: " + ", ".join(item.title for item in workflow.tasks) + ".")
    minutes = task.duration_minutes if request.done else 0
    workflow = workflow.model_copy(update={"tasks": [item.model_copy(update={"completed_minutes": minutes}) if item.id == task.id else item
                                                     for item in workflow.tasks]})
    note = f"{task.title} is marked {'finished' if request.done else 'not done, so it starts from the beginning'}."
    return _replan(request.shop_id, workflow, now, _assumed_note([title for title in assumed if title != task.title]) + [note],
                   "job_done" if request.done else "job_not_done", _unproven(state["generator"]), loaded=state)
