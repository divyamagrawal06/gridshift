---
title: Public ESMI export yielded no rows in a live-location test
author: Dumbly_smart
date: 2026-11-30
branch: main
id: l-32ca8c05
scope: repo
status: active
src: agent
touches:
  - docs/build-summary.md
  - docs/deployment.md
  - docs/research-and-data.md
  - backend/app/datasets.py
---

## Decided
Keep ESMI out of the integrated historical dataset until actual tabular rows can be inspected. The public WatchYourPower form is a possible alternate route to Dataverse, but the tested request did not return rows.

## Tried and ruled out
On 30 Nov 2026, the public download form for the listed Aundh-Pune location and 1–7 Nov 2026 returned an HTML alert saying no data was found. The ESMI Expanse spreadsheet link returned 404. The separate Harvard Dataverse download still required a guestbook response. Documented this in docs/research-and-data.md; no schema or outage values were inferred.

## Watch out
One empty location/date result does not prove all ESMI locations or date ranges are unavailable. WatchYourPower says its displayed data can be downloaded for up to 100 days, while the form JavaScript caps a query at 90 days. If a future export or user-provided file is obtained, inspect its headers, timestamps, missing values, and zero-voltage semantics before enabling ingestion. Relevant files: docs/research-and-data.md, backend/app/datasets.py.
