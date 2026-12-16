"""Run EventBridge tasks in the same Lambda that serves the API."""
from typing import Any, Callable

from . import calls, notices

TASKS = {"refresh-notices": notices.refresh, "call-ahead": calls.scheduled_call}


def with_tasks(http_handler: Callable[[dict, Any], dict]) -> Callable[[dict, Any], dict]:
    """API Gateway sets every top-level key of its own events, so a web request cannot name a task."""
    def handler(event: dict, context: Any) -> dict:
        if "gridshift_task" in event:
            return TASKS[event["gridshift_task"]]()
        return http_handler(event, context)

    return handler
