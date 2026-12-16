from datetime import datetime, timedelta
import hashlib
import json
import time

from .models import OutageWindow, ScheduleResult, Task, Workflow
from .reschedule import progress_at_cut
from .scheduler import SLOT_MINUTES, greedy_starts, optimize_schedule, placements_from_starts

POLICIES = ("GridShift CP-SAT", "FIFO", "Earliest deadline first", "Electricity-aware greedy")
SOLVE_BUDGET_SECONDS = 9.0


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
        idle += max(0, int((min(outage.end, horizon_end) - current).total_seconds() // 60))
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


def _row(workflow: Workflow, policy: str, finishes: dict[str, datetime], lost_work: int, idle_time: int) -> dict:
    total = len(workflow.tasks)
    return {"policy": policy, "scenario_id": "same-input-scenario", "completed_tasks": len(finishes),
            "completed_rate_pct": round(len(finishes) * 100 / total) if total else 0,
            "lost_work_minutes": lost_work, "idle_minutes": idle_time,
            "deadline_violations": sum(1 for task in workflow.tasks if task.id not in finishes or finishes[task.id] > task.deadline)}


def _simulate(workflow: Workflow, policy: str, outages: list[OutageWindow]) -> dict:
    """Run a fixed-order dispatch rule: each task starts once its dependencies and resources are free."""
    horizon_end = workflow.horizon_start + timedelta(hours=workflow.horizon_hours)
    ends: dict[str, datetime] = {}
    finishes: dict[str, datetime] = {}
    resource_ready: dict[str, datetime] = {}
    lost_work = idle_time = 0
    for task in _task_order(workflow.tasks, policy, workflow.horizon_start):
        if task.completed_minutes >= task.duration_minutes:
            ends[task.id] = finishes[task.id] = workflow.horizon_start
            continue
        ready = max([workflow.horizon_start, *(ends[dep] for dep in task.dependencies), *(resource_ready.get(name, workflow.horizon_start) for name in task.resources)])
        finish, lost, idle, complete = _run_task(task, ready, outages, horizon_end)
        ends[task.id] = finish
        for name in task.resources:
            resource_ready[name] = finish
        lost_work += lost
        idle_time += idle
        if complete:
            finishes[task.id] = finish
    return _row(workflow, policy, finishes, lost_work, idle_time)


def _waiting_minutes(workflow: Workflow, outages: list[OutageWindow], runs: list[tuple[Task, datetime, datetime]], finishes: dict[str, datetime]) -> int:
    """Minutes an electric task was ready, with its resources otherwise unused, but had no power.

    This is what the fixed-order rules count as idle, so time spent on other work during a cut is not idle.
    """
    horizon = workflow.horizon_start
    horizon_minutes = workflow.horizon_hours * 60

    def at(instant: datetime) -> int:
        return max(0, min(horizon_minutes, int((instant - horizon).total_seconds() // 60)))

    last_start = {task.id: at(start) for task, start, _ in runs}
    electric = sorted((task for task in workflow.tasks if task.requires_electricity and task.completed_minutes < task.duration_minutes),
                      key=lambda task: last_start.get(task.id, horizon_minutes))
    waiting = 0
    for minute in sorted({minute for item in outages for minute in range(at(item.start), at(item.end))}):
        used = {name for task, start, end in runs if at(start) <= minute < at(end) for name in task.resources}
        for task in electric:
            if task.id in finishes and at(finishes[task.id]) <= minute:
                continue
            if any(dep not in finishes or at(finishes[dep]) > minute for dep in task.dependencies) or used.intersection(task.resources):
                continue
            waiting += 1
            used.update(task.resources)
    return waiting


def _simulate_gridshift(workflow: Workflow, outages: list[OutageWindow]) -> tuple[dict, bool]:
    """Plan without any upcoming cut, then replan at each cut start knowing only the cuts that have begun."""
    started = time.monotonic()
    horizon_end = workflow.horizon_start + timedelta(hours=workflow.horizon_hours)
    cuts = [item.model_copy(update={"status": "confirmed"}) for item in outages if item.end > workflow.horizon_start and item.start < horizon_end]
    decisions = sorted({workflow.horizon_start, *(max(item.start, workflow.horizon_start) for item in cuts)})
    tasks = list(workflow.tasks)
    finishes = {task.id: workflow.horizon_start for task in tasks if task.completed_minutes >= task.duration_minutes}
    runs: list[tuple[Task, datetime, datetime]] = []
    rank: dict[str, int] = {}
    lost_work = 0
    always_solved = True
    for now, until in zip(decisions, [*decisions[1:], horizon_end]):
        known = [item for item in cuts if item.start <= now < item.end]
        planning = workflow.model_copy(update={"horizon_start": now, "tasks": tasks, "outages": known})
        seconds = min(3.0, SOLVE_BUDGET_SECONDS - (time.monotonic() - started))
        plan = optimize_schedule(planning, seconds, horizon_end) if seconds > 0.2 else None
        if plan is None or plan.solver_status not in ("OPTIMAL", "FEASIBLE"):
            always_solved = False
            slots = int((horizon_end - now).total_seconds() // (SLOT_MINUTES * 60))
            plan = ScheduleResult(solver_status="FALLBACK", placements=placements_from_starts(planning, greedy_starts(planning, slots, rank)),
                                  objective_score=0, explanation="Kept the previous order around known cuts.", generated_at=now)
        planned = sorted((item for item in plan.placements if item.status == "scheduled"), key=lambda item: item.start)
        rank = {item.task_id: index for index, item in enumerate(planned)}
        task_by_id = {task.id: task for task in tasks}
        for item in planned:
            task = task_by_id[item.task_id]
            if task.id in finishes or item.start >= until:
                continue
            finish = item.start + timedelta(minutes=task.duration_minutes - task.completed_minutes)
            runs.append((task, item.start, min(finish, until)))
            if finish <= until:
                finishes[task.id] = finish
        if until < horizon_end:
            progress = progress_at_cut(tasks, plan, until)
            lost_work += sum(lost for _, lost in progress.values())
            tasks = [task.model_copy(update={"completed_minutes": progress[task.id][0]}) if task.id in progress else task for task in tasks]
    return _row(workflow, POLICIES[0], finishes, lost_work, _waiting_minutes(workflow, outages, runs, finishes)), always_solved


def evaluate_scenario(workflow: Workflow) -> dict:
    """Compare dispatch policies on the same labeled scenario; no future prediction is claimed."""
    # Scenario events belong to the simulator; a policy only ever receives those that have already begun.
    outages = [item for item in workflow.outages if item.status in ("historical", "confirmed")]
    gridshift, always_solved = _simulate_gridshift(workflow, outages)
    rows = [gridshift, *(_simulate(workflow, policy, outages) for policy in POLICIES[1:])]
    scenario_material = {"horizon": workflow.horizon_start.isoformat(), "task_ids": [t.id for t in workflow.tasks],
                        "outages": [(o.start.isoformat(), o.end.isoformat(), o.status) for o in workflow.outages]}
    scenario_hash = hashlib.sha256(json.dumps(scenario_material, sort_keys=True).encode()).hexdigest()[:8]
    scenario_id = f"scenario-{scenario_hash}"
    for row in rows:
        row["scenario_id"] = scenario_id
    description = ("All policies start from the same task set and none sees an outage before it begins. "
                   "GridShift replans when an outage begins: it then knows that outage's end time, may move unfinished work around it, and keeps completed checkpoints. "
                   "FIFO, earliest deadline first and electricity-aware greedy follow the order they fixed at the start; an electric task waits for power and resumes from its last checkpoint.")
    if not always_solved:
        description += " The solver time limit was reached, so some GridShift replans kept the previous order instead of solving again."
    return {"label": "Illustrative simulation — not a measured impact result", "scenario_id": scenario_id,
            "scenario_description": description,
            "policies": rows}
