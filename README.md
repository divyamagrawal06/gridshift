# GridShift

**Plan around the power you have.** GridShift is an offline-first household and microbusiness workflow scheduler that accounts for dependencies, deadlines, people/equipment, electricity needs, outages and checkpointed progress.

## Run it locally

See [deployment and local run instructions](docs/deployment.md). The frontend is in `frontend/`; the FastAPI/CP-SAT service is in `backend/`.

## What works

- DAG validation and OR-Tools CP-SAT scheduling on 15-minute slots, with resource no-overlap, dependencies, priorities, deadlines, electricity constraints and historical report exposure costs.
- Manual planned and confirmed outage windows; outage-triggered rescheduling and checkpoint-aware recovery.
- FIFO, earliest-deadline-first and electricity-aware greedy comparisons against GridShift using the same clearly labeled simulation.
- TrustBridge Delhi historical reports from BRPL/BYPL/TPDDL, validated from the actual 2024–25 CSVs and bundled as an aggregate with provenance.
- A verified ESMI minute-level sample for Aundh, Pune (March 2018), showing source-reported no-supply windows separately from unknown/no-data minutes; the sample is not a live signal or scheduler forecast.
- Responsive PWA, IndexedDB persistence, service-worker app-shell caching, CSV import and local historical/confirmed/unknown evidence labels.
- AWS SAM infrastructure and Amplify build configuration.

## Evidence limits

There is no live outage feed. TrustBridge data is historical, Delhi-only, unevenly reported and not a household outage probability. The ESMI integration is one historical report from a single Maharashtra location, not a representative sample or forecast; source-reported no-data intervals remain unknown. See [research and data notes](docs/research-and-data.md).

## Submission materials

- [Idea brief](docs/idea-brief.md)
- [Build summary](docs/build-summary.md)
- [Architecture diagram and notes](docs/architecture.md)
- [Deployment guide](docs/deployment.md)
- [Under-3-minute demo outline](docs/demo-script.md)
- [Public source repository](https://github.com/dumbly-smart/gridshift)
- Source PDF: `Campus_to_Cloud_Hackathon_sponsored_by_AWS.docx_2_compressed.pdf`

The public source repository is available above. The AWS prototype URL is not available yet: this workspace's AWS role is denied CloudFormation and Amplify access, so no live stack or hosted app has been deployed.

## Test

```bash
cd backend && python -m pytest -q
cd ../frontend && npm test && npm run build
```
