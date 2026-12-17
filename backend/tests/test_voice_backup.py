from datetime import datetime, timedelta
import json
import random

from fastapi.testclient import TestClient
import pytest

from app import voice
from app.main import app

client = TestClient(app)
START = datetime(2026, 12, 17, 14, 0, tzinfo=voice.IST)
# Stitching must start by 4:30 PM, so a four hour cut from 2 PM makes it and the finishing late.
JOBS = [
    {"title": "Stitch blouses", "minutes": 90, "needs_power": True, "due": "18:00", "machine": "sewing machine"},
    {"title": "Hand finish lehenga", "minutes": 60, "needs_power": False, "due": "19:00", "after": "Stitch blouses"},
    {"title": "Cut cloth", "minutes": 45, "needs_power": False, "due": "21:00"},
]


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    monkeypatch.setenv("VOICE_TOOL_TOKEN", "test-token")
    monkeypatch.delenv("SCHEDULE_CACHE_TABLE", raising=False)
    voice._memory.clear()
    at(monkeypatch, 0)


def at(monkeypatch, minutes):
    monkeypatch.setattr(voice, "_now", lambda: START + timedelta(minutes=minutes))


def post(path, token="test-token", **body):
    return client.post(f"/api/voice/{path}", json=body, headers={"Authorization": f"Bearer {token}"})


def say(path, **body):
    response = post(path, **body)
    assert response.status_code == 200, response.text
    return response.json()


def saved():
    return json.loads(voice._memory["voice#demo-shop"])


def placement(task_id):
    row = next(item for item in saved()["schedule"]["placements"] if item["task_id"] == task_id)
    return tuple(int((datetime.fromisoformat(row[key]) - START).total_seconds() // 60) for key in ("start", "end"))


def window():
    run = saved()["generator"]
    return run and tuple(int((datetime.fromisoformat(run[key]) - START).total_seconds() // 60) for key in ("start", "end"))


def assert_electric_work_has_power():
    """No electric job may overlap the part of the cut that the generator does not cover."""
    state = saved()
    electric = {task["id"] for task in state["workflow"]["tasks"] if task["requires_electricity"] and task["completed_minutes"] < task["duration_minutes"]}
    run = state["generator"]
    allowed = [(datetime.fromisoformat(run["start"]), datetime.fromisoformat(run["end"]))] if run else []
    for cut in state["workflow"]["outages"]:
        low, high = (datetime.fromisoformat(cut[key]) for key in ("start", "end"))
        for item in state["schedule"]["placements"]:
            if item["task_id"] not in electric or item["status"] != "scheduled":
                continue
            start, end = max(datetime.fromisoformat(item["start"]), low), min(datetime.fromisoformat(item["end"]), high)
            if start >= end:
                continue
            assert any(first <= start and end <= last for first, last in allowed), (item, cut, run)


def cut_for(minutes=240, jobs=JOBS):
    say("save-day", jobs=jobs)
    return say("power-cut", expected_minutes=minutes)


def test_the_tool_needs_the_voice_token():
    assert post("backup-plan", token="wrong").status_code == 401
    assert client.post("/api/voice/backup-plan", json={}).status_code == 401


def test_no_saved_day_and_no_saved_cut_ask_for_what_is_missing(monkeypatch):
    assert "No jobs are saved" in say("backup-plan")["say"]
    say("save-day", jobs=JOBS)
    body = say("backup-plan")
    assert body["ok"] is False and "No power cut is saved" in body["say"]
    say("power-cut", expected_minutes=60)
    at(monkeypatch, 65)
    body = say("backup-plan")
    assert body["ok"] is False and "Ask if the power is back" in body["say"]


def test_question_gives_the_whole_answer_and_leaves_the_plan_alone():
    cut_for()
    before = saved()
    body = say("backup-plan")
    assert body["ok"] and body["recommended"] and body["shortest_proven"] and not body["saved_to_plan"]
    assert (body["start"], body["end"], body["minutes"], body["cost_rupees"]) == ("2:00 PM", "3:30 PM", 90, 300)
    assert body["jobs_saved"] == ["Stitch blouses", "Hand finish lehenga"] and body["jobs_at_risk"] == []
    assert (body["whole_cut_minutes"], body["whole_cut_cost_rupees"]) == (240, 800)
    for part in ("from 2:00 PM to 3:30 PM, 90 minutes", "about 300 rupees", "an example rate of 200 rupees an hour", "It saves Stitch blouses and Hand finish lehenga",
                 "for the whole cut, 240 minutes, would cost about 800 rupees", "shortest run", "Ask if they want to run it"):
        assert part in body["say"]
    assert "guess" not in body["say"]
    after = saved()
    assert after["workflow"] == before["workflow"] and after["schedule"] == before["schedule"] and after["generator"] is None
    assert after["answer"]["chosen"] is False and after["revision"] >= before["revision"]


def test_part_way_through_a_cut_the_comparison_is_with_the_rest_of_it(monkeypatch):
    cut_for()
    at(monkeypatch, 30)
    assert "for the rest of the cut, 210 minutes, would cost about 700 rupees" in say("backup-plan")["say"]


def test_caller_rate_and_limit_are_used_and_not_called_an_example():
    cut_for()
    body = say("backup-plan", cost_per_hour="Rs 350", max_minutes="2 hours")
    assert body["cost_rupees"] == 525 and body["whole_cut_minutes"] == 120
    assert "example" not in body["say"] and "to its limit, 120 minutes, would cost about 700 rupees" in body["say"]
    too_short = say("backup-plan", max_minutes="30")
    assert too_short["recommended"] is False
    assert too_short["say"].startswith("Do not run the generator. No single run of up to 30 minutes saves a job. Still at risk: Stitch blouses")


def test_a_marathi_call_works_when_the_agent_passes_the_words_on():
    say("save-day", jobs=JOBS)
    assert "return at about 6:00 PM" in say("power-cut", expected_minutes="४ तास")["say"]
    answer = {"cost_per_hour": "३५० रुपये", "max_minutes": "माहित नाही"}
    assert say("backup-plan", run_it="नाही", **answer)["saved_to_plan"] is False and window() is None
    body = say("backup-plan", run_it="हो", **answer)
    assert body["saved_to_plan"] is True and body["cost_rupees"] == 525 and window() == (0, 90)
    assert "guesses about 46 minutes" in say("power-cut", expected_minutes="माहित नाही")["say"]


@pytest.mark.parametrize("value", ["", "unknown", None, "0"])
def test_blank_and_unknown_mean_the_defaults(value):
    cut_for()
    body = say("backup-plan", cost_per_hour=value, max_minutes=value, run_it=value)
    assert body["cost_rupees"] == 300 and body["saved_to_plan"] is False and "example rate" in body["say"]


@pytest.mark.parametrize("change", [{"cost_per_hour": "cheap"}, {"max_minutes": "5"}, {"max_minutes": "soon"}, {"run_it": "maybe"}])
def test_unusable_values_are_asked_about_and_change_nothing(change):
    cut_for()
    before = saved()
    body = say("backup-plan", **change)
    assert body["ok"] is False and "Ask the caller" in body["say"]
    assert saved() == before


def test_a_guessed_cut_length_is_passed_on_with_the_answer():
    # Due 45 minutes after the guessed 46 minute cut starts, so even the guess puts it at risk.
    cut_for("unknown", [{"title": "Print labels", "minutes": 30, "needs_power": True, "due": "14:45"}])
    body = say("backup-plan")
    assert body["recommended"] and "depends on the guess" in body["say"]
    say("power-cut", expected_minutes=60)
    assert "guess" not in say("backup-plan")["say"]


def test_nothing_at_risk_says_not_to_run_and_saves_no_window():
    cut_for(60)
    for run_it in (False, True):
        body = say("backup-plan", run_it=run_it)
        assert body["ok"] and not body["recommended"] and body["minutes"] == 0 and body["cost_rupees"] == 0
        assert body["say"].startswith("Do not run the generator. All remaining jobs can finish on time")
        assert window() is None


def test_shortest_is_only_said_when_it_was_proven(monkeypatch):
    cut_for()
    real = voice.plan_backup
    monkeypatch.setattr(voice, "plan_backup", lambda *args, **kwargs: real(*args, **kwargs).model_copy(update={"proven_optimal": False}))
    body = say("backup-plan")
    assert body["recommended"] and "shortest" not in body["say"] and "A shorter run may exist" in body["say"] and body["shortest_proven"] is False


def test_jobs_still_at_risk_are_named():
    jobs = [*JOBS, {"title": "Press uniforms", "minutes": 120, "needs_power": True, "due": "15:00", "worker": "Ravi", "machine": "iron"}]
    cut_for(jobs=jobs)
    body = say("backup-plan")
    assert body["jobs_at_risk"] == ["Press uniforms"] and "Still at risk: Press uniforms." in body["say"]


def test_saving_the_run_lets_electric_work_use_it_but_nothing_else(monkeypatch):
    cut_for()
    body = say("backup-plan", run_it="true")
    assert body["saved_to_plan"] and body["jobs_at_risk"] == []
    assert "now part of the plan" in body["say"] and "Do now: Stitch blouses until 3:30 PM" in body["say"]
    assert window() == (0, 90) and placement("job-1") == (0, 90)
    # The cut itself is stored whole, so it can still be updated or ended.
    assert [(item["id"], item["end"]) for item in saved()["workflow"]["outages"]] == [("voice-cut", (START + timedelta(minutes=240)).isoformat())]
    assert_electric_work_has_power()


@pytest.mark.parametrize("minutes", [5, 10, 25, 40, 85])
def test_following_the_plan_never_makes_the_run_too_short(monkeypatch, minutes):
    cut_for()
    say("backup-plan", run_it=True)
    at(monkeypatch, minutes)
    body = say("plan")
    assert body["jobs_at_risk"] == [] and placement("job-1") == (minutes, 90) and window() == (0, 90)
    assert "Power is marked off until about 6:00 PM. The generator is on until 3:30 PM." in body["say"]
    assert_electric_work_has_power()


def test_after_the_run_ends_power_is_off_again(monkeypatch):
    cut_for(jobs=[*JOBS, {"title": "Iron shirts", "minutes": 30, "needs_power": True, "due": "21:30", "worker": "Ravi"}])
    say("backup-plan", run_it=True)
    at(monkeypatch, 100)
    say("job-status", title="Iron shirts", done=False)
    body = say("plan")
    assert "The generator run ended at 3:30 PM" in body["say"]
    assert placement("job-4")[0] == 240
    assert_electric_work_has_power()


def test_asking_again_while_it_runs_keeps_the_same_end(monkeypatch):
    cut_for()
    say("backup-plan", run_it=True, cost_per_hour=300)
    at(monkeypatch, 40)
    body = say("backup-plan")
    assert "already on. Keep it on until 3:30 PM, 50 more minutes. That costs about 250 rupees more, at 300 rupees an hour" in body["say"]
    assert body["saved_to_plan"] and body["minutes"] == 90 and body["cost_rupees"] == 450 and window() == (0, 90)
    say("backup-plan", run_it=True)
    assert window() == (0, 90) and placement("job-1") == (40, 90)


def test_a_longer_cut_keeps_the_run_and_its_progress(monkeypatch):
    cut_for()
    say("backup-plan", run_it=True)
    at(monkeypatch, 30)
    body = say("power-cut", expected_minutes=300)
    assert window() == (0, 90) and placement("job-1") == (30, 90) and body["jobs_at_risk"] == []
    cut = saved()["workflow"]["outages"]
    assert len(cut) == 1 and cut[0]["start"] == START.isoformat() and cut[0]["end"] == (START + timedelta(minutes=330)).isoformat()
    run = saved()["generator"]
    assert run["whole_cut_minutes"] == 240 and run["limited"] is True and run["proven"] is False
    assert_electric_work_has_power()


def test_a_shorter_cut_trims_the_run_and_work_moves_to_the_grid(monkeypatch):
    cut_for()
    say("backup-plan", run_it=True)
    at(monkeypatch, 30)
    body = say("power-cut", expected_minutes=20)
    assert window() == (0, 50) and placement("job-1") == (30, 90) and body["jobs_at_risk"] == []
    assert_electric_work_has_power()


def test_a_run_planned_for_later_is_cancelled_when_power_returns_first():
    # Power returns 30 minutes before this is due, so the shortest run bridges the end of the cut.
    cut_for(180, [{"title": "Sew", "minutes": 60, "needs_power": True, "due": "17:30"}])
    body = say("backup-plan", run_it=True)
    assert window() == (150, 180) and body["minutes"] == 30
    assert "planned from 4:30 PM to 5:00 PM" in say("plan")["say"]
    assert "that run is cancelled" in say("power-cut", expected_minutes=60)["say"]
    assert window() is None
    assert placement("job-1") == (60, 120)


def test_power_back_clears_the_run(monkeypatch):
    cut_for()
    say("backup-plan", run_it=True)
    at(monkeypatch, 30)
    body = say("power-back")
    assert "Power is back. The generator can be switched off." in body["say"]
    assert window() is None and saved()["answer"] is None and saved()["workflow"]["outages"] == [] and placement("job-1") == (30, 90)
    assert "No power cut is saved" in say("backup-plan")["say"]


def test_a_new_cut_does_not_reuse_an_old_run(monkeypatch):
    cut_for()
    say("backup-plan", run_it=True)
    at(monkeypatch, 30)
    say("power-back")
    at(monkeypatch, 60)
    say("power-cut", expected_minutes=120)
    assert window() is None and placement("job-1")[0] == 180
    assert_electric_work_has_power()


def test_job_status_keeps_the_run(monkeypatch):
    cut_for()
    say("backup-plan", run_it=True)
    at(monkeypatch, 95)
    assert "Assuming these are finished: Stitch blouses" in say("plan")["say"]
    body = say("job-status", title="stitch blouses", done=False)
    assert "Stitch blouses" in body["jobs_at_risk"] and window() == (0, 90) and placement("job-1")[0] == 240
    say("job-status", title="stitch blouses", done=True)
    assert saved()["schedule"]["placements"][0]["reason"] == "Completed"
    assert_electric_work_has_power()


def test_a_new_job_list_during_the_cut_keeps_the_run():
    cut_for()
    say("backup-plan", run_it=True)
    say("save-day", jobs=JOBS[:1])
    assert window() == (0, 90) and placement("job-1") == (0, 90) and saved()["generator"]["proven"] is False


def test_an_answer_that_no_longer_fits_is_dropped_when_the_facts_change():
    cut_for()
    say("backup-plan")
    say("plan")
    assert saved()["answer"] is not None
    say("power-cut", expected_minutes=60)
    assert saved()["answer"] is None


def test_saving_again_when_the_run_is_no_longer_needed_removes_it():
    cut_for()
    say("backup-plan", run_it=True)
    say("job-status", title="stitch blouses", done=True)
    body = say("backup-plan", run_it=True)
    assert "It can be switched off now" in body["say"] and window() is None


@pytest.mark.parametrize("value, end", [("unknown", 46), ("Unknown", 46), (" not sure ", 46), ("", 46), (None, 46), ("90", 90), ("90 minutes", 90), ("1.5 hours", 90), (90.0, 90)])
def test_power_cut_accepts_the_forms_agents_send(value, end):
    body = cut_for(value)
    assert body["ok"] is True
    cut = saved()["workflow"]["outages"][0]
    assert cut["end"] == (START + timedelta(minutes=end)).isoformat() and cut["source"] == ("estimate" if end == 46 else "caller")


def test_power_cut_asks_about_a_length_it_cannot_read():
    say("save-day", jobs=JOBS)
    for value in ("2-3 hours", "2", 900):
        body = say("power-cut", expected_minutes=value)
        assert body["ok"] is False and "Ask the caller" in body["say"]
    assert saved()["workflow"]["outages"] == []


def test_a_question_just_before_the_cut_does_not_protect_unsaved_progress(monkeypatch):
    say("save-day", jobs=JOBS[:1])
    at(monkeypatch, 40)
    say("plan")
    say("power-cut", expected_minutes=60)
    assert saved()["workflow"]["tasks"][0]["completed_minutes"] == 30


def test_a_wrong_guess_continues_the_same_cut_without_inventing_progress(monkeypatch):
    say("save-day", jobs=JOBS[:1])
    say("power-cut", expected_minutes="unknown")
    at(monkeypatch, 70)
    say("power-cut", expected_minutes=30)
    state = saved()["workflow"]
    assert state["tasks"][0]["completed_minutes"] == 0
    assert state["outages"][0]["start"] == START.isoformat()


def test_days_saved_before_this_version_still_load():
    say("save-day", jobs=JOBS)
    old = {key: saved()[key] for key in ("workflow", "schedule")}
    voice._memory["voice#demo-shop"] = json.dumps(old)
    assert say("power-cut", expected_minutes=240)["ok"] and say("backup-plan")["recommended"]


@pytest.mark.parametrize("seed", range(6))
def test_any_order_of_calls_keeps_electric_work_powered(monkeypatch, seed):
    rng = random.Random(seed)
    jobs = [{"title": f"Job {number}", "minutes": rng.choice([20, 35, 60, 90]), "needs_power": rng.random() < .6, "due": f"{rng.randint(16, 22)}:30",
             "worker": rng.choice(["Asha", "Ravi"])} for number in range(5)]
    clock = 0
    say("save-day", jobs=jobs)
    say("power-cut", expected_minutes=rng.choice([60, 180, 240]))
    for _ in range(12):
        clock += rng.choice([0, 5, 10, 25])
        at(monkeypatch, clock)
        call = rng.choice(["plan", "backup", "save-run", "save-run", "cut", "done", "not-done", "back"])
        if call == "cut":
            say("power-cut", expected_minutes=rng.choice(["unknown", 30, 120, 200]))
        elif call in ("done", "not-done"):
            say("job-status", title=f"Job {rng.randrange(5)}", done=call == "done")
        elif call in ("backup", "save-run"):
            say("backup-plan", run_it=call == "save-run", max_minutes=rng.choice(["", 45, 120]))
        else:
            say("power-back" if call == "back" else "plan")
        assert_electric_work_has_power()
        run, cuts = saved()["generator"], saved()["workflow"]["outages"]
        assert run is None or (run["start"] < run["end"] and any(cut["start"] <= run["start"] and run["end"] <= cut["end"] for cut in cuts))
