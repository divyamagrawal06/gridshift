"""Regressions found by running the frontend's bakery demo workflow end to end."""
from datetime import datetime, timedelta

from app.evaluation import evaluate_scenario
from app.models import OutageWindow
from app.reschedule import reschedule_for_outage
from app.scheduler import optimize_schedule
from app.validation import validate_workflow

START = datetime.fromisoformat("2026-11-30T08:00:00+05:30")


def _at(minutes: int) -> str:
    return (START + timedelta(minutes=minutes)).isoformat()


def _task(id, duration, deps, deadline, priority, resources, electric, checkpoint):
    return {"id": id, "title": id, "duration_minutes": duration, "dependencies": deps, "deadline": _at(deadline),
            "priority": priority, "resources": resources, "requires_electricity": electric,
            "checkpoint_minutes": checkpoint, "completed_minutes": 0}


def bakery_payload() -> dict:
    """Mirrors demoWorkflow in frontend/src/App.tsx."""
    return {"horizon_start": START.isoformat(), "horizon_hours": 10, "historical_hourly_risk": {}, "outages": [], "tasks": [
        _task("prep", 45, [], 180, 4, ["Asha"], False, 15),
        _task("charge", 30, [], 240, 3, ["Charger"], True, 15),
        _task("bake", 90, ["prep"], 300, 5, ["Asha", "Oven"], True, 30),
        _task("pack", 60, ["bake"], 420, 5, ["Asha"], False, 15),
        _task("invoice", 45, [], 480, 2, ["Asha"], False, 15),
        _task("deliver", 60, ["pack"], 540, 4, ["Delivery"], False, 30),
        _task("messages", 30, [], 240, 3, ["Asha"], False, 15),
    ]}


def test_reschedule_marks_work_finished_before_the_outage_as_complete():
    workflow = validate_workflow(bakery_payload())
    current = optimize_schedule(workflow)
    outage = OutageWindow(id="sim", start=START + timedelta(minutes=75), end=START + timedelta(minutes=195), status="confirmed")
    finished = {p.task_id for p in current.placements if p.status == "scheduled" and p.end <= outage.start}
    assert finished, "fixture should have work that ends before the outage"

    revised, schedule = reschedule_for_outage(workflow, current, outage)

    for task in revised.tasks:
        if task.id in finished:
            assert task.completed_minutes == task.duration_minutes, task.id
    replanned = {p.task_id: p for p in schedule.placements}
    for task_id in finished:
        assert replanned[task_id].reason == "Completed", task_id


def test_higher_priority_chain_is_not_delayed_by_low_priority_work():
    schedule = optimize_schedule(validate_workflow(bakery_payload()))
    placements = {p.task_id: p for p in schedule.placements}
    # The priority-2 ledger must not run on Asha before the dough prep that unlocks the priority-5 bake.
    assert placements["invoice"].start >= placements["prep"].end


def test_outage_already_in_progress_at_planning_time_is_visible_to_the_planner():
    # State captured from the app after "Optimize", "Simulate outage", then "Run comparison":
    # the replanned horizon starts at the outage, with the bundled TrustBridge hour weights applied.
    payload = bakery_payload()
    payload["horizon_start"] = _at(75)
    payload["historical_hourly_risk"] = {0: 10, 1: 8, 2: 8, 3: 7, 4: 6, 5: 7, 6: 11, 7: 13, 8: 12, 9: 17, 10: 74, 11: 100,
                                         12: 46, 13: 31, 14: 30, 15: 28, 16: 21, 17: 14, 18: 13, 19: 11, 20: 9, 21: 10, 22: 9, 23: 11}
    payload["outages"] = [{"id": "sim", "start": _at(75), "end": _at(195), "status": "confirmed"}]
    for task in payload["tasks"]:
        task["completed_minutes"] = {"prep": 45, "charge": 30, "bake": 30}.get(task["id"], 0)
    result = evaluate_scenario(validate_workflow(payload))
    rows = {row["policy"]: row for row in result["policies"]}
    assert rows["GridShift CP-SAT"]["deadline_violations"] == 0


def test_gridshift_simulation_follows_the_optimized_order():
    result = evaluate_scenario(validate_workflow(bakery_payload()))
    rows = {row["policy"]: row for row in result["policies"]}
    # With no outage events the CP-SAT plan meets every deadline; replaying it must not invent misses.
    assert rows["GridShift CP-SAT"]["deadline_violations"] == 0
