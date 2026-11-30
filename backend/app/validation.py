from collections import defaultdict, deque
from typing import Any

from .models import Workflow


def validate_workflow(payload: dict[str, Any]) -> Workflow:
    workflow = Workflow.model_validate(payload)
    ids = [task.id for task in workflow.tasks]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate task id")
    task_ids = set(ids)
    graph: dict[str, list[str]] = defaultdict(list)
    indegree = {task_id: 0 for task_id in ids}
    tasks = {task.id: task for task in workflow.tasks}
    for task in workflow.tasks:
        if task.completed_minutes > task.duration_minutes:
            raise ValueError(f"completed_minutes exceeds duration for task {task.id}")
        if len(task.dependencies) != len(set(task.dependencies)):
            raise ValueError(f"duplicate dependency for task {task.id}")
        for dependency in task.dependencies:
            if dependency not in task_ids:
                raise ValueError(f"unknown dependency {dependency} for task {task.id}")
            if dependency == task.id:
                raise ValueError(f"workflow contains a cycle at task {task.id}")
            graph[dependency].append(task.id)
            indegree[task.id] += 1
    ready = deque(task_id for task_id, degree in indegree.items() if degree == 0)
    visited = 0
    while ready:
        current = ready.popleft()
        visited += 1
        for child in graph[current]:
            indegree[child] -= 1
            if indegree[child] == 0:
                ready.append(child)
    if visited != len(task_ids):
        raise ValueError("workflow contains a dependency cycle")
    for outage in workflow.outages:
        if outage.end <= outage.start:
            raise ValueError(f"outage {outage.id} end must be after start")
    return workflow
