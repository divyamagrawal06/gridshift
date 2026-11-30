#!/usr/bin/env python3
"""Fetch and validate one public ESMI report, then write small derived summaries."""
from __future__ import annotations

import argparse
from datetime import datetime
from email.utils import parsedate_to_datetime
import json
from pathlib import Path
import sys
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.datasets import parse_esmi_report_html  # noqa: E402


REPORT_PARAMS = {
    "category_id": "3",
    "state": "Maharashtra",
    "district": "Pune",
    "location_id": "130",
    "from_date": "01/03/2018",
    "to_date": "31/03/2018",
}
REPORT_URL = f"https://watchyourpower.org/reports.php?{urlencode(REPORT_PARAMS)}"
EXPECTED_START = datetime(2018, 3, 1, 0, 0)
EXPECTED_END = datetime(2018, 3, 31, 23, 59)
SOURCE_HTML = ROOT / "data/source-download/esmi-aun-pune-2018-03.html"
OUTPUTS = (
    ROOT / "data/esmi-summary.json",
    ROOT / "backend/app/esmi-summary.json",
    ROOT / "frontend/public/data/esmi-summary.json",
)


def fetch_report() -> tuple[str, str]:
    request = Request(REPORT_URL, headers={"User-Agent": "GridShiftNonCommercialResearch/1.0"})
    with urlopen(request, timeout=30) as response:
        body = response.read().decode("utf-8")
        received = response.headers.get("Date")
    if response.status != 200:
        raise RuntimeError(f"ESMI report returned HTTP {response.status}")
    if "No data found for selected date range" in body:
        raise RuntimeError("ESMI report page returned no data for the pinned location and period")
    try:
        retrieved_at = parsedate_to_datetime(received).astimezone(ZoneInfo("Asia/Kolkata")).isoformat(timespec="seconds") if received else None
    except (TypeError, ValueError, OverflowError):
        retrieved_at = None
    return body, retrieved_at or datetime.now(ZoneInfo("Asia/Kolkata")).isoformat(timespec="seconds")


def build_summary(report_html: str, retrieved_at: str | None = None) -> dict:
    summary = parse_esmi_report_html(
        report_html,
        expected_start=EXPECTED_START,
        expected_end=EXPECTED_END,
        expected_location="Aundh- Pune",
        expected_district="Pune",
        expected_state="Maharashtra",
        source_url=REPORT_URL,
    )
    summary["retrieved_at"] = retrieved_at
    return summary


def write_outputs(summary: dict, output: Path | None = None) -> None:
    outputs = list(OUTPUTS)
    if output is not None:
        outputs[0] = output
    encoded = json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    for path in outputs:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(encoded, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-html", type=Path, help="Parse a previously downloaded ESMI report instead of fetching it")
    parser.add_argument("--retrieved-at", help="ISO timestamp for a previously downloaded report")
    parser.add_argument("--output", type=Path, help="Additional primary output path (default: data/esmi-summary.json)")
    args = parser.parse_args()

    if args.source_html:
        report_html = args.source_html.read_text(encoding="utf-8")
        retrieved_at = args.retrieved_at
    else:
        report_html, retrieved_at = fetch_report()
        SOURCE_HTML.parent.mkdir(parents=True, exist_ok=True)
        SOURCE_HTML.write_text(report_html, encoding="utf-8")

    summary = build_summary(report_html, retrieved_at)
    write_outputs(summary, args.output)
    primary_output = args.output or OUTPUTS[0]
    print(
        f"validated {summary['minute_series_rows']:,} ESMI minute rows; "
        f"{summary['no_supply_minutes']} no-supply minutes, "
        f"{summary['unknown_minutes']} unknown minutes; wrote {primary_output}"
    )


if __name__ == "__main__":
    main()
