from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
import time

from ortools.sat.python import cp_model

from .models import Placement, ScheduleResult, Task, Workflow

SLOT_MINUTES = 15
# Used by callers that replan every few minutes. Windows and progress then stay on the grid, so a plan
# that is being followed does not slip by a slot each time the day is planned again.
FINE_SLOT_MINUTES = 5
SOLVED = (cp_model.OPTIMAL, cp_model.FEASIBLE)


def _slot_at(horizon: datetime, instant: datetime, slot_minutes: int = SLOT_MINUTES) -> int:
    # Work ends on slot boundaries, so "ends by the floored slot" is exactly "ends by the deadline".
    return int((instant - horizon).total_seconds() // (slot_minutes * 60))


def _slot_after(horizon: datetime, instant: datetime, slot_minutes: int = SLOT_MINUTES) -> int:
    """First slot boundary at or after an instant; a partly cut slot counts as having no power."""
    return -int(-(instant - horizon).total_seconds() // (slot_minutes * 60))


def _remaining_slots(task: Task, slot_minutes: int = SLOT_MINUTES) -> int:
    remaining = max(0, task.duration_minutes - task.completed_minutes)
    return (remaining + slot_minutes - 1) // slot_minutes


@dataclass
class TaskVars:
    start: cp_model.IntVar
    end: cp_model.IntVar
    scheduled: cp_model.IntVar
    on_time: cp_model.IntVar
    interval: cp_model.IntervalVar


@dataclass
class ScheduleModel:
    """One CP-SAT model plus its objective tiers, most important first.

    ``completion``, ``on_time`` and ``lateness`` decide which work gets done and when it is due.
    The soft tiers only separate schedules that are equal on all of those, so they can never buy a
    missed deadline: least ``exposure`` to advisory planned cuts, then electric work early while the
    grid is on, then lower historical ``risk``, then everything else early. Old outage counts are not a
    forecast, so waiting for a calmer hour must not use up time while there is power.
    """
    workflow: Workflow
    slot_count: int
    model: cp_model.CpModel
    slot_minutes: int = SLOT_MINUTES
    variables: dict[str, TaskVars] = field(default_factory=dict)
    completion: list = field(default_factory=list)
    on_time: list = field(default_factory=list)
    lateness: list = field(default_factory=list)
    exposure: list = field(default_factory=list)
    risk: list = field(default_factory=list)
    electric_starts: list = field(default_factory=list)
    starts: list = field(default_factory=list)
    on_time_max: int = 0
    lateness_max: int = 0
    risk_max: int = 0

    def primary(self):
        """Completion, then on-time work, then lateness. Weights come from each lower tier's upper bound."""
        on_time_weight = self.lateness_max + 1
        completion_weight = on_time_weight * self.on_time_max + self.lateness_max + 1
        return (completion_weight * sum(self.completion) + on_time_weight * sum(self.on_time) - sum(self.lateness))

    def soft(self):
        starts_max = len(self.starts) * self.slot_count
        risk_weight = starts_max + 1
        electric_weight = risk_weight * self.risk_max + starts_max + 1
        exposure_weight = electric_weight * (len(self.electric_starts) * self.slot_count + 1)
        return (exposure_weight * sum(self.exposure) + electric_weight * sum(self.electric_starts)
                + risk_weight * sum(self.risk) + sum(self.starts))


@dataclass
class Solution:
    """A solver snapshot that stays readable after the model is changed and solved again."""
    solver: cp_model.CpSolver
    status: int

    @property
    def proven(self) -> bool:
        return self.status == cp_model.OPTIMAL

    def total(self, terms: list) -> int:
        return int(self.solver.Value(sum(terms))) if terms else 0


def build_schedule_model(workflow: Workflow, horizon_end: datetime | None = None, slot_minutes: int = SLOT_MINUTES) -> ScheduleModel:
    horizon = workflow.horizon_start
    slot_count = workflow.horizon_hours * 60 // slot_minutes
    if horizon_end is not None:
        slot_count = max(0, min(slot_count, _slot_at(horizon, horizon_end, slot_minutes)))
    model = cp_model.CpModel()
    built = ScheduleModel(workflow=workflow, slot_count=slot_count, model=model, slot_minutes=slot_minutes)
    task_by_id = {task.id: task for task in workflow.tasks}
    intervals_by_resource: dict[str, list[cp_model.IntervalVar]] = {}
    confirmed = [(_slot_at(horizon, item.start, slot_minutes), _slot_after(horizon, item.end, slot_minutes)) for item in workflow.outages if item.status == "confirmed"]
    planned = [(_slot_at(horizon, item.start, slot_minutes), _slot_after(horizon, item.end, slot_minutes)) for item in workflow.outages if item.status == "planned"]
    slot_risk = [int(max(0.0, workflow.historical_hourly_risk.get((horizon + timedelta(minutes=slot * slot_minutes)).hour, 0.0)) * 2) for slot in range(slot_count)]

    for task in workflow.tasks:
        duration = _remaining_slots(task, slot_minutes)
        last_start = slot_count - duration
        if duration == 0 or last_start < 0:
            continue
        start = model.NewIntVar(0, last_start, f"start_{task.id}")
        end = model.NewIntVar(duration, slot_count, f"end_{task.id}")
        scheduled = model.NewBoolVar(f"scheduled_{task.id}")
        on_time = model.NewBoolVar(f"on_time_{task.id}")
        interval = model.NewOptionalIntervalVar(start, duration, end, scheduled, f"interval_{task.id}")
        built.variables[task.id] = TaskVars(start, end, scheduled, on_time, interval)
        model.Add(start == 0).OnlyEnforceIf(scheduled.Not())
        for resource in set(task.resources):
            intervals_by_resource.setdefault(resource, []).append(interval)

        remaining_minutes = task.duration_minutes - task.completed_minutes
        built.completion.append(scheduled * (task.priority * 10_000 + min(4000, remaining_minutes)))

        deadline_slot = max(0, min(slot_count, _slot_at(horizon, task.deadline, slot_minutes)))
        model.AddImplication(on_time, scheduled)
        model.Add(end <= deadline_slot).OnlyEnforceIf(on_time)
        # Priority decides between competing deadlines; the +1 prefers more tasks when priorities tie.
        on_time_value = task.priority * 1000 + 1
        built.on_time.append(on_time * on_time_value)
        built.on_time_max += on_time_value
        late = model.NewIntVar(0, slot_count - deadline_slot, f"late_{task.id}")
        model.Add(late >= end - deadline_slot).OnlyEnforceIf(scheduled)
        built.lateness.append(late * task.priority)
        built.lateness_max += (slot_count - deadline_slot) * task.priority

        built.starts.append(start)
        if not task.requires_electricity:
            continue
        built.electric_starts.append(start)
        advisory: list[int] = []
        risk: list[tuple[int, int]] = []
        for slot in range(last_start + 1):
            finish = slot + duration
            if any(slot < cut_end and cut_start < finish for cut_start, cut_end in confirmed):
                model.Add(start != slot).OnlyEnforceIf(scheduled)
            if any(slot < cut_end and cut_start < finish for cut_start, cut_end in planned):
                advisory.append(slot)
            risk.append((slot, sum(slot_risk[slot:finish])))
        if advisory:
            # Planned reports are advisory: the slot stays feasible but carries a cost.
            exposed = model.NewBoolVar(f"exposed_{task.id}")
            for slot in advisory:
                model.Add(start != slot).OnlyEnforceIf(scheduled, exposed.Not())
            built.exposure.append(exposed)
        worst = max(cost for _, cost in risk)
        if worst:
            risk_cost = model.NewIntVar(0, worst, f"risk_{task.id}")
            model.AddAllowedAssignments([start, risk_cost], risk).OnlyEnforceIf(scheduled)
            built.risk.append(risk_cost)
            built.risk_max += worst

    for intervals in intervals_by_resource.values():
        model.AddNoOverlap(intervals)

    for task_id, task_vars in built.variables.items():
        for dependency_id in task_by_id[task_id].dependencies:
            if _remaining_slots(task_by_id[dependency_id], slot_minutes) == 0:
                continue
            dependency = built.variables.get(dependency_id)
            if dependency is None:
                model.Add(task_vars.scheduled == 0)
                continue
            model.AddImplication(task_vars.scheduled, dependency.scheduled)
            model.Add(dependency.end <= task_vars.start).OnlyEnforceIf(task_vars.scheduled)
    return built


def greedy_starts(workflow: Workflow, slot_count: int, rank: dict[str, int] | None = None, slot_minutes: int = SLOT_MINUTES) -> dict[str, int]:
    """Place tasks one by one (by rank, else earliest deadline) in the first slot that works.

    Used as a solver starting point, and as the replacement plan when no solver time is left.
    """
    horizon = workflow.horizon_start
    blocked: set[int] = set()
    for item in workflow.outages:
        if item.status == "confirmed":
            blocked.update(range(max(0, _slot_at(horizon, item.start, slot_minutes)), min(slot_count, _slot_after(horizon, item.end, slot_minutes))))
    ends = {task.id: 0 for task in workflow.tasks if _remaining_slots(task, slot_minutes) == 0}
    pending = {task.id: task for task in workflow.tasks if task.id not in ends}
    busy: dict[str, set[int]] = {}
    starts: dict[str, int] = {}
    unranked = len(workflow.tasks)
    while True:
        ready = [task for task in pending.values() if all(dependency in ends for dependency in task.dependencies)]
        if not ready:
            return starts
        task = min(ready, key=lambda item: ((rank or {}).get(item.id, unranked), item.deadline, -item.priority))
        del pending[task.id]
        duration = _remaining_slots(task, slot_minutes)
        taken = set().union(*(busy.get(name, set()) for name in task.resources), blocked if task.requires_electricity else set())
        earliest = max((ends[dependency] for dependency in task.dependencies), default=0)
        slot = next((s for s in range(earliest, slot_count - duration + 1) if taken.isdisjoint(range(s, s + duration))), None)
        if slot is None:
            continue
        starts[task.id] = slot
        ends[task.id] = slot + duration
        for name in task.resources:
            busy.setdefault(name, set()).update(range(slot, slot + duration))


def hint_starts(built: ScheduleModel, starts: dict[str, int]) -> None:
    built.model.ClearHints()
    for task_id, task_vars in built.variables.items():
        built.model.AddHint(task_vars.scheduled, task_id in starts)
        built.model.AddHint(task_vars.start, starts.get(task_id, 0))


def solution_starts(built: ScheduleModel, solution: Solution) -> dict[str, int]:
    return {task_id: solution.solver.Value(task_vars.start) for task_id, task_vars in built.variables.items() if solution.solver.Value(task_vars.scheduled)}


def solve(built: ScheduleModel, objective, seconds: float) -> Solution:
    built.model.Maximize(objective)
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = max(0.05, seconds)
    solver.parameters.num_search_workers = 8
    status = solver.Solve(built.model)
    if status == cp_model.UNKNOWN:
        # Out of time on a large plan: fall back to the hinted schedule instead of returning nothing.
        solver = cp_model.CpSolver()
        solver.parameters.fix_variables_to_their_hinted_value = True
        solver.parameters.max_time_in_seconds = 1.0
        status = solver.Solve(built.model)
        status = cp_model.FEASIBLE if status in SOLVED else cp_model.UNKNOWN
    return Solution(solver, status)


def solve_in_tiers(built: ScheduleModel, seconds: float) -> tuple[Solution, bool]:
    """Settle completion and deadlines first, then improve soft preferences without giving any of that back.

    Returns the best solution and whether its completion/deadline tiers were proven optimal.
    """
    if not built.variables:
        solution = solve(built, 0, seconds)
        return solution, solution.proven
    started = time.monotonic()
    first = solve(built, built.primary(), seconds * 0.7)
    if first.status not in SOLVED:
        return first, False
    model = built.model
    model.Add(sum(built.completion) >= first.total(built.completion))
    model.Add(sum(built.on_time) >= first.total(built.on_time))
    model.Add(sum(built.lateness) <= first.total(built.lateness))
    hint_starts(built, solution_starts(built, first))
    second = solve(built, -built.soft(), seconds - (time.monotonic() - started))
    if second.status not in SOLVED:
        return Solution(first.solver, cp_model.FEASIBLE), first.proven
    return (second if first.proven else Solution(second.solver, cp_model.FEASIBLE)), first.proven


def placements_from_starts(workflow: Workflow, starts: dict[str, int], slot_minutes: int = SLOT_MINUTES) -> list[Placement]:
    horizon = workflow.horizon_start
    task_by_id = {task.id: task for task in workflow.tasks}
    placements: list[Placement] = []
    for task in workflow.tasks:
        duration = _remaining_slots(task, slot_minutes)
        if duration == 0:
            placements.append(Placement(task_id=task.id, start=horizon, end=horizon, status="scheduled", reason="Completed", checkpoint_minutes=task.checkpoint_minutes))
        elif task.id in starts:
            start = horizon + timedelta(minutes=starts[task.id] * slot_minutes)
            placements.append(Placement(task_id=task.id, start=start, end=start + timedelta(minutes=duration * slot_minutes), status="scheduled", checkpoint_minutes=task.checkpoint_minutes))
        else:
            reason = "No feasible slot in planning horizon"
            if any(_remaining_slots(task_by_id[item], slot_minutes) > 0 and item not in starts for item in task.dependencies):
                reason = "Waiting for a dependency"
            elif task.requires_electricity and any(outage.status == "confirmed" for outage in workflow.outages):
                reason = "Power window is constrained by an outage"
            placements.append(Placement(task_id=task.id, start=horizon, end=horizon, status="unscheduled", reason=reason, checkpoint_minutes=task.checkpoint_minutes))
    return placements


def schedule_result(built: ScheduleModel, solution: Solution, explanation: str) -> ScheduleResult:
    solved = solution.status in SOLVED
    starts = solution_starts(built, solution) if solved else {}
    score = solution.total(built.completion) - 100 * solution.total(built.lateness) - solution.total(built.exposure + built.risk + built.starts) if solved else 0
    return ScheduleResult(solver_status=solution.solver.StatusName(solution.status), placements=placements_from_starts(built.workflow, starts, built.slot_minutes),
                          objective_score=score, explanation=explanation, generated_at=datetime.now(tz=built.workflow.horizon_start.tzinfo))


def optimize_schedule(workflow: Workflow, max_seconds: float = 3.0, horizon_end: datetime | None = None, slot_minutes: int = SLOT_MINUTES) -> ScheduleResult:
    """Solve a small household schedule with CP-SAT, on a 15-minute grid unless told otherwise."""
    built = build_schedule_model(workflow, horizon_end, slot_minutes)
    hint_starts(built, greedy_starts(workflow, built.slot_count, slot_minutes=slot_minutes))
    solution, _ = solve_in_tiers(built, max_seconds)
    return schedule_result(built, solution, f"CP-SAT on {slot_minutes}-minute slots. Finishing work and meeting deadlines come first; confirmed outages exclude electric work, "
                           "and avoiding planned outages, then using grid power early, then historical hour counts only choose between schedules with equal deadlines.")
