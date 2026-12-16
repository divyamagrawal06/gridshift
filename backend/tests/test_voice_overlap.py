"""Phone agents send tool calls that overlap. A slower call must never undo a faster one."""
from concurrent.futures import ThreadPoolExecutor
import json
import threading
import time

from fastapi.testclient import TestClient
import pytest

from app import voice
from app.main import app

client = TestClient(app)
AUTH = {"Authorization": "Bearer secret-for-tests"}
KEY = "voice#demo-shop"


class ConditionFailed(Exception):
    response = {"Error": {"Code": "ConditionalCheckFailedException"}}


class FakeTable:
    """Enforces the two conditions voice.py uses, atomically, as DynamoDB does."""

    def __init__(self):
        self.items, self.lock = {}, threading.Lock()

    def get_item(self, Key, ConsistentRead):
        assert ConsistentRead
        with self.lock:
            item = self.items.get(Key["request_hash"])
            return {"Item": dict(item)} if item else {}

    def put_item(self, Item, ConditionExpression=None, ExpressionAttributeValues=None):
        with self.lock:
            old = self.items.get(Item["request_hash"])
            if ConditionExpression == "schedule_json = :loaded":
                allowed = old is not None and old["schedule_json"] == ExpressionAttributeValues[":loaded"]
            elif ConditionExpression == "attribute_not_exists(request_hash) OR expires_at <= :now":
                allowed = old is None or old["expires_at"] <= ExpressionAttributeValues[":now"]
            else:
                assert ConditionExpression is None
                allowed = True
            if not allowed:
                raise ConditionFailed
            self.items[Item["request_hash"]] = dict(Item)


@pytest.fixture(params=["memory", "dynamodb"])
def store(request, monkeypatch):
    monkeypatch.setenv("VOICE_TOOL_TOKEN", "secret-for-tests")
    monkeypatch.setenv("DEMO_PIN", "pin-for-tests")
    voice._memory.clear()
    table = FakeTable() if request.param == "dynamodb" else None
    monkeypatch.setattr(voice, "_table", lambda: table)
    assert reset().status_code == 200
    yield table
    voice._memory.clear()


def call(tool, **body):
    response = client.post(f"/api/voice/{tool}", json={"shop_id": "demo-shop", **body}, headers=AUTH)
    assert response.status_code == 200, response.text
    return response.json()


def reset():
    return client.post("/api/demo/reset", headers={"X-Demo-Pin": "pin-for-tests"})


def state():
    return voice._load("demo-shop")


def done(title):
    return voice._finished(voice._find(state()["workflow"], title))


def cut():
    return next((item for item in state()["workflow"].outages if item.id == voice.CUT_ID), None)


def during(monkeypatch, other, times=1):
    """Run `other` after the next call has read the day and before it saves."""
    real, left = voice._save, [times]

    def save(*args, **kwargs):
        if left[0]:
            left[0] -= 1
            monkeypatch.setattr(voice, "_save", real)
            other()
            monkeypatch.setattr(voice, "_save", save)
        return real(*args, **kwargs)

    monkeypatch.setattr(voice, "_save", save)


def test_plan_does_not_bring_back_a_finished_job(store, monkeypatch):
    during(monkeypatch, lambda: call("job-status", title="Update supplier ledger", done=True))
    reply = call("plan")
    assert reply["ok"] and done("Update supplier ledger")
    assert "Update supplier ledger" not in [item["title"] for item in reply["plan"]]


def test_plan_does_not_undo_a_power_cut_or_its_end(store, monkeypatch):
    during(monkeypatch, lambda: call("power-cut", expected_minutes=180))
    assert "Power is marked off" in call("plan")["say"] and cut()
    during(monkeypatch, lambda: call("power-back"))
    assert "Power is marked off" not in call("plan")["say"] and cut() is None


def test_plan_does_not_drop_a_chosen_generator_run(store, monkeypatch):
    call("power-cut", expected_minutes=180)
    during(monkeypatch, lambda: call("backup-plan", run_it=True))
    reply = call("plan")
    assert "generator" in reply["say"].lower() and state()["generator"].minutes > 0


def test_generator_question_does_not_undo_a_finished_job(store, monkeypatch):
    call("power-cut", expected_minutes=180)
    during(monkeypatch, lambda: call("job-status", title="Update supplier ledger", done=True))
    assert call("backup-plan")["recommended"] and done("Update supplier ledger") and state()["answer"]


def test_a_new_day_keeps_a_cut_reported_at_the_same_moment(store, monkeypatch):
    during(monkeypatch, lambda: call("power-cut", expected_minutes=180))
    assert call("save-day", jobs=[{"title": "Bake", "minutes": 30, "due": "23:59", "needs_power": True}])["ok"]
    assert cut() and [task.title for task in state()["workflow"].tasks] == ["Bake"]


def test_an_older_call_cannot_undo_a_demo_reset(store, monkeypatch):
    call("power-cut", expected_minutes=180)
    during(monkeypatch, lambda: reset())
    assert call("plan")["ok"] and cut() is None


def test_first_day_saved_twice_at_once_keeps_the_last(store, monkeypatch):
    jobs = lambda title: [{"title": title, "minutes": 30, "due": "23:59", "needs_power": True}]
    during(monkeypatch, lambda: call("save-day", shop_id="new-shop", jobs=jobs("First")))
    assert call("save-day", shop_id="new-shop", jobs=jobs("Second"))["ok"]
    assert [task.title for task in voice._load("new-shop")["workflow"].tasks] == ["Second"]


def test_constant_conflicts_end_with_an_honest_answer(store, monkeypatch):
    during(monkeypatch, lambda: call("power-cut", expected_minutes=180), times=99)
    reply = call("job-status", title="Update supplier ledger", done=True)
    assert reply["ok"] is False and "Nothing was saved" in reply["say"] and not done("Update supplier ledger")


def test_two_writers_at_the_same_moment_both_count(store, monkeypatch):
    titles = ["Update supplier ledger", "Reply to customer messages"]
    real, barrier, waited = voice._load, threading.Barrier(2, timeout=10), threading.local()

    def load(shop_id):
        loaded = real(shop_id)
        if not getattr(waited, "once", False):
            waited.once = True
            barrier.wait()
        return loaded

    monkeypatch.setattr(voice, "_load", load)
    with ThreadPoolExecutor(2) as pool:
        replies = list(pool.map(lambda title: voice.job_status(voice.JobStatusRequest(shop_id="demo-shop", title=title, done=True)), titles))
    monkeypatch.setattr(voice, "_load", real)
    assert all(reply["ok"] for reply in replies) and all(done(title) for title in titles)


def test_days_saved_before_this_check_and_expired_days_can_be_replaced(store):
    if store is None:
        return
    old = json.loads(store.items[KEY]["schedule_json"])
    del old["revision"], old["action"]
    store.items[KEY]["schedule_json"] = json.dumps(old)
    assert call("plan")["ok"] and state()["revision"]
    store.items[KEY]["expires_at"] = int(time.time()) - 1
    assert call("plan")["ok"] is False
    assert call("save-day", jobs=[{"title": "Bake", "minutes": 30, "due": "23:59", "needs_power": True}])["ok"]
