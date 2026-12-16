from datetime import datetime

from .models import OutageWindow, ScheduleResult, Task, Workflow
from .scheduler import optimize_schedule


def progress_at_cut(tasks: list[Task], current: ScheduleResult, instant: datetime) -> dict[str, tuple[int, int]]:
    """Return (kept, lost) minutes for tasks the current schedule started before power failed at ``instant``."""
    placements = {placement.task_id: placement for placement in current.placements}
    progress: dict[str, tuple[int, int]] = {}
    for task in tasks:
        placement = placements.get(task.id)
        if not placement or placement.status != "scheduled" or placement.start >= instant:
            continue
        worked = int((instant - placement.start).total_seconds() // 60)
        total = min(task.duration_minutes, task.completed_minutes + worked)
        if total >= task.duration_minutes or placement.end <= instant:
            progress[task.id] = (task.duration_minutes, 0)
            continue
        # Checkpointed units survive a power loss; uncheckpointed work is replayed.
        kept = max(task.completed_minutes, (total // task.checkpoint_minutes) * task.checkpoint_minutes) if task.requires_electricity else total
        progress[task.id] = (kept, total - kept)
    return progress


def reschedule_for_outage(workflow: Workflow, current: ScheduleResult, outage: OutageWindow) -> tuple[Workflow, ScheduleResult]:
    """Replan at an outage start, retaining finished tasks and completed checkpoint work."""
    # Keep the workspace's UTC offset: browsers send outage times in UTC, and hour-of-day risk is local.
    instant = max(outage.start, workflow.horizon_start).astimezone(workflow.horizon_start.tzinfo)
    progress = progress_at_cut(workflow.tasks, current, instant)
    revised_tasks = [task.model_copy(update={"completed_minutes": progress[task.id][0]}) if task.id in progress else task for task in workflow.tasks]
    revised_outages = [item for item in workflow.outages if item.id != outage.id] + [outage]
    replanned_input = workflow.model_copy(update={"horizon_start": instant, "tasks": revised_tasks, "outages": revised_outages})
    return replanned_input, optimize_schedule(replanned_input)
