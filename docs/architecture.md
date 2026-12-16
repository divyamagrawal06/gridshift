# GridShift architecture

```mermaid
flowchart LR
  H[Household / microbusiness] -->|React + TypeScript PWA| A[Amplify Hosting]
  A -->|IndexedDB + service worker| L[Local workflow and last schedule]
  A -->|HTTPS JSON| G[API Gateway]
  G --> F[Python Lambda · FastAPI + OR-Tools CP-SAT]
  F -->|12-hour result cache| D[(DynamoDB on-demand)]
  F -->|read only historical aggregate| S[(Private S3 bucket)]
  S --> T[TrustBridge-derived summary]
  U[Manual planned / confirmed outage entry] --> A
  E[Historical report CSV import] --> A
  W[EventBridge schedules] -->|hourly; 7 PM call is off by default| F
  F -->|hourly read| N[Tata Power-DDL notice page]
  F -->|evening-before call| V[Sarvam Voice Agents]
```

## Runtime responsibilities

- **Amplify Hosting** builds and serves the static responsive PWA. Its environment variable `VITE_API_BASE_URL` points to the API Gateway stage. Service-worker caching keeps the app shell available; IndexedDB stores the workflow and last schedule on the device.
- **API Gateway** exposes health, historical summary, optimize, reschedule, evaluation and backup-plan endpoints. CORS is open by default for the starter build; set `ALLOWED_ORIGINS` to the exact Amplify domain before inviting real users.
- **Lambda** validates task DAGs and outage inputs, runs CP-SAT on 15-minute slots, applies checkpoint recovery for a supplied in-progress schedule, and simulates four policies against the same event list. The solver has a 3-second search budget per schedule (about 10 seconds of solving in total for an evaluation or a backup plan; a stress test with 100 tasks and 500 cuts took about 14 seconds locally) and the Lambda a 30-second timeout / 1,024 MB memory allocation.
- **DynamoDB** is an optional 12-hour cache for schedule responses only. It stores the request hash and task IDs/timestamps in the result, not task titles or the submitted workflow. TTL removes expired entries asynchronously.
- **S3** holds the small derived historical summary as a private, encrypted object. The Lambda has read-only access to that single object. Uploading the aggregate is a post-deploy step.

- **EventBridge** asks the same Lambda to refresh the announced cuts every hour and, only if switched on, to place the evening-before call at 7 PM IST. `GET /api/upcoming-cuts` serves the saved list and never contacts the utility. See [voice-agent.md](voice-agent.md) for the call.

## Scheduling objective

For each unfinished task, CP-SAT chooses a start slot and whether to schedule it. Optional intervals enforce horizon bounds. DAG edges enforce completion-before-start, and `AddNoOverlap` on each shared resource prevents conflicts. A confirmed outage forbids overlapping starts only for electricity-dependent tasks; planned windows remain advisory. The objective has strict tiers: task completion by priority and work duration, then on-time tasks by priority, then total lateness. Only between schedules equal on all of those does it avoid planned windows, then start electric work early, then prefer hours with fewer historical reports, then start everything early. A missing signal produces no assumed reliable window.

Durations are rounded up to 15-minute slots. Deadline and outage behavior is therefore approximate at that granularity. The formulation is sized for up to 100 tasks and 72 hours, but Lambda limits and solver time still cap practical instances. `FEASIBLE` means the solver found a valid schedule within its budget; it does not mean a globally optimal schedule.

## Trust boundaries and privacy

Task content remains on the device until the user explicitly requests optimization or evaluation. Requests are sent to the API for those operations. The optional cache stores only the schedule result under a SHA-256 request hash and expires in 12 hours. There is no authentication or account model in this MVP. Do not use the shared API for sensitive business or household data until authentication, access control, and deletion are added.

Historical and manually imported records stay local in the browser. The preloaded summary is aggregate-only. No source dataset is treated as a live feed.
