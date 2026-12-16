# GridShift build summary

| AWS service | Use | Why it fits this MVP |
| --- | --- | --- |
| AWS Amplify Hosting | Static React/TypeScript PWA build and hosting | Managed static hosting and branch-based builds; no always-on web server |
| Amazon API Gateway | HTTPS API for solve, reschedule, evaluation and source summary | Provides an AWS-hosted endpoint for the frontend |
| AWS Lambda | FastAPI + OR-Tools CP-SAT scheduling and evaluation | Runs only on requests; 1,024 MB and 30-second settings are adequate for the documented small household instances |
| Amazon S3 | Private, encrypted storage for the derived historical aggregate | Separates the source summary from application code and grants Lambda read-only access |
| Amazon DynamoDB | Optional 12-hour schedule-result cache | Avoids repeat solving for an identical request without storing task titles or the submitted workflow |

## Local technology

React, TypeScript, Vite, IndexedDB, a service worker, Python 3.12, FastAPI, Pydantic, OR-Tools CP-SAT, pytest, Vitest, Papa Parse, and AWS SAM.

## Build trade-offs

- A 15-minute integer time grid keeps the model explainable and fast for home-scale workflows. It cannot express sub-slot timing.
- Confirmed outage windows are hard exclusions for electric tasks. Planned windows are advisory. Historical report counts are a soft penalty only, and unknown conditions remain unknown.
- The dataset integration bundles a derived TrustBridge aggregate rather than the raw files, plus a validated ESMI summary from one actual 31-day public WatchYourPower report. The ESMI report is rendered as historical evidence only; it does not feed outage probabilities or the scheduler. Its no-data minutes remain unknown and are not assigned to hours.
- Offline access includes the app shell, hashed production assets, TrustBridge and ESMI summaries, and locally saved workflows/schedules. Optimization and evaluation need connectivity to the API; the app reports API unavailability.
- No authentication is included. Requests are not persisted in the clear, but optimization results may be cached by hash for 12 hours. Do not use real sensitive data on the shared endpoint before adding authentication and account isolation.

- Deadlines are settled before soft costs: historical risk, advisory planned windows and start times only choose between schedules that finish the same work equally on time. Among those, electric work goes first while the grid is on, unless that means a planned window or an hour with more historical reports. Waiting for a calmer hour can use up slack, so GridShift can still miss a deadline that a simpler rule meets when an unannounced cut follows.
- `POST /api/backup-plan` finds the shortest single backup run that saves the most deadlines, with a total solver budget of about 10 seconds. It claims "shortest" only when CP-SAT proved it. The live prototype does not include it until the next deployment.

## AWS Free Tier fit

The design avoids EC2, NAT gateways, always-on containers, and managed database instances. As checked on 2026-11-30, every selected service is listed for AWS's new Free Tier account experience, but service access, allowances, and credits depend on account plan, age, region, and usage. Lambda's published allowance is 1 million requests and 400,000 GB-seconds monthly; API Gateway's is 1 million REST calls monthly for eligible new accounts; Amplify includes up to 1,000 standard build minutes monthly on its listed offer. The new-customer S3 offer lists 5 GB, 20,000 GETs, and 2,000 PUTs monthly for the first year. DynamoDB's 25 GB and 25 RCU/25 WCU allowance is for provisioned capacity, while this template uses `PAY_PER_REQUEST`; on-demand request charges are not covered by that capacity allowance. See [deployment.md](deployment.md) for service-by-service limits, source links, and operating guidance. CloudFormation has no service fee, but deployed resources do. Create a budget alert, monitor actual spend, and remove the stack after the hackathon if it is no longer needed.

## Deployment verification

AWS SAM CLI 1.174.1 successfully validated `template.yaml` with lint and built the Python 3.12 Lambda package locally (about 193 MB uncompressed, under Lambda's 250 MB unzipped package quota). CP-SAT has a solve budget of about 3 seconds per schedule and about 10 seconds in total for an evaluation or a backup plan, within API Gateway REST's default 29-second integration timeout. The source is published at [github.com/dumbly-smart/gridshift](https://github.com/dumbly-smart/gridshift). Live CloudFormation validation and deployment were not completed: the configured AWS role lacks `cloudformation:ValidateTemplate` and `cloudformation:ListStacks`, and it also lacks `amplify:ListApps`. Deploy from an account role with the required CloudFormation, IAM, Lambda, API Gateway, S3, DynamoDB and Amplify permissions. No live URL is available in this workspace.

Sources: [AWS Free Tier overview](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier.html), [Amplify Hosting quotas](https://docs.aws.amazon.com/amplify/latest/userguide/quotas-chapter.html), [Lambda web function timeout limits](https://docs.aws.amazon.com/lambda/latest/dg/web-functions-configuration.html), [supported services for new AWS accounts](https://docs.aws.amazon.com/accounts/latest/reference/supported-services-sign-up-new.html).
