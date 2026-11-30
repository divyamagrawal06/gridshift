# Deployment guide

## What is included

`template.yaml` provisions API Gateway, a Python 3.12 Lambda, a private encrypted S3 bucket for the derived source summary, and an on-demand DynamoDB table with a 12-hour TTL cache. Amplify builds the static PWA from `frontend/`. There is no live URL in this repository; deployment requires an AWS account, a public Git provider connection for Amplify, and account credentials.

## Prerequisites

- AWS account with an active plan and enough Free Tier credits/allowances. Check current offers in the Billing console; service usage can charge after included amounts or credits end.
- AWS CLI and AWS SAM CLI installed and authenticated (`aws sts get-caller-identity` should succeed).
- Node.js 20+ and Python 3.12 for local development. The frontend build uses `npm ci`.
- Set an AWS Budget alert before deployment. Avoid enabling paid Amplify compute upgrades or unrelated services.

## Deploy the backend

From the repository root:

```bash
sam build --template-file template.yaml
sam deploy --guided --template-file .aws-sam/build/template.yaml --stack-name gridshift --region ap-south-1
```

Choose a unique stack name, confirm the IAM role creation, and keep the generated `samconfig.toml` locally. The deploy output contains `ApiBaseUrl` and `HistoricalDataBucketName`.

Upload the small aggregate to the S3 bucket printed by CloudFormation:

```bash
aws s3 cp data/trustbridge-summary.json s3://<HistoricalDataBucketName>/datasets/trustbridge-summary.json --content-type application/json
```

Check the API:

```bash
curl <ApiBaseUrl>/api/health
curl <ApiBaseUrl>/api/data-summary
```

Before public use, restrict the API CORS origin to the Amplify domain. In `template.yaml`, replace `'*'` with that origin and redeploy. No authentication is configured in this MVP; do not put sensitive household or business details into a public endpoint.

## Deploy the frontend

1. Push the repository to a Git provider account and connect the repo to AWS Amplify Hosting.
2. Configure the monorepo app root as `frontend`; Amplify reads `frontend/amplify.yml`.
3. Set the Amplify environment variable `VITE_API_BASE_URL` to the `ApiBaseUrl` output, including `/prod` and without a trailing slash.
4. Trigger a build. Verify the app loads, the source summary reports 32,697 rows, `/api/health` is online, optimization returns CP-SAT placements, and outage simulation updates the schedule.
5. Keep the Amplify URL available through Demo Day, as required by the hackathon brief.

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

When finished, remove resources with `sam delete --stack-name gridshift --region ap-south-1`, then delete the Amplify app and any remaining S3 object versions/bucket if you no longer need the data. The source summary is reproducible from the source CSVs and `scripts/build_historical_summary.py`.
