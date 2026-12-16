"""Announced power cuts from Tata Power-DDL's public notice page.

A schedule refreshes the saved list; visitors only ever read it. The page shows one day at a
time, so days already saved are kept until their cuts end, even after the page moves on.
Page text is untrusted: it is reduced to plain text, length-limited and validated row by row.

Run `python -m app.notices` from `backend/` to refresh the bundled copy used as a last resort.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from html.parser import HTMLParser
import json
import logging
from pathlib import Path
import re
import time
import urllib.request

from fastapi import APIRouter

from . import voice
from .voice import IST

logger = logging.getLogger(__name__)

SOURCE_NAME = "Tata Power-DDL"
SOURCE_URL = "https://www.tatapower-ddl.com/scheduleoutage/119/customers/outage-details/scheduled-outage"
COVERAGE = "North and North-West Delhi"
USER_AGENT = "Mozilla/5.0 (compatible; outage-notice-reader/1.0)"
FETCH_TIMEOUT_SECONDS = 10
MAX_PAGE_BYTES = 2_000_000
MAX_ROWS = 300
MAX_DAYS = 5
STORE_KEY = "notices#tata-power-ddl"
STORE_TTL_SECONDS = 7 * 24 * 60 * 60
# Refreshes run hourly, so two hours allows one to fail before the list stops being called current.
CURRENT_FOR = timedelta(hours=2)
SNAPSHOT = Path(__file__).with_name("cuts-snapshot.json")

COLUMNS = {"district": "distt", "zone": "zone", "reason": "description", "start": "date time from",
           "end": "date time to", "area": "area affected", "consumers": "consumer"}
TEXT_LIMITS = {"district": 40, "zone": 20, "reason": 120, "area": 160}


class LayoutChanged(ValueError):
    """The page no longer looks like the table this module knows how to read."""


def _now() -> datetime:
    return datetime.now(IST).replace(microsecond=0)


def _plain(text: str) -> str:
    return " ".join("".join(char if char.isprintable() else " " for char in text).split())


class _Rows(HTMLParser):
    """Collect the text of every table row."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[str]] = []
        self._cell: list[str] | None = None

    def _end_cell(self) -> None:
        if self._cell is not None and self.rows:
            self.rows[-1].append(_plain("".join(self._cell)))
        self._cell = None

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag == "tr":
            self._end_cell()
            self.rows.append([])
        elif tag in ("td", "th"):
            self._end_cell()
            self._cell = []
        elif self._cell is not None:
            self._cell.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th", "tr", "table"):
            self._end_cell()

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)


def _read_row(cells: list[str], columns: dict[str, int], now: datetime) -> dict:
    """Return one cut, or raise ValueError if any field is not believable."""
    if len(cells) <= max(columns.values()):
        raise ValueError("missing cells")
    values = {name: cells[index] for name, index in columns.items()}
    start, end = (datetime.strptime(values[name], "%d.%m.%y %H:%M").replace(tzinfo=IST) for name in ("start", "end"))
    if not timedelta(0) < end - start <= timedelta(hours=24):
        raise ValueError("end is not within a day after start")
    if abs(start - now) > timedelta(days=14):
        raise ValueError("date is too far away")
    if any(len(values[name]) > limit for name, limit in TEXT_LIMITS.items()) or not values["area"] or not values["district"]:
        raise ValueError("text is missing or too long")
    if not re.fullmatch(r"[0-9]{1,6}", values["consumers"]):
        raise ValueError("consumer count is not a number")
    return {**{name: values[name] for name in TEXT_LIMITS}, "start": start.isoformat(), "end": end.isoformat(),
            # The page's own duration column is sometimes wrong, so it is not used.
            "minutes": int((end - start).total_seconds() // 60), "consumers": int(values["consumers"])}


def parse_page(html: str, now: datetime) -> dict:
    """Read the notice table into {"cuts": [...], "skipped_rows": n}."""
    parser = _Rows()
    parser.feed(html)
    parser.close()
    columns: dict[str, int] = {}
    header_at = -1
    for index, row in enumerate(parser.rows):
        names = [cell.casefold() for cell in row]
        if all(name in names for name in COLUMNS.values()):
            columns = {field: names.index(name) for field, name in COLUMNS.items()}
            header_at = index
            break
    if not columns:
        raise LayoutChanged("the notice table was not found")
    cuts, skipped = [], 0
    rows = [row for row in parser.rows[header_at + 1:] if any(row)]
    for row in rows[:MAX_ROWS]:
        try:
            cut = _read_row(row, columns, now)
        except ValueError:
            skipped += 1
            continue
        if cut not in cuts:
            cuts.append(cut)
    skipped += max(0, len(rows) - MAX_ROWS)
    if skipped > len(rows) / 2:
        raise LayoutChanged(f"{skipped} of {len(rows)} rows could not be read")
    return {"cuts": cuts, "skipped_rows": skipped}


def fetch_page() -> str:
    request = urllib.request.Request(SOURCE_URL, headers={"User-Agent": USER_AGENT, "Accept": "text/html"})
    with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT_SECONDS) as response:
        body = response.read(MAX_PAGE_BYTES + 1)
    if len(body) > MAX_PAGE_BYTES:
        raise LayoutChanged("the page is larger than expected")
    return body.decode("utf-8", errors="replace")


def _ends_after(cut: dict, now: datetime) -> bool:
    return datetime.fromisoformat(cut["end"]) > now


def _merge(saved: dict | None, page: dict, now: datetime) -> dict:
    """Add a fresh page to the saved days. The page's main day replaces the saved copy of that day."""
    stamp = now.isoformat()
    # Days stay until they are over, so an older bundled copy can never stand in for a day already read.
    midnight = now.replace(hour=0, minute=0, second=0)
    days = {date: day for date, day in (saved or {}).get("days", {}).items()
            if any(_ends_after(cut, midnight) for cut in day["cuts"])}
    by_date: dict[str, list[dict]] = {}
    for cut in page["cuts"]:
        by_date.setdefault(cut["start"][:10], []).append(cut)
    main_day = max(by_date, key=lambda date: len(by_date[date]), default=None)
    for date, cuts in by_date.items():
        missing = [cut for cut in days[date]["cuts"] if cut not in cuts] if date in days and date != main_day else []
        # A stray row for another day adds to that day but does not vouch for the rest of its list.
        days[date] = {"fetched_at": days[date]["fetched_at"] if missing else stamp, "cuts": missing + cuts}
    return {"fetched_at": stamp, "skipped_rows": page["skipped_rows"], "days": dict(sorted(days.items())[:MAX_DAYS])}


def _load_saved() -> dict | None:
    table = voice._table()
    if table is None:
        raw = voice._memory.get(STORE_KEY)
    else:
        item = table.get_item(Key={"request_hash": STORE_KEY}, ConsistentRead=True).get("Item")
        raw = item["schedule_json"] if item and int(item["expires_at"]) > time.time() else None
    return json.loads(raw) if raw else None


def _save(record: dict) -> None:
    raw = json.dumps(record, separators=(",", ":"))
    table = voice._table()
    if table is None:
        voice._memory[STORE_KEY] = raw
    else:
        table.put_item(Item={"request_hash": STORE_KEY, "schedule_json": raw,
                             "expires_at": int(time.time()) + STORE_TTL_SECONDS})


def refresh() -> dict:
    """Fetch the page once and save it. Any failure leaves the last good list in place."""
    now = _now()
    try:
        page = parse_page(fetch_page(), now)
        record = _merge(_load_saved(), page, now)
        _save(record)
    except Exception as error:
        logger.warning("Announced cuts were not refreshed: %s", type(error).__name__)
        return {"ok": False, "error": type(error).__name__}
    if page["skipped_rows"]:
        logger.warning("Announced cuts: %d rows skipped", page["skipped_rows"])
    return {"ok": True, "cuts": len(page["cuts"]), "skipped_rows": page["skipped_rows"]}


def upcoming_cuts() -> dict:
    """Cuts that have not ended, grouped by day, each day marked live, saved or bundled."""
    now = _now()
    try:
        saved = _load_saved()
    except Exception as error:
        logger.warning("Saved cuts could not be read: %s", type(error).__name__)
        saved = None
    bundled = json.loads(SNAPSHOT.read_text(encoding="utf-8"))
    fresh = saved is not None and now - datetime.fromisoformat(saved["fetched_at"]) <= CURRENT_FOR

    def status_of(day: dict) -> str:
        return "live" if fresh and day["fetched_at"] == saved["fetched_at"] else "saved"

    days = {date: {**day, "status": "bundled"} for date, day in bundled["days"].items()}
    days.update({date: {**day, "status": status_of(day)} for date, day in (saved or {}).get("days", {}).items()})
    upcoming = []
    for date, day in sorted(days.items()):
        cuts = [cut for cut in day["cuts"] if _ends_after(cut, now)]
        if cuts:
            upcoming.append({"date": date, "status": day["status"], "fetched_at": day["fetched_at"],
                             "cuts": sorted(cuts, key=lambda cut: (cut["start"], cut["area"]))})
    return {"source": {"name": SOURCE_NAME, "url": SOURCE_URL, "coverage": COVERAGE},
            "status": "bundled" if saved is None else "live" if fresh else "saved",
            "fetched_at": (saved or bundled)["fetched_at"],
            "skipped_rows": (saved or bundled)["skipped_rows"], "days": upcoming}


router = APIRouter()


@router.get("/api/upcoming-cuts")
def get_upcoming_cuts() -> dict:
    return upcoming_cuts()


if __name__ == "__main__":
    fetched_at = _now()
    record = _merge(None, parse_page(fetch_page(), fetched_at), fetched_at)
    SNAPSHOT.write_text(json.dumps(record, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"Saved {sum(len(day['cuts']) for day in record['days'].values())} cuts to {SNAPSHOT.name}")
