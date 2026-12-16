from datetime import datetime, timedelta

from app.models import OutageWindow, Placement, ScheduleResult
from app.reschedule import reschedule_for_outage
from app.scheduler import optimize_schedule
from app.validation import validate_workflow


def test_reschedule_keeps_checkpointed_progress_and_places_non_electric_work_during_outage():
    start = datetime.fromisoformat("2026-11-30T08:00:00+05:30")
    payload = {"horizon_start": start.isoformat(), "horizon_hours": 4, "tasks": [
        {"id": "press", "title": "Press shirts", "duration_minutes": 120, "dependencies": [], "deadline": (start + timedelta(hours=4)).isoformat(), "priority": 4, "resources": ["person"], "requires_electricity": True, "checkpoint_minutes": 30},
        {"id": "calls", "title": "Call customers", "duration_minutes": 45, "dependencies": [], "deadline": (start + timedelta(hours=4)).isoformat(), "priority": 3, "resources": ["phone"], "requires_electricity": False, "checkpoint_minutes": 15},
    ], "outages": []}
    workflow = validate_workflow(payload)
    outage_start = start + timedelta(minutes=45)
    current = ScheduleResult(solver_status="FEASIBLE", objective_score=1, explanation="test", generated_at=start,
        placements=[Placement(task_id="press", start=start, end=start + timedelta(hours=2), status="scheduled", checkpoint_minutes=30),
                    Placement(task_id="calls", start=start + timedelta(minutes=30), end=start + timedelta(minutes=75), status="scheduled", checkpoint_minutes=15)])
    outage = OutageWindow(id="unexpected", start=outage_start, end=outage_start + timedelta(hours=1), status="confirmed", source="simulation")
    revised, schedule = reschedule_for_outage(workflow, current, outage)
    assert next(t for t in revised.tasks if t.id == "press").completed_minutes == 30
    assert next(t for t in revised.tasks if t.id == "calls").completed_minutes == 15
    placements = {p.task_id: p for p in schedule.placements}
    assert placements["calls"].start < outage.end
    assert placements["press"].start >= outage.end


def test_reschedule_does_not_repeat_finished_work_and_keeps_local_time():
    start = datetime.fromisoformat("2026-11-30T08:00:00+05:30")
    workflow = validate_workflow({"horizon_start": start.isoformat(), "horizon_hours": 6, "tasks": [
        {"id": "cut", "title": "Cut cloth", "duration_minutes": 40, "deadline": (start + timedelta(hours=1)).isoformat(), "priority": 3, "resources": ["person"], "checkpoint_minutes": 30},
        {"id": "sew", "title": "Sew", "duration_minutes": 60, "dependencies": ["cut"], "deadline": (start + timedelta(hours=4)).isoformat(), "priority": 3, "resources": ["person"], "requires_electricity": True, "checkpoint_minutes": 30}]})
    current = optimize_schedule(workflow)
    # Browsers send UTC timestamps.
    outage = OutageWindow(id="cut", start="2026-11-30T03:30:00Z", end="2026-11-30T04:30:00Z", status="confirmed")
    revised, schedule = reschedule_for_outage(workflow, current, outage)
    assert {task.id: task.completed_minutes for task in revised.tasks} == {"cut": 40, "sew": 0}
    assert revised.horizon_start.isoformat() == "2026-11-30T09:00:00+05:30"
    assert next(p for p in schedule.placements if p.task_id == "sew").start == outage.end
