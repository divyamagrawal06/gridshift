from app.datasets import classify_esmi_voltage, parse_trustbridge_csv


def test_dataset_validation_does_not_turn_missing_into_outage():
    assert classify_esmi_voltage(0) == "historical_outage"
    assert classify_esmi_voltage(230) == "historical_voltage_reading"
    assert classify_esmi_voltage("") == "unknown"
    assert classify_esmi_voltage(None) == "unknown"


def test_trustbridge_import_keeps_historical_source_label():
    content = "Date,Grid_Name,Feeder_Name,Outage_Start_Time,Outage_End_Time,Duration_minutes,Reason_for_Outage,Affected_Area,Action_Taken\n01-05-2024,ITPO,feeder,07:19,07:20,1,NA,Delhi,NA\n"
    result = parse_trustbridge_csv(content, "BRPL")
    assert result["rows_seen"] == result["valid_rows"] == 1
    assert result["malformed_rows"] == 0
    assert result["records"][0]["status"] == "historical"
    assert result["records"][0]["source"] == "TrustBridge Foundation / BRPL"


def test_trustbridge_import_rejects_unknown_schema():
    try:
        parse_trustbridge_csv("date,time\n", "BRPL")
    except ValueError as error:
        assert "missing required columns" in str(error)
    else:
        raise AssertionError("expected schema validation error")
