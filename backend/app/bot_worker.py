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
    _begin_bot_transaction,
    _end_bot_transaction,
    _commit_bot_writes,
    _pending_reply,
    _dispatch_reply,
    _record_whatsapp_inbound,
    _provider_received_at,
    PermanentAttachmentError,
)


def handler(event: dict[str, Any], _context: Any) -> dict[str, list[dict[str, str]]]:
    failures = []
    records = event.get("Records", [])
    for index, record in enumerate(records):
        try:
            item = json.loads(record["body"])
            channel = item["channel"]
            payload = item["payload"]
            messages = _telegram_messages(payload) if channel == "telegram" else _whatsapp_messages(payload)
            for user_id, message_id, text in messages:
                if channel == "whatsapp":
                    _record_whatsapp_inbound(user_id, _provider_received_at(channel, payload, message_id))
                event_id = str(payload.get("update_id", message_id)) if channel == "telegram" else message_id
                lease_token = _claim_event(channel, event_id)
                if not lease_token:
                    # The transaction may have committed before an invocation
                    # died while enqueueing its SQS delivery.
                    reply = _pending_reply(channel, event_id)
                    if reply:
                        _dispatch_reply(reply)
                    continue
                token = _begin_bot_transaction()
                transaction_open = True
                try:
                    if text.startswith("__FILE__"):
                        try:
                            document = json.loads(text[len("__FILE__"):])
                        except (json.JSONDecodeError, TypeError):
                            reply = "File not imported. The attachment metadata is invalid. Send a CSV report or GridShift JSON export again."
                        except UnicodeDecodeError:
                            reply = "File not imported. The attachment metadata is not valid UTF-8."
                        else:
                            filename = str(document.get("filename", "upload")) if isinstance(document, dict) else ""
                            if not isinstance(document, dict) or not document.get("file_id") or not filename.lower().endswith((".csv", ".json")):
                                reply = "File not imported. Send a UTF-8 CSV report or a GridShift JSON workspace export."
                            else:
                                try:
                                    content = _download_document(document)
                                    if filename.lower().endswith(".csv"):
                                        reply = _import_csv(channel, user_id, content, filename)
                                    else:
                                        reply = handle_message(channel, user_id, "import " + content.decode("utf-8-sig"))
                                except PermanentAttachmentError as error:
                                    reply = f"File not imported. {error} Send a valid CSV report or GridShift JSON export."
                                except UnicodeDecodeError:
                                    reply = "File not imported. The JSON export is not valid UTF-8."
                    else:
                        reply = handle_message(channel, user_id, text)
                    _enqueue_reply(channel, user_id, reply, event_id)
                    _finish_event(channel, event_id, lease_token)
                    writes = _commit_bot_writes()
                    _end_bot_transaction(token)
                    transaction_open = False
                    pending = _pending_reply(channel, event_id)
                    if pending:
                        _dispatch_reply(pending)
                except Exception:
                    if transaction_open:
                        _end_bot_transaction(token)
                        _release_event(channel, event_id, lease_token)
                    raise
        except Exception:
            # For FIFO batches, stop after the first failure so later messages
            # cannot be acknowledged ahead of the failed message.
            failures.extend({"itemIdentifier": pending["messageId"]} for pending in records[index:])
            break
    return {"batchItemFailures": failures}
