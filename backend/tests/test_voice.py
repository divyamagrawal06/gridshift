from datetime import datetime, timedelta
import json

from fastapi.testclient import TestClient
import pytest

from app import voice
from app.main import app

client = TestClient(app)
START = datetime(2026, 12, 17, 14, 0, tzinfo=voice.IST)
JOBS = [
    {"title": "Cut blouse cloth", "minutes": 45, "needs_power": False, "due": "20:00"},
    {"title": "Stitch blouses", "minutes": 90, "needs_power": True, "due": "18:00", "machine": "sewing machine"},
    {"title": "Hand finish lehenga", "minutes": 60, "needs_power": False, "due": "20:00", "after": "Stitch blouses"},
]


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    monkeypatch.setenv("VOICE_TOOL_TOKEN", "test-token")
    monkeypatch.delenv("SCHEDULE_CACHE_TABLE", raising=False)
    voice._memory.clear()
    at(monkeypatch, 0)


def at(monkeypatch, minutes):
    monkeypatch.setattr(voice, "_now", lambda: START + timedelta(minutes=minutes))


def post(path, body=None, token="test-token"):
    return client.post(f"/api/voice/{path}", json=body or {}, headers={"Authorization": f"Bearer {token}"})


def saved():
    return json.loads(voice._memory["voice#demo-shop"])


def test_token_is_required_and_tools_are_off_without_one(monkeypatch):
    assert post("plan", token="wrong").status_code == 401
    assert client.post("/api/voice/plan", json={}).status_code == 401
    monkeypatch.delenv("VOICE_TOOL_TOKEN")
    assert post("plan", token="").status_code == 503


def test_plan_without_saved_day_asks_for_jobs():
    body = post("plan").json()
    assert body["ok"] is False
    assert "No jobs are saved" in body["say"]


def test_save_day_accepts_a_list_or_json_text():
    for jobs in (JOBS, json.dumps(JOBS)):
        body = post("save-day", {"jobs": jobs}).json()
        assert body["ok"] is True
        assert len(body["plan"]) == 3
        assert body["jobs_at_risk"] == []


def test_power_cut_moves_machine_work_and_keeps_hand_work_going():
    post("save-day", {"jobs": JOBS})
    body = post("power-cut", {"expected_minutes": 60}).json()
    plan = {row["title"]: row for row in body["plan"]}
    assert plan["Cut blouse cloth"]["start"] == "2:00 PM"
    stitch = next(row for row in saved()["schedule"]["placements"] if row["task_id"] == "job-2")
    assert datetime.fromisoformat(stitch["start"]) >= START + timedelta(minutes=60)
    assert "Do now: Cut blouse cloth" in body["say"]


def test_unknown_cut_length_is_described_as_a_guess():
    post("save-day", {"jobs": JOBS})
    body = post("power-cut", {"expected_minutes": ""}).json()
    assert "guesses about 46 minutes" in body["say"]
    assert "not a forecast" in body["say"]


def test_long_cut_names_the_job_at_risk():
    post("save-day", {"jobs": JOBS})
    body = post("power-cut", {"expected_minutes": 240}).json()
    assert "Stitch blouses" in body["jobs_at_risk"]
    assert "due at 6:00 PM" in body["say"]


def test_power_cut_keeps_only_checkpointed_machine_progress(monkeypatch):
    post("save-day", {"jobs": [JOBS[1]]})
    at(monkeypatch, 40)
    post("power-cut", {"expected_minutes": 30})
    assert saved()["workflow"]["tasks"][0]["completed_minutes"] == 30


def test_updating_an_ongoing_cut_does_not_lose_progress_again(monkeypatch):
    post("save-day", {"jobs": [JOBS[1]]})
    at(monkeypatch, 40)
    post("power-cut", {"expected_minutes": 30})
    at(monkeypatch, 50)
    post("power-cut", {"expected_minutes": 60})
    state = saved()["workflow"]
    assert state["tasks"][0]["completed_minutes"] == 30
    assert len(state["outages"]) == 1


def test_power_back_restarts_machine_work_now():
    post("save-day", {"jobs": [JOBS[1]]})
    post("power-cut", {"expected_minutes": 120})
    body = post("power-back").json()
    assert body["plan"][0]["start"] == "2:00 PM"
    assert saved()["workflow"]["outages"] == []


def test_assumed_finished_job_is_named_and_can_be_corrected(monkeypatch):
    post("save-day", {"jobs": [JOBS[0]]})
    at(monkeypatch, 60)
    assert "Assuming these are finished: Cut blouse cloth" in post("plan").json()["say"]
    body = post("job-status", {"title": "cut blouse cloth", "done": False}).json()
    assert [row["title"] for row in body["plan"]] == ["Cut blouse cloth"]
    assert post("job-status", {"title": "blouse cloth", "done": True}).json()["plan"] == []


def test_unclear_job_name_lists_the_choices():
    post("save-day", {"jobs": JOBS})
    body = post("job-status", {"title": "embroidery", "done": True}).json()
    assert body["ok"] is False
    assert "Stitch blouses" in body["say"]


@pytest.mark.parametrize("change", [{"due": "6pm"}, {"after": ["Press saree"]}])
def test_unusable_job_gets_a_spoken_reason(change):
    body = post("save-day", {"jobs": [{**JOBS[0], **change}]}).json()
    assert body["ok"] is False
    assert body["say"]


def test_storage_failure_is_not_reported_as_saved(monkeypatch):
    def broken():
        raise RuntimeError("table unavailable")
    monkeypatch.setattr(voice, "_table", broken)
    assert post("save-day", {"jobs": JOBS}).status_code == 503
