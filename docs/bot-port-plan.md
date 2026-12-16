# GridShift WhatsApp and Telegram port

## Execution handoff

Use **Luna High** for every implementation step, including code changes, migrations, tests, deployment scripts and staging verification. **SOL is for planning and reasoning only.** Select Luna High in the execution environment before starting. If it is unavailable, pause execution and surface the blocker. The model selection applies to the coding agent. The deployed bots use command routing and the existing deterministic scheduler without an LLM dependency.

Start from the current checkout. Implement the milestones in order. A milestone is complete when its stated checks pass. Keep the existing web app usable through migration so users can access local data and export it.

## Implementation status

The current code includes shared Telegram and WhatsApp command handling, authenticated webhooks, provider media/replies, versioned DynamoDB workspaces, encrypted SQS inbox/outbox queues and dead-letter queues, chart rendering, and a scoped phone-agent linking API. `start` creates an empty private workspace and `demo` loads the sample workflow. The PWA remains available for offline use and workspace export; bots accept JSON exports and CSV reports up to 5 MB. See [bot-port-completion.md](bot-port-completion.md) for the current release acceptance scope and remaining gates.

Validation snapshot (2026-12-16): backend tests pass (76 passed) with real dependencies installed in a temporary Python 3.14 environment, including Pillow; the frontend `npm ci` and production build pass with no reported audit vulnerabilities. Standalone `cfn-lint` reports no findings on `template.yaml`. This does not replace SAM validation/build: SAM CLI installation is blocked by severely throttled package downloads, and the cross-platform Python 3.12 wheel package check is still blocked on the pandas wheel download. Read-only AWS checks confirm STS identity access but deny `cloudformation:ListStacks` and `cloudformation:ValidateTemplate`; provider credential configuration was not present in the environment. No staging deployment or live provider calls were made. Staging on both providers, trusted voice-session integration, SAM lint/build, and Lambda Python 3.12 packaging remain release gates.

## What the repo already provides

- [FastAPI API](../backend/app/main.py) exposes health, data summary, optimization, evaluation and rescheduling. [Validation](../backend/app/validation.py), the [CP-SAT scheduler](../backend/app/scheduler.py), [checkpoint recovery](../backend/app/reschedule.py) and [policy evaluation](../backend/app/evaluation.py) are shared Python code for both channels.
- [React workspace](../frontend/src/App.tsx) owns task entry and search, the dependency graph, the Gantt view, outage entry and simulation, the policy comparison, and the evidence screens. It also computes the historical hourly index and handles CSV imports. Move those calculations into shared Python services and use frontend fixtures to verify parity.
- [Browser storage](../frontend/src/storage.ts) keeps the workflow and last schedule in IndexedDB with a localStorage fallback. The import count has a separate localStorage key. The [service worker](../frontend/public/sw.js) caches the app shell. The [SAM template](../template.yaml) provisions a result cache and historical data storage. Bot workspaces need a separate durable store.
- The current [deployment guide](deployment.md) describes the AWS packaging and account requirements. Use the existing SAM stack as the starting point.

## Design based on current main

Current main now includes the Sarvam phone-agent API in `backend/app/voice.py`. Those routes already use the same Pydantic workflow, validator, CP-SAT scheduler, checkpoint logic and schedule cache as the web app. The bot routes and voice routes should remain transport adapters over that shared scheduling domain. Do not build a second scheduling algorithm for chat.

```mermaid
flowchart LR
  TG[Telegram private chat] --> WH[Authenticated webhook]
  WA[WhatsApp private chat] --> WH
  WH --> IN[SQS inbox]
  IN --> BOT[Bot worker and command flow]
  BOT --> ID[Workspace identity map]
  ID --> DB[(Versioned workspace store)]
  BOT --> CORE[GridShift domain services]
  CORE --> SOLVER[Existing validator and CP-SAT scheduler]
  BOT --> OUT[SQS FIFO outbox]
  OUT --> SEND[Provider delivery worker]
  SEND --> TG
  SEND --> WA
  PHONE[Phone agent] --> VOICE[Existing authenticated voice routes]
  VOICE --> CORE
  PWA[Existing offline PWA] -->|versioned export| BOT
```

Use one internal workspace storage key across linked channels. Map each verified Telegram user or WhatsApp business-scoped identity to that key. The current implementation supports short-lived link codes with approval from the already-linked channel. Keep phone-agent `shop_id` mapped to the same workspace only after an explicit, authenticated account-link step. Current main's `demo-shop` is a shared demonstration identity and must not be used for real user workspaces.

Each inbound provider event is authenticated, normalized and queued. The worker claims the event ID, resolves the workspace, applies one validated domain operation with a version check, and writes a response to the per-user FIFO outbox. The delivery worker retries provider failures independently. Message sends can still have ambiguous outcomes, so user-visible commands must have stable operation IDs and mutations must be idempotent. Do not treat provider delivery as a transaction with DynamoDB.

The chat flow should ask for one missing task or outage field at a time and store a resumable draft. Before saving, read the proposed entry back and ask for confirmation. Support command and plain-text entry as a fallback on both platforms. Short menu actions use Telegram reply keyboards and WhatsApp reply buttons. Long result lists paginate. CSV and JSON documents use provider media APIs with a hard size limit, content-type checks, and the existing historical-data semantics. Historical rows remain historical and never become confirmed outages.

The voice endpoints currently store one `demo-shop` state in the schedule cache table, while bot workspaces use `BotWorkspacesTable`. The release design should migrate voice state to the shared workspace identity before claiming unified accounts. Retain the voice bearer token and provider webhook secrets as separate credentials. Never derive user identity from a spoken shop name.

Use the existing SQS inbox and outbox, DynamoDB workspace store, and `main.py` FastAPI application. Keep bot code in adapters and command flow modules, and move reusable task, outage, import, evaluation and schedule operations into domain functions callable from voice and bots. Preserve the PWA as an offline-capable client and provide explicit export/import for migration. Configure secrets through a managed secret store for production. The current SAM parameters are suitable only for local or staging bootstrap.

Release gates are backend unit tests, provider fixture replay, `sam validate --lint`, `sam build`, staging webhook checks for both providers, account-link authorization checks, attachment limits, queue retry and dead-letter replay, voice and bot workspace isolation, and a documented rollback. Live cutover also requires platform accounts and valid provider credentials.

## Feature parity

| GridShift behavior | WhatsApp and Telegram experience |
| --- | --- |
| Overview and demo | `start` opens an empty personal workspace. `demo` loads the Bakehouse fixture into a separate sandbox with dates relative to the demo start. Show task counts, power needs, checkpoint counts, latest schedule and evidence status. |
| Workflow and dependency graph | `tasks [offset]` lists tasks by stable ID with pagination. `task add <JSON>` and `task update <id> <JSON>` create and edit tasks. `task show <id>` displays predecessors and downstream work. `horizon <ISO datetime> <hours>` changes the timezone-aware planning window. Chat supports guided field-by-field task and outage drafts with a final confirmation, plus structured JSON commands. |
| Schedule and Gantt | `optimize` creates a versioned schedule. `schedule` shows a paginated chronological timeline with reasons for unplaced tasks, planned and confirmed outage windows, checkpoint intervals, and solver status. Offer a downloadable chart rendered from the same placements for visual parity. |
| Planned and confirmed outages | `outage add` previews start, end, timezone, status and scope before saving. A planned window is advisory. A confirmed interruption replans against a compatible prior schedule with checkpoint recovery, or optimizes from the current workflow when no compatible schedule exists. |
| Disruption simulation | `simulate` reproduces the current outage scenario, from +75 to +195 minutes relative to the selected horizon, on a sandbox copy. Show changed placements and recovered progress. Require confirmation to apply anything to a real workspace. |
| Evaluation | `evaluate` compares GridShift, FIFO, earliest-deadline-first and electricity-aware greedy on one scenario. Show completion, lost work, idle time and deadline misses. Preserve the simulation label and the rule that confirmed events are revealed only at their start. |
| Data and reliability | `data` displays TrustBridge's Delhi report coverage and the single historical Aundh ESMI sample with dates, provenance and no-data totals. `import csv` accepts the current report format as an attachment and previews accepted/rejected rows and the relative hour-of-day index. Imported reports stay historical. Current supply remains unknown absent a confirmed local window. |
| Workspace persistence and portability | `import workspace`, `export` and confirmed `delete workspace` cover migration, retrieval and removal. Keep the PWA available for fully offline edits and cached views. Chat interactions require connectivity. |

## Milestones for Luna High

### 1. Extract shared application services

- Keep the existing FastAPI routes and Pydantic contracts. Extract shared operations from the handlers where necessary, preserving API status codes, response shapes, scenario behavior and caching. Both adapters call the same application services.
- Build golden fixtures from the Bakehouse flow and representative report CSVs, including alias columns, midnight rollover, malformed rows, filenames with unsafe characters and India-time hour bucketing. The current UI normalizes bundled counts to a 0–100 index and averages an imported normalized index with existing values. Preserve the chosen import order and persist the resulting index so a restart cannot silently replace it. Keep raw report rows transient.
- Use the original solver and validator for schedules. Accept an empty onboarding workspace as a draft, and require a complete valid workflow before solving. Parse chat times using a confirmed workspace timezone, defaulting the demo to `Asia/Kolkata`. Preserve timezone-aware values at the service boundary and the scheduler's existing hour-bucket semantics.
- **Exit check** — Existing API and engine tests pass. Golden fixtures produce equivalent placements, progress, evidence and evaluation data after normalizing generated IDs and timestamps. For tied solver solutions, compare constraints and objective as well as the expected result fields.

### 2. Implement a platform-independent conversation runner

- Add a package under `backend/app/bots/` for commands, prompts, documents and normalized events. Route both button actions and plain-text commands through the same handlers. Persist each conversation step so a user can recover or cancel an interrupted draft.
- Store workspace data in a dedicated DynamoDB table keyed by internal workspace ID. Store a versioned workflow, owner/channel bindings, preferences, historical import metadata, and a reference to the latest compatible schedule. Keep larger snapshots or attachments in encrypted private object storage if they exceed the item budget. Use version checks to invalidate stale menus and prevent a slow solve from overwriting newer edits.
- Use private chats as the initial scope. Keep channel identities separate by default. To use the same workspace across platforms, generate a short-lived, single-use link code from the source chat and require approval there after the destination redeems it. Scope all reads, button tokens and exports to the verified workspace owner.
- Use a durable webhook inbox, worker and outgoing message records. Deduplicate by provider event/message ID plus bot account, and make the workspace mutation, inbox completion and outbox record atomic. Retain a stable outage ID across retries. Persist confirmed outage, revised progress and schedule as one state change, or leave the outage explicitly pending if the replan fails. Guard against stale schedule versions and out-of-order replies. Retry rate limits and transient failures with backoff and route exhausted jobs to a dead-letter queue. Provider sends can have ambiguous outcomes after timeouts, so avoid promising duplicate-free delivery.
- **Exit check** — A fake transport can exercise every row of the parity matrix. Restart, concurrent mutation, stale buttons, duplicate events and failed solves preserve consistent workspace state. A cross-user token or operation cannot read or mutate another workspace.

### 3. Connect both providers

- **Telegram** — Use Bot API commands, inline keyboards, and document upload/download. Verify the `X-Telegram-Bot-Api-Secret-Token` header, deduplicate `update_id`, acknowledge callback queries promptly, and keep callback payloads as short opaque tokens within the 64-byte limit. Keep plain-text commands available. [Telegram Bot API](https://core.telegram.org/bots/api)
- **WhatsApp** — Use the official Cloud API. Implement the GET subscription challenge and verify `X-Hub-Signature-256` on the raw POST body before parsing it. Normalize message IDs independently of delivery statuses. Support Meta's business-scoped user identifier when present and handle older phone-number-based payloads without merging identities by display name or username. Render short actions as reply buttons and longer menus as paginated lists with numbered text equivalents. [WhatsApp webhook setup](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/create-webhook-endpoint), [webhook events and identifiers](https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/overview)
- **WhatsApp delivery** — Render free-form results and menus within the 24-hour service window. If a queued result finishes after the window, keep it retrievable on the next inbound message. Any later proactive message requires the applicable approved template and opt-in. [WhatsApp service messages](https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/send-messages)
- Limit attachment size and parse validated CSV or JSON in the worker. Fetch media only through provider-controlled endpoints, escape user content in formatted replies, and keep tokens, raw webhook bodies and workspace contents out of logs.
- **Exit check** — Replay realistic provider fixtures for the same workflow, including invalid signature, batched WhatsApp payloads, repeated messages, old callbacks, private chat restrictions, media errors and rate limits. The saved business state is equivalent for both providers.

### 4. Migrate existing workspaces and release

- Add an explicit export in the PWA using `loadWorkspace()` and the saved import count. Emit a versioned JSON file with workflow, last schedule and import metadata. Prompt the user to upload it in a private bot chat. Validate the payload and preview counts before writing. Recompute incompatible schedules from the imported workflow. Keep the original local copy available. Explain that bot use stores task data server-side and routes messages through the selected provider.
- Extend `template.yaml` with provider webhook routes, a durable work queue and dead-letter queue, a worker, workspace storage and scoped secret access. Preserve the existing AWS S3 summaries and schedule cache. Document local mock runs and staging setup, including the Telegram bot token and webhook secret, Meta app secret and verify token, Cloud API access token, business phone ID and pinned Graph API version. Use separate provider identities and secrets for staging and production.
- Deploy to staging using approved credentials. Verify both real chats from creation through optimization, planned and confirmed outages, checkpoint recovery, simulation, evaluation, evidence, CSV import, browser migration and deletion. Run the same scenario from each channel and compare outcomes. Verify dead-letter replay and rollback. Track pending jobs, duplicate events, delivery failures and solve latency without logging user content.
- Cut over after both channels pass. Rollback restores prior application configuration and keeps persisted workspaces and in-flight jobs available. Document any account access needed for live verification and record what was actually exercised.

## Verification commands

```bash
(cd backend && python -m pytest -q)
(cd frontend && npm ci && npm test && npm run build)
sam validate --lint --template-file template.yaml
sam build --template-file template.yaml
```

Add bot-specific tests under `backend/tests/` as the milestones land. Local tests use fake provider clients and run without platform credentials. The end-to-end staging checks require Telegram, Meta and deployment access.
