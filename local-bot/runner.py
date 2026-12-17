"""Local GridShift chat bot runner: the real bot commands, with workspaces kept in a local file.

The deployed bot (backend/app/bots.py) stores workspaces in DynamoDB and moves messages through SQS. This
runner reuses its command handler unchanged and swaps only the storage functions, the same three the
backend tests replace, so the bot can run on one laptop without AWS. The WhatsApp bridge (bridge.mjs)
posts each incoming message here and sends the reply back.

    python local-bot/runner.py            # listens on http://127.0.0.1:8765

Commands that need the shared AWS store (link, pending) answer that they are unavailable locally.
"""
from __future__ import annotations

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "backend"))
sys.path.insert(0, str(HERE))

from fastapi import HTTPException  # noqa: E402
from app import bots  # noqa: E402
from friendly import Friendly  # noqa: E402

STORE = Path(os.getenv("GRIDSHIFT_LOCAL_STORE", HERE / "data" / "workspaces.json"))
PORT = int(os.getenv("GRIDSHIFT_LOCAL_PORT", "8765"))
_lock = threading.Lock()


def _read() -> dict:
    try:
        return json.loads(STORE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {}


def _write(data: dict) -> None:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STORE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    tmp.replace(STORE)


def _workspace(channel: str, user_id: str):
    item = _read().get(f"{channel}:{user_id}")
    return json.loads(json.dumps(item)) if item else None


def _save(channel: str, user_id: str, workspace: dict) -> None:
    data = _read()
    workspace["version"] = int(workspace.get("version", 0)) + 1
    workspace.setdefault("storage_key", f"{channel}:{user_id}")
    data[f"{channel}:{user_id}"] = {key: workspace.get(key) for key in
        ("workflow", "schedule", "draft", "delete_pending", "storage_key", "imported_report_count", "version")}
    _write(data)


def _delete(channel: str, user_id: str) -> bool:
    data = _read()
    existed = data.pop(f"{channel}:{user_id}", None) is not None
    _write(data)
    return existed


def _no_shared_store():
    raise HTTPException(status_code=503, detail="local")


# Swap only storage; every command, prompt and scheduling call is the deployed bot's own code.
bots._workspace = _workspace
bots._save = _save
bots._delete = _delete
bots._table = _no_shared_store
bots._pending_chat_reply = lambda *_: None


def _bot_command(user_id: str, text: str) -> dict:
    """One raw bot command (the deployed bot's own handler), shaped as {"text"} or {"image", "caption"}."""
    try:
        reply = bots.handle_message("whatsapp", user_id, text)
    except HTTPException as error:
        if error.detail == "local":
            return {"text": "That needs the online GridShift service, which this local version doesn't use."}
        return {"text": str(error.detail)}
    except Exception:  # never echo internals or chat content into the chat or logs
        return {"text": "Something went wrong there. Try again, or send menu."}
    if reply.startswith("__CHART__"):
        chart = json.loads(reply[len("__CHART__"):])
        return {"image": chart["image"], "caption": chart.get("caption", "")}
    return {"text": reply}


# Plain-language, bilingual layer on top of the bot. Each person's language choice is kept in a file.
PREFS = STORE.with_name("prefs.json")


def _load_prefs() -> dict:
    try:
        return json.loads(PREFS.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return {}


def _save_prefs(prefs: dict) -> None:
    PREFS.parent.mkdir(parents=True, exist_ok=True)
    PREFS.write_text(json.dumps(prefs, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


_friendly = Friendly(bot_for=lambda user: (lambda command: _bot_command(user, command)),
                     workspace_for=lambda user: _workspace("whatsapp", user), state={},
                     prefs=_load_prefs(), save_prefs=_save_prefs)


def reply_for(user_id: str, text: str) -> list[dict]:
    """Messages to send back for one incoming message."""
    with _lock:  # one message at a time keeps the file store and conversation state consistent
        try:
            return _friendly.handle(user_id, text)
        except Exception:
            return [{"text": "Something went wrong there. Send menu to start again. / कुछ गड़बड़ हो गई, दोबारा शुरू करने के लिए मेनू लिखें।"}]


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        if self.path != "/message":
            self.send_error(404)
            return
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            result = {"messages": reply_for(str(body["user"]), str(body["text"])[:4000])}
        except (KeyError, ValueError):
            self.send_error(400)
            return
        payload = json.dumps(result).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *_):  # keep chat content out of the console
        pass


if __name__ == "__main__":
    print(f"GridShift local bot runner on http://127.0.0.1:{PORT} (workspaces in {STORE})")
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
