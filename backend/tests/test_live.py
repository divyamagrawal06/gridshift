from datetime import datetime, timedelta
import json
from pathlib import Path
import re

from fastapi.testclient import TestClient
import pytest

from app import live, voice
from app.main import app

client = TestClient(app)
START = datetime(2026, 12, 17, 14, 0, tzinfo=voice.IST)
PIN = "test-pin-only"


@pytest.fixture(autouse=True)
def clean_state(monkeypatch):
    monkeypatch.setenv("VOICE_TOOL_TOKEN", "test-token")
    monkeypatch.setenv("DEMO_PIN", PIN)
    monkeypatch.delenv("SCHEDULE_CACHE_TABLE", raising=False)
    voice._memory.clear()
    at(monkeypatch, START)


def at(monkeypatch, moment):
    monkeypatch.setattr(voice, "_now", lambda: moment)


def say(path, **body):
    response = client.post(f"/api/voice/{path}", json=body, headers={"Authorization": "Bearer test-token"})
    assert response.status_code == 200, response.text
    return response.json()


def reset(pin=PIN):
    return client.post("/api/demo/reset", headers={"X-Demo-Pin": pin})


def view():
    response = client.get("/api/live-plan")
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    return response.json()


def by_title(body):
    return {job["title"]: job for job in body["jobs"]}


def test_no_saved_day_is_not_an_error():
    assert view()["has_day"] is False


def test_only_the_demo_shop_is_readable():
    say("save-day", shop_id="other-shop", jobs=[{"title": "Private order", "minutes": 30, "needs_power": False, "due": "18:00"}])
    for request in ("/api/live-plan", "/api/live-plan?shop_id=other-shop", "/api/live-plan?shop=other-shop"):
        body = client.get(request).json()
        assert body["has_day"] is False and "Private" not in json.dumps(body)


def test_reading_does_not_change_or_solve_anything(monkeypatch):
    reset()
    before = voice._memory["voice#demo-shop"]
    monkeypatch.setattr(voice, "optimize_schedule", None)
    monkeypatch.setattr(voice, "plan_backup", None)
    view()
    assert voice._memory["voice#demo-shop"] == before


def test_the_view_follows_the_call(monkeypatch):
    reset()
    first = view()
    assert first["power"] == "on" and first["cut"] is None and first["last_action"] == "demo_reset"
    assert by_title(first)["Bake morning batch"]["status"] == "now" and by_title(first)["Prep dough & ingredients"]["status"] == "done"
    assert not any(job["at_risk"] for job in first["jobs"])

    say("power-cut", expected_minutes=180)
    off = view()
    assert off["power"] == "off" and off["cut"]["guess"] is False and off["last_action"] == "power_cut" and off["revision"] >= first["revision"]
    assert {job["title"] for job in off["jobs"] if job["at_risk"]} == {"Charge POS & phone", "Bake morning batch", "Pack online orders", "Hand off delivery orders"}

    say("backup-plan")
    asked = view()
    assert asked["generator"] is None and asked["answer"]["recommended"] and asked["answer"]["chosen"] is False and asked["answer"]["cost_rupees"] == 200
    assert asked["answer"]["max_minutes"] == 240 and asked["answer"]["whole_cut_cost_rupees"] == 600 and asked["answer"]["shortest_proven"] is True
    assert asked["power"] == "off" and any(job["at_risk"] for job in asked["jobs"])

    say("backup-plan", run_it=True)
    saved = view()
    assert saved["power"] == "generator" and saved["generator"]["chosen"] and len(saved["generator"]["saved_job_ids"]) == 4
    assert not any(job["at_risk"] for job in saved["jobs"]) and by_title(saved)["Bake morning batch"]["status"] == "now"

    # The clock moves the picture on without another call.
    at(monkeypatch, START + timedelta(minutes=65))
    later = view()
    assert later["power"] == "off" and by_title(later)["Bake morning batch"]["status"] == "done" and by_title(later)["Pack online orders"]["status"] == "now"
    at(monkeypatch, START + timedelta(minutes=185))
    assert view()["power"] == "check"
    say("power-back")
    back = view()
    assert back["power"] == "on" and back["cut"] is None and back["generator"] is None and back["answer"] is None


def test_unknown_cut_length_is_marked_as_a_guess():
    reset()
    say("power-cut", expected_minutes="unknown")
    assert view()["cut"]["guess"] is True


def test_private_details_are_not_published_and_titles_are_cleaned():
    title = "<img src=x onerror=alert(1)>\u202e\x07 क्‍ष"
    say("save-day", jobs=[{"title": title, "minutes": 30, "needs_power": False, "due": "18:00", "worker": "Secret Name", "machine": "oven"}])
    body = view()
    assert "secret" not in json.dumps(body).casefold()
    shown = body["jobs"][0]["title"]
    # Markup stays plain text for the page to escape; control and direction characters go, joiners stay.
    assert shown.startswith("<img") and "\u202e" not in shown and "\x07" not in shown and "\u200d" in shown


def test_reset_needs_the_pin_and_is_off_without_a_long_enough_one(monkeypatch):
    say("save-day", jobs=[{"title": "Keep me", "minutes": 30, "needs_power": False, "due": "18:00"}])
    before = voice._memory["voice#demo-shop"]
    assert reset("wrong").status_code == 401
    assert client.post("/api/demo/reset").status_code == 401
    assert client.post(f"/api/demo/reset?x-demo-pin={PIN}&pin={PIN}").status_code == 401
    for pin in ("", "short12"):
        monkeypatch.setenv("DEMO_PIN", pin)
        assert reset(pin).status_code == 503
    monkeypatch.delenv("DEMO_PIN")
    assert reset("").status_code == 503
    assert voice._memory["voice#demo-shop"] == before


def test_reset_replaces_the_day_and_clears_the_cut():
    reset()
    say("power-cut", expected_minutes=240)
    say("backup-plan", run_it=True)
    old = view()["revision"]
    response = reset()
    body = response.json()
    assert response.status_code == 200 and PIN not in response.text
    assert body["power"] == "on" and body["cut"] is None and body["generator"] is None and body["answer"] is None and len(body["jobs"]) == 7
    assert body["revision"] >= old
    assert list(voice._memory) == ["voice#demo-shop"]


@pytest.mark.parametrize("clock", ["09:00", "18:55", "23:40"])
@pytest.mark.parametrize("wait", [0, 15])
def test_the_story_works_at_any_hour(monkeypatch, clock, wait):
    """Before the cut all is well, a long cut puts several orders at risk, and a short run saves most of them."""
    moment = datetime.fromisoformat(f"2026-12-17T{clock}:00+05:30")
    for length in ("unknown", 60, 120, 180, 240):
        at(monkeypatch, moment)
        reset()
        at(monkeypatch, moment + timedelta(minutes=wait))
        assert say("plan")["jobs_at_risk"] == []
        risk = say("power-cut", expected_minutes=length)["jobs_at_risk"]
        answer = say("backup-plan")
        if length in (180, 240):
            assert len(risk) >= 3 and answer["recommended"] and answer["minutes"] <= 60
            assert len(answer["jobs_saved"]) > len(answer["jobs_at_risk"]) and answer["whole_cut_cost_rupees"] >= 3 * answer["cost_rupees"]
        else:
            assert answer["recommended"] is bool(risk)


def test_the_browser_may_send_the_pin_header():
    response = client.options("/api/demo/reset", headers={"Origin": "https://example.test", "Access-Control-Request-Method": "POST",
                                                          "Access-Control-Request-Headers": "x-demo-pin"})
    assert response.status_code == 200 and "x-demo-pin" in response.headers["access-control-allow-headers"].lower()


def test_every_route_is_in_the_api_gateway_template():
    template = (Path(__file__).resolve().parents[2] / "template.yaml").read_text(encoding="utf-8")
    listed = set(re.findall(r"Path: (/\S+)\s+Method: (\w+)", template))
    served = {(path, method.upper()) for path, item in app.openapi()["paths"].items() for method in item}
    assert {(path, method) for path, method in served if (path, "ANY") not in listed} <= listed
    assert "X-Demo-Pin" in template and live.MIN_PIN_LENGTH == 8 and "'^$|^.{8,}$'" in template
