from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import time
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from mangum import Mangum
from pydantic import ValidationError

from .backup import plan_backup
from .evaluation import evaluate_scenario
from .bots import router as bot_router
from .live import router as live_router
from .models import BackupSource, OutageWindow, ScheduleResult
from .reschedule import reschedule_for_outage
from .scheduler import optimize_schedule
from .validation import validate_workflow
from .voice import router as voice_router
from .calls import router as calls_router
from .notices import router as notices_router
from .scheduled import with_tasks

# Part of the cache key, so a deploy that changes scheduling does not serve plans from the old rules.
SCHEDULER_VERSION = "2"

app = FastAPI(title="GridShift API", version="1.0.0")
app.include_router(bot_router)
app.add_middleware(
    CORSMiddleware,
    allow_origins=os.getenv("ALLOWED_ORIGINS", "*").split(","),
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-Demo-Pin"],
)


def _cache_table():
    table_name = os.getenv("SCHEDULE_CACHE_TABLE")
    if not table_name:
        return None
    try:
        import boto3

        return boto3.resource("dynamodb").Table(table_name)
    except Exception:
        return None


def _cache_key(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(f"{SCHEDULER_VERSION}:{canonical}".encode("utf-8")).hexdigest()


def _cached_schedule(key: str) -> dict | None:
    table = _cache_table()
    if table is None:
        return None
    try:
        response = table.get_item(Key={"request_hash": key}, ConsistentRead=False)
        record = response.get("Item")
        if record and int(record.get("expires_at", 0)) > int(time.time()):
            return json.loads(record["schedule_json"])
    except Exception:
        return None
    return None


def _save_schedule(key: str, result: dict) -> None:
    table = _cache_table()
    if table is None:
        return
    try:
        table.put_item(Item={"request_hash": key, "expires_at": int(time.time()) + 12 * 60 * 60,
                             "schedule_json": json.dumps(result, separators=(",", ":"))})
    except Exception:
        # Caching is optional; a table/service issue must not block a fresh solve.
        return


def _historical_summary() -> dict:
    bucket = os.getenv("DATA_BUCKET")
    object_key = os.getenv("DATA_OBJECT_KEY", "datasets/trustbridge-summary.json")
    esmi_key = os.getenv("ESMI_DATA_OBJECT_KEY", "datasets/esmi-summary.json")
    summary = None
    if bucket:
        try:
            import boto3

            response = boto3.client("s3").get_object(Bucket=bucket, Key=object_key)
            summary = json.loads(response["Body"].read())
        except Exception:
            pass
    local_dir = Path(__file__).resolve().parent
    if not isinstance(summary, dict):
        local_file = local_dir / "trustbridge-summary.json"
        if local_file.exists():
            summary = json.loads(local_file.read_text(encoding="utf-8"))
    if not isinstance(summary, dict):
        raise HTTPException(status_code=503, detail="Historical summary is not available")

    esmi_summary = None
    if bucket:
        try:
            import boto3

            response = boto3.client("s3").get_object(Bucket=bucket, Key=esmi_key)
            esmi_summary = json.loads(response["Body"].read())
        except Exception:
            pass
    if not isinstance(esmi_summary, dict):
        local_esmi_file = local_dir / "esmi-summary.json"
        if local_esmi_file.exists():
            esmi_summary = json.loads(local_esmi_file.read_text(encoding="utf-8"))
    if isinstance(esmi_summary, dict):
        summary["esmi_sample"] = esmi_summary
    return summary


@app.get("/api/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "gridshift"}


@app.get("/api/data-summary")
def data_summary() -> dict:
    return _historical_summary()


@app.post("/api/optimize")
def optimize(payload: dict[str, Any]) -> dict:
    try:
        workflow = validate_workflow(payload)
    except (ValidationError, ValueError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    key = _cache_key(payload)
    cached = _cached_schedule(key)
    if cached is not None:
        return cached
    result = optimize_schedule(workflow).model_dump(mode="json")
    _save_schedule(key, result)
    return result


@app.post("/api/evaluate")
def evaluate(payload: dict[str, Any]) -> dict:
    try:
        workflow = validate_workflow(payload)
    except (ValidationError, ValueError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return evaluate_scenario(workflow)


@app.post("/api/reschedule")
def reschedule(payload: dict[str, Any]) -> dict:
    """Replan at an outage start and return checkpoint-preserved task progress."""
    try:
        workflow = validate_workflow(payload["workflow"])
        current = ScheduleResult.model_validate(payload["current_schedule"])
        outage = OutageWindow.model_validate(payload["outage"])
    except (KeyError, ValidationError, ValueError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    revised, schedule = reschedule_for_outage(workflow, current, outage)
    return {"workflow": revised.model_dump(mode="json"), "schedule": schedule.model_dump(mode="json")}


@app.post("/api/backup-plan")
def backup_plan(payload: dict[str, Any]) -> dict:
    """Recommend the shortest single backup run that saves deadlines during planned or confirmed cuts."""
    try:
        workflow = validate_workflow(payload["workflow"])
        backup = BackupSource.model_validate(payload["backup"])
    except KeyError as error:
        raise HTTPException(status_code=422, detail=f"missing field {error}") from error
    except (ValidationError, ValueError) as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return plan_backup(workflow, backup).model_dump(mode="json")


app.include_router(voice_router)
app.include_router(live_router)
app.include_router(calls_router)
app.include_router(notices_router)
handler = with_tasks(Mangum(app, lifespan="off"))
