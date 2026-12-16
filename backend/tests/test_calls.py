from datetime import datetime, timedelta
import json
import logging
from pathlib import Path
import sys
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from app import calls, notices, voice
from app.main import app, handler
from app.models import Placement

client = TestClient(app)
PAGE = (Path(__file__).parent / "fixtures" / "tata-power-notice.html").read_text(encoding="utf-8")
EVENING = datetime(2026, 12, 17, 19, 0, tzinfo=voice.IST)
KEY, RECIPIENT = "test-key-value", "+910000000001"
SETTINGS = {"api-key": KEY, "recipient-number": RECIPIENT, "org-id": "org-1", "workspace-id": "ws-1", "app-id": "app-1",
            "app-version": "3", "connection-id": "conn-1", "agent-phone-number": "+910000000002"}


class Refused(Exception):
    response = {"Error": {"Code": "ConditionalCheckFailedException"}}


class FakeTable:
    """Just enough DynamoDB to check the call limit's condition."""

    def __init__(self):
        self.items = {}

    def get_item(self, Key, ConsistentRead):
        item = self.items.get(Key["request_hash"])
        return {"Item": item} if item else {}

    def put_item(self, Item, ConditionExpression=None, ExpressionAttributeValues=None):
        held = self.items.get(Item["request_hash"])
        if ConditionExpression:
            assert ConditionExpression == "attribute_not_exists(request_hash) OR called_at <= :cutoff"
            if held and held["called_at"] > ExpressionAttributeValues[":cutoff"]:
                raise Refused
        self.items[Item["request_hash"]] = Item


@pytest.fixture(autouse=True)
def setup(monkeypatch, tmp_path):
    monkeypatch.setenv("VOICE_TOOL_TOKEN", "test-token")
    monkeypatch.delenv("CALL_AREA", raising=False)
    monkeypatch.delenv("CALL_CONFIG_PREFIX", raising=False)
    table = FakeTable()
    monkeypatch.setattr(voice, "_table", lambda: table)
    monkeypatch.setattr(notices, "SNAPSHOT", tmp_path / "snapshot.json")
    notices.SNAPSHOT.write_text(json.dumps({"fetched_at": EVENING.isoformat(), "skipped_rows": 0, "days": {}}), encoding="utf-8")
    notices._save(notices._merge(None, notices.parse_page(PAGE, EVENING), EVENING))
    monkeypatch.setattr(notices, "_now", lambda: EVENING)
    return table


@pytest.fixture
def sarvam(monkeypatch):
    """Configured settings and a Sarvam that records each request."""
    sent = []
    monkeypatch.setattr(calls, "_parameters", lambda: dict(SETTINGS))

    def reply(path, api_key, body):
        sent.append((path, api_key, body))
        return 200, b'{"attempt_id": "attempt-1"}'
    monkeypatch.setattr(calls, "_post_to_sarvam", reply)
    return sent


def post(body=None, token="test-token"):
    return client.post("/api/voice/call-ahead", json=body or {}, headers={"Authorization": f"Bearer {token}"})


def test_token_is_required():
    assert post(token="wrong").status_code == 401
    assert client.post("/api/voice/call-ahead", json={}).status_code == 401


@pytest.mark.parametrize("area, matches", [
    ("PART OF SEC-20 ROHINI", True), ("SECTOR 20 ROHINI", True), ("ROHINI SEC.20", True), ("SEC-19, 20 ROHINI", True),
    ("F-2 SEC 20, ROHINI", True), ("PART OF F-2,F-3 G-2,G-3 SEC-11 ROHINI", False), ("SEC-2 ROHINI", False),
    ("SEC-201 ROHINI", False), ("POCKET 20 SEC-3 ROHINI", False), ("SEC-20 DWARKA", False), ("ROHINI", False),
])
def test_area_matching(area, matches):
    assert calls.area_matches("Sector 20, Rohini", {"area": area, "district": "MANGOLPURI"}) is matches


def test_area_can_take_its_place_name_from_the_district_and_blank_never_matches():
    assert calls.area_matches("Sector 20, Rohini", {"area": "SEC-20", "district": "ROHINI"})
    assert not calls.area_matches(" , ", {"area": "SEC-20", "district": "ROHINI"})


@pytest.mark.parametrize("clock, spoken", [
    ("08:00", "सुबह आठ बजे"), ("08:30", "सुबह साढ़े आठ बजे"), ("09:45", "सुबह पौने दस बजे"), ("12:00", "दोपहर बारह बजे"),
    ("12:45", "दोपहर पौने एक बजे"), ("13:30", "दोपहर डेढ़ बजे"), ("14:30", "दोपहर ढाई बजे"), ("16:15", "शाम सवा चार बजे"),
    ("20:10", "रात आठ बजकर 10 मिनट"), ("00:00", "रात बारह बजे"),
])
def test_hindi_times(clock, spoken):
    hour, minute = map(int, clock.split(":"))
    assert calls.hindi_time(datetime(2026, 12, 18, hour, minute, tzinfo=voice.IST)) == spoken


def test_message_template():
    cuts, day = calls.tomorrows_cuts(calls.DEFAULT_AREA, EVENING)
    workflow = calls.bakery_day(calls._windows(cuts))

    def placed(task, start, end):
        return Placement(task_id=task, start=datetime.fromisoformat(f"2026-12-18T{start}+05:30"),
                         end=datetime.fromisoformat(f"2026-12-18T{end}+05:30"), status="scheduled")
    spoken = calls.build_message(calls.DEFAULT_AREA, cuts, day, workflow, [placed("charge", "08:00", "08:30"), placed("bake", "09:15", "10:45")])
    assert spoken["message"] == (
        "नमस्ते आशा जी, मैं GridShift हूँ। टाटा पावर की सूचना के अनुसार कल, 18 दिसंबर को, सेक्टर 20, रोहिणी के कुछ हिस्सों में "
        "दोपहर बारह बजे से दो बजे तक बिजली बंद रहेगी। बिजली जाने से पहले ये काम पूरे कर लीजिए: "
        "पेमेंट मशीन और फ़ोन की चार्जिंग, सुबह आठ बजे से साढ़े आठ बजे तक; सुबह की बेकिंग, सुबह सवा नौ बजे से पौने ग्यारह बजे तक। "
        "ये काम तब तक नहीं हुए, तो समय पर पूरे नहीं हो पाएँगे। इस योजना से सब काम समय पर हो सकते हैं। क्या मैं योजना दोबारा बताऊँ?")

    risky = calls.build_message(calls.DEFAULT_AREA, cuts, {**day, "status": "saved"}, workflow, [placed("bake", "14:00", "15:30")])
    assert "17 दिसंबर को देखी गई सूचना" in risky["message"]
    assert "बाद में रखिए: सुबह की बेकिंग, दोपहर दो बजे से साढ़े तीन बजे तक" in risky["message"]
    assert "देर होने का ख़तरा है: सुबह की बेकिंग" in risky["message"]
    assert risky["jobs_at_risk"] == ["Bake morning batch"]


def test_dry_run_is_the_default_and_changes_nothing(setup, sarvam):
    before = dict(setup.items)
    body = post().json()
    assert body["dry_run"] is True and body["called"] is False
    assert "दोपहर बारह बजे से दो बजे तक" in body["message"]
    assert body["power_off"] == "12:00 PM to 2:00 PM"
    assert body["notice"]["status"] == "live"
    assert body["settings_needed"] == []
    assert sarvam == [] and setup.items == before


def test_plan_keeps_electric_jobs_out_of_the_cut_and_spoken_times_come_from_it():
    body = post().json()
    cut = [datetime(2026, 12, 18, hour) for hour in (12, 14)]
    for job in (job for job in body["plan"] if job["needs_power"]):
        start, end = (datetime.strptime(f"2026-12-18 {job[key]}", "%Y-%m-%d %I:%M %p") for key in ("start", "end"))
        assert end <= cut[0] or start >= cut[1]
        assert f"{job['title']}, {job['start']} to {job['end']}" in body["message_english"]


def test_no_matching_cut_means_no_call(monkeypatch, sarvam):
    monkeypatch.setenv("CALL_AREA", "Sector 7, Rohini")
    body = post({"dry_run": False}).json()
    assert body["called"] is False and body["reason"] == "no_matching_cut"
    assert sarvam == []


def test_tomorrow_is_worked_out_in_india_time():
    for now, found in (("2026-12-16T18:00:00+00:00", False), ("2026-12-16T18:29:00+00:00", False),
                       ("2026-12-16T18:30:00+00:00", True), ("2026-12-17T18:29:00+00:00", True), ("2026-12-17T18:30:00+00:00", False)):
        cuts, _ = calls.tomorrows_cuts(calls.DEFAULT_AREA, datetime.fromisoformat(now))
        # 18:30 UTC is midnight in India, when 18 December becomes "tomorrow" and then "today".
        assert bool(cuts) is found, now


def test_missing_configuration_blocks_the_call_but_not_the_dry_run(monkeypatch):
    response = post({"dry_run": False})
    assert response.status_code == 503
    assert "not configured" in response.json()["detail"]
    assert "recipient-number" in response.json()["detail"]
    assert post().json()["settings_needed"] == list(calls.SETTINGS)
    monkeypatch.setattr(calls, "_parameters", lambda: {**SETTINGS, "recipient-number": "98-not-a-number"})
    detail = post({"dry_run": False}).json()["detail"]
    assert detail.endswith("recipient-number") and "98" not in detail


def test_real_call_sends_one_request_to_the_configured_number(setup, sarvam):
    setup.items["voice#demo-shop"] = {"schedule_json": "today", "expires_at": 0}
    body = post({"dry_run": False}).json()
    assert body["called"] is True and body["attempt_id"] == "attempt-1"
    (path, key, sent), = sarvam
    assert path == "/api/outbounds/v1/orgs/org-1/workspaces/ws-1/outbounds" and key == KEY
    assert sent["user_config"] == {"user_phone_number": RECIPIENT}
    config = sent["app_config"]
    assert (config["app_id"], config["app_version"]) == ("app-1", 3)
    assert config["app_overrides"] == {"initial_bot_message": body["message"], "initial_language_name": "Hindi"}
    assert config["agent_variables"]["call_message"] == body["message"]
    assert "voice#demo-shop-tomorrow" in setup.items
    assert setup.items["voice#demo-shop"]["schedule_json"] == "today"
    assert RECIPIENT not in json.dumps(body) and KEY not in json.dumps(body)


def test_request_cannot_choose_a_number_or_use_a_loose_flag(sarvam):
    assert post({"dry_run": False, "phone": "+910000000009"}).status_code == 422
    assert post({"dry_run": "false"}).status_code == 422
    assert sarvam == []


def test_calls_are_limited_to_one_every_two_minutes(monkeypatch, sarvam):
    clock = [1_800_000_000]
    monkeypatch.setattr(calls.time, "time", lambda: clock[0])
    monkeypatch.setattr(calls.voice.time, "time", lambda: clock[0])
    notices._save(notices._load_saved() or notices._merge(None, notices.parse_page(PAGE, EVENING), EVENING))
    assert post({"dry_run": False}).status_code == 200
    clock[0] += 119
    refused = post({"dry_run": False})
    assert refused.status_code == 429 and refused.headers["retry-after"] == "120"
    assert post().status_code == 200
    clock[0] += 1
    assert post({"dry_run": False}).status_code == 200
    assert len(sarvam) == 2


def test_no_call_when_the_limit_cannot_be_enforced(monkeypatch, sarvam):
    monkeypatch.setattr(calls.voice, "_table", lambda: None)
    voice._memory.clear()
    notices._save(notices._merge(None, notices.parse_page(PAGE, EVENING), EVENING))
    assert post({"dry_run": False}).status_code == 503
    assert sarvam == []
    voice._memory.clear()


@pytest.mark.parametrize("outcome", [(422, f'{{"detail": "{RECIPIENT} {KEY}"}}'.encode()), (500, b"oops"), TimeoutError(f"{RECIPIENT} {KEY}")])
def test_sarvam_errors_are_not_retried_or_leaked(monkeypatch, sarvam, caplog, outcome):
    attempts = []

    def fail(*_):
        attempts.append(1)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome
    monkeypatch.setattr(calls, "_post_to_sarvam", fail)
    with caplog.at_level(logging.DEBUG):
        response = post({"dry_run": False})
    assert response.status_code == 502
    for text in (response.text, caplog.text):
        assert RECIPIENT not in text and KEY not in text and "Asha" not in text
    # The failed attempt keeps the slot, because Sarvam may still have dialled.
    assert post({"dry_run": False}).status_code == 429
    assert len(attempts) == 1


def test_scheduled_call_reports_problems_without_raising(sarvam, monkeypatch):
    assert handler({"gridshift_task": "call-ahead"}, None) == {"called": True}
    assert handler({"gridshift_task": "call-ahead"}, None)["called"] is False
    assert len(sarvam) == 1
    monkeypatch.setattr(calls, "_parameters", lambda: {})
    assert "not configured" in handler({"gridshift_task": "call-ahead"}, None)["detail"]


def test_settings_are_read_decrypted_from_one_prefix(monkeypatch):
    asked = {}

    class Ssm:
        def get_parameters(self, **request):
            asked.update(request)
            return {"Parameters": [{"Name": f"/gridshift/calls/{name}", "Value": f"{value}\n"} for name, value in SETTINGS.items()],
                    "InvalidParameters": []}
    monkeypatch.setitem(sys.modules, "boto3", SimpleNamespace(client=lambda service: Ssm()))
    monkeypatch.setenv("CALL_CONFIG_PREFIX", "/gridshift/calls/")
    assert calls.call_settings() == (SETTINGS, [])
    assert asked["WithDecryption"] is True
    assert len(asked["Names"]) == 8 and all(name.startswith("/gridshift/calls/") for name in asked["Names"])


def test_sarvam_request_goes_to_one_host_with_a_timeout(monkeypatch):
    seen = {}

    class Connection:
        def __init__(self, host, timeout):
            seen.update(host=host, timeout=timeout)

        def request(self, method, path, body, headers):
            seen.update(method=method, path=path, body=json.loads(body), headers=headers)

        def getresponse(self):
            return SimpleNamespace(status=200, read=lambda limit: b'{"attempt_id": "a"}')

        def close(self):
            seen["closed"] = True
    monkeypatch.setattr(calls.http.client, "HTTPSConnection", Connection)
    assert calls._post_to_sarvam("/path", KEY, {"message": "नमस्ते"}) == (200, b'{"attempt_id": "a"}')
    assert (seen["host"], seen["timeout"], seen["method"], seen["path"], seen["closed"]) == ("apps.sarvam.ai", 10, "POST", "/path", True)
    assert seen["headers"]["X-API-Key"] == KEY and seen["body"] == {"message": "नमस्ते"}
