from datetime import datetime, timedelta

from app import evaluation
from app.evaluation import evaluate_scenario
from app.validation import validate_workflow


def test_evaluation_uses_shared_scenario_and_labels_simulation():
    start = datetime.fromisoformat("2026-11-30T08:00:00+05:30")
    data = {
        "horizon_start": start.isoformat(), "horizon_hours": 6,
        "tasks": [
            {"id": "work", "title": "Pack orders", "duration_minutes": 90, "dependencies": [], "deadline": (start + timedelta(hours=4)).isoformat(), "priority": 5, "resources": ["person"], "requires_electricity": True, "checkpoint_minutes": 30},
            {"id": "calls", "title": "Call suppliers", "duration_minutes": 45, "dependencies": [], "deadline": (start + timedelta(hours=5)).isoformat(), "priority": 3, "resources": ["person"], "requires_electricity": False, "checkpoint_minutes": 15},
        ],
        "outages": [{"id": "event", "start": (start + timedelta(minutes=30)).isoformat(), "end": (start + timedelta(hours=1, minutes=30)).isoformat(), "status": "historical", "source": "demo scenario"}],
    }
    result = evaluate_scenario(validate_workflow(data))
    assert result["label"] == "Illustrative simulation — not a measured impact result"
    assert {row["policy"] for row in result["policies"]} == {"GridShift CP-SAT", "FIFO", "Earliest deadline first", "Electricity-aware greedy"}
    assert all(row["scenario_id"] == result["scenario_id"] for row in result["policies"])
    assert all(row["completed_rate_pct"] >= 0 and row["lost_work_minutes"] >= 0 for row in result["policies"])


def test_confirmed_future_event_is_hidden_from_prior_schedule_decision():
    start = datetime.fromisoformat("2026-11-30T08:00:00+05:30")
    data = {"horizon_start": start.isoformat(), "horizon_hours": 4, "tasks": [
        {"id": "wash", "title": "Run washing machine", "duration_minutes": 60, "dependencies": [], "deadline": (start + timedelta(hours=3)).isoformat(), "priority": 5, "resources": ["machine"], "requires_electricity": True, "checkpoint_minutes": 15}],
        "outages": [{"id": "event", "start": (start + timedelta(minutes=30)).isoformat(), "end": (start + timedelta(hours=1, minutes=30)).isoformat(), "status": "confirmed"}]}
    result = evaluate_scenario(validate_workflow(data))
    optimized = next(row for row in result["policies"] if row["policy"] == "GridShift CP-SAT")
    assert optimized["idle_minutes"] == 60


def test_evaluation_counts_only_work_since_last_checkpoint_as_lost():
    start = datetime.fromisoformat("2026-11-30T08:00:00+05:30")
    data = {"horizon_start": start.isoformat(), "horizon_hours": 4, "tasks": [
        {"id": "wash", "title": "Run washing machine", "duration_minutes": 60, "dependencies": [], "deadline": (start + timedelta(hours=3)).isoformat(), "priority": 5, "resources": ["machine"], "requires_electricity": True, "checkpoint_minutes": 30}],
        "outages": [{"id": "event", "start": (start + timedelta(minutes=15)).isoformat(), "end": (start + timedelta(minutes=45)).isoformat(), "status": "confirmed"}]}
    result = evaluate_scenario(validate_workflow(data))
    optimized = next(row for row in result["policies"] if row["policy"] == "GridShift CP-SAT")
    assert optimized["lost_work_minutes"] == 15
    assert optimized["idle_minutes"] == 30


def scenario(tasks, outages=()):
    start = datetime.fromisoformat("2026-11-30T08:00:00+05:30")
    defaults = {"priority": 3, "resources": ["person"], "checkpoint_minutes": 15}
    return validate_workflow({"horizon_start": start.isoformat(), "horizon_hours": 8,
        "tasks": [{"id": name, "title": name, "duration_minutes": duration, "deadline": (start + timedelta(minutes=due)).isoformat(), **defaults, **extra} for name, duration, due, extra in tasks],
        "outages": [{"id": f"cut-{index}", "start": (start + timedelta(minutes=low)).isoformat(), "end": (start + timedelta(minutes=high)).isoformat(), "status": "confirmed"} for index, (low, high) in enumerate(outages)]})


def gridshift(workflow):
    return next(row for row in evaluate_scenario(workflow)["policies"] if row["policy"] == "GridShift CP-SAT")


def test_gridshift_runs_tasks_in_planned_order_not_input_order():
    row = gridshift(scenario([("later", 60, 480, {}), ("urgent", 30, 30, {})]))
    assert row["deadline_violations"] == 0


def test_gridshift_replans_when_a_cut_begins():
    tasks = [("sew", 90, 300, {"requires_electricity": True}), ("buttons", 60, 150, {})]
    row = gridshift(scenario(tasks, [(30, 150)]))
    assert row["deadline_violations"] == 0 and row["idle_minutes"] == 60


def test_planning_never_receives_a_cut_before_it_begins(monkeypatch):
    seen = []
    real = evaluation.optimize_schedule

    def record(workflow, *args):
        seen.append((workflow.horizon_start, [item.start for item in workflow.outages]))
        return real(workflow, *args)

    monkeypatch.setattr(evaluation, "optimize_schedule", record)
    workflow = scenario([("sew", 120, 400, {"requires_electricity": True})], [(30, 90), (200, 260)])
    result = evaluate_scenario(workflow)
    assert [len(outages) for _, outages in seen] == [0, 1, 1]
    assert all(begins <= now for now, outages in seen for begins in outages)
    assert "none sees an outage before it begins" in result["scenario_description"]
    assert "GridShift replans" in result["scenario_description"]


def test_finished_dependency_may_come_after_its_dependent_in_a_policy_order():
    workflow = scenario([("done", 60, 480, {"completed_minutes": 60, "priority": 1}), ("next", 15, 60, {"priority": 5, "dependencies": ["done"]})])
    result = evaluate_scenario(workflow)
    assert all(row["completed_tasks"] == 2 and row["deadline_violations"] == 0 for row in result["policies"])
