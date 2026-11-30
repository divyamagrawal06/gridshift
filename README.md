# GridShift

**Plan around the power you have.** GridShift is an offline-first household and microbusiness workflow scheduler that accounts for dependencies, deadlines, people/equipment, electricity needs, outages and checkpointed progress.

## Run it locally

See [deployment and local run instructions](docs/deployment.md). The frontend is in `frontend/`; the FastAPI/CP-SAT service is in `backend/`.

## What works

- DAG validation and OR-Tools CP-SAT scheduling on 15-minute slots, with resource no-overlap, dependencies, priorities, deadlines, electricity constraints and historical report exposure costs.
- Manual planned and confirmed outage windows; outage-triggered rescheduling and checkpoint-aware recovery.
- FIFO, earliest-deadline-first and electricity-aware greedy comparisons against GridShift using the same clearly labeled simulation.
- TrustBridge Delhi historical reports from BRPL/BYPL/TPDDL, validated from the actual 2024–25 CSVs and bundled as an aggregate with provenance.
- Responsive PWA, IndexedDB persistence, service-worker app-shell caching, CSV import and local historical/confirmed/unknown evidence labels.
- AWS SAM infrastructure and Amplify build configuration.

## Evidence limits

There is no live outage feed. TrustBridge data is historical, Delhi-only, unevenly reported and not a household outage probability. ESMI's actual CSV/TSV contents could not be inspected because Harvard Dataverse requires a guestbook response, so ESMI readings are not integrated. See [research and data notes](docs/research-and-data.md).

## Submission materials

- [Idea brief](docs/idea-brief.md)
- [Build summary](docs/build-summary.md)
- [Architecture diagram and notes](docs/architecture.md)
- [Deployment guide](docs/deployment.md)
- [Under-3-minute demo outline](docs/demo-script.md)
- Source PDF: `Campus_to_Cloud_Hackathon_sponsored_by_AWS.docx_2_compressed.pdf`

The AWS prototype URL and public repository link must be added after deploying and publishing from an AWS account. The infrastructure is prepared, but this workspace has not been deployed to AWS.

## Test

```bash
cd backend && python -m pytest -q
cd ../frontend && npm test && npm run build
```
