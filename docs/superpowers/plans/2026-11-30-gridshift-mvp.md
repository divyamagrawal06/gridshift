# GridShift MVP Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [x]`) syntax for tracking.

**Goal:** Build a local-first, outage-aware household workflow scheduler and AWS-deployable Round 1 submission package.

**Architecture:** React/TypeScript PWA with IndexedDB and offline service worker; Python API and OR-Tools CP-SAT solver; compact TrustBridge historical summaries with provenance; AWS SAM API/Lambda/DynamoDB template and Amplify static hosting.

**Tech Stack:** React, TypeScript, Vite, Python 3.12, FastAPI adapter, OR-Tools, pytest, Vitest, AWS SAM.

**Spec:** `docs/design.md` and `Campus_to_Cloud_Hackathon_sponsored_by_AWS.docx_2_compressed.pdf`.

## Global Constraints

- Deliver a working prototype for Indian users and include idea brief, build summary, code repository instructions, and demo-video outline.
- Never imply historical reports are current outage truth or predictions.
- Unknown conditions remain explicitly unknown; confirmed outages constrain electric tasks.
- Historical replay/simulation must use only information available at each simulated decision point.
- Use AWS Free Tier compatible, usage-bounded services; disclose potential charges beyond allowances.
- Preserve task dependencies, resource conflicts, deadlines, priorities, electricity requirements, and recoverable progress.

## Review Focus

- Invalid/cyclic workflow graphs must return actionable validation errors (`test_workflow_rejects_cycle`).
- Confirmed outages must not overlap electric tasks, while non-electric work remains schedulable (`test_solver_avoids_confirmed_outage_for_electric_task`).
- Dependencies/resources/deadlines and unschedulable tasks must be handled consistently (`test_solver_respects_dependency_and_resource_exclusion`).
- Baselines and optimized policy must be compared with identical scenario evidence and label simulation outputs (`test_evaluation_uses_shared_scenario_and_labels_simulation`).
- Dataset parsing must distinguish missing values from zero/outage and report malformed rows (`test_dataset_validation_does_not_turn_missing_into_outage`).
- Offline storage must survive reload and gracefully handle unavailable API (`frontend IndexedDB persistence and API fallback checks`).

### Task 1: Backend domain and validated workflow input

**Files:** Create `backend/app/models.py`, `backend/app/validation.py`, `backend/tests/test_validation.py`, `backend/pyproject.toml`.

- [x] Write tests for DAG cycle, missing dependency, invalid time, and duplicate task ID.
- [x] Run tests and confirm expected failures.
- [x] Implement typed Pydantic models and validation.
- [x] Run backend validation tests.

### Task 2: CP-SAT schedule and disruption recovery

**Files:** Create `backend/app/scheduler.py`, `backend/app/reschedule.py`, `backend/tests/test_scheduler.py`.

- [x] Write the outage, precedence, resource exclusion, deadline tradeoff, and checkpoint recovery tests.
- [x] Run tests and confirm expected failures.
- [x] Implement 15-minute CP-SAT optional intervals, objective weights, and recovery policy.
- [x] Run scheduler tests.

### Task 3: Historical source import and evaluation

**Files:** Create `backend/app/datasets.py`, `backend/app/evaluation.py`, `backend/tests/test_datasets.py`, `backend/tests/test_evaluation.py`, `scripts/build_historical_summary.py`, `data/trustbridge-summary.json`, `docs/data-provenance.md`.

- [x] Validate the actual source CSV columns, row counts, date/time formats, and duration agreement before generating the aggregate.
- [x] Write tests for missing versus zero voltage, malformed reports, source labels, and shared-scenario baselines.
- [x] Implement parser, compact aggregate generation, explicit simulation evaluator, and provenance details.
- [x] Run dataset and evaluation tests and record actual validation counts.

### Task 4: API and frontend PWA

**Files:** Create `backend/app/main.py`, `frontend/package.json`, Vite/TypeScript config, `frontend/src/*`, `public/*`, frontend tests.

- [x] Write tests for offline persistence, CSV parsing, and API error fallback.
- [x] Implement API endpoints and responsive React views: evidence heatmap, workflow dependency graph, Gantt, outage import/simulation, comparison, and evaluation dashboard.
- [x] Add service worker, manifest, and IndexedDB-backed workflow/schedule cache.
- [x] Run frontend and backend test suites and build.

### Task 5: AWS deployment and submission materials

**Files:** Create `template.yaml`, `frontend/amplify.yml`, `docs/architecture.md`, `docs/idea-brief.md`, `docs/build-summary.md`, `docs/deployment.md`, `docs/demo-script.md`, `README.md`.

- [x] Add SAM API/Lambda/DynamoDB stack with environment, CORS, timeout, and least-privilege policy.
- [x] Document Amplify hosting setup, deployment commands, AWS limits, and costs/credits caveat.
- [x] Add architecture diagram and submission-ready content.
- [x] Run all automated tests, production build, SAM validation if available, and inspect final diff.
