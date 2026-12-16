"""SQS worker that delivers durable bot replies to channel APIs."""

from __future__ import annotations

import json
from typing import Any

from .bots import _send


def handler(event: dict[str, Any], _context: Any) -> dict[str, list[dict[str, str]]]:
    failures = []
    for record in event.get("Records", []):
        try:
            item = json.loads(record["body"])
            _send(item["channel"], item["user_id"], item["text"])
        except Exception:
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}
