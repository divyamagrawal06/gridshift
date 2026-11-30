#!/usr/bin/env python3
"""Validate TrustBridge Delhi outage CSVs and write an aggregate, not raw rows."""
from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from pathlib import Path

SOURCE_REVISION = "7426fddbd9aaa0973b538f77dbce025fbdf29871"
SOURCES = {
    "BRPL": ("outages_BRPL.csv", "Date", "Outage_Start_Time", "Outage_End_Time", "Duration_minutes"),
    "BYPL": ("outages_BYPL.csv", "Date", "Start_Time", "End_Time", "Duration_minutes"),
    "TPDDL": ("outages_TPDDL.csv", "Date", "From_Time", "To_Time", "Duration_minutes"),
}


def parse_row(discom: str, row: dict[str, str]) -> tuple[datetime, int] | None:
    _, date_col, start_col, end_col, duration_col = SOURCES[discom]
    date_text = row.get(date_col, "").strip()
    start_text = row.get(start_col, "").strip()
    end_text = row.get(end_col, "").strip()
    if not date_text or not start_text or not end_text:
        return None
    try:
        start = datetime.strptime(f"{date_text} {start_text}", "%d-%m-%Y %H:%M")
        end_date = row.get("To_Date", "").strip() or row.get("To_Date\r\r\nTransformer (in 11KV)", "").strip()
        if end_date:
            end = datetime.strptime(f"{end_date} {end_text}", "%d-%m-%Y %H:%M")
        else:
            end = datetime.strptime(f"{date_text} {end_text}", "%d-%m-%Y %H:%M")
            if end < start:
                end += timedelta(days=1)
    except ValueError:
        return None
    duration = max(0, round((end - start).total_seconds() / 60))
    reported_text = row.get(duration_col, "").strip()
    try:
        reported = int(float(reported_text)) if reported_text else None
    except ValueError:
        reported = None
    return start, reported if reported is not None else duration


def build_summary(source_dir: Path) -> dict:
    by_discom: dict[str, dict] = {}
    all_reports = 0
    for discom, (filename, *_cols) in SOURCES.items():
        path = source_dir / filename
        if not path.exists():
            raise FileNotFoundError(f"Missing {path}; download the source CSV before aggregation")
        total = valid = malformed = duration_disagreements = zero_length_rows = 0
        months: Counter[str] = Counter()
        hours: Counter[int] = Counter()
        durations: Counter[str] = Counter()
        with path.open(newline="", encoding="utf-8-sig") as stream:
            for row in csv.DictReader(stream):
                total += 1
                parsed = parse_row(discom, row)
                if parsed is None:
                    malformed += 1
                    continue
                start, duration = parsed
                valid += 1
                months[start.strftime("%Y-%m")] += 1
                hours[start.hour] += 1
                durations[start.strftime("%Y-%m")] += duration
                reported = row.get(SOURCES[discom][4], "").strip()
                if reported:
                    try:
                        delta = abs(int(float(reported)) - duration)
                        if delta > 1:
                            duration_disagreements += 1
                        if int(float(reported)) == 0:
                            zero_length_rows += 1
                    except ValueError:
                        duration_disagreements += 1
        all_reports += total
        by_discom[discom] = {
            "rows": total,
            "valid_rows": valid,
            "malformed_rows": malformed,
            "duration_disagreements_over_1_min": duration_disagreements,
            "zero_length_rows": zero_length_rows,
            "reports_by_month": dict(sorted(months.items())),
            "reports_by_start_hour": {str(hour): hours[hour] for hour in range(24)},
            "reported_minutes_by_month": dict(sorted(durations.items())),
        }
    return {
        "dataset": "TrustBridge Foundation Delhi DISCOM outage reports 2024-25",
        "source_url": f"https://github.com/TrustBridge-Foundation/AnalysingPowerOutage_Delhi_2024-25/tree/{SOURCE_REVISION}",
        "source_revision": SOURCE_REVISION,
        "rows": all_reports,
        "discoms": by_discom,
        "semantics": "Historical utility reports; source definitions and granularity differ by DISCOM. Not current outage status and not a forecast.",
        "aggregation": "Counts and reported-duration totals by source DISCOM, month, and reported start hour. Raw rows are not bundled.",
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source_dir", type=Path, help="Directory containing the three downloaded source CSVs")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    summary = build_summary(args.source_dir)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(f"validated {summary['rows']} rows; wrote {args.output}")


if __name__ == "__main__":
    main()
