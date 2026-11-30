from __future__ import annotations

import csv
import html
import io
import json
import math
import re
from datetime import datetime, timedelta


TRUSTBRIDGE_COLUMNS = {
    "BRPL": ("Date", "Outage_Start_Time", "Outage_End_Time", "Duration_minutes"),
    "BYPL": ("Date", "Start_Time", "End_Time", "Duration_minutes"),
    "TPDDL": ("Date", "From_Time", "To_Time", "Duration_minutes"),
}


def parse_trustbridge_csv(content: str, discom: str) -> dict:
    """Parse actual TrustBridge report rows, preserving their historical-report status."""
    if discom not in TRUSTBRIDGE_COLUMNS:
        raise ValueError("DISCOM must be BRPL, BYPL, or TPDDL")
    reader = csv.DictReader(io.StringIO(content.lstrip("\ufeff")))
    date_col, start_col, end_col, duration_col = TRUSTBRIDGE_COLUMNS[discom]
    required = {date_col, start_col, end_col, duration_col}
    if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
        raise ValueError(f"CSV missing required columns: {', '.join(sorted(required))}")
    windows = []
    malformed = 0
    for row in reader:
        try:
            date_text = row[date_col].strip()
            start = datetime.strptime(f"{date_text} {row[start_col].strip()}", "%d-%m-%Y %H:%M")
            end = datetime.strptime(f"{date_text} {row[end_col].strip()}", "%d-%m-%Y %H:%M")
            if end < start:
                end += timedelta(days=1)
            reported_duration = int(float(row[duration_col]))
            if end <= start or reported_duration < 0:
                raise ValueError("non-positive interval")
            windows.append({"start": start.isoformat(), "end": end.isoformat(), "duration_minutes": reported_duration,
                            "status": "historical", "source": f"TrustBridge Foundation / {discom}",
                            "reason": row.get("Reason_for_Outage") or row.get("Main_Reason") or row.get("Reason") or None,
                            "scope": row.get("Grid_Name") or row.get("Division") or row.get("Zone") or "Delhi"})
        except (KeyError, ValueError, TypeError):
            malformed += 1
    return {"source": f"TrustBridge Foundation / {discom}", "records": windows,
            "rows_seen": len(windows) + malformed, "valid_rows": len(windows), "malformed_rows": malformed,
            "classification": "Historical utility reports; not confirmed current outages or forecasts."}


def classify_esmi_voltage(value: str | float | int | None) -> str:
    """Classify an ESMI voltage using its no-supply threshold; missing stays unknown."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return "unknown"
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return "unknown"
    if not math.isfinite(numeric) or numeric < 0:
        return "unknown"
    return "historical_outage" if numeric <= 130 else "historical_voltage_reading"


def _report_array(report_html: str, variable: str) -> list[dict]:
    match = re.search(rf"\bvar\s+{re.escape(variable)}\s*=\s*", report_html)
    if not match:
        raise ValueError(f"ESMI report is missing {variable}")
    start = report_html.find("[", match.end())
    if start < 0:
        raise ValueError(f"ESMI report has no array for {variable}")
    try:
        value, _end = json.JSONDecoder().raw_decode(report_html[start:])
    except json.JSONDecodeError as error:
        raise ValueError(f"ESMI report has invalid JSON in {variable}") from error
    if not isinstance(value, list) or any(not isinstance(item, dict) for item in value):
        raise ValueError(f"ESMI report {variable} must be an array of records")
    return value


def parse_esmi_report_html(
    report_html: str,
    *,
    expected_start: datetime,
    expected_end: datetime,
    expected_location: str,
    expected_district: str,
    expected_state: str,
    source_url: str,
) -> dict:
    """Validate a public WatchYourPower report and summarize observed no-supply minutes.

    The site provides a minute-axis series and a separate quality summary. The latter is
    authoritative for unknown-minute totals because the series may still contain numeric
    chart values during source-classified no-data periods.
    """
    if expected_start.tzinfo is not None or expected_end.tzinfo is not None:
        raise ValueError("ESMI report timestamps are local wall-clock values without an offset")
    if expected_start.second or expected_start.microsecond or expected_end.second or expected_end.microsecond:
        raise ValueError("ESMI report boundaries must align to whole minutes")
    if expected_end < expected_start:
        raise ValueError("ESMI report end must not precede its start")

    title_match = re.search(r"<title>\s*(.*?)\s*</title>", report_html, re.IGNORECASE | re.DOTALL)
    if not title_match:
        raise ValueError("ESMI report is missing its title")
    title = html.unescape(title_match.group(1)).strip()
    metadata = re.search(
        r"Prayas-ESMI Reports\s*-\s*(?P<location>.*?),\s*(?P<district>.*?),\s*(?P<state>.+?)\s+for\s+"
        r"(?P<start>\d{2}/\d{2}/\d{4})\s+to\s+(?P<end>\d{2}/\d{2}/\d{4})\.?$",
        title,
        re.IGNORECASE,
    )
    if not metadata:
        raise ValueError("ESMI report title does not match the expected location/date format")
    expected_title = (expected_location, expected_district, expected_state)
    actual_title = tuple(metadata.group(key).strip() for key in ("location", "district", "state"))
    if actual_title != expected_title:
        raise ValueError(f"ESMI report identity mismatch: expected {expected_title}, got {actual_title}")
    expected_dates = (expected_start.strftime("%d/%m/%Y"), expected_end.strftime("%d/%m/%Y"))
    actual_dates = (metadata.group("start"), metadata.group("end"))
    if actual_dates != expected_dates:
        raise ValueError(f"ESMI report date mismatch: expected {expected_dates}, got {actual_dates}")

    expected_minutes = int((expected_end - expected_start).total_seconds() // 60) + 1
    categories: dict[str, int] = {}
    for row in _report_array(report_html, "chartData"):
        name = str(row.get("param", ""))
        if name in categories:
            raise ValueError(f"ESMI report repeats quality category {name}")
        try:
            count = int(row["value"])
            category_total = int(row["total_minutes"])
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError("ESMI report has invalid quality counts") from error
        if count < 0 or category_total != expected_minutes:
            raise ValueError("ESMI quality counts do not match the selected report period")
        categories[name] = count
    required_categories = {"normal", "low", "high", "no_supply", "no_data"}
    if set(categories) != required_categories:
        raise ValueError("ESMI report quality categories are incomplete or unexpected")
    if sum(categories.values()) != expected_minutes:
        raise ValueError("ESMI report quality category totals do not match the selected period")

    points = _report_array(report_html, "linechartData")
    if len(points) != expected_minutes:
        raise ValueError("ESMI report minute-series row count does not match the selected period")
    parsed_points: list[tuple[datetime, float | None]] = []
    for row in points:
        try:
            timestamp = datetime.strptime(str(row["date"]), "%a %b %d %Y %H:%M:%S")
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError("ESMI report contains an invalid local timestamp") from error
        raw_voltage = row.get("voltage")
        if raw_voltage is None or (isinstance(raw_voltage, str) and not raw_voltage.strip()):
            voltage = None
        else:
            try:
                voltage = float(raw_voltage)
            except (TypeError, ValueError) as error:
                raise ValueError("ESMI report contains a non-numeric voltage value") from error
            if not math.isfinite(voltage) or voltage < 0:
                raise ValueError("ESMI report contains an invalid voltage value")
        parsed_points.append((timestamp, voltage))

    if parsed_points[0][0] != expected_start or parsed_points[-1][0] != expected_end:
        raise ValueError("ESMI report minute-series boundaries do not match the selected period")
    if any(right[0] - left[0] != timedelta(minutes=1) for left, right in zip(parsed_points, parsed_points[1:])):
        raise ValueError("ESMI report minute-series has missing, duplicate, or unordered timestamps")

    no_supply_points = [(timestamp, voltage) for timestamp, voltage in parsed_points if voltage is not None and voltage <= 130]
    if len(no_supply_points) != categories["no_supply"]:
        raise ValueError(
            "ESMI no-supply count does not match voltage values at or below 130 V in the minute series"
        )

    events: list[dict] = []
    event_start: datetime | None = None
    previous: datetime | None = None
    for timestamp, voltage in parsed_points:
        if voltage is not None and voltage <= 130:
            if event_start is None or (previous is not None and timestamp != previous + timedelta(minutes=1)):
                if event_start is not None and previous is not None:
                    end = previous + timedelta(minutes=1)
                    events.append({"start_local": event_start.isoformat(), "end_local": end.isoformat(),
                                   "duration_minutes": int((end - event_start).total_seconds() // 60)})
                event_start = timestamp
            previous = timestamp
        elif event_start is not None and previous is not None:
            end = previous + timedelta(minutes=1)
            events.append({"start_local": event_start.isoformat(), "end_local": end.isoformat(),
                           "duration_minutes": int((end - event_start).total_seconds() // 60)})
            event_start = previous = None
    if event_start is not None and previous is not None:
        end = previous + timedelta(minutes=1)
        events.append({"start_local": event_start.isoformat(), "end_local": end.isoformat(),
                       "duration_minutes": int((end - event_start).total_seconds() // 60)})

    by_hour = {str(hour): 0 for hour in range(24)}
    for timestamp, _voltage in no_supply_points:
        by_hour[str(timestamp.hour)] += 1
    unknown_minutes = categories["no_data"]
    return {
        "dataset": "ESMI observed supply-quality report",
        "source_organization": "Prayas Energy Group / Electricity Supply Monitoring Initiative",
        "source_url": source_url,
        "location": expected_location,
        "district": expected_district,
        "state": expected_state,
        "period_start_local": expected_start.isoformat(),
        "period_end_local": expected_end.isoformat(),
        "timezone_note": "Source timestamps are timezone-naive local wall-clock values; no UTC offset is supplied or inferred.",
        "total_minutes": expected_minutes,
        "category_minutes": categories,
        "observed_minutes": expected_minutes - unknown_minutes,
        "unknown_minutes": unknown_minutes,
        "no_supply_minutes": categories["no_supply"],
        "no_supply_event_count": len(events),
        "no_supply_events": events,
        "no_supply_minutes_by_hour_local": by_hour,
        "minute_series_rows": len(points),
        "validation": {
            "category_totals_match_period": True,
            "minute_series_contiguous": True,
            "no_supply_count_matches_series": True,
            "unknown_periods_are_not_time_localized": True,
        },
        "semantics": (
            "Historical, single-location measurements only. ESMI classifies voltage at or below 130 V as no supply. "
            "The source-reported no-data total remains unknown and is not allocated to hours. This report is not a live signal or forecast."
        ),
    }
