"""The public demo screen: one read-only view of the shared demo day, and a PIN-protected reset."""
from __future__ import annotations

from datetime import datetime, timedelta
import hmac
import os
import unicodedata

from fastapi import APIRouter, Header, HTTPException, Response

from . import voice
from .models import Task, Workflow
from .scheduler import FINE_SLOT_MINUTES, optimize_schedule
from .voice import GeneratorRun

# The only shop this module ever reads or writes. It is not a parameter anywhere.
DEMO_SHOP = "demo-shop"
MIN_PIN_LENGTH = 8

router = APIRouter()

# Asha's bakery from the website sample, part way through the day. Only progress, durations and deadlines differ.
# (id, title, minutes, minutes already done, due in minutes from now, priority, resources, needs power, checkpoint, after)
BAKERY_DAY = [
    ("prep", "Prep dough & ingredients", 45, 45, 15, 4, ["Asha"], False, 15, []),
    ("charge", "Charge POS & phone", 30, 0, 150, 3, ["Charger"], True, 15, []),
    ("bake", "Bake morning batch", 90, 30, 150, 5, ["Asha", "Oven"], True, 30, ["prep"]),
    ("pack", "Pack online orders", 60, 0, 225, 5, ["Asha"], False, 15, ["bake"]),
    ("invoice", "Update supplier ledger", 45, 0, 390, 2, ["Asha"], False, 15, []),
    ("deliver", "Hand off delivery orders", 60, 0, 300, 4, ["Delivery"], False, 30, ["pack"]),
    ("messages", "Reply to customer messages", 30, 0, 240, 3, ["Asha"], False, 15, []),
]
DUE_STEP_MINUTES = 15


def demo_day(now: datetime) -> Workflow:
    """The bakery day placed around `now`, with deadlines on quarter hours so they are easy to say."""
    def due(minutes: int) -> datetime:
        at = now + timedelta(minutes=minutes)
        return at + timedelta(minutes=-at.minute % DUE_STEP_MINUTES)

    tasks = [Task(id=task_id, title=title, duration_minutes=minutes, completed_minutes=done, deadline=due(due_in), priority=priority, resources=resources,
                  requires_electricity=power, checkpoint_minutes=checkpoint, dependencies=after)
             for task_id, title, minutes, done, due_in, priority, resources, power, checkpoint, after in BAKERY_DAY]
    return Workflow(horizon_start=now, horizon_hours=voice._horizon_hours(tasks, now), tasks=tasks)


def _safe_text(text: str) -> str:
    """Callers choose job titles. Drop control and text-direction characters but keep the joiners Indian scripts need."""
    return "".join(char for char in text if char in "\u200c\u200d" or not unicodedata.category(char).startswith("C"))[:80].strip()


def _run_view(run: GeneratorRun | None) -> dict | None:
    if run is None:
        return None
    return {"recommended": run.minutes > 0, "chosen": run.chosen, "start": run.start, "end": run.end, "minutes": run.minutes, "cost_rupees": run.cost,
            "cost_per_hour": run.cost_per_hour, "example_rate": run.example_rate, "max_minutes": run.max_minutes, "whole_cut_minutes": run.whole_cut_minutes,
            "whole_cut_cost_rupees": run.whole_cut_cost, "limited": run.limited, "rest_of_cut": run.rest_of_cut, "saved_job_ids": run.saved_task_ids, "at_risk_job_ids": run.at_risk_task_ids,
            "shortest_proven": run.proven, "guess": run.guess, "asked_at": run.asked_at}


def live_view(now: datetime) -> dict:
    """Read the saved plan against the clock. Nothing is solved or saved here, so polling stays cheap."""
    state = voice._load(DEMO_SHOP)
    if state is None:
        return {"has_day": False, "server_time": now, "revision": 0}
    workflow, generator = state["workflow"], state["generator"]
    tasks = {task.id: task for task in workflow.tasks}
    jobs = []
    for item in state["schedule"].placements:
        task = tasks[item.task_id]
        placed = item.status == "scheduled"
        done = voice._finished(task) or (placed and item.end <= now)
        status = "done" if done else "unscheduled" if not placed else "now" if item.start <= now else "later"
        shown = placed and not voice._finished(task)
        jobs.append({"id": task.id, "title": _safe_text(task.title), "needs_power": task.requires_electricity, "status": status,
                     "start": item.start if shown else None, "end": item.end if shown else None, "due": task.deadline,
                     "at_risk": not done and (not placed or item.end > task.deadline)})
    jobs.sort(key=lambda job: (job["start"] is None, job["start"] or job["due"]))
    cut = next((item for item in workflow.outages if item.id == voice.CUT_ID), None)
    if cut is None:
        power = "on"
    elif cut.end <= now:
        power = "check"
    else:
        power = "generator" if generator and generator.start <= now < generator.end else "off"
    return {"has_day": True, "server_time": now, "revision": state["revision"], "last_action": state["action"], "planned_at": workflow.horizon_start,
            "power": power, "cut": {"start": cut.start, "end": cut.end, "guess": cut.source == "estimate"} if cut else None,
            "jobs": jobs, "generator": _run_view(generator), "answer": _run_view(state["answer"])}


@router.get("/api/live-plan")
def live_plan(response: Response) -> dict:
    """What the "Live call" page shows. It only ever returns the demo shop."""
    response.headers["Cache-Control"] = "no-store"
    return live_view(voice._now())


@router.post("/api/demo/reset")
def reset_demo(response: Response, x_demo_pin: str = Header(default="")) -> dict:
    """Put the demo shop back to the start of the story."""
    expected = os.getenv("DEMO_PIN", "")
    if len(expected) < MIN_PIN_LENGTH:
        raise HTTPException(status_code=503, detail="Demo reset is not configured")
    if not hmac.compare_digest(x_demo_pin.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Wrong demo PIN")
    now = voice._now()
    workflow = demo_day(now)
    voice._save(DEMO_SHOP, workflow, optimize_schedule(workflow, max_seconds=2.0, slot_minutes=FINE_SLOT_MINUTES), "demo_reset")
    response.headers["Cache-Control"] = "no-store"
    return live_view(now)
