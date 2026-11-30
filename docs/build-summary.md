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
- The dataset integration bundles a derived TrustBridge aggregate rather than the raw files. ESMI's file schema remains unvalidated because Dataverse currently requires a guestbook response.
- Offline access covers the app shell and local workflow/schedule data. Optimization and evaluation need connectivity to the API; the app clearly reports API unavailability.
- No authentication is included. Requests are not persisted in the clear, but optimization results may be cached by hash for 12 hours. Do not use real sensitive data on the shared endpoint before adding authentication and account isolation.

## AWS Free Tier fit

The design avoids EC2, NAT gateways, always-on containers, and managed database instances. Lambda, API Gateway, Amplify, S3, and DynamoDB are supported AWS services, but “Free Tier” is usage- and account-plan-dependent. Current AWS accounts may receive promotional credits; once credits or included usage are exceeded, standard charges can apply. DynamoDB uses on-demand billing, and Amplify build/storage/transfer usage is metered. Create an AWS Budget alert before deploying and remove the stack after the hackathon if it is no longer needed.

Sources: [AWS Free Tier overview](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier.html), [Amplify Hosting quotas](https://docs.aws.amazon.com/amplify/latest/userguide/quotas-chapter.html), [Lambda web function timeout limits](https://docs.aws.amazon.com/lambda/latest/dg/web-functions-configuration.html), [supported services for new AWS accounts](https://docs.aws.amazon.com/accounts/latest/reference/supported-services-sign-up-new.html).
