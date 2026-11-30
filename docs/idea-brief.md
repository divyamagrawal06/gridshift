# GridShift — Idea brief

## The problem

An electricity interruption can stop cooking, refrigeration, sewing, billing, charging, or a small business order. Households and microbusinesses often have a list of work to do, but those tasks depend on one another, share people or equipment, and do not all need electricity. A fixed task order wastes the power window and leaves people to rebuild their plan during a disruption.

## Who it is for

Indian households, home-based sellers, food stalls, tailoring shops, and other microbusinesses that need to sequence daily work around uncertain electricity and limited people or equipment.

## How it works

The user lists tasks with duration, deadline, priority, prerequisites, resources, electricity needs, and a checkpoint interval. GridShift solves the schedule with OR-Tools CP-SAT, displays a dependency map and Gantt timeline, and makes the evidence status visible. The user can add planned outage windows, confirm an interruption, import historical DISCOM reports, or simulate an unexpected outage. During rescheduling, electric tasks avoid confirmed outage windows, non-electric tasks remain available, and only progress past the last checkpoint must be repeated.

## Evidence and impact

The MVP includes aggregate historical reports from TrustBridge Foundation's Delhi BRPL, BYPL and TPDDL CSVs, with source and coverage limits shown in the app. It does not have a live outage feed. ESMI's voltage data is not integrated because its files were gated behind a guestbook response and the actual tabular contents could not be validated. Historical records provide context; they are not household-specific predictions.

GridShift's intended benefit is less avoidable idle time and less repeated work when power is interrupted. The app includes a transparent simulation comparison against FIFO, earliest-deadline-first and electricity-aware greedy policies. Those are generated scenario results, not measured user impact. Real impact needs a field pilot with consenting households and businesses, reliable event timing, and an agreed comparison method.

## What makes it different

Outage dashboards help people see or report interruptions. GridShift turns an interruption into a work plan: it reasons about dependencies, people, equipment, deadlines, electricity needs, and recoverable progress in one household-scale schedule.

## Round 1 prototype

The responsive PWA works offline for viewing and editing saved workflows. Optimization and evaluation require the Python API when online. The AWS deployment uses Amplify Hosting, API Gateway, Lambda, S3, and a short-lived DynamoDB cache. It is designed to fit low-volume hackathon use, with usage charges still possible after Free Tier allowances or credits.
