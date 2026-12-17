# GridShift architecture

![How GridShift runs on AWS: the web app, phone agent and chat apps reach one Lambda through API Gateway, with DynamoDB, S3, SQS and EventBridge around it](architecture.png)

It is also a page on the site, at `/architecture`, drawn from [this SVG](../frontend/src/assets/architecture.svg). It shows the stack in `template.yaml`; optional parts need their settings before they do anything. Follow a number:

1. **Web app.** Amplify serves the React app. It calls `/api/*`, and the Lambda solves the plan. `/api/optimize` returns a saved plan from DynamoDB when the same request was solved in the last 12 hours.
2. **Phone call.** The voice agent calls `/api/voice/*`. The Lambda loads the shop's day from DynamoDB, replans and saves it. The Live call page reads the same saved day.
3. **Chat.** The webhook checks the sender's secret or signature and puts the message on the SQS inbox. The worker runs the command, saves the workspace and reply in DynamoDB, and puts the reply on the SQS outbox for the delivery Lambda.
4. **Cut notices.** EventBridge starts the Lambda every hour. It reads the Tata Power-DDL page and saves the list in DynamoDB.
5. **Evening call.** At 7 PM IST, if switched on, EventBridge starts the Lambda. It finds tomorrow's cut, plans the day, and asks Sarvam to phone the shop.

The same flows as a text diagram:

```mermaid
flowchart LR
  H[Household / microbusiness] -->|React + TypeScript PWA| A[Amplify Hosting]
  A -->|IndexedDB + service worker| L[Local workflow and last schedule]
  A -->|HTTPS JSON| G[API Gateway]
  P[Phone call · Sarvam Voice Agents] -->|bearer-token tool calls| G
  C[Telegram / WhatsApp] -->|webhooks| G
  G --> F[Python Lambda · FastAPI + OR-Tools CP-SAT]
  F -->|schedule cache, voice day state, saved cuts, call lock| D[(DynamoDB · schedule cache table)]
  F -->|read only historical aggregate| S[(Private S3 bucket)]
  S --> T[TrustBridge and ESMI summaries]
  F -->|linked workspaces| B[(DynamoDB · bot workspaces)]
  F -->|enqueue update| Q1[[SQS inbox · FIFO]]
  Q1 --> W[Bot worker Lambda]
  W --> B
  W -->|reply| Q2[[SQS outbox · FIFO]]
  Q2 --> X[Bot delivery Lambda]
  X --> C
  R[Secrets Manager and Parameter Store] -.->|credentials, call settings| F
  U[Manual planned / confirmed outage entry] --> A
  E[Historical report CSV import] --> A
  W2[EventBridge schedules] -->|hourly; 7 PM call is off by default| F
  F -->|hourly read| N[Tata Power-DDL notice page]
  F -->|evening-before call| V[Sarvam Voice Agents]
```

## Entry points

| Entry point | Reaches the backend through | Notes |
|---|---|---|
| Web app (React PWA) | `/api/*` | Home page, planner at `/app`, and the Live call page at `/app/live`. |
| Phone voice agent | `/api/voice/*` | Bearer-token tools that keep the day's jobs, replan on a cut and plan a generator run. Every reply carries a `say` string for the agent to speak. |
| Linked phone session | `/api/voice/link/exchange`, `/api/voice/linked/*` | A signed session assertion links a call to a chat workspace. |
| Telegram and WhatsApp | `/webhooks/telegram`, `/webhooks/whatsapp` | The webhook only verifies and enqueues. The worker does the work. |
| EventBridge | The same Lambda, with `{"gridshift_task": ...}` | `refresh-notices` every hour, `call-ahead` at 7 PM IST when switched on. |

## Runtime responsibilities

- **Amplify Hosting** builds and serves the static responsive PWA. Its environment variable `VITE_API_BASE_URL` points to the API Gateway stage. Service-worker caching keeps the app shell available; IndexedDB stores the workflow and last schedule on the device.
- **API Gateway** exposes health, historical summary, optimize, reschedule, evaluation and backup-plan endpoints, plus the voice tools, upcoming cuts, the live demo plan and the two chat webhooks. CORS is open by default for the starter build; set `ALLOWED_ORIGINS` to the exact Amplify domain before inviting real users.
- **Lambda (`GridShiftFunction`)** is one FastAPI app behind Mangum. It validates task DAGs and outage inputs, runs CP-SAT on 15-minute slots, applies checkpoint recovery for a supplied in-progress schedule, and simulates four policies against the same event list. The solver has a 3-second search budget per schedule (about 10 seconds of solving in total for an evaluation or a backup plan; a stress test with 100 tasks and 500 cuts took about 14 seconds locally) and the Lambda a 30-second timeout / 1,024 MB memory allocation. Automatic retries are off, because a repeated run could place a second phone call.
- **Voice tools** (`voice.py`) keep one shop's jobs and plan, and replan when the caller reports a cut. The agent only handles speech and language, so every plan, time and deadline comes from the solver. They also plan a generator run and can link a call to a bot workspace.
- **Live page** (`live.py`) serves one read-only view of the shared demo shop at `GET /api/live-plan`. `POST /api/demo/reset` restores the demo day and is off unless a `DemoPin` of at least 8 characters is set.
- **Announced cuts** (`notices.py`) reads Tata Power-DDL's public notice page once an hour, reduces it to validated rows and saves the list. `GET /api/upcoming-cuts` only reads the saved list and never contacts the utility. If nothing is saved, it falls back to the bundled `cuts-snapshot.json`.
- **Evening-before call** (`calls.py`) finds tomorrow's cut for the configured area, plans the day around it, and asks Sarvam Voice Agents to place one call to the single number stored in Parameter Store. A DynamoDB conditional write allows at most one call every two minutes, so two requests at once cannot both call. The EventBridge rule is `DISABLED` unless `EveningCallSchedule` is set to `ENABLED`.
- **Bot worker and delivery** are two more Lambdas. The worker reads the FIFO inbox queue, claims each provider event ID so repeats are ignored, runs the shared scheduling commands, and queues the reply. The delivery Lambda sends replies from the FIFO outbox queue to Telegram or WhatsApp, one at a time to keep each chat in order. Each queue has a dead-letter queue (five receives). The previous standard inbox queue stays attached to the worker until its backlog is drained.
- **DynamoDB** has two on-demand tables with TTL and encryption. The schedule cache table keeps schedule responses for 12 hours, keyed by a SHA-256 request hash (task IDs and timestamps, not titles or the submitted workflow). The same table also holds the voice shop's day (48 hours), the saved announced cuts, and the call lock. The bot workspaces table holds linked chat workspaces and processed event IDs.
- **S3** holds the small derived historical summaries as private, encrypted objects. The Lambda has read-only access to those two objects. Uploading the aggregates is a post-deploy step.
- **Secrets Manager and Parameter Store** hold the bot, voice and Sarvam credentials. The stack takes Secrets Manager identifiers for the bot and voice ones, not their values. The exception is the demo reset PIN, a `NoEcho` stack parameter that becomes a Lambda environment variable. Secret values are fetched at runtime and cached for up to five minutes per Lambda environment. Call settings (including the Sarvam key and the number to call) come from Parameter Store under `/gridshift/calls`.

## Scheduling objective

For each unfinished task, CP-SAT chooses a start slot and whether to schedule it. Optional intervals enforce horizon bounds. DAG edges enforce completion-before-start, and `AddNoOverlap` on each shared resource prevents conflicts. A confirmed outage forbids overlapping starts only for electricity-dependent tasks; planned windows remain advisory. The objective has strict tiers: task completion by priority and work duration, then on-time tasks by priority, then total lateness. Only between schedules equal on all of those does it avoid planned windows, then start electric work early, then prefer hours with fewer historical reports, then start everything early. A missing signal produces no assumed reliable window.

Durations are rounded up to 15-minute slots. Deadline and outage behavior is therefore approximate at that granularity. The formulation is sized for up to 100 tasks and 72 hours, but Lambda limits and solver time still cap practical instances. `FEASIBLE` means the solver found a valid schedule within its budget; it does not mean a globally optimal schedule.

## Trust boundaries and privacy

Task content remains on the device until the user explicitly requests optimization or evaluation. Requests are sent to the API for those operations. The optional cache stores only the schedule result under a SHA-256 request hash and expires in 12 hours. The web API has no authentication or account model in this MVP. The phone tools need a bearer token, and the chat bots keep each user's tasks in a workspace in DynamoDB until they send `/delete workspace`. The phone demo shares a single shop for every caller. Do not use the shared API for sensitive business or household data until authentication, access control, and deletion are added.

Historical and manually imported records stay local in the browser. The preloaded summary is aggregate-only. No source dataset is treated as a live feed.
