from datetime import datetime, timedelta
import json
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from app import notices, voice
from app.main import app, handler

client = TestClient(app)
PAGE = (Path(__file__).parent / "fixtures" / "tata-power-notice.html").read_text(encoding="utf-8")
FETCHED = datetime(2026, 12, 16, 22, 30, tzinfo=voice.IST)


@pytest.fixture(autouse=True)
def clean_state(monkeypatch, tmp_path):
    monkeypatch.delenv("SCHEDULE_CACHE_TABLE", raising=False)
    voice._memory.clear()
    monkeypatch.setattr(notices, "SNAPSHOT", tmp_path / "snapshot.json")
    bundle(notices._merge(None, notices.parse_page(PAGE, FETCHED), FETCHED - timedelta(hours=1)))
    at(monkeypatch, FETCHED)
    page(monkeypatch, PAGE)


def bundle(record):
    notices.SNAPSHOT.write_text(json.dumps(record), encoding="utf-8")


def at(monkeypatch, now):
    monkeypatch.setattr(notices, "_now", lambda: now)


def page(monkeypatch, html):
    def fetch():
        if isinstance(html, Exception):
            raise html
        return html
    monkeypatch.setattr(notices, "fetch_page", fetch)


def get():
    response = client.get("/api/upcoming-cuts")
    assert response.status_code == 200
    return response.json()


def test_parses_real_rows_and_works_out_duration_from_the_times():
    parsed = notices.parse_page(PAGE, FETCHED)
    assert parsed["skipped_rows"] == 0
    assert len(parsed["cuts"]) == 6
    rohini = next(cut for cut in parsed["cuts"] if "SEC-20" in cut["area"])
    assert rohini == {"district": "MANGOLPURI", "zone": "519", "reason": "PLANED MAINTENANCE", "area": "PART OF SEC-20 ROHINI",
                      "start": "2026-12-18T12:00:00+05:30", "end": "2026-12-18T14:00:00+05:30", "minutes": 120, "consumers": 1400}
    # The page says 2 hours for this 09:00 to 11:30 cut.
    assert next(cut for cut in parsed["cuts"] if cut["area"] == "PART OF A-2 MIG")["minutes"] == 150
    assert parsed["cuts"][0]["reason"] == "FAULTY ASSET RECTIFICATION DT REPLACEMENT"


@pytest.mark.parametrize("old, new", [
    ("18.12.26  12:00", "18.12.26 noon"),
    ("18.12.26  12:00", "18.12.26 23:00"),
    ("18.12.26  12:00", "18.12.28 12:00"),
    (">1400<", ">many<"),
    (">1400<", ">-5<"),
    ("PART  OF SEC-20 ROHINI", ""),
    ("PART  OF SEC-20 ROHINI", "X" * 500),
])
def test_bad_rows_are_skipped_and_counted(old, new):
    rows = PAGE.split("<tr")
    index = next(i for i, row in enumerate(rows) if "SEC-20" in row)
    assert old in rows[index]
    rows[index] = rows[index].replace(old, new, 1)
    parsed = notices.parse_page("<tr".join(rows), FETCHED)
    assert parsed["skipped_rows"] == 1
    assert len(parsed["cuts"]) == 5


def test_page_text_is_reduced_to_plain_text():
    html = PAGE.replace("PART  OF SEC-20 ROHINI", "<b>SEC-20</b><script>alert(1)</script>‮\x07 &lt;ROHINI&gt;")
    areas = [cut["area"] for cut in notices.parse_page(html, FETCHED)["cuts"]]
    assert any(area.startswith("SEC-20") and area.endswith("<ROHINI>") and "‮" not in area and "\x07" not in area for area in areas)


def test_changed_layout_is_an_error_but_an_empty_table_is_not():
    for html in ("", "<html><p>Maintenance</p></html>", PAGE.replace("Area  affected", "Locality")):
        with pytest.raises(notices.LayoutChanged):
            notices.parse_page(html, FETCHED)
    with pytest.raises(notices.LayoutChanged):
        notices.parse_page(PAGE.replace("18.12.26", "18/12/26"), FETCHED)
    header_only = "<tr".join(PAGE.split("<tr")[:3]) + "</table>"
    assert notices.parse_page(header_only, FETCHED) == {"cuts": [], "skipped_rows": 0}


def test_live_then_saved_then_bundled(monkeypatch):
    assert get()["status"] == "bundled"
    assert get()["days"][0]["status"] == "bundled"

    assert notices.refresh() == {"ok": True, "cuts": 6, "skipped_rows": 0}
    body = get()
    assert (body["status"], body["days"][0]["status"], body["fetched_at"]) == ("live", "live", FETCHED.isoformat())
    assert body["source"]["url"] == notices.SOURCE_URL

    at(monkeypatch, FETCHED + timedelta(hours=3))
    for broken in (TimeoutError("slow"), "<html>new design</html>"):
        page(monkeypatch, broken)
        assert notices.refresh()["ok"] is False
        body = get()
        assert (body["status"], body["days"][0]["status"], body["fetched_at"]) == ("saved", "saved", FETCHED.isoformat())
        assert len(body["days"][0]["cuts"]) == 6


def test_storage_failure_falls_back_to_the_bundled_copy(monkeypatch):
    monkeypatch.setattr(voice, "_table", lambda: (_ for _ in ()).throw(RuntimeError("down")))
    body = get()
    assert body["status"] == "bundled"
    assert body["fetched_at"] == (FETCHED - timedelta(hours=1)).isoformat()


def test_visitors_never_trigger_a_fetch(monkeypatch):
    monkeypatch.setattr(notices, "fetch_page", lambda: pytest.fail("fetched"))
    get()


def test_ended_cuts_are_dropped_using_india_time(monkeypatch):
    notices.refresh()
    # 08:05 UTC is 13:35 in Delhi, so only cuts ending after 13:35 remain.
    at(monkeypatch, datetime.fromisoformat("2026-12-18T08:05:00+00:00"))
    ends = [cut["end"][11:16] for cut in get()["days"][0]["cuts"]]
    assert ends and all(end > "13:35" for end in ends)
    at(monkeypatch, datetime(2026, 12, 18, 18, 0, tzinfo=voice.IST))
    assert get()["days"] == []


def test_a_day_is_kept_after_the_page_moves_on(monkeypatch):
    notices.refresh()
    later = FETCHED + timedelta(hours=20)
    at(monkeypatch, later)
    page(monkeypatch, PAGE.replace("18.12.26", "19.12.26"))
    notices.refresh()
    body = get()
    assert [(day["date"], day["status"], day["fetched_at"]) for day in body["days"]] == [
        ("2026-12-18", "saved", FETCHED.isoformat()), ("2026-12-19", "live", later.isoformat())]


def test_a_cut_removed_from_the_same_day_is_not_kept(monkeypatch):
    notices.refresh()
    rows = PAGE.split("<tr")
    page(monkeypatch, "<tr".join(row for row in rows if "SEC-20" not in row))
    notices.refresh()
    assert not any("SEC-20" in cut["area"] for cut in get()["days"][0]["cuts"])


def test_schedule_event_refreshes_and_web_events_still_reach_the_api():
    assert handler({"gridshift_task": "refresh-notices"}, None)["ok"] is True
    event = {"resource": "/api/upcoming-cuts", "path": "/api/upcoming-cuts", "httpMethod": "GET", "headers": {},
             "multiValueHeaders": {}, "queryStringParameters": None, "multiValueQueryStringParameters": None,
             "pathParameters": None, "stageVariables": None, "body": None, "isBase64Encoded": False,
             "requestContext": {"resourcePath": "/api/upcoming-cuts", "httpMethod": "GET", "path": "/prod/api/upcoming-cuts",
                                "stage": "prod", "identity": {"sourceIp": "127.0.0.1"}}}
    response = handler(event, None)
    assert response["statusCode"] == 200
    assert json.loads(response["body"])["status"] == "live"


def test_the_bundled_file_is_readable():
    record = json.loads((Path(notices.__file__).parent / "cuts-snapshot.json").read_text(encoding="utf-8"))
    assert record["fetched_at"].endswith("+05:30")
    assert all(day["cuts"] for day in record["days"].values())
