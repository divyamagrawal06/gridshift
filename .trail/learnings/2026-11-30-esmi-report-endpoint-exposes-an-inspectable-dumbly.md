---
title: ESMI report endpoint exposes an inspectable minute series
author: Dumbly_smart
date: 2026-11-30
branch: main
id: l-7cc6a402
scope: repo
status: active
src: agent
touches:
  - README.md
  - backend/app/datasets.py
  - backend/app/esmi-summary.json
  - backend/app/main.py
  - backend/tests/test_esmi_report.py
  - backend/tests/test_esmi_summary_api.py
  - data/esmi-summary.json
  - docs/build-summary.md
  - docs/deployment.md
  - docs/research-and-data.md
---

## Decided
Use the pinned WatchYourPower report page in `scripts/build_esmi_summary.py` for the inspected Aundh, Pune March 2018 sample. `backend/app/datasets.py::parse_esmi_report_html` validates 44,640 unique, contiguous minute rows; category totals include 27 no-supply minutes and 1,380 no-data minutes.

## Tried and ruled out
The Harvard Dataverse raw/download flow and a public location/date export did not provide inspectable rows in the tested attempts. That limitation does not mean every ESMI route is empty: the public `reports.php` route returns the chart series used by this integration.

## Watch out
The report contains timezone-naive local wall-clock values. The 1,380 no-data minutes have no localized timestamps, so keep them unknown and do not allocate them across hours. This is one historical site report, not live telemetry, a representative sample, or a forecast; it is excluded from scheduler risk.
