# GridShift

**Plan around the power you have.** GridShift is an offline-first household and microbusiness workflow scheduler that accounts for dependencies, deadlines, people/equipment, electricity needs, outages and checkpointed progress.

## Run it locally

See [deployment and local run instructions](docs/deployment.md). The frontend is in `frontend/`; the FastAPI/CP-SAT service is in `backend/`.

## What works

- DAG validation and OR-Tools CP-SAT scheduling on 15-minute slots, with resource no-overlap, dependencies, priorities, deadlines, electricity constraints and historical report exposure costs.
- Manual planned and confirmed outage windows; outage-triggered rescheduling and checkpoint-aware recovery.
- FIFO, earliest-deadline-first and electricity-aware greedy comparisons against GridShift using the same clearly labeled simulation. No policy sees an outage before it begins; GridShift replans when one does.
- Backup-power planning: the shortest generator or inverter run that saves the most deadlines during a cut (in this repository; not yet deployed to the live prototype).
- TrustBridge Delhi historical reports from BRPL/BYPL/TPDDL, validated from the actual 2024–25 CSVs and bundled as an aggregate with provenance.
- A verified ESMI minute-level sample for Aundh, Pune (March 2018), showing source-reported no-supply windows separately from unknown/no-data minutes; the sample is not a live signal or scheduler forecast.
- Responsive PWA, IndexedDB persistence, service-worker app-shell caching, CSV import and local historical/confirmed/unknown evidence labels.
- Heatmap of maintenance cuts announced by Tata Power-DDL for North and North-West Delhi, with the source, time and age always shown (in this repository; not yet deployed).
- [Evening-before phone call](docs/voice-agent.md#evening-before-call) about a matching announced cut, off by default (in this repository; not yet deployed, and no call has been placed).
- AWS SAM infrastructure and Amplify build configuration.
- Telegram and WhatsApp Cloud API bot integration with shared scheduling commands and queued message delivery. See the [bot port plan](docs/bot-port-plan.md) and [deployment guide](docs/deployment.md) for setup and remaining staging requirements.

## Backup power

`POST /api/backup-plan` answers: which work is still on time during the cut, and what is the shortest backup run that saves the rest?

```json
{
  "workflow": { "...": "same shape as /api/optimize" },
  "backup": { "label": "Generator", "cost_per_hour_inr": 200, "max_runtime_minutes": 240 }
}
```

Both `planned` and `confirmed` outages count as power-off; `historical` ones do not. The response has the schedule with and without backup, the recommended `window` (or `null`), its runtime and cost, the cost of running for the whole cut up to the source's limit, the tasks at risk before and after, the tasks saved, and a one-paragraph `summary`.

How it decides, in order: never drop work the grid-only plan would finish, finish the most work on time (weighted by priority), run backup for the least time, then apply the usual soft preferences. If no run saves a deadline it recommends none.

Limits:

- One continuous run inside one cut, in 15-minute steps. It is trimmed to the cut when a cut starts or ends between steps.
- A task runs in one uninterrupted block, and backup is assumed able to power every electric task scheduled in the window. Electrical load is not modelled.
- Cost is only the hourly rate you enter times the runtime. No order value or revenue is estimated.
- Solving is limited to about 10 seconds. `proven_optimal` is `false` when the search stopped early, and the summary then does not call the run the shortest.

## Evidence limits

There is no live outage feed. Announced cuts are one utility's planned maintenance, not a forecast and not all of Delhi. TrustBridge data is historical, Delhi-only, unevenly reported and not a household outage probability. The ESMI integration is one historical report from a single Maharashtra location, not a representative sample or forecast; source-reported no-data intervals remain unknown. See [research and data notes](docs/research-and-data.md).

## Submission materials

- [Idea brief](docs/idea-brief.md)
- [Build summary](docs/build-summary.md)
- [Architecture diagram and notes](docs/architecture.md)
- [Deployment guide](docs/deployment.md)
- [Under-3-minute demo outline](docs/demo-script.md)
- [Public source repository](https://github.com/dumbly-smart/gridshift)
- Source PDF: `Campus_to_Cloud_Hackathon_sponsored_by_AWS.docx_2_compressed.pdf`

**Live AWS prototype:** https://gridshift.indexd.app (Amplify Hosting + API Gateway + Lambda + S3 + DynamoDB, region ap-south-1).

## Test

```bash
cd backend && python -m pytest -q
cd ../frontend && npm test && npm run build
```
