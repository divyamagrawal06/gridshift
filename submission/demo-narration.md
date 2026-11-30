# GridShift demo narration

## 0:00 — The problem

Electricity interruptions do not stop every job. In a bakery, charging the point of sale and running the oven need power; preparation, packing and customer messages can continue. GridShift helps a household or microbusiness keep work moving when electricity is uncertain.

## Workflow

Work is modeled as a directed dependency graph. Tasks have duration, deadline, priority, shared people or equipment, an electricity requirement and a checkpoint interval. The schedule respects prerequisites and resource conflicts.

## Evidence and uncertainty

These sources are historical, not a live forecast. TrustBridge provides 32,697 Delhi outage reports. GridShift also inspected one ESMI report for Aundh, Pune: 44,640 minute records from March 2018. It contains 27 no-supply minutes and 1,380 unknown minutes. Those unknown intervals stay unknown.

## Schedule and disruption

The OR-Tools CP-SAT solver places the example tasks inside a ten-hour horizon. Electric work avoids confirmed interruptions while non-electric work remains schedulable. When a confirmed outage arrives, power-dependent tasks move, non-electric tasks can continue, and completed checkpoint units are preserved.

## Evaluation and deployment

GridShift compares CP-SAT with FIFO, earliest-deadline-first and an electricity-aware greedy policy under the same deterministic scenario. Completion, lost work, idle time and deadline misses are simulated metrics, not measured impact. The app is an offline-first React PWA with a Python API and a reproducible AWS SAM template for Lambda, API Gateway, S3 and DynamoDB, plus Amplify Hosting. The local deployment package is verified; this workspace's AWS role does not allow CloudFormation deployment yet.
