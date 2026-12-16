from datetime import datetime, timedelta

from app.scheduler import optimize_schedule
from app.validation import validate_workflow


def test_solver_avoids_confirmed_outage_for_electric_task():
    start = datetime.fromisoformat("2026-11-30T08:00:00+05:30")
    payload = {
        "horizon_start": start.isoformat(), "horizon_hours": 4,
        "tasks": [{"id": "machine", "title": "Run machine", "duration_minutes": 60,
                   "dependencies": [], "deadline": (start + timedelta(hours=3)).isoformat(),
                   "priority": 5, "resources": ["machine"], "requires_electricity": True,
                   "checkpoint_minutes": 15, "completed_minutes": 0}],
        "outages": [{"id": "cut", "start": (start + timedelta(hours=1)).isoformat(),
                     "end": (start + timedelta(hours=2)).isoformat(), "status": "confirmed"}],
    }
    result = optimize_schedule(validate_workflow(payload))
    placement = result.placements[0]
    assert placement.status == "scheduled"
    assert placement.end <= start + timedelta(hours=1) or placement.start >= start + timedelta(hours=2)


def test_solver_respects_dependency_and_resource_exclusion():
    start = datetime.fromisoformat("2026-11-30T08:00:00+05:30")
    payload = {
        "horizon_start": start.isoformat(), "horizon_hours": 4,
        "tasks": [
            {"id": "prep", "title": "Prepare", "duration_minutes": 60, "dependencies": [], "deadline": (start + timedelta(hours=4)).isoformat(), "priority": 4, "resources": ["person"], "requires_electricity": False},
            {"id": "bake", "title": "Bake", "duration_minutes": 60, "dependencies": ["prep"], "deadline": (start + timedelta(hours=4)).isoformat(), "priority": 5, "resources": ["person", "oven"], "requires_electricity": True},
            {"id": "invoice", "title": "Invoice", "duration_minutes": 60, "dependencies": [], "deadline": (start + timedelta(hours=4)).isoformat(), "priority": 3, "resources": ["person"], "requires_electricity": False},
        ], "outages": [],
    }
    result = optimize_schedule(validate_workflow(payload))
    placements = {p.task_id: p for p in result.placements if p.status == "scheduled"}
    assert placements["prep"].end <= placements["bake"].start
    assert placements["prep"].end <= placements["invoice"].start or placements["invoice"].end <= placements["prep"].start
    assert placements["bake"].end <= placements["invoice"].start or placements["invoice"].end <= placements["bake"].start


START = datetime.fromisoformat("2026-11-30T08:00:00+05:30")


def solve_day(tasks, risk=None, outages=(), hours=8):
    defaults = {"priority": 3, "resources": ["worker"], "requires_electricity": True, "checkpoint_minutes": 15}
    payload = {"horizon_start": START.isoformat(), "horizon_hours": hours, "historical_hourly_risk": risk or {}, "outages": list(outages),
               "tasks": [{"id": name, "title": name, "duration_minutes": duration, "deadline": (START + timedelta(minutes=due)).isoformat(), **defaults, **extra}
                         for name, duration, due, extra in tasks]}
    return {p.task_id: p for p in optimize_schedule(validate_workflow(payload)).placements}


def test_deadline_beats_historical_risk_even_at_lowest_priority():
    risky_morning = {hour: 100 if hour < 12 else 0 for hour in range(24)}
    placement = solve_day([("sew", 60, 240, {"priority": 1})], risky_morning)["sew"]
    assert placement.end <= START + timedelta(minutes=240)


def test_deadline_beats_an_advisory_planned_outage():
    outage = {"id": "maybe", "start": START.isoformat(), "end": (START + timedelta(hours=4)).isoformat(), "status": "planned"}
    placement = solve_day([("sew", 60, 240, {"priority": 1})], outages=[outage])["sew"]
    assert placement.end <= START + timedelta(minutes=240)


def test_late_work_is_still_scheduled():
    placements = solve_day([("a", 60, 60, {}), ("b", 60, 60, {"priority": 5})], {hour: 100 for hour in range(24)})
    assert all(item.status == "scheduled" for item in placements.values())
    assert placements["b"].end <= START + timedelta(minutes=60) < placements["a"].end


def test_deadline_between_grid_lines_is_met_by_the_slot_before_it():
    placements = solve_day([("first", 45, 480, {"priority": 5}), ("due", 45, 50, {"priority": 1})])
    assert placements["due"].end <= START + timedelta(minutes=50)


def test_grid_power_is_used_first_when_deadlines_do_not_care():
    tasks = [("buttons", 45, 300, {"requires_electricity": False}), ("blouses", 90, 150, {})]
    placements = solve_day(tasks)
    assert placements["blouses"].start == START
    assert placements["buttons"].start == placements["blouses"].end


def test_using_grid_power_first_never_costs_a_deadline():
    placements = solve_day([("buttons", 45, 45, {"requires_electricity": False, "priority": 1}), ("blouses", 90, 300, {"priority": 5})])
    assert placements["buttons"].end <= START + timedelta(minutes=45)


def test_using_grid_power_first_does_not_move_work_into_worse_hours_or_planned_cuts():
    tasks = [("buttons", 60, 480, {"requires_electricity": False}), ("blouses", 60, 480, {})]
    slightly_worse_first_hour = {hour: 11 if hour == 8 else 10 for hour in range(24)}
    assert solve_day(tasks, slightly_worse_first_hour)["blouses"].start >= START + timedelta(hours=1)
    outage = {"id": "maybe", "start": START.isoformat(), "end": (START + timedelta(hours=1)).isoformat(), "status": "planned"}
    assert solve_day(tasks, outages=[outage])["blouses"].start >= START + timedelta(hours=1)
