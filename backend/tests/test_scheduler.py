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
