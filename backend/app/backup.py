"""Find the shortest single backup-power run that saves the most deadlines during known cuts."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
import time

from ortools.sat.python import cp_model

from .models import BackupPlan, BackupSource, BackupWindow, FullCutRun, OutageWindow, ScheduleResult, TasksAtRisk, Workflow
from .scheduler import SLOT_MINUTES, SOLVED, ScheduleModel, build_schedule_model, greedy_starts, hint_starts, schedule_result, solution_starts, solve, solve_in_tiers

# API Gateway gives up at 29 s and a cold start takes a few seconds, so all solves share this budget.
SOLVE_BUDGET_SECONDS = 9.0
BASELINE_SHARE = 3 / 9
SEARCH_SHARE = 4 / 9


@dataclass
class Cut:
    """A merged power-off period in whole minutes from the start of the plan."""
    start: int
    end: int

    @property
    def minutes(self) -> int:
        return self.end - self.start


def merged_cuts(workflow: Workflow) -> list[Cut]:
    """Planned and confirmed outages that touch the plan, joined where they overlap or meet."""
    horizon = workflow.horizon_start
    cuts: list[Cut] = []
    for item in sorted((o for o in workflow.outages if o.status in ("planned", "confirmed")), key=lambda o: o.start):
        start = max(0, int((item.start - horizon).total_seconds() // 60))
        end = -int(-(item.end - horizon).total_seconds() // 60)
        if end <= 0 or start >= workflow.horizon_hours * 60:
            continue
        if cuts and start <= cuts[-1].end:
            cuts[-1].end = max(cuts[-1].end, end)
        else:
            cuts.append(Cut(start, end))
    return cuts


@dataclass
class RunVars:
    first: cp_model.IntVar
    last: cp_model.IntVar
    used: cp_model.IntVar
    minutes: cp_model.IntVar
    cut: Cut
    slot_minutes: int

    def window(self, solver: cp_model.CpSolver, horizon: datetime) -> BackupWindow | None:
        if not solver.Value(self.used):
            return None
        start = max(self.cut.start, solver.Value(self.first) * self.slot_minutes)
        end = min(self.cut.end, solver.Value(self.last) * self.slot_minutes)
        return BackupWindow(start=horizon + timedelta(minutes=start), end=horizon + timedelta(minutes=end))


def _add_backup_run(built: ScheduleModel, cuts: list[Cut], max_minutes: int) -> list[RunVars]:
    """Block electric work during every cut except inside one contiguous run within one cut.

    The run moves in whole slots and is trimmed to the cut where a cut starts or ends mid-slot.
    """
    model = built.model
    slot_minutes = built.slot_minutes
    electric = [built.variables[task.id].interval for task in built.workflow.tasks if task.requires_electricity and task.id in built.variables]
    blocks: list[cp_model.IntervalVar] = []
    runs: list[RunVars] = []
    for index, cut in enumerate(cuts):
        low = cut.start // slot_minutes
        high = min(built.slot_count, -(-cut.end // slot_minutes))
        first, last = (model.NewIntVar(low, high, f"run_{name}_{index}") for name in ("first", "last"))
        used, before, after, to_end = (model.NewBoolVar(f"run_{name}_{index}") for name in ("used", "before", "after", "to_end"))
        model.Add(last >= first + 1).OnlyEnforceIf(used)
        # Unused: the "before" block covers the whole cut.
        model.Add(first == high).OnlyEnforceIf(used.Not())
        model.Add(last == high).OnlyEnforceIf(used.Not())
        # Empty blocks are absent rather than zero-length, which no-overlap could treat as a conflict.
        model.Add(first >= low + 1).OnlyEnforceIf(before)
        model.Add(first == low).OnlyEnforceIf(before.Not())
        model.Add(last <= high - 1).OnlyEnforceIf(after)
        model.Add(last == high).OnlyEnforceIf(after.Not())
        blocks.append(model.NewOptionalIntervalVar(low, first - low, first, before, f"cut_before_{index}"))
        blocks.append(model.NewOptionalIntervalVar(last, high - last, high, after, f"cut_after_{index}"))
        model.Add(to_end + after == used)
        minutes = model.NewIntVar(0, min(max_minutes, (high - low) * slot_minutes), f"run_minutes_{index}")
        # before is false only when the run starts with the cut, to_end only when it lasts until the cut ends.
        trimmed_start = cut.start - low * slot_minutes
        trimmed_end = max(0, high * slot_minutes - cut.end)
        model.Add(minutes == slot_minutes * (last - first) - trimmed_start * (1 - before) - trimmed_end * to_end)
        runs.append(RunVars(first, last, used, minutes, cut, slot_minutes))
    model.AddAtMostOne(run.used for run in runs)
    for interval in electric:
        model.AddNoOverlap([interval, *blocks])
    return runs


def _at_risk(workflow: Workflow, schedule: ScheduleResult) -> TasksAtRisk:
    deadlines = {task.id: task.deadline for task in workflow.tasks}
    return TasksAtRisk(
        late_task_ids=[item.task_id for item in schedule.placements if item.status == "scheduled" and item.reason != "Completed" and item.end > deadlines[item.task_id]],
        unscheduled_task_ids=[item.task_id for item in schedule.placements if item.status == "unscheduled"])


def _cost(minutes: int, backup: BackupSource) -> float:
    return round(minutes * backup.cost_per_hour_inr / 60, 2)


def _full_cut(cut: Cut, horizon: datetime, backup: BackupSource) -> FullCutRun:
    minutes = min(cut.minutes, backup.max_runtime_minutes)
    return FullCutRun(cut_start=horizon + timedelta(minutes=cut.start), cut_end=horizon + timedelta(minutes=cut.end), runtime_minutes=minutes,
                      cost_inr=_cost(minutes, backup), limited_by_max_runtime=cut.minutes > backup.max_runtime_minutes)


def _clock(value: datetime) -> str:
    return value.strftime("%I:%M %p").lstrip("0")


def _rupees(value: float) -> str:
    return f"Rs {value:,.2f}".removesuffix(".00")


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def plan_backup(workflow: Workflow, backup: BackupSource, slot_minutes: int = SLOT_MINUTES, budget_seconds: float = SOLVE_BUDGET_SECONDS) -> BackupPlan:
    started = time.monotonic()
    horizon = workflow.horizon_start
    cuts = merged_cuts(workflow)
    # If these cuts happen, power is off: an advisory cut is as binding as a confirmed one here.
    cut_windows = [OutageWindow(id=f"cut-{index}", start=horizon + timedelta(minutes=cut.start), end=horizon + timedelta(minutes=cut.end), status="confirmed")
                   for index, cut in enumerate(cuts)]
    without = build_schedule_model(workflow.model_copy(update={"outages": cut_windows}), slot_minutes=slot_minutes)
    hint_starts(without, greedy_starts(without.workflow, without.slot_count, slot_minutes=slot_minutes))
    before, before_proven = solve_in_tiers(without, budget_seconds * BASELINE_SHARE)
    schedule_before = schedule_result(without, before, "Best schedule if electric work waits for the grid during every planned or confirmed cut.")
    risk_before = _at_risk(workflow, schedule_before)
    risky_before = [*risk_before.late_task_ids, *risk_before.unscheduled_task_ids]

    def finish(outcome: str, proven: bool, summary: str, schedule: ScheduleResult | None = None, window: BackupWindow | None = None, cut: Cut | None = None) -> BackupPlan:
        schedule = schedule or schedule_before
        minutes = int((window.end - window.start).total_seconds() // 60) if window else 0
        risk_after = _at_risk(workflow, schedule)
        risky_after = [*risk_after.late_task_ids, *risk_after.unscheduled_task_ids]
        compared = cut or max(cuts, key=lambda item: item.minutes, default=None)
        return BackupPlan(outcome=outcome, backup=backup, window=window, runtime_minutes=minutes, cost_inr=_cost(minutes, backup),
                          full_cut=_full_cut(compared, horizon, backup) if compared else None,
                          schedule_without_backup=schedule_before, schedule_with_backup=schedule,
                          at_risk_without_backup=risk_before, at_risk_with_backup=risk_after,
                          saved_task_ids=[item for item in risky_before if item not in risky_after],
                          newly_at_risk_task_ids=[item for item in risky_after if item not in risky_before],
                          proven_optimal=proven, summary=summary)

    still_at_risk = f" {_count(len(risky_before), 'task')} will still be late or unscheduled." if risky_before else ""
    if not cuts:
        return finish("no_outage", before_proven or not risky_before, f"No planned or confirmed power cut falls inside this plan, so no backup is needed.{still_at_risk}")
    if not risky_before:
        return finish("nothing_at_risk", True, "No backup needed. All work can still finish on time around the power cut.")

    with_backup = build_schedule_model(workflow.model_copy(update={"outages": []}), slot_minutes=slot_minutes)
    model = with_backup.model
    runs = _add_backup_run(with_backup, cuts, backup.max_runtime_minutes)
    runtime = sum(run.minutes for run in runs)
    on_time = sum(with_backup.on_time)
    if before.status in SOLVED:
        # Backup may only add to what the grid-only plan finishes, never drop a task to save another.
        model.Add(sum(with_backup.completion) >= before.total(without.completion))
        hint_starts(with_backup, solution_starts(without, before))
        for run in runs:
            model.AddHint(run.used, False)
    search = solve(with_backup, on_time * (backup.max_runtime_minutes + 1) - runtime, budget_seconds * SEARCH_SHARE)
    proven = before_proven and search.proven
    saves_more = search.status in SOLVED and search.total(with_backup.on_time) > before.total(without.on_time)
    if not saves_more:
        if proven:
            return finish("backup_does_not_help", True, f"Do not run the {backup.label}: no single run of up to {backup.max_runtime_minutes} minutes saves a deadline.{still_at_risk}")
        return finish("backup_does_not_help", False, f"No {backup.label} run that saves a deadline was found before the time limit, but the search did not finish.{still_at_risk}")

    # Keep that result, then tidy the rest of the schedule around it.
    best_runtime = search.solver.Value(runtime)
    model.Add(on_time >= search.total(with_backup.on_time))
    model.Add(runtime == best_runtime)
    hint_starts(with_backup, solution_starts(with_backup, search))
    for run in runs:
        for variable in (run.first, run.last, run.used):
            model.AddHint(variable, search.solver.Value(variable))
    tidy, _ = solve_in_tiers(with_backup, budget_seconds - (time.monotonic() - started))
    final = tidy if tidy.status in SOLVED else search
    run = next((item for item in runs if final.solver.Value(item.used)), None)
    window = run.window(final.solver, horizon) if run else None
    if window is None:
        # The grid-only search was cut short and this one found a better grid-only schedule.
        schedule_before = schedule_result(with_backup, final, "Best schedule found if electric work waits for the grid.")
        risk_before = _at_risk(workflow, schedule_before)
        risky_before = [*risk_before.late_task_ids, *risk_before.unscheduled_task_ids]
        return finish("backup_does_not_help", False, f"The best schedule found does not need the {backup.label}, but the search hit its time limit.")
    schedule_after = schedule_result(with_backup, final, "Electric work runs on the grid, or inside the one backup window during a cut.")
    risk_after = _at_risk(workflow, schedule_after)
    risky_after = {*risk_after.late_task_ids, *risk_after.unscheduled_task_ids}
    saved = len(set(risky_before) - risky_after)
    worse = len(risky_after - set(risky_before))
    full = _full_cut(run.cut, horizon, backup)
    parts = [f"Run the {backup.label} {_clock(window.start)} to {_clock(window.end)}{', not for the whole cut' if best_runtime < run.cut.minutes else ', the whole cut'}.",
             f"Cost about {_rupees(_cost(best_runtime, backup))} for {best_runtime} minutes.",
             f"Saves {_count(saved, 'deadline')}."]
    if full.runtime_minutes > best_runtime:
        parts.append(f"Running {'for its full ' + str(full.runtime_minutes) + '-minute limit' if full.limited_by_max_runtime else 'through the whole cut'} would cost about {_rupees(full.cost_inr)}.")
    if worse:
        parts.append(f"This makes {_count(worse, 'other task')} late or unscheduled.")
    if risky_after:
        parts.append(f"{_count(len(risky_after), 'task')} still at risk.")
    parts.append(f"This is the shortest run that saves this much work on a {slot_minutes}-minute grid." if proven
                 else "The search hit its time limit, so a shorter or better run may exist.")
    return finish("backup_recommended", proven, " ".join(parts), schedule_after, window, run.cut)
