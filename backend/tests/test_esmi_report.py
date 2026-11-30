import json
from datetime import datetime

import pytest

from app.datasets import classify_esmi_voltage, parse_esmi_report_html


def report_html(*, no_supply: int = 2) -> str:
    categories = [
        {"param": "normal", "value": 3 - no_supply, "total_minutes": 4},
        {"param": "low", "value": 0, "total_minutes": 4},
        {"param": "high", "value": 0, "total_minutes": 4},
        {"param": "no_supply", "value": no_supply, "total_minutes": 4},
        {"param": "no_data", "value": 1, "total_minutes": 4},
    ]
    points = [
        {"date": "Thu Mar 01 2018 00:00:00", "voltage": "240"},
        {"date": "Thu Mar 01 2018 00:01:00", "voltage": "0"},
        {"date": "Thu Mar 01 2018 00:02:00", "voltage": "0"},
        # The report also has numeric chart values at minutes its summary classifies as no-data.
        {"date": "Thu Mar 01 2018 00:03:00", "voltage": "220"},
    ]
    return (
        "<html><title>Prayas-ESMI Reports - Aundh- Pune, Pune, Maharashtra "
        "for 01/03/2018 to 01/03/2018.</title><script>"
        f"var chartData = {json.dumps(categories)};"
        f"var linechartData = {json.dumps(points)};"
        "</script></html>"
    )


def test_esmi_report_parser_preserves_unknown_and_extracts_no_supply_window():
    report = parse_esmi_report_html(
        report_html(),
        expected_start=datetime(2018, 3, 1, 0, 0),
        expected_end=datetime(2018, 3, 1, 0, 3),
        expected_location="Aundh- Pune",
        expected_district="Pune",
        expected_state="Maharashtra",
        source_url="https://watchyourpower.org/reports.php?sample=1",
    )

    assert report["minute_series_rows"] == 4
    assert report["observed_minutes"] == 3
    assert report["unknown_minutes"] == 1
    assert report["no_supply_minutes"] == 2
    assert report["no_supply_minutes_by_hour_local"]["0"] == 2
    assert report["no_supply_events"] == [
        {
            "start_local": "2018-03-01T00:01:00",
            "end_local": "2018-03-01T00:03:00",
            "duration_minutes": 2,
        }
    ]
    assert "timezone-naive" in report["timezone_note"]


def test_esmi_report_parser_rejects_mismatched_outage_aggregate():
    with pytest.raises(ValueError, match="no-supply count does not match"):
        parse_esmi_report_html(
            report_html(no_supply=1),
            expected_start=datetime(2018, 3, 1, 0, 0),
            expected_end=datetime(2018, 3, 1, 0, 3),
            expected_location="Aundh- Pune",
            expected_district="Pune",
            expected_state="Maharashtra",
            source_url="https://watchyourpower.org/reports.php?sample=1",
        )


def test_esmi_no_supply_uses_published_130_volt_threshold_and_missing_stays_unknown():
    assert classify_esmi_voltage(0) == "historical_outage"
    assert classify_esmi_voltage(130) == "historical_outage"
    assert classify_esmi_voltage(131) == "historical_voltage_reading"
    assert classify_esmi_voltage(230) == "historical_voltage_reading"
    assert classify_esmi_voltage("") == "unknown"
    assert classify_esmi_voltage(None) == "unknown"
