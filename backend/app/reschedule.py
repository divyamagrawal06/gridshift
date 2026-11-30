from datetime import datetime

from .models import OutageWindow, ScheduleResult, Workflow
from .scheduler import optimize_schedule


def reschedule_for_outage(workflow: Workflow, current: ScheduleResult, outage: OutageWindow) -> tuple[Workflow, ScheduleResult]:
    """Replan at an outage start, retaining only completed checkpoint work."""
    task_map = {task.id: task for task in workflow.tasks}
    updates: dict[str, int] = {}
    placements = {placement.task_id: placement for placement in current.placements}
    for task in workflow.tasks:
        placement = placements.get(task.id)
        if not placement or placement.status != "scheduled" or not (placement.start < outage.start < placement.end):
            continue
        worked = max(0, int((outage.start - placement.start).total_seconds() // 60))
        total_progress = task.completed_minutes + worked
        # Checkpointed units survive a power loss; uncheckpointed work is replayed.
        durable = (max(task.completed_minutes, (total_progress // task.checkpoint_minutes) * task.checkpoint_minutes)
                   if task.requires_electricity else total_progress)
        updates[task.id] = min(task.duration_minutes, durable)
    revised_tasks = [task.model_copy(update={"completed_minutes": updates.get(task.id, task.completed_minutes)}) for task in task_map.values()]
    revised_outages = [item for item in workflow.outages if item.id != outage.id] + [outage]
    replanned_input = workflow.model_copy(update={"horizon_start": outage.start, "tasks": revised_tasks, "outages": revised_outages})
    return replanned_input, optimize_schedule(replanned_input)
