---
title: Version the service-worker cache when hashed assets change
author: Dumbly_smart
date: 2026-11-30
branch: main
id: l-e554c7ff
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
Bump the cache identifier in `frontend/public/sw.js` for each static release so browsers install a new worker, remove the prior app-shell cache, and precache the newly hashed JS and CSS. The lifecycle regression in `frontend/src/sw.test.ts` seeds an old cache and verifies upgrade cleanup plus the current assets.

## Tried and ruled out
Leaving the cache name unchanged keeps the service-worker script byte-identical across builds. A returning browser then continues serving its prior cached `index.html` and hashed bundle even though the host has a newer build. Rebuilding the frontend alone does not trigger an install.

## Watch out
During the first navigation that detects a worker update, the current page can still be controlled by the old worker; reload once more after activation to confirm the new bundle is active. Validate both cache contents and rendered content on an already-used browser profile.
