"""Evening-before phone call about an announced power cut.

Finds tomorrow's cut for the shop's area, plans the bakery's day around it with the solver and
speaks a fixed Hindi message. Every time in the message comes from the notice or the solver.
Only the one number in Parameter Store is ever called, and never because of request content.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import http.client
import json
import logging
import os
import re
import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, StrictBool

from . import notices, voice
from .models import OutageWindow, Placement, Task, Workflow
from .scheduler import optimize_schedule
from .validation import validate_workflow
from .voice import IST

logger = logging.getLogger(__name__)

PLAN_ID = "demo-shop-tomorrow"
DEFAULT_AREA = "Sector 20, Rohini"
CALL_GAP_SECONDS = 120
CALL_LOCK_KEY = "call-ahead#last"
SARVAM_HOST = "apps.sarvam.ai"
SARVAM_TIMEOUT_SECONDS = 10

_ID = r"[A-Za-z0-9._-]{1,100}"
_PHONE = r"\+[1-9][0-9]{7,14}"
# Names under CALL_CONFIG_PREFIX in Parameter Store, with the form each value must take.
SETTINGS = {"api-key": r"[!-~]{8,500}", "recipient-number": _PHONE, "org-id": _ID, "workspace-id": _ID, "app-id": _ID,
            "app-version": r"[1-9][0-9]{0,8}", "connection-id": _ID, "agent-phone-number": _PHONE}

OPENS_AT = 8
OPEN_HOURS = 10
# The website's sample bakery day: id, English name, Hindi name, minutes, waits for, due (minutes after opening),
# priority, resources, needs power, checkpoint minutes.
BAKERY_JOBS = [
    ("prep", "Prep dough and ingredients", "आटा और सामान की तैयारी", 45, [], 180, 4, ["Asha"], False, 15),
    ("charge", "Charge POS and phone", "पेमेंट मशीन और फ़ोन की चार्जिंग", 30, [], 240, 3, ["Charger"], True, 15),
    ("bake", "Bake morning batch", "सुबह की बेकिंग", 90, ["prep"], 300, 5, ["Asha", "Oven"], True, 30),
    ("pack", "Pack online orders", "ऑनलाइन ऑर्डर की पैकिंग", 60, ["bake"], 420, 5, ["Asha"], False, 15),
    ("invoice", "Update supplier ledger", "सप्लायर का हिसाब", 45, [], 480, 2, ["Asha"], False, 15),
    ("deliver", "Hand off delivery orders", "ऑर्डर की डिलीवरी", 60, ["pack"], 540, 4, ["Delivery"], False, 30),
    ("messages", "Reply to customer messages", "ग्राहकों के मैसेज के जवाब", 30, [], 240, 3, ["Asha"], False, 15),
]
HINDI_JOBS = {job[0]: job[2] for job in BAKERY_JOBS}

HINDI_HOURS = ["बारह", "एक", "दो", "तीन", "चार", "पाँच", "छह", "सात", "आठ", "नौ", "दस", "ग्यारह"]
HINDI_MONTHS = ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"]
HINDI_PLACES = {"sector": "सेक्टर", "rohini": "रोहिणी"}


# Area matching

def _area_parts(text: str) -> tuple[set[str], set[str]]:
    """Split an area into sector numbers and other words, so "SEC-20" and "Sector 20" agree."""
    sectors: set[str] = set()

    def take(match: re.Match) -> str:
        sectors.update(number.lstrip("0") for number in re.findall(r"\d+", match[1]))
        return " "

    rest = re.sub(r"\bsec(?:tor|t)?s?[\s.:-]*(\d+\b(?:\s*(?:,|&|/|and)\s*\d+\b)*)", take, text.casefold())
    return sectors, set(re.findall(r"[a-z0-9]+", rest))


def area_matches(wanted: str, cut: dict) -> bool:
    wanted_sectors, wanted_words = _area_parts(wanted)
    sectors, words = _area_parts(cut["area"])
    words |= _area_parts(cut["district"])[1]
    return bool(wanted_sectors or wanted_words) and wanted_sectors <= sectors and wanted_words <= words


def tomorrows_cuts(area: str, now: datetime) -> tuple[list[dict], dict | None]:
    tomorrow = (now.astimezone(IST) + timedelta(days=1)).date().isoformat()
    day = next((item for item in notices.upcoming_cuts()["days"] if item["date"] == tomorrow), None)
    return ([cut for cut in day["cuts"] if area_matches(area, cut)] if day else []), day


def _windows(cuts: list[dict]) -> list[tuple[datetime, datetime]]:
    """Merge cuts that touch or overlap, so the message never repeats a time."""
    merged: list[tuple[datetime, datetime]] = []
    for start, end in sorted((datetime.fromisoformat(cut["start"]), datetime.fromisoformat(cut["end"])) for cut in cuts):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


# Planning

def bakery_day(windows: list[tuple[datetime, datetime]]) -> Workflow:
    opens = windows[0][0].astimezone(IST).replace(hour=OPENS_AT, minute=0, second=0, microsecond=0)
    tasks = [Task(id=job, title=title, duration_minutes=minutes, dependencies=after, deadline=opens + timedelta(minutes=due),
                  priority=priority, resources=resources, requires_electricity=power, checkpoint_minutes=checkpoint)
             for job, title, _, minutes, after, due, priority, resources, power, checkpoint in BAKERY_JOBS]
    # "confirmed" makes the solver treat the announced cut as power being off, not as advice.
    outages = [OutageWindow(id=f"announced-{index + 1}", start=start, end=end, status="confirmed",
                            source=notices.SOURCE_NAME, reason="Announced cut") for index, (start, end) in enumerate(windows)]
    workflow = Workflow(horizon_start=opens, horizon_hours=OPEN_HOURS, tasks=tasks, outages=outages)
    return validate_workflow(workflow.model_dump(mode="json"))


# Message

def hindi_time(value: datetime, daypart: bool = True) -> str:
    """Say a time the way people do, for example 8:30 as "सुबह साढ़े आठ बजे"."""
    value = value.astimezone(IST)
    hour, minute = value.hour, value.minute
    part = "सुबह" if 4 <= hour < 12 else "दोपहर" if 12 <= hour < 16 else "शाम" if 16 <= hour < 20 else "रात"
    name, following = HINDI_HOURS[hour % 12], HINDI_HOURS[(hour + 1) % 12]
    if minute == 0:
        words = f"{name} बजे"
    elif minute == 15:
        words = f"सवा {name} बजे"
    elif minute == 30:
        words = {1: "डेढ़ बजे", 2: "ढाई बजे"}.get(hour % 12, f"साढ़े {name} बजे")
    elif minute == 45:
        words = f"पौने {following} बजे"
    else:
        words = f"{name} बजकर {minute} मिनट"
    return f"{part} {words}" if daypart else words


def _hindi_range(start: datetime, end: datetime) -> str:
    first, last = hindi_time(start), hindi_time(end)
    if first.split()[0] == last.split()[0]:
        last = hindi_time(end, daypart=False)
    return f"{first} से {last} तक"


def _hindi_area(area: str) -> str:
    return re.sub(r"[A-Za-z]+", lambda match: HINDI_PLACES.get(match[0].casefold(), match[0]), area)


def _and(items: list[str], word: str) -> str:
    return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} {word} {items[-1]}"


def build_message(area: str, cuts: list[dict], day: dict, workflow: Workflow, placements: list[Placement]) -> dict:
    windows = _windows(cuts)
    tasks = {task.id: task for task in workflow.tasks}
    placed = sorted((item for item in placements if item.status == "scheduled"), key=lambda item: item.start)
    powered = [item for item in placed if tasks[item.task_id].requires_electricity]
    before = [item for item in powered if item.end <= windows[0][0]]
    after = [item for item in powered if item.end > windows[0][0]]
    late = [item.task_id for item in placed if item.end > tasks[item.task_id].deadline]
    late += [item.task_id for item in placements if item.status == "unscheduled"]
    # Jobs placed before the cut that could not still meet their deadline once the power returns.
    must_finish = [item.task_id for item in before
                   if windows[0][1] + timedelta(minutes=tasks[item.task_id].duration_minutes) > tasks[item.task_id].deadline]
    partly = all(re.match(r"part\b", cut["area"], re.IGNORECASE) for cut in cuts)
    date = windows[0][0].astimezone(IST)
    seen = datetime.fromisoformat(day["fetched_at"]).astimezone(IST)

    def english(ids: list[str]) -> str:
        return _and([tasks[job].title for job in ids], "and")

    def hindi(ids: list[str]) -> str:
        return _and([HINDI_JOBS[job] for job in ids], "और")

    def jobs(items: list[Placement]) -> tuple[str, str]:
        return ("; ".join(f"{HINDI_JOBS[item.task_id]}, {_hindi_range(item.start, item.end)}" for item in items),
                "; ".join(f"{tasks[item.task_id].title}, {voice._clock(item.start)} to {voice._clock(item.end)}" for item in items))

    off_hi = _and([_hindi_range(*window) for window in windows], "और")
    off_en = _and([f"{voice._clock(start)} to {voice._clock(end)}" for start, end in windows], "and")
    lines = [(f"नमस्ते आशा जी, मैं GridShift हूँ। टाटा पावर की सूचना के अनुसार कल, {date.day} {HINDI_MONTHS[date.month - 1]} को, "
              f"{_hindi_area(area)}{' के कुछ हिस्सों' if partly else ''} में {off_hi} बिजली बंद रहेगी।",
              f"Hello Asha, this is GridShift. According to Tata Power's notice, tomorrow, {date.day} {date:%B}, the power will be off "
              f"{'in parts of' if partly else 'in'} {area} from {off_en}.")]
    if day["status"] != "live":
        lines.append((f"यह जानकारी {seen.day} {HINDI_MONTHS[seen.month - 1]} को देखी गई सूचना से है।",
                      f"This is from a notice last seen on {seen.day} {seen:%B}."))
    if before:
        text = jobs(before)
        lines.append((f"बिजली जाने से पहले ये काम पूरे कर लीजिए: {text[0]}।", f"Finish these before the power goes: {text[1]}."))
    if len(must_finish) == 1:
        lines.append((f"{hindi(must_finish)} तब तक नहीं हुई, तो समय पर पूरी नहीं हो पाएगी।",
                      f"If {english(must_finish)} is not done by then, it will not finish on time."))
    elif must_finish:
        lines.append(("ये काम तब तक नहीं हुए, तो समय पर पूरे नहीं हो पाएँगे।",
                      "If these are not done by then, they will not finish on time."))
    if after:
        text = jobs(after)
        lines.append((f"बिजली से चलने वाले ये काम बाद में रखिए: {text[0]}।", f"Keep these electric jobs for later: {text[1]}."))
    if late:
        lines.append((f"इस योजना में भी इन कामों में देर होने का ख़तरा है: {hindi(late)}।",
                      f"Even with this plan, these jobs are at risk of being late: {english(late)}."))
    else:
        lines.append(("इस योजना से सब काम समय पर हो सकते हैं।",
                      "With this plan, every job can finish on time."))
    lines.append(("क्या मैं योजना दोबारा बताऊँ?", "Shall I repeat the plan?"))
    return {"message": " ".join(line[0] for line in lines), "message_english": " ".join(line[1] for line in lines),
            "power_off": off_en, "jobs_at_risk": [tasks[job].title for job in late],
            "plan": [{"title": tasks[item.task_id].title, "start": voice._clock(item.start), "end": voice._clock(item.end),
                      "needs_power": tasks[item.task_id].requires_electricity} for item in placed]}


# Settings, call limit and Sarvam

def _parameters() -> dict[str, str]:
    """Read the call settings from Parameter Store. Absent names are simply missing from the result."""
    prefix = os.getenv("CALL_CONFIG_PREFIX", "").rstrip("/")
    if not prefix:
        return {}
    import boto3

    names = [f"{prefix}/{name}" for name in SETTINGS]
    found = boto3.client("ssm").get_parameters(Names=names, WithDecryption=True)["Parameters"]
    return {item["Name"].removeprefix(f"{prefix}/"): item["Value"].strip() for item in found}


def call_settings() -> tuple[dict[str, str], list[str]]:
    """Return the settings and the names, never the values, of any that are missing or malformed."""
    try:
        values = _parameters()
    except Exception as error:
        logger.error("Call settings could not be read: %s", type(error).__name__)
        raise HTTPException(status_code=503, detail="Call settings could not be read from Parameter Store") from None
    return values, [name for name, form in SETTINGS.items() if not re.fullmatch(form, values.get(name, ""))]


def _claim_call() -> None:
    """Take the single call slot in DynamoDB before dialling, so two requests cannot both call."""
    now = int(time.time())
    try:
        table = voice._table()
        if table is None:
            raise HTTPException(status_code=503, detail="Calls need the DynamoDB table to enforce the call limit")
        table.put_item(Item={"request_hash": CALL_LOCK_KEY, "called_at": now, "expires_at": now + 24 * 60 * 60},
                       ConditionExpression="attribute_not_exists(request_hash) OR called_at <= :cutoff",
                       ExpressionAttributeValues={":cutoff": now - CALL_GAP_SECONDS})
    except HTTPException:
        raise
    except Exception as error:
        if getattr(error, "response", {}).get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            raise HTTPException(status_code=429, detail="A call was started in the last 2 minutes. Wait before trying again.",
                                headers={"Retry-After": str(CALL_GAP_SECONDS)}) from None
        logger.error("Call limit could not be checked: %s", type(error).__name__)
        raise HTTPException(status_code=503, detail="The call limit could not be checked, so no call was made") from None


def _post_to_sarvam(path: str, api_key: str, body: dict) -> tuple[int, bytes]:
    # http.client does not follow redirects, so the key and phone number only ever go to this host.
    connection = http.client.HTTPSConnection(SARVAM_HOST, timeout=SARVAM_TIMEOUT_SECONDS)
    try:
        connection.request("POST", path, body=json.dumps(body).encode(),
                           headers={"X-API-Key": api_key, "Content-Type": "application/json"})
        response = connection.getresponse()
        return response.status, response.read(20_000)
    finally:
        connection.close()


def start_call(settings: dict[str, str], spoken: dict) -> str | None:
    """Ask Sarvam to dial once and return its attempt id. Errors never include the request or Sarvam's reply."""
    body = {
        "app_config": {
            "app_id": settings["app-id"],
            "app_version": int(settings["app-version"]),
            "connection_config": {"connection_id": settings["connection-id"],
                                  "agent_phone_number": settings["agent-phone-number"]},
            "agent_variables": {
                "call_type": "evening_before",
                "call_message": spoken["message"],
                "power_off": spoken["power_off"],
                "tomorrow_plan": "; ".join(f"{job['title']}: {job['start']} to {job['end']}" for job in spoken["plan"]),
                "jobs_at_risk": ", ".join(spoken["jobs_at_risk"]) or "none",
            },
            "app_overrides": {"initial_bot_message": spoken["message"], "initial_language_name": "Hindi"},
        },
        "user_config": {"user_phone_number": settings["recipient-number"]},
    }
    path = f"/api/outbounds/v1/orgs/{settings['org-id']}/workspaces/{settings['workspace-id']}/outbounds"
    try:
        status, reply = _post_to_sarvam(path, settings["api-key"], body)
    except Exception as error:
        logger.error("Sarvam call request failed: %s", type(error).__name__)
        raise HTTPException(status_code=502, detail="No answer from Sarvam. The call may or may not have been placed, "
                                                    "so check Sarvam before trying again.") from None
    if not 200 <= status < 300:
        logger.error("Sarvam refused the call: HTTP %s", status)
        raise HTTPException(status_code=502, detail=f"Sarvam refused the call (HTTP {status})")
    try:
        attempt = json.loads(reply)["attempt_id"]
    except (ValueError, KeyError, TypeError):
        attempt = None
    logger.info("Sarvam accepted the evening-before call")
    return attempt if isinstance(attempt, str) and re.fullmatch(_ID, attempt) else None


# Entry points

class CallAheadRequest(BaseModel):
    # Unknown fields are refused so nobody can believe they sent a phone number.
    model_config = ConfigDict(extra="forbid")
    dry_run: StrictBool = True


def call_ahead(dry_run: bool) -> dict:
    area = os.getenv("CALL_AREA", "").strip() or DEFAULT_AREA
    settings, problems = call_settings()
    if problems and not dry_run:
        raise HTTPException(status_code=503, detail=f"Calls are not configured. Missing or invalid: {', '.join(problems)}")
    cuts, day = tomorrows_cuts(area, notices._now())
    result = {"ok": True, "dry_run": dry_run, "called": False, "area": area, "settings_needed": problems}
    if not cuts:
        return {**result, "reason": "no_matching_cut", "message": "", "message_english": "",
                "detail": f"No announced cut for {area} tomorrow, so no call is needed."}
    workflow = bakery_day(_windows(cuts))
    schedule = optimize_schedule(workflow, max_seconds=2.0)
    if not any(item.status == "scheduled" for item in schedule.placements):
        raise HTTPException(status_code=503, detail="Tomorrow could not be planned, so no call was made")
    spoken = build_message(area, cuts, day, workflow, schedule.placements)
    result.update(spoken, cuts=cuts, notice={"status": day["status"], "fetched_at": day["fetched_at"]})
    if dry_run:
        return result
    _claim_call()
    voice._save(PLAN_ID, workflow, schedule)
    return {**result, "called": True, "attempt_id": start_call(settings, spoken)}


def scheduled_call() -> dict:
    """7 PM trigger. Failures are logged and not raised, so nothing retries a call."""
    try:
        result = call_ahead(dry_run=False)
    except HTTPException as error:
        logger.error("Evening call was not made: %s", error.detail)
        return {"called": False, "detail": error.detail}
    logger.info("Evening call: %s", "started" if result["called"] else "not needed")
    return {"called": result["called"]}


router = APIRouter(prefix="/api/voice", dependencies=[Depends(voice.require_token)])


@router.post("/call-ahead")
def post_call_ahead(request: CallAheadRequest) -> dict:
    return call_ahead(request.dry_run)
