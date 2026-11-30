import pytest

from app.validation import validate_workflow


def workflow(tasks):
    return {"horizon_start": "2026-11-30T08:00:00+05:30", "horizon_hours": 8, "tasks": tasks, "outages": []}


def task(task_id, **kwargs):
    return {"id": task_id, "title": task_id, "duration_minutes": 60, "dependencies": [], "deadline": "2026-11-30T17:00:00+05:30", "priority": 3, "resources": [], "requires_electricity": False, "checkpoint_minutes": 15, "completed_minutes": 0, **kwargs}


def test_workflow_rejects_cycle():
    data = workflow([task("a", dependencies=["b"]), task("b", dependencies=["a"])])
    with pytest.raises(ValueError, match="cycle"):
        validate_workflow(data)


def test_workflow_rejects_missing_dependency():
    with pytest.raises(ValueError, match="unknown dependency"):
        validate_workflow(workflow([task("a", dependencies=["missing"]) ]))


def test_workflow_rejects_duplicate_task_ids():
    with pytest.raises(ValueError, match="duplicate task id"):
        validate_workflow(workflow([task("same"), task("same")]))


def test_workflow_rejects_invalid_duration():
    with pytest.raises(ValueError, match="duration_minutes"):
        validate_workflow(workflow([task("a", duration_minutes=0)]))


def test_workflow_rejects_timezone_naive_deadline():
    with pytest.raises(ValueError, match="timezone-aware"):
        validate_workflow(workflow([task("a", deadline="2026-11-30T17:00:00")]))
