# Deployment guide

## What is included

`template.yaml` provisions API Gateway, a Python 3.12 Lambda, a private encrypted S3 bucket for the derived source summary, and an on-demand DynamoDB table with a 12-hour TTL cache. Amplify builds the static PWA from `frontend/`. There is no live URL in this repository; deployment requires an AWS account, a public Git provider connection for Amplify, and account credentials.

## Prerequisites

- AWS account with an active plan and enough Free Tier credits/allowances. Check current offers in the Billing console; service usage can charge after included amounts or credits end.
- AWS CLI and AWS SAM CLI installed and authenticated (`aws sts get-caller-identity` should succeed).
- Node.js 20+ and Python 3.12 for local development. The frontend build uses `npm ci`.
- Set an AWS Budget alert before deployment. Avoid enabling paid Amplify compute upgrades or unrelated services.

## Free Tier compatibility

Checked against AWS pricing and account-plan documentation on 2026-11-30. The SAM stack is single-region and uses services listed for AWS's new Free Tier account experience: CloudFormation, API Gateway, Lambda, S3, DynamoDB, and Amplify. Service access, free allowances, and credits depend on the account's age and plan; included usage can expire or be exceeded, so this is Free Tier compatible, not a zero-cost guarantee. CloudFormation itself is free, but the resources it creates are billed at their service rates.

- Lambda's published monthly allowance is 1 million requests and 400,000 GB-seconds. This function uses 1,024 MB and has a 30-second timeout; actual compute depends on solve duration and traffic.
- API Gateway's published allowance is 1 million REST API calls per month for eligible new accounts, for up to 12 months.
- Amplify's Standard build instance includes up to 1,000 build minutes per month on the listed Free Tier offer; CDN storage and data transfer also have usage limits.
- S3's new-customer offer lists 5 GB storage, 20,000 GET requests, and 2,000 PUT requests per month for the first year. This bucket has versioning enabled, so old object versions continue to use storage.
- DynamoDB's published 25 GB storage and 25 RCU/25 WCU allowance uses provisioned capacity. GridShift currently uses `PAY_PER_REQUEST`, whose request charges are not covered by those provisioned-capacity allowances; keep the cache small and monitor usage or switch to provisioned capacity if predictable low traffic matters more than burst handling.

Sources: [AWS Free Tier account plans](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier.html), [supported services for new AWS accounts](https://docs.aws.amazon.com/accounts/latest/reference/supported-services-sign-up-new.html), [Lambda pricing](https://aws.amazon.com/lambda/pricing/), [API Gateway pricing](https://aws.amazon.com/api-gateway/pricing/), [Amplify pricing](https://aws.amazon.com/amplify/pricing/), [S3 Free Tier FAQ](https://aws.amazon.com/s3/faqs/), [DynamoDB pricing](https://aws.amazon.com/dynamodb/pricing/), and [CloudFormation charges](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/GettingStarted.html).

## Deploy the backend

From the repository root:

```bash
sam validate --lint --template-file template.yaml
sam build --template-file template.yaml
sam deploy --config-file samconfig.toml.example --config-env default --template-file .aws-sam/build/template.yaml
```

The checked-in `samconfig.toml.example` records non-secret defaults for the stack name, region, packaging bucket resolution, and IAM acknowledgement. Copy it to `samconfig.toml` and change the stack name if it conflicts in your account; `samconfig.toml` is git-ignored. The deployment asks for change-set confirmation before it applies resources. The Python 3.12 runtime must be available to SAM during `sam build`. The built Lambda package includes OR-Tools and measured about 193 MB uncompressed, below Lambda's 250 MB unzipped deployment-package quota. Leave room for future dependencies. The default API Gateway REST integration timeout is 29 seconds; CP-SAT is budgeted about 3 seconds for one schedule and about 10 seconds in total for an evaluation or a backup plan, leaving time for validation and response handling.

Choose a unique stack name, confirm the IAM role creation, and keep the generated `samconfig.toml` locally. The deploy output contains `ApiBaseUrl` and `HistoricalDataBucketName`.

Upload the small aggregate to the S3 bucket printed by CloudFormation:

```bash
aws s3 cp data/trustbridge-summary.json s3://<HistoricalDataBucketName>/datasets/trustbridge-summary.json --content-type application/json
aws s3 cp data/esmi-summary.json s3://<HistoricalDataBucketName>/datasets/esmi-summary.json --content-type application/json
```

Check the API:

```bash
curl <ApiBaseUrl>/api/health
curl <ApiBaseUrl>/api/data-summary
```

Before public use, restrict the API CORS origin to the site's domain with the `AllowedOrigin` stack parameter (for example `--parameter-overrides AllowedOrigin=https://gridshift.indexd.app`). It sets both the API Gateway preflight response and the FastAPI `ALLOWED_ORIGINS` variable. SAM does not create a new API Gateway deployment when only a parameter value changes, so after changing it run `aws apigateway create-deployment --rest-api-id <id> --stage-name prod`. No authentication is configured in this MVP; do not put sensitive household or business details into a public endpoint.

## Deploy the frontend

1. Push the repository to a Git provider account and connect the repo to AWS Amplify Hosting.
2. Configure the monorepo app root as `frontend`; Amplify reads `frontend/amplify.yml`.
3. Set the Amplify environment variable `VITE_API_BASE_URL` to the `ApiBaseUrl` output, including `/prod` and without a trailing slash.
4. Trigger a build. Verify the app loads, the source summary reports 32,697 TrustBridge rows and the verified ESMI sample reports 44,640 minute records, `/api/health` is online, optimization returns CP-SAT placements, and outage simulation updates the schedule.
5. Keep the Amplify URL available through Demo Day, as required by the hackathon brief.

## Notes from the live deployment

The live prototype (https://gridshift.indexd.app, ap-south-1) was deployed from Windows with these differences from the steps above:

- **Lambda package built without `sam build`.** On Windows, `sam build` without `--use-container` bundles Windows wheels for OR-Tools and pydantic-core, which fail to import on Lambda. Instead, Linux wheels were installed into a build folder with `pip install --platform manylinux_2_28_x86_64 --platform manylinux2014_x86_64 --implementation cp --python-version 3.12 --only-binary=:all: --target <dir> -r backend/requirements.txt`, `backend/app` was copied in, `CodeUri` was pointed at that folder, and the stack was deployed with `aws cloudformation package` + `aws cloudformation deploy --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND`.
- **Frontend uploaded without a Git connection.** `npm run build` was run locally with `VITE_API_BASE_URL` set, `dist/` was zipped, and the zip was uploaded with Amplify `create-deployment` / `start-deployment`.
- **Custom domain.** If the domain's CAA records include `issuewild` entries that do not list Amazon, Amplify's managed certificate (which covers the wildcard) fails. Issue an ACM certificate in us-east-1 for just the subdomain and attach it as a `CUSTOM` certificate instead. DNS records must be DNS-only (not proxied) when the domain is on Cloudflare.

## Local run

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements-dev.txt
cd backend && uvicorn app.main:app --reload --port 8000
```

In a second terminal:

```bash
cd frontend
npm ci
printf 'VITE_API_BASE_URL=http://127.0.0.1:8000\n' > .env.local
npm run dev
```

Open the Vite URL shown in the terminal. If the API is unavailable, saved workflow edits remain on device; solver and evaluation actions report that they require a connection.

## Cost and cleanup

Amplify builds and data transfer, API Gateway calls, Lambda duration, S3 storage/requests, and DynamoDB on-demand reads/writes are usage-metered. Free Tier coverage depends on account age/plan and current offers; do not assume every service stays at zero cost. Check the Billing console and budget alerts during the demo period.

When finished, remove resources with `sam delete --stack-name gridshift --region ap-south-1`, then delete the Amplify app and any remaining S3 object versions/bucket if you no longer need the data. The TrustBridge summary is reproducible from the source CSVs and `scripts/build_historical_summary.py`. The ESMI summary is reproducible from the pinned public report URL with `python scripts/build_esmi_summary.py`; fetched HTML stays in the ignored `data/source-download/` folder.

## Bot webhooks

The SAM stack exposes `/prod/webhooks/telegram`, `/prod/webhooks/whatsapp`, and the phone-agent routes, creates encrypted bot workspace storage, and queues inbound events and outbound replies through encrypted SQS queues with dead-letter queues. Create one Secrets Manager secret per credential and pass only its ARN through `VoiceToolTokenSecretId`, `VoiceSessionAuthSecretId`, `TelegramBotTokenSecretId`, `TelegramWebhookSecretSecretId`, `WhatsAppAppSecretSecretId`, `WhatsAppVerifyTokenSecretId`, or `WhatsAppAccessTokenSecretId`. The Lambda roles receive `GetSecretValue` access only to the configured secret ARNs. `WhatsAppPhoneNumberId` and pinned `WhatsAppGraphVersion` (default `v27.0`) are public configuration. Never pass secret values as CloudFormation parameters. Secret values are fetched at runtime and cached in each process for up to five minutes; after rotation, allow that cache to expire or restart the relevant Lambda execution environments before relying on the new credential. The webhook URL must use HTTPS. Configure Telegram's webhook with its verification secret and subscribe the Meta app to WhatsApp `messages` webhooks.

The initial bot command interface supports `/start`, `/help`, `/demo`, `/link create`, `/link redeem <code>`, `/link approve <code>`, `/tasks`, `/task show <id>`, guided `/task add` or `/task add <JSON>`, `/task update <id> <JSON>`, `/task remove <id>`, `/outage list`, guided `/outage add` or `/outage add <JSON>`, `/outage remove <id>`, `/horizon <ISO datetime> <hours>`, `/optimize`, `/schedule`, `/simulate`, `/evaluate`, `/data`, `/export`, `/import <JSON>`, `/delete workspace`, and `/confirm delete`. You can send `.csv` reports and `.json` workspace exports as documents, up to 5 MB. Task JSON uses the `Task` fields in `backend/app/models.py`. Outage JSON uses `id`, timezone-aware `start` and `end`, `status`, `scope`, and `source`. The worker suppresses repeated provider event IDs and the queue retries failures before routing them to its dead-letter queue. Live provider staging and replay verification remain outstanding; treat this as a development integration until those flows pass staging.

## Bot staging runbook

Keep staging isolated from production: use a separate stack name, provider bot/app identities, webhook URLs, queues, tables, and secret identifiers. Do not point staging at production workspaces or reuse production bot credentials. Before deploying, verify `aws sts get-caller-identity`, the target region, SAM lint/build, and that the chosen secret identifiers exist in Secrets Manager and are readable by only the staging Lambda roles that need them. Put provider credentials in Secrets Manager; pass identifiers and non-secret settings to CloudFormation. Do not put credential values in shell history, command-line parameter overrides, logs, screenshots, or Git. Use the provider consoles to register the staging HTTPS webhook and verification token, then send a private test message and confirm the expected queue and reply path.

Run the staging acceptance flow with disposable accounts and data. For each provider, verify webhook authentication, `/start` and `/help`, duplicate event delivery, task and outage CRUD, import preview and confirmation, optimization, schedule, simulation, chart, export, deletion, and link authorization. Exercise a reply delayed beyond the provider service window and retrieve it from the same chat. Check that malformed/oversized media is rejected without repeated retries, chat content and credentials do not appear in logs, and failed inbox/outbox records reach their respective dead-letter queues. Record timestamps, stack version, provider, and pass/fail evidence; redact sender identifiers and payloads. Fixture results are local evidence and do not count as provider staging traffic.

### Rollback

Pause webhook delivery or disable the staging webhook at each provider before changing or removing the stack. For a failed CloudFormation update, inspect the stack events and let CloudFormation finish rollback; do not delete the stack as a first response. Re-deploy the last known-good template/artifact and configuration using the same staging stack name. If the stack is in `UPDATE_ROLLBACK_FAILED`, inspect the failed resource and use CloudFormation's continue-update-rollback recovery before another deployment. Keep the previous Lambda artifact and deployment configuration until the new version passes the acceptance flow. If data or queue resources must be replaced, export the disposable staging data first and confirm the replacement is still isolated. After recovery, verify health, webhook authentication, one new event per provider, and reply delivery before re-enabling provider webhooks.

### Queue replay and dead-letter handling

Inspect queue depth, oldest-message age, Lambda errors/throttles, and dead-letter queue depth before replay. Save the message identifiers and failure reason in the staging incident record; do not copy message bodies into tickets or logs. Fix the cause before redrive. Redrive only a small batch to the source queue, monitor both workers and reply delivery, and stop if errors recur. FIFO ordering and deduplication do not make provider sends exactly-once: a provider timeout can leave delivery ambiguous, so check the durable event/reply receipt and the destination chat before manually resending. Do not replay expired, malformed, or production messages into staging. If an event is unsafe to retry, preserve the redacted evidence and resolve it manually rather than deleting the only record of the failure.

The FIFO inbox migration retains the previous standard `BotInboxQueue` and its `LegacyInboxDrain` event mapping while the new `BotInboxFifoQueue` receives webhook traffic. When transitioning a staging stack, pause inbound webhook delivery if practical, deploy the update, and confirm the FIFO queue and mapping are active before resuming traffic. Monitor both queues and their dead-letter queues during rollout. Remove the legacy mapping and queue only after its visible backlog is zero and any legacy dead-letter messages have been reviewed and safely resolved; do not discard queued events as part of cleanup.

After staging, disable provider webhooks, drain or document remaining queue/DLQ messages, and remove the staging stack and provider test configuration when no longer needed. Retain only redacted acceptance evidence and the non-secret stack configuration.
