from datetime import datetime, timedelta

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
