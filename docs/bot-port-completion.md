# GridShift bot completion

Baseline: `e4e5690`. SOL owns this design. Luna High owns implementation and verification. Use the existing scheduler, checkpoint recovery and evaluation code for both providers. Preserve the offline PWA.

## 1. Make commands safe to retry

Normalize each authenticated webhook message into a typed event with provider, bot account, sender, event ID and receipt timestamp. Keep attachments separate from user text. Serialize work per provider and sender and use DynamoDB version checks for edits across linked channels. On a conflict, reload state and retry the operation against the current version. Keep confirmation drafts tied to the initiating chat and the version they previewed.

Make command processing produce a reply and a set of proposed DynamoDB writes. Commit workspace changes, identity or link updates, an event receipt and a durable reply together using TransactWriteItems. Require a unique event receipt and expected versions or ownership checks for affected records. On an ambiguous result, reread the receipt. A duplicate may resume delivery but must never rerun the business operation. Use opaque workspace IDs for new workspaces and preserve existing channel identity mappings during migration. Approve links in a transaction that checks the source owner and verifies the destination has no workspace. Ensure unlink and deletion revoke old approvals and aliases.

Dispatch committed replies independently. Retain a retry or recovery path for a crash between recording and queuing a reply, with a stable reply ID. For FIFO batch failures, do not acknowledge later replies of the same group ahead of a failed reply. Document that an ambiguous provider response can still cause duplicate deliveries. Bound stored payloads and outgoing text to platform limits. Keep logs free of chat data and secrets.

## 2. Finish chat feature parity

- Add `schedule chart` and `tasks graph` with downloadable images rendered from the saved workspace and placements. Include outage windows and checkpoint markers in the timeline, and explicit unplaced task reasons in the text summary. Paginate large charts, dependency lists and outage lists.
- Add task search, workspace overview, full evaluation metrics and historical source details. Keep confirmed, planned and historical evidence distinct. Keep simulations isolated from saved work and report recovered progress.
- Make CSV imports preview accepted and rejected rows and the historical hourly index. Cover column aliases, midnight rollover and the PWA's India-time buckets and index rounding. Persist the normalized index and count on confirmation. Keep historical reports separate from confirmed outages. Preview JSON imports before replacing work, support empty exports and recompute schedules when compatibility cannot be established.
- Fix commands on empty workspaces and prevent demo from replacing personal data. Use explicit menu actions during guided entry and provide a cancel route. Use provider-supported media types, extensions and message lengths. Keep malformed or oversized attachments from entering a retry loop.
- Record the most recent inbound WhatsApp timestamp per scoped identity. Hold replies that cannot be sent in the service window, and make them retrievable from the same chat with `pending` after the user returns. Keep pending replies private and expire them. No proactive template is needed for this flow.

## 3. Link the phone agent through explicit authorization

Keep the existing demo route isolated. Use a short-lived, single-use handoff approved in the owning bot chat and bound to an authenticated voice session. Require a scoped session credential for every linked voice operation. The shared voice tool token authenticates the integration and must never grant workspace access by itself. Move linked voice reads and version-checked writes onto the shared store. Do not infer ownership from caller-supplied `shop_id`, names or unverified phone numbers. If the real voice platform cannot supply a trustworthy session identity, leave linked access off and record that staging dependency.

The linked voice API contract uses `POST /api/voice/link/exchange` with the one-time bot code and an `X-Voice-Session-Assertion`. The trusted voice integration signs `base64url(compact-json).base64url(HMAC-SHA256(first-part))` with a separately managed `VOICE_SESSION_AUTH_SECRET`; claims are `aud=gridshift-voice-link`, authenticated call `sub`, and `exp` no more than five minutes ahead. The response gives an eight-hour scoped token. Each `/api/voice/linked/*` request requires both that token and a fresh session assertion for the same call subject, in addition to the shared integration bearer. The API consumes the hashed claim once, rechecks that the bot owner still resolves to the workspace, and writes with the workspace version condition. This is an implementation contract only: linked staging remains gated until the voice platform can supply a trustworthy signed call identity and its secret is configured securely.

## 4. Package and verify release

- Read provider secrets at runtime from Secrets Manager using separate IAM grants for webhook verification, media retrieval and delivery. Pass only secret identifiers and public configuration to the stack. Document secure staging setup and rotation without putting values into commands, logs or Git. Isolate provider identities across environments.
- Verify the backend with real dependencies, run frontend checks, and run SAM lint and build with the Lambda runtime and architecture. Use provider fixtures for webhook authentication and media. Exercise duplicate delivery, crash recovery, concurrent writes, link authorization, import parity, late replies and retry replay. Add a runbook for staging checks, rollback and handling dead-letter messages.
- Deploy to staging once AWS access and provider accounts are available. Register staging webhooks and complete the same private-chat workflow on Telegram and WhatsApp through import, optimization, outage, simulation, chart, export and deletion. Exercise linking, delayed reply retrieval and queue replay. Record actual results and leave production cutover pending when access or verification is missing.

Pass each local check with real dependencies before calling the repo implementation complete. Live integration requires successful provider staging for both channels. Report open gates individually and distinguish fixture results from actual provider traffic.
