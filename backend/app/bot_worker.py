"""SQS worker that executes queued provider updates and sends bot replies."""

from __future__ import annotations

import json
from typing import Any

from .bots import (
    _claim_event,
    _download_document,
    _finish_event,
    _import_csv,
    _release_event,
    _enqueue_reply,
    _telegram_messages,
    _whatsapp_messages,
    handle_message,
)


def handler(event: dict[str, Any], _context: Any) -> dict[str, list[dict[str, str]]]:
    failures = []
    for record in event.get("Records", []):
        try:
            item = json.loads(record["body"])
            channel = item["channel"]
            payload = item["payload"]
            messages = _telegram_messages(payload) if channel == "telegram" else _whatsapp_messages(payload)
            for user_id, message_id, text in messages:
                event_id = str(payload.get("update_id", message_id)) if channel == "telegram" else message_id
                if not _claim_event(channel, event_id):
                    continue
                try:
                    if text.startswith("__FILE__"):
                        document = json.loads(text[len("__FILE__"):])
                        filename = str(document.get("filename", "upload"))
                        content = _download_document(document)
                        if filename.lower().endswith(".csv"):
                            reply = _import_csv(channel, user_id, content, filename)
                        elif filename.lower().endswith(".json"):
                            reply = handle_message(channel, user_id, "import " + content.decode("utf-8-sig"))
                        else:
                            reply = "File not imported. Send a UTF-8 CSV report or a GridShift JSON workspace export."
                    else:
                        reply = handle_message(channel, user_id, text)
                    _enqueue_reply(channel, user_id, reply, event_id)
                    _finish_event(channel, event_id)
                except Exception:
                    _release_event(channel, event_id)
                    raise
        except Exception:
            failures.append({"itemIdentifier": record["messageId"]})
    return {"batchItemFailures": failures}
