from datetime import datetime, timedelta, timezone

from app.bot_charts import render_dependency_chart, render_schedule_chart


def workspace(count=10):
    start = datetime(2026, 12, 16, 8, tzinfo=timezone.utc)
    tasks = [{"id": f"t{i}", "title": f"Task {i}", "dependencies": [f"t{i-1}"] if i else [], "checkpoint_minutes": 15}
             for i in range(count)]
    placements = [{"task_id": f"t{i}", "status": "scheduled", "start": (start + timedelta(minutes=i*30)).isoformat(),
                   "end": (start + timedelta(minutes=i*30+20)).isoformat(), "checkpoint_minutes": 15}
                  for i in range(count-1)]
    placements.append({"task_id": f"t{count-1}", "status": "unscheduled", "reason": "No feasible slot"})
    return {"workflow": {"horizon_start": start.isoformat(), "horizon_hours": 12, "tasks": tasks,
                          "outages": [{"start": start.isoformat(), "end": (start+timedelta(hours=1)).isoformat(), "status": "confirmed"}]},
            "schedule": {"placements": placements}}


def test_schedule_chart_is_png_paginated_and_summarizes_unplaced_reason():
    data, summary = render_schedule_chart(workspace())
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    assert "1–8 of 10" in summary
    assert "More chart pages" in summary
    _, second_summary = render_schedule_chart(workspace(), 1)
    assert "No feasible slot" in second_summary
    assert "confirmed" in second_summary


def test_dependency_chart_is_png_and_paginated():
    data, summary = render_dependency_chart(workspace())
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    assert "1–8 of 10" in summary
    assert "Task 7" in summary
    assert "More graph pages" in summary
