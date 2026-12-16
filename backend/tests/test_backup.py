from datetime import datetime, timedelta

from fastapi.testclient import TestClient
import pytest

from app import backup as backup_module
from app.main import app

client = TestClient(app)
START = datetime.fromisoformat("2026-11-30T08:00:00+05:30")
GENERATOR = {"label": "Generator", "cost_per_hour_inr": 200, "max_runtime_minutes": 240}


def at(minutes):
    return (START + timedelta(minutes=minutes)).isoformat()


def task(task_id, duration, deadline, **kwargs):
    return {"id": task_id, "title": task_id, "duration_minutes": duration, "deadline": at(deadline), "priority": 3,
            "resources": ["Machine"], "requires_electricity": True, "checkpoint_minutes": 15, **kwargs}


def cut(start, end, status="confirmed", cut_id="cut"):
    return {"id": cut_id, "start": at(start), "end": at(end), "status": status}


def plan(tasks, outages, source=None, hours=8, **workflow):
    response = client.post("/api/backup-plan", json={
        "workflow": {"horizon_start": START.isoformat(), "horizon_hours": hours, "tasks": tasks, "outages": outages, **workflow},
        "backup": {**GENERATOR, **(source or {})}})
    assert response.status_code == 200, response.text
    return response.json()


def placed(schedule):
    return {item["task_id"]: (datetime.fromisoformat(item["start"]), datetime.fromisoformat(item["end"]))
            for item in schedule["placements"] if item["status"] == "scheduled"}


@pytest.mark.parametrize("status", ["planned", "confirmed"])
def test_backup_rescues_a_deadline_with_less_than_the_full_cut(status):
    result = plan([task("blouses", 45, 240)], [cut(0, 360, status)])

    assert result["outcome"] == "backup_recommended"
    assert result["at_risk_without_backup"] == {"late_task_ids": ["blouses"], "unscheduled_task_ids": []}
    assert result["at_risk_with_backup"] == {"late_task_ids": [], "unscheduled_task_ids": []}
    assert result["saved_task_ids"] == ["blouses"]
    assert result["runtime_minutes"] == 45 and result["cost_inr"] == 150
    assert result["full_cut"]["runtime_minutes"] == 240 and result["full_cut"]["limited_by_max_runtime"]
    assert result["full_cut"]["cost_inr"] == 800
    assert result["proven_optimal"] is True
    assert result["summary"].startswith("Run the Generator 8:00 AM to 8:45 AM, not for the whole cut. Cost about Rs 150 for 45 minutes. Saves 1 deadline.")


def test_run_bridges_into_grid_power_when_that_is_shorter():
    # Due one hour after the cut ends, so only the first 30 of 90 minutes need backup.
    result = plan([task("sew", 90, 300)], [cut(0, 240)])
    assert result["window"] == {"start": at(210), "end": at(240)}


def test_no_backup_when_everything_already_fits_around_the_cut():
    result = plan([task("sew", 60, 360)], [cut(60, 180)])
    assert result["outcome"] == "nothing_at_risk"
    assert result["window"] is None and result["cost_inr"] == 0 and result["saved_task_ids"] == []
    assert result["schedule_with_backup"] == result["schedule_without_backup"]
    assert "No backup needed" in result["summary"]


def test_no_backup_when_running_it_would_not_save_anything():
    # Too little time before the deadline, with or without power.
    result = plan([task("sew", 120, 60)], [cut(0, 120)])
    assert result["outcome"] == "backup_does_not_help"
    assert result["window"] is None and result["runtime_minutes"] == 0
    assert result["at_risk_with_backup"]["late_task_ids"] == ["sew"]


def test_max_runtime_is_respected():
    tasks, outages = [task("a", 60, 120), task("b", 60, 120, priority=5)], [cut(0, 360)]
    assert plan(tasks, outages)["runtime_minutes"] == 120
    limited = plan(tasks, outages, {"max_runtime_minutes": 70})
    assert limited["runtime_minutes"] == 60
    assert limited["saved_task_ids"] == ["b"] and limited["at_risk_with_backup"]["late_task_ids"] == ["a"]
    assert plan(tasks, outages, {"max_runtime_minutes": 45})["outcome"] == "backup_does_not_help"


def test_electric_work_in_a_cut_stays_inside_the_single_window():
    tasks = [task("a", 60, 150, resources=["M1"]), task("b", 45, 200, resources=["M2"]), task("c", 30, 420, resources=["M1"]),
             task("calls", 60, 120, resources=["Asha"], requires_electricity=False)]
    cuts = [(40, 190), (200, 320)]  # the first starts and ends between grid lines
    result = plan(tasks, [cut(*span, cut_id=str(index)) for index, span in enumerate(cuts)])
    window = tuple(datetime.fromisoformat(result["window"][key]) for key in ("start", "end"))
    assert any(START + timedelta(minutes=low) <= window[0] and window[1] <= START + timedelta(minutes=high) for low, high in cuts)
    placements = placed(result["schedule_with_backup"])
    for task_id in ("a", "b", "c"):
        for low, high in cuts:
            start = max(placements[task_id][0], START + timedelta(minutes=low))
            end = min(placements[task_id][1], START + timedelta(minutes=high))
            assert start >= end or (window[0] <= start and end <= window[1])


@pytest.mark.parametrize("outages", [[], [cut(0, 360, "historical")], [cut(900, 960)]])
def test_no_planned_or_confirmed_cut_in_the_plan(outages):
    result = plan([task("sew", 60, 240)], outages)
    assert result["outcome"] == "no_outage"
    assert result["window"] is None and result["full_cut"] is None


def test_backup_never_drops_work_that_grid_power_could_finish():
    tasks = [task("long", 120, 60, priority=1), task("short", 60, 60, priority=5)]
    result = plan(tasks, [cut(0, 60)], hours=4)
    assert result["at_risk_with_backup"]["unscheduled_task_ids"] == []
    assert result["saved_task_ids"] == ["short"]


@pytest.mark.parametrize("change", [
    {"cost_per_hour_inr": -1}, {"cost_per_hour_inr": 1_000_000}, {"cost_per_hour_inr": "lots"}, {"max_runtime_minutes": 0},
    {"max_runtime_minutes": 5000}, {"label": "   "}, {"label": "x" * 41}])
def test_invalid_backup_source_returns_422(change):
    workflow = {"horizon_start": START.isoformat(), "tasks": [task("sew", 60, 240)]}
    assert client.post("/api/backup-plan", json={"workflow": workflow, "backup": {**GENERATOR, **change}}).status_code == 422


def test_missing_or_invalid_workflow_returns_422():
    assert client.post("/api/backup-plan", json={"backup": GENERATOR}).status_code == 422
    assert client.post("/api/backup-plan", json={"workflow": {"tasks": []}, "backup": GENERATOR}).status_code == 422
    assert client.post("/api/backup-plan", json={"workflow": {"horizon_start": START.isoformat(), "tasks": [task("sew", 60, 240)]}}).status_code == 422


def test_unproven_search_never_claims_the_shortest_run(monkeypatch):
    real_solve = backup_module.solve

    def stopped_early(*args):
        solution = real_solve(*args)
        solution.status = backup_module.cp_model.FEASIBLE
        return solution

    monkeypatch.setattr(backup_module, "solve", stopped_early)
    result = plan([task("sew", 45, 240)], [cut(0, 360)])
    assert result["outcome"] == "backup_recommended" and result["proven_optimal"] is False
    assert "time limit" in result["summary"] and "shortest" not in result["summary"] and "cheapest" not in result["summary"]
