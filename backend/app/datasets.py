from __future__ import annotations

import csv
import io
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
    """Apply ESMI's documented zero/missing semantics to a reviewed voltage value."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return "unknown"
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return "unknown"
    return "historical_outage" if numeric == 0 else "historical_voltage_reading"
