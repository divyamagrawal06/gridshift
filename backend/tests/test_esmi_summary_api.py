from app.main import _historical_summary


def test_data_summary_combines_trustbridge_and_validated_esmi_sample(monkeypatch):
    monkeypatch.delenv("DATA_BUCKET", raising=False)
    monkeypatch.delenv("DATA_OBJECT_KEY", raising=False)
    monkeypatch.delenv("ESMI_DATA_OBJECT_KEY", raising=False)

    summary = _historical_summary()

    assert summary["rows"] == 32697
    assert summary["esmi_sample"]["location"] == "Aundh- Pune"
    assert summary["esmi_sample"]["no_supply_minutes"] == 27
    assert summary["esmi_sample"]["unknown_minutes"] == 1380
