---
title: ESMI Dataverse guestbook gate blocks schema inspection
author: Dumbly_smart
date: 2026-11-30
id: l-2bb0e2df
scope: repo
status: active
src: agent
---

## Decided
Keep ESMI out of GridShift's integrated outage dataset until the actual tabular files can be inspected. `backend/app/datasets.py` contains only the documented zero/missing voltage semantics; `docs/research-and-data.md` records why no ESMI schema adapter is enabled. Source-page semantics are not enough to infer file columns, units, or time-zone encoding.

## Tried and ruled out
The public WatchYourPower page and Dataverse metadata were readable, but downloading the ESMI location-information file returned a guestbook-required error. Do not submit guessed identity/guestbook fields or build a parser around assumed column names. TrustBridge's three Delhi CSVs were downloadable and their real headers and rows were validated, so those are the only bundled historical aggregates.

## Watch out
ESMI's documented series is historical (Nov 2014–Dec 2018), locations can have gaps, zero voltage means an outage, and missing readings mean unavailable data. If access is granted later, inspect the original files and validate location metadata, timestamps/time zone, voltage units, zero values and missingness before enabling ESMI import; keep it separate from live outage status.
