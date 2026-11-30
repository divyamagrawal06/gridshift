from datetime import datetime, timedelta
import hashlib
import json

from .models import Task, Workflow
from .scheduler import SLOT_MINUTES, optimize_schedule

POLICIES = ("GridShift CP-SAT", "FIFO", "Earliest deadline first", "Electricity-aware greedy")


def _run_task(task: Task, start: datetime, outages: list, horizon_end: datetime) -> tuple[datetime, int, int, bool]:
    remaining = max(0, task.duration_minutes - task.completed_minutes)
    lost = idle = 0
    persisted = task.completed_minutes
    uncheckpointed = 0
    current = start
    events = sorted((o for o in outages if task.requires_electricity and o.end > start), key=lambda o: o.start)
    for outage in events:
        if remaining <= 0 or current >= horizon_end:
            break
        if outage.end <= current:
            continue
        if current < outage.start:
            worked = min(remaining, max(0, int((outage.start - current).total_seconds() // 60)))
            if worked >= remaining:
                current += timedelta(minutes=remaining)
                remaining = 0
                break
            current += timedelta(minutes=worked)
            remaining -= worked
            uncheckpointed += worked
        if remaining > 0 and current < outage.end:
            durable = max(persisted, ((persisted + uncheckpointed) // task.checkpoint_minutes) * task.checkpoint_minutes)
            lost += max(0, uncheckpointed - (durable - persisted))
            remaining = max(0, task.duration_minutes - durable)
            persisted = durable
            uncheckpointed = 0
        wait = max(0, int((outage.end - current).total_seconds() // 60))
        idle += wait
        current = max(current, outage.end)
    finish = current + timedelta(minutes=remaining)
    complete = finish <= horizon_end
    return min(finish, horizon_end), lost, idle, complete


def _task_order(tasks: list[Task], policy: str, at: datetime) -> list[Task]:
    pending = {task.id: task for task in tasks}
    finished: set[str] = {task.id for task in tasks if task.completed_minutes >= task.duration_minutes}
    order: list[Task] = []
    while pending:
        ready = [task for task in pending.values() if all(dep in finished for dep in task.dependencies)]
        if not ready:
            ready = list(pending.values())
        if policy == "FIFO":
            chosen = next(task for task in tasks if task.id in {item.id for item in ready})
        elif policy == "Earliest deadline first":
            chosen = min(ready, key=lambda task: (task.deadline, -task.priority))
        else:
            chosen = max(ready, key=lambda task: (task.priority * 1000 / max(15, task.duration_minutes), not task.requires_electricity, -task.deadline.timestamp()))
        order.append(chosen)
        finished.add(chosen.id)
        pending.pop(chosen.id)
    return order


def _simulate(workflow: Workflow, policy: str, proposed: dict[str, datetime] | None = None) -> dict:
    tasks = {task.id: task for task in workflow.tasks}
    outages = [item for item in workflow.outages if item.status in ("historical", "confirmed")]
    horizon_end = workflow.horizon_start + timedelta(hours=workflow.horizon_hours)
    finishes: dict[str, datetime] = {}
    resource_ready: dict[str, datetime] = {}
    lost_work = idle_time = completed = violations = 0
    order = list(tasks.values()) if policy == "GridShift CP-SAT" else _task_order(list(tasks.values()), policy, workflow.horizon_start)
    for task in order:
        if task.completed_minutes >= task.duration_minutes:
            finishes[task.id] = workflow.horizon_start
            completed += 1
            continue
        dependencies_ready = max((finishes.get(dep, workflow.horizon_start) for dep in task.dependencies), default=workflow.horizon_start)
        resource_names = task.resources or ["household"]
        ready = max([workflow.horizon_start, dependencies_ready, *(resource_ready.get(name, workflow.horizon_start) for name in resource_names)])
        if proposed and task.id in proposed:
            ready = max(ready, proposed[task.id])
        finish, lost, idle, complete = _run_task(task, ready, outages, horizon_end)
        finishes[task.id] = finish
        for name in resource_names:
            resource_ready[name] = finish
        lost_work += lost
        idle_time += idle
        if complete:
            completed += 1
        if not complete or finish > task.deadline:
            violations += 1
    total = len(workflow.tasks)
    return {"policy": policy, "scenario_id": "same-input-scenario", "completed_tasks": completed,
            "completed_rate_pct": round(completed * 100 / total) if total else 0,
            "lost_work_minutes": lost_work, "idle_minutes": idle_time,
            "deadline_violations": violations}


def evaluate_scenario(workflow: Workflow) -> dict:
    """Compare dispatch policies on the same labeled scenario; no future prediction is claimed."""
    # The upcoming scenario events are simulator-only. Planning against them would leak future outage information.
    planning_workflow = workflow.model_copy(update={"outages": []})
    optimized = optimize_schedule(planning_workflow)
    optimized_starts = {item.task_id: item.start for item in optimized.placements if item.status == "scheduled"}
    rows = [_simulate(workflow, "GridShift CP-SAT", optimized_starts)]
    rows.extend(_simulate(workflow, policy) for policy in POLICIES[1:])
    scenario_material = {"horizon": workflow.horizon_start.isoformat(), "task_ids": [t.id for t in workflow.tasks],
                        "outages": [(o.start.isoformat(), o.end.isoformat(), o.status) for o in workflow.outages]}
    scenario_hash = hashlib.sha256(json.dumps(scenario_material, sort_keys=True).encode()).hexdigest()[:8]
    scenario_id = f"scenario-{scenario_hash}"
    for row in rows:
        row["scenario_id"] = scenario_id
    return {"label": "Illustrative simulation — not a measured impact result", "scenario_id": scenario_id,
            "scenario_description": "All policies plan from the same task set without future outage events. The simulator applies the same event list only when each event begins.",
            "policies": rows}
