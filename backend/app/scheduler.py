from datetime import datetime, timedelta

from ortools.sat.python import cp_model

from .models import Placement, ScheduleResult, Workflow

SLOT_MINUTES = 15


def _slot_at(horizon: datetime, instant: datetime) -> int:
    return int((instant - horizon).total_seconds() // (SLOT_MINUTES * 60))


def _overlaps(start: datetime, end: datetime, outage_start: datetime, outage_end: datetime) -> bool:
    return start < outage_end and outage_start < end


def optimize_schedule(workflow: Workflow, max_seconds: float = 3.0) -> ScheduleResult:
    """Solve a small household schedule on a 15-minute grid with CP-SAT."""
    horizon = workflow.horizon_start
    slot_count = workflow.horizon_hours * 60 // SLOT_MINUTES
    model = cp_model.CpModel()
    tasks = workflow.tasks
    task_by_id = {task.id: task for task in tasks}
    variables: dict[str, tuple[cp_model.IntVar, cp_model.IntVar, cp_model.BoolVar, cp_model.IntervalVar, int]] = {}
    intervals_by_resource: dict[str, list[cp_model.IntervalVar]] = {}
    scheduled_terms = []
    cost_terms = []

    for task in tasks:
        remaining_minutes = max(0, task.duration_minutes - task.completed_minutes)
        duration_slots = max(1, (remaining_minutes + SLOT_MINUTES - 1) // SLOT_MINUTES)
        if remaining_minutes == 0:
            continue
        max_start = slot_count - duration_slots
        if max_start < 0:
            scheduled = model.NewBoolVar(f"scheduled_{task.id}")
            model.Add(scheduled == 0)
            start_slot = model.NewIntVar(0, max(0, slot_count), f"start_{task.id}")
            end_slot = model.NewIntVar(0, max(0, slot_count), f"end_{task.id}")
            interval = model.NewOptionalIntervalVar(start_slot, duration_slots, end_slot, scheduled, f"interval_{task.id}")
            variables[task.id] = (start_slot, end_slot, scheduled, interval, duration_slots)
            continue
        scheduled = model.NewBoolVar(f"scheduled_{task.id}")
        start_slot = model.NewIntVar(0, max_start, f"start_{task.id}")
        end_slot = model.NewIntVar(duration_slots, slot_count, f"end_{task.id}")
        model.Add(start_slot == 0).OnlyEnforceIf(scheduled.Not())
        interval = model.NewOptionalIntervalVar(start_slot, duration_slots, end_slot, scheduled, f"interval_{task.id}")
        variables[task.id] = (start_slot, end_slot, scheduled, interval, duration_slots)
        scheduled_terms.append(scheduled * (task.priority * 10_000 + min(4000, remaining_minutes)))
        cost_terms.append(start_slot)
        for resource in set(task.resources):
            intervals_by_resource.setdefault(resource, []).append(interval)

        confirmed = [outage for outage in workflow.outages if outage.status == "confirmed"]
        planned = [outage for outage in workflow.outages if outage.status == "planned"]
        risk_by_start: list[tuple[int, int]] = []
        latest_deadline = task.deadline
        deadline_slot = max(0, min(slot_count, _slot_at(horizon, latest_deadline)))
        for start in range(max_start + 1):
            start_dt = horizon + timedelta(minutes=start * SLOT_MINUTES)
            end_dt = start_dt + timedelta(minutes=duration_slots * SLOT_MINUTES)
            if task.requires_electricity and any(_overlaps(start_dt, end_dt, item.start, item.end) for item in confirmed):
                model.Add(start_slot != start).OnlyEnforceIf(scheduled)
            # Planned reports are advisory: retain a feasible slot but attach a cost.
            planned_cost = 250 if task.requires_electricity and any(_overlaps(start_dt, end_dt, item.start, item.end) for item in planned) else 0
            late_slots = max(0, start + duration_slots - deadline_slot)
            hour_cost = 0
            if task.requires_electricity:
                for offset in range(duration_slots):
                    hour = (start_dt + timedelta(minutes=offset * SLOT_MINUTES)).hour
                    hour_cost += int(max(0.0, workflow.historical_hourly_risk.get(hour, 0.0)) * 2)
            risk_by_start.append((start, planned_cost + hour_cost + late_slots * task.priority * 100))
        if risk_by_start:
            risk_var = model.NewIntVar(0, max(cost for _, cost in risk_by_start), f"risk_{task.id}")
            model.AddAllowedAssignments([start_slot, risk_var], risk_by_start).OnlyEnforceIf(scheduled)
            cost_terms.append(risk_var)

    for tasks_on_resource in intervals_by_resource.values():
        model.AddNoOverlap(tasks_on_resource)

    for task in tasks:
        if task.id not in variables:
            continue
        start_slot, end_slot, scheduled, _interval, _duration = variables[task.id]
        for dependency_id in task.dependencies:
            dependency = task_by_id[dependency_id]
            if dependency.completed_minutes >= dependency.duration_minutes:
                continue
            dep_vars = variables.get(dependency_id)
            if dep_vars is None:
                model.Add(scheduled == 0)
                continue
            dep_start, dep_end, dep_scheduled, _dep_interval, _dep_duration = dep_vars
            model.Add(dep_scheduled == 1).OnlyEnforceIf(scheduled)
            model.Add(dep_end <= start_slot).OnlyEnforceIf(scheduled)

    if scheduled_terms:
        model.Maximize(sum(scheduled_terms) - sum(cost_terms))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max_seconds
    solver.parameters.num_search_workers = 8
    status_code = solver.Solve(model)
    placements: list[Placement] = []
    for task in tasks:
        if task.completed_minutes >= task.duration_minutes:
            placements.append(Placement(task_id=task.id, start=horizon, end=horizon, status="scheduled", reason="Completed", checkpoint_minutes=task.checkpoint_minutes))
            continue
        values = variables.get(task.id)
        if values and status_code in (cp_model.OPTIMAL, cp_model.FEASIBLE) and solver.Value(values[2]):
            start_dt = horizon + timedelta(minutes=solver.Value(values[0]) * SLOT_MINUTES)
            end_dt = horizon + timedelta(minutes=solver.Value(values[1]) * SLOT_MINUTES)
            placements.append(Placement(task_id=task.id, start=start_dt, end=end_dt, status="scheduled", checkpoint_minutes=task.checkpoint_minutes))
        else:
            reason = "No feasible slot in planning horizon"
            if task.dependencies and any(task_by_id[d].completed_minutes < task_by_id[d].duration_minutes and (d not in variables or (status_code in (cp_model.OPTIMAL, cp_model.FEASIBLE) and not solver.Value(variables[d][2]))) for d in task.dependencies):
                reason = "Waiting for a dependency"
            elif task.requires_electricity and any(outage.status == "confirmed" for outage in workflow.outages):
                reason = "Power window is constrained by a confirmed outage"
            placements.append(Placement(task_id=task.id, start=horizon, end=horizon, status="unscheduled", reason=reason, checkpoint_minutes=task.checkpoint_minutes))
    status = solver.StatusName(status_code)
    score = int(solver.ObjectiveValue()) if status_code in (cp_model.OPTIMAL, cp_model.FEASIBLE) else 0
    return ScheduleResult(solver_status=status, placements=placements, objective_score=score,
                          explanation="CP-SAT on 15-minute slots; confirmed outages exclude electric work, planned outages are advisory, and historical hour counts add a soft exposure cost.",
                          generated_at=datetime.now(tz=horizon.tzinfo))
