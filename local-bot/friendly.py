"""A plain-language front for the GridShift chat bot.

The bot (backend/app/bots.py) understands commands such as `task add <JSON>` and shows ISO timestamps.
This layer lets a shop owner chat normally: a numbered menu, everyday phrases ("power gone", "bijli
gayi", "plan my day"), short guided questions with answers like "45 min" or "5 pm", and replies with
readable times. It builds the bot's own commands underneath, so all planning is still the bot's.
"""
from __future__ import annotations

import json
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Callable

IST = timezone(timedelta(hours=5, minutes=30))
Bot = Callable[[str], dict]  # sends one bot command, returns {"text": ...} or {"image": ..., "caption": ...}

MENU = (
    "*GridShift* plans your day around power cuts.\n\n"
    "Reply with a number:\n"
    "*1*  Plan my day\n"
    "*2*  What should I do now?\n"
    "*3*  Power just went\n"
    "*4*  A power cut is coming later\n"
    "*5*  Add a job\n"
    "*6*  See my jobs\n"
    "*7*  See the plan as a picture\n"
    "*8*  Try a sample bakery day\n"
    "*9*  More options\n\n"
    "You can also just type, like _plan my day_ or _bijli gayi_. Send *menu* any time."
)
MORE = (
    "*More options*\n"
    "*remove* — remove a job\n"
    "*what if* — try a power cut without changing your plan\n"
    "*compare* — how GridShift compares with simpler ways of ordering the day\n"
    "*cuts* — power cuts you've told me about\n"
    "*reset* — delete everything and start fresh\n"
    "*cancel* — stop what you're doing\n"
    "*commands* — the full command list"
)

PHRASES = [  # (words or phrase, action); checked in order, whole-message or leading match
    (("hi", "hello", "hey", "hii", "namaste", "menu", "start", "options", "0"), "menu"),
    (("1", "plan", "plan my day", "make a plan", "plan the day", "optimize", "my day"), "plan"),
    (("2", "now", "what now", "what next", "next", "what should i do", "what should i do now", "kya karu", "ab kya"), "now"),
    (("3", "power gone", "power went", "power cut", "power is gone", "no power", "light gone", "lights gone",
      "bijli gayi", "bijli chali gayi", "light chali gayi", "current gone", "outage"), "cut_now"),
    (("4", "cut later", "planned cut", "power cut later", "power cut coming", "cut coming", "scheduled cut"), "cut_later"),
    (("5", "add", "add job", "add a job", "add task", "new job", "new task"), "add"),
    (("6", "jobs", "my jobs", "tasks", "list"), "jobs"),
    (("7", "picture", "chart", "plan picture", "show plan", "image", "schedule chart"), "chart"),
    (("8", "demo", "sample", "try", "example"), "demo"),
    (("9", "more", "more options"), "more"),
    (("remove", "delete job", "remove job", "remove task"), "remove"),
    (("what if", "simulate", "try a cut"), "simulate"),
    (("compare", "evaluate"), "compare"),
    (("cuts", "outages", "power cuts"), "cuts"),
    (("reset", "start over", "delete everything"), "reset"),
    (("power back", "power is back", "bijli aa gayi", "light aa gayi", "current back"), "back"),
    (("commands", "help"), "commands"),
    (("cancel", "stop", "nevermind", "never mind"), "cancel"),
    (("thanks", "thank you", "ok", "okay", "great", "👍", "dhanyavad", "shukriya"), "thanks"),
]


def _match(text: str) -> str | None:
    """Exact phrase first; otherwise the longest phrase found in the message (so "power cut now" is a cut, not "now")."""
    clean = re.sub(r"[^\w\s']", " ", text.lower()).strip()
    clean = re.sub(r"\s+", " ", clean)
    for words, action in PHRASES:
        if clean in words:
            return action
    best, best_len = None, 0
    for words, action in PHRASES:
        for w in words:
            if len(w) > 2 and not w.isdigit() and f" {w} " in f" {clean} " and len(w) > best_len:
                best, best_len = action, len(w)
    return best


# ---- parsing everyday answers -------------------------------------------------------------------

def parse_minutes(text: str) -> int | None:
    """'45', '45 min', '1.5 hours', '1h 30m', 'half an hour', 'an hour' -> minutes."""
    t = text.lower().replace("half an hour", "30 min").replace("an hour", "1 hour").replace("half hour", "30 min")
    hours = re.search(r"(\d+(?:\.\d+)?)\s*(h|hr|hrs|hour|hours|ghanta|ghante)\b", t)
    mins = re.search(r"(\d+)\s*(m|min|mins|minute|minutes)\b", t)
    if hours or mins:
        total = (float(hours.group(1)) * 60 if hours else 0) + (int(mins.group(1)) if mins else 0)
        return int(round(total)) or None
    bare = re.fullmatch(r"\s*(\d+(?:\.\d+)?)\s*", t)
    if bare:
        value = float(bare.group(1))
        return int(value * 60) if value <= 12 and "." in bare.group(1) else int(value)
    return None


def parse_clock(text: str, now: datetime) -> datetime | None:
    """'5 pm', '5:30pm', '17:00', 'tomorrow 11 am', 'in 2 hours' -> an IST datetime (next occurrence)."""
    t = text.lower().strip()
    rel = re.search(r"in\s+(.+)", t)
    if rel and (m := parse_minutes(rel.group(1))):
        return now + timedelta(minutes=m)
    if t in {"now", "abhi", "right now"}:
        return now
    m = re.search(r"(\d{1,2})(?::|\.)?(\d{2})?\s*(am|pm|a\.m\.|p\.m\.)?", t)
    if not m:
        return None
    hour, minute = int(m.group(1)), int(m.group(2) or 0)
    half = (m.group(3) or "").replace(".", "")
    if half == "pm" and hour < 12:
        hour += 12
    if half == "am" and hour == 12:
        hour = 0
    if not half and hour < 7:  # "5" with no am/pm in a working day most likely means 5 pm
        hour += 12
    if hour > 23 or minute > 59:
        return None
    when = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if "tomorrow" in t or "kal" in t.split():
        when += timedelta(days=1)
    elif when < now - timedelta(minutes=5):
        when += timedelta(days=1)
    return when


def yes_no(text: str) -> bool | None:
    t = text.lower().strip()
    if t in {"yes", "y", "haan", "ha", "han", "yes it does", "yeah", "yep", "sure", "1"}:
        return True
    if t in {"no", "n", "nahi", "nahin", "nope", "2"}:
        return False
    return None


# ---- readable output ----------------------------------------------------------------------------

def clock(value: str | datetime) -> str:
    when = value if isinstance(value, datetime) else datetime.fromisoformat(value)
    when = when.astimezone(IST)
    return when.strftime("%I:%M %p").lstrip("0").lower().replace(":00 ", " ")


def day_label(value: str | datetime, now: datetime) -> str:
    when = (value if isinstance(value, datetime) else datetime.fromisoformat(value)).astimezone(IST)
    if when.date() == now.date():
        return "today"
    if when.date() == (now + timedelta(days=1)).date():
        return "tomorrow"
    return when.strftime("%a %d %b")


_ISO = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})")


def humanize(text: str) -> str:
    """Make the bot's replies read like a person wrote them."""
    text = _ISO.sub(lambda m: clock(m.group(0).replace("Z", "+00:00")), text)
    for old, new in [
        ("Use optimize to create a schedule.", "Reply *1* to plan your day."),
        ("Send optimize to build a new schedule.", "Reply *1* to plan your day with it."),
        ("Send optimize to rebuild the schedule.", "Reply *1* to update your plan."),
        ("Use schedule to view it.", "Reply *2* to see what to do now, or *7* for a picture."),
        ("Send start or demo first.", "Reply *8* to try a sample day, or *5* to add your first job."),
        ("Send task add to create your first task, or demo to try a sample workflow.", "Reply *5* to add your first job, or *8* to try a sample bakery day."),
        ("Send demo to create a fresh sample workspace.", "Reply *8* for a sample day, or *5* to add a job."),
        ("Illustrative simulation only. No workspace changes were saved.", "*What if the power went 75 minutes into the day?* (Just a test, your plan is unchanged.)"),
    ]:
        text = text.replace(old, new)
    return text.replace(" | ", "\n")


class Friendly:
    """Per-user conversation on top of the bot. `state` holds unfinished questions, keyed by user."""

    def __init__(self, bot_for: Callable[[str], Bot], workspace_for: Callable[[str], dict | None], state: dict):
        self.bot_for, self.workspace_for, self.state = bot_for, workspace_for, state

    def handle(self, user: str, text: str, now: datetime | None = None) -> list[dict]:
        now = (now or datetime.now(IST)).astimezone(IST)
        bot = self.bot_for(user)
        pending = self.state.get(user)
        action = _match(text)
        if action == "cancel":
            self.state.pop(user, None)
            bot("cancel")
            return [{"text": "Okay, stopped. Send *menu* for options."}]
        if pending and action not in {"menu", "more", "commands"}:
            return self._continue(user, text, pending, bot, now)
        if pending:
            self.state.pop(user, None)

        workspace = self.workspace_for(user)
        if workspace is None and action not in {"demo", "commands"}:
            bot("start")
            intro = "Welcome! 👋\n\n"
            if action in {None, "menu", "thanks"}:
                return [{"text": intro + MENU}]
            workspace = self.workspace_for(user)

        if action in {"menu", None} and action is None and self._looks_like_bot_command(text):
            return [{"text": humanize(bot(text).get("text", ""))}]
        handler = getattr(self, f"_do_{action}", None) if action else None
        if handler:
            return handler(user, bot, now)
        if action == "menu":
            return [{"text": MENU}]
        return [{"text": "Sorry, I didn't get that. Here's what I can do:\n\n" + MENU}]

    @staticmethod
    def _looks_like_bot_command(text: str) -> bool:
        first = text.strip().split(maxsplit=1)[0].lower().lstrip("/") if text.strip() else ""
        return first in {"task", "outage", "horizon", "schedule", "workspace", "overview", "data", "export", "import",
                         "delete", "confirm", "link", "pending", "evaluate", "simulate", "tasks", "optimize"}

    # ---- one-step actions ----
    def _do_menu(self, user, bot, now):
        return [{"text": MENU}]

    def _do_more(self, user, bot, now):
        return [{"text": MORE}]

    def _do_commands(self, user, bot, now):
        return [{"text": humanize(bot("help").get("text", ""))}]

    def _do_thanks(self, user, bot, now):
        return [{"text": "You're welcome! Send *menu* any time."}]

    def _do_demo(self, user, bot, now):
        bot("start")
        reply = bot("demo").get("text", "")
        if "already" in reply.lower() or "replace" in reply.lower():
            return [{"text": humanize(reply)}]
        planned = bot("optimize").get("text", "")
        return [{"text": "Loaded a sample day for *Asha's home bakery*: dough, baking, packing and deliveries. "
                         "Baking and charging need power; the rest doesn't.\n\n" + self._plan_text(user, now) +
                         "\n\nTry *3* to see what happens if the power goes."}] if "ready" in planned.lower() else [{"text": humanize(planned)}]

    def _do_plan(self, user, bot, now):
        tasks = (self.workspace_for(user) or {}).get("workflow", {}).get("tasks", [])
        if tasks:  # plan from now, never in the past
            self._fit_day(user, bot, now, max(datetime.fromisoformat(t["deadline"]) for t in tasks))
        reply = bot("optimize").get("text", "")
        if "ready" not in reply.lower():
            return [{"text": humanize(reply)}]
        return [{"text": self._plan_text(user, now) + "\n\nReply *2* for what to do now, or *7* for a picture."}]

    def _do_now(self, user, bot, now):
        workspace = self.workspace_for(user) or {}
        schedule = workspace.get("schedule")
        if not schedule:
            return [{"text": "You don't have a plan yet. Reply *1* to plan your day."}]
        titles = {t["id"]: t for t in workspace["workflow"].get("tasks", [])}
        placed = sorted((p for p in schedule["placements"] if p.get("status") == "scheduled" and p["end"] > p["start"]),
                        key=lambda p: p["start"])
        current = [p for p in placed if datetime.fromisoformat(p["start"]) <= now < datetime.fromisoformat(p["end"])]
        upcoming = [p for p in placed if datetime.fromisoformat(p["start"]) > now]
        cut = next((o for o in workspace["workflow"].get("outages", []) if o.get("status") == "confirmed"
                    and datetime.fromisoformat(o["start"]) <= now < datetime.fromisoformat(o["end"])), None)
        lines = []
        if cut:
            lines.append(f"🔌 Power is off until about *{clock(cut['end'])}*, so do jobs that don't need power.")
        for p in current:
            lines.append(f"*Now:* {titles.get(p['task_id'], {}).get('title', p['task_id'])} (until {clock(p['end'])})")
        if upcoming:
            nxt = upcoming[0]
            lines.append(f"*Next:* {titles.get(nxt['task_id'], {}).get('title', nxt['task_id'])} at {clock(nxt['start'])}")
        if not lines:
            if placed and datetime.fromisoformat(placed[0]["start"]) > now:
                lines.append(f"Your day starts at {clock(placed[0]['start'])} with {titles[placed[0]['task_id']]['title']}.")
            elif placed:
                lines.append("Everything in this plan is done or its time has passed. Reply *1* to plan again.")
            else:
                lines.append("Nothing is planned. Reply *5* to add a job.")
        return [{"text": "\n".join(lines)}]

    def _do_chart(self, user, bot, now):
        workspace = self.workspace_for(user) or {}
        if not workspace.get("schedule"):
            plan = bot("optimize").get("text", "")
            if "ready" not in plan.lower():
                return [{"text": humanize(plan)}]
        reply = bot("schedule chart")
        if reply.get("image"):
            return [{"image": reply["image"], "caption": "Your plan. ⚡ marks jobs that need power."}]
        return [{"text": humanize(reply.get("text", ""))}]

    def _do_jobs(self, user, bot, now):
        workspace = self.workspace_for(user) or {}
        tasks = workspace.get("workflow", {}).get("tasks", [])
        if not tasks:
            return [{"text": "No jobs yet. Reply *5* to add one, or *8* for a sample day."}]
        lines = [f"{i}. {t['title']} — {self._duration(t['duration_minutes'])}{' ⚡' if t.get('requires_electricity') else ''}"
                 f", due {clock(t['deadline'])}" for i, t in enumerate(tasks, 1)]
        return [{"text": "*Your jobs* (⚡ needs power)\n" + "\n".join(lines) + "\n\nReply *5* to add one or *remove* to remove one."}]

    def _do_cuts(self, user, bot, now):
        outages = (self.workspace_for(user) or {}).get("workflow", {}).get("outages", [])
        if not outages:
            return [{"text": "You haven't told me about any power cuts. Reply *3* if the power just went, or *4* for a planned cut."}]
        lines = [f"• {'Power cut' if o['status'] == 'confirmed' else 'Expected cut'} {clock(o['start'])}–{clock(o['end'])} {day_label(o['start'], now)}" for o in outages]
        return [{"text": "*Power cuts*\n" + "\n".join(lines)}]

    def _do_simulate(self, user, bot, now):
        return [{"text": humanize(bot("simulate").get("text", ""))}]

    def _do_compare(self, user, bot, now):
        return [{"text": humanize(bot("evaluate").get("text", ""))}]

    def _do_back(self, user, bot, now):
        return [{"text": "Good! Reply *1* to replan with the power back, or *2* for what to do now."}]

    # ---- guided actions ----
    def _do_cut_now(self, user, bot, now):
        if not (self.workspace_for(user) or {}).get("workflow", {}).get("tasks"):
            return [{"text": "Noted. You don't have any jobs yet, so there's nothing to replan. Reply *5* to add a job or *8* for a sample day."}]
        self.state[user] = {"flow": "cut_now"}
        return [{"text": "Sorry about the power cut. 🔌\nHow long do you think it will last? (for example *1 hour*, *30 min*, or *don't know*)"}]

    def _do_cut_later(self, user, bot, now):
        self.state[user] = {"flow": "cut_later", "step": "start"}
        return [{"text": "When does the cut start? (for example *3 pm* or *tomorrow 10 am*)"}]

    def _do_add(self, user, bot, now):
        self.state[user] = {"flow": "add", "step": "name"}
        return [{"text": "What's the job? (for example *Bake bread* or *Stitch 5 blouses*)\nSend *cancel* to stop."}]

    def _do_remove(self, user, bot, now):
        tasks = (self.workspace_for(user) or {}).get("workflow", {}).get("tasks", [])
        if not tasks:
            return [{"text": "There are no jobs to remove."}]
        self.state[user] = {"flow": "remove"}
        lines = [f"{i}. {t['title']}" for i, t in enumerate(tasks, 1)]
        return [{"text": "Which job should I remove? Reply with its number.\n" + "\n".join(lines)}]

    def _do_reset(self, user, bot, now):
        self.state[user] = {"flow": "reset"}
        return [{"text": "This deletes all your jobs and your plan. Are you sure? Reply *yes* or *no*."}]

    def _continue(self, user, text, pending, bot, now):
        flow = pending["flow"]
        if flow == "cut_now":
            minutes = 120 if re.search(r"don'?t know|not sure|pata nahi|no idea|\?", text.lower()) else parse_minutes(text)
            if not minutes or minutes < 5 or minutes > 12 * 60:
                return [{"text": "Please send a length like *1 hour* or *45 min*, or *don't know*."}]
            self.state.pop(user, None)
            start = now.replace(second=0, microsecond=0)
            return self._add_outage(user, bot, now, start, start + timedelta(minutes=minutes), "confirmed",
                                    note="" if "know" not in text.lower() else "I've assumed 2 hours. ")
        if flow == "cut_later":
            if pending["step"] == "start":
                when = parse_clock(text, now)
                if not when:
                    return [{"text": "Please send a time like *3 pm* or *tomorrow 10 am*."}]
                pending.update(step="length", start=when.isoformat())
                return [{"text": f"Okay, from {clock(when)} {day_label(when, now)}. How long will it last? (for example *2 hours*)"}]
            minutes = parse_minutes(text)
            if not minutes or minutes < 5 or minutes > 12 * 60:
                return [{"text": "Please send a length like *2 hours* or *90 min*."}]
            self.state.pop(user, None)
            start = datetime.fromisoformat(pending["start"])
            return self._add_outage(user, bot, now, start, start + timedelta(minutes=minutes), "planned")
        if flow == "add":
            return self._continue_add(user, text, pending, bot, now)
        if flow == "remove":
            tasks = (self.workspace_for(user) or {}).get("workflow", {}).get("tasks", [])
            if not text.strip().isdigit() or not 1 <= int(text) <= len(tasks):
                return [{"text": f"Please reply with a number from 1 to {len(tasks)}, or *cancel*."}]
            self.state.pop(user, None)
            task = tasks[int(text) - 1]
            reply = bot(f"task remove {task['id']}").get("text", "")
            return [{"text": f"Removed *{task['title']}*. Reply *1* to update your plan." if "removed" in reply.lower() else humanize(reply)}]
        if flow == "reset":
            self.state.pop(user, None)
            if yes_no(text):
                bot("delete workspace")
                bot("confirm delete")
                return [{"text": "Done, everything is deleted. Send *hi* to start again."}]
            return [{"text": "Okay, nothing was deleted."}]
        self.state.pop(user, None)
        return [{"text": MENU}]

    def _continue_add(self, user, text, pending, bot, now):
        step = pending["step"]
        if step == "name":
            name = text.strip()[:80]
            if len(name) < 2:
                return [{"text": "Please send the job's name."}]
            pending.update(step="minutes", title=name)
            return [{"text": f"How long does *{name}* take? (for example *45 min* or *2 hours*)"}]
        if step == "minutes":
            minutes = parse_minutes(text)
            if not minutes or minutes > 24 * 60:
                return [{"text": "Please send a length like *45 min* or *1.5 hours*."}]
            pending.update(step="power", minutes=minutes)
            return [{"text": "Does it need electricity? (*yes* or *no*)\nFor example an oven, sewing machine or charger needs it."}]
        if step == "power":
            answer = yes_no(text)
            if answer is None:
                return [{"text": "Please reply *yes* or *no*."}]
            pending.update(step="due", power=answer)
            return [{"text": "By when must it be done? (for example *5 pm*, *tomorrow 11 am*, or *no rush*)"}]
        if step == "due":
            if re.search(r"no rush|any ?time|whenever|skip|none|no deadline", text.lower()):
                due = now.replace(hour=21, minute=0, second=0, microsecond=0)
                if due <= now:
                    due += timedelta(days=1)
            else:
                due = parse_clock(text, now)
            if not due:
                return [{"text": "Please send a time like *5 pm*, or *no rush*."}]
            self.state.pop(user, None)
            minutes = pending["minutes"]
            # A small shop usually has one person: give the job to whoever does the other jobs, so the
            # planner doesn't schedule two of your jobs at the same time.
            people = [r for t in (self.workspace_for(user) or {}).get("workflow", {}).get("tasks", []) for r in t.get("resources", [])]
            worker = max(set(people), key=people.count) if people else "Me"
            task = {"id": f"job-{secrets.token_hex(3)}", "title": pending["title"], "duration_minutes": minutes,
                    "dependencies": [], "deadline": due.isoformat(), "priority": 3, "resources": [worker],
                    "requires_electricity": pending["power"], "checkpoint_minutes": max(5, min(30, minutes)),
                    "completed_minutes": 0}
            self._fit_day(user, bot, now, due)
            reply = bot("task add " + json.dumps(task)).get("text", "")
            if "added" not in reply.lower():
                return [{"text": "I couldn't add that job: " + humanize(reply)}]
            return [{"text": f"Added *{task['title']}* ({self._duration(minutes)}{', needs power' if task['requires_electricity'] else ''}, due {clock(due)} {day_label(due, now)}).\n\n"
                             "Reply *5* to add another job, or *1* to plan your day."}]
        return [{"text": MENU}]

    # ---- helpers ----
    def _fit_day(self, user, bot, now, until: datetime):
        """Make the planning window start now and reach the latest deadline, so new jobs fit."""
        workflow = (self.workspace_for(user) or {}).get("workflow", {})
        deadlines = [datetime.fromisoformat(t["deadline"]) for t in workflow.get("tasks", [])] + [until]
        start = now.replace(minute=(now.minute // 15) * 15, second=0, microsecond=0)
        hours = max(4, min(72, int((max(deadlines) - start).total_seconds() // 3600) + 2))
        current = workflow.get("horizon_start")
        if not current or datetime.fromisoformat(current) < start - timedelta(hours=1) or workflow.get("horizon_hours", 0) < hours:
            bot(f"horizon {start.isoformat()} {hours}")

    def _add_outage(self, user, bot, now, start, end, status, note=""):
        outage = {"id": f"cut-{secrets.token_hex(3)}", "start": start.isoformat(), "end": end.isoformat(),
                  "status": status, "scope": "My shop", "source": "WhatsApp chat"}
        self._fit_day(user, bot, now, end)
        if status == "confirmed" and not (self.workspace_for(user) or {}).get("schedule"):
            bot("optimize")
        reply = bot("outage add " + json.dumps(outage)).get("text", "")
        if "saved" not in reply.lower():
            return [{"text": "I couldn't save that power cut: " + humanize(reply)}]
        if status == "planned":
            bot("optimize")
            return [{"text": f"Noted: a power cut is expected *{clock(start)}–{clock(end)} {day_label(start, now)}*. "
                             "I've planned power jobs around it.\n\n" + self._plan_text(user, now)}]
        return [{"text": f"{note}I've replanned your day around the cut ({clock(start)}–{clock(end)}). "
                         "Work already done is kept.\n\n" + self._plan_text(user, now) + "\n\nReply *2* for what to do right now."}]

    def _plan_text(self, user, now) -> str:
        workspace = self.workspace_for(user) or {}
        schedule = workspace.get("schedule") or {}
        tasks = {t["id"]: t for t in workspace.get("workflow", {}).get("tasks", [])}
        placed = sorted((p for p in schedule.get("placements", []) if p.get("status") == "scheduled" and p["end"] > p["start"]),
                        key=lambda p: p["start"])
        lines = [f"*Your plan* ({day_label(placed[0]['start'], now)})" if placed else "*Your plan*"]
        cuts = [o for o in workspace.get("workflow", {}).get("outages", []) if o.get("status") in {"confirmed", "planned"}]
        events = [(p["start"], f"{clock(p['start'])}–{clock(p['end'])}  {tasks.get(p['task_id'], {}).get('title', p['task_id'])}"
                   f"{' ⚡' if tasks.get(p['task_id'], {}).get('requires_electricity') else ''}") for p in placed]
        events += [(o["start"], f"🔌 {clock(o['start'])}–{clock(o['end'])}  {'Power cut' if o['status'] == 'confirmed' else 'Expected cut'}") for o in cuts]
        lines += [line for _, line in sorted(events)]
        done = [tasks[p["task_id"]]["title"] for p in schedule.get("placements", []) if p.get("reason") == "Completed" and p["task_id"] in tasks]
        if done:
            lines.append("✅ Done: " + ", ".join(done))
        missing = [f"{tasks.get(p['task_id'], {}).get('title', p['task_id'])} ({p.get('reason') or 'no time left'})"
                   for p in schedule.get("placements", []) if p.get("status") == "unscheduled"]
        if missing:
            lines.append("⚠️ Doesn't fit: " + "; ".join(missing))
        if len(lines) == 1:
            lines.append("Nothing planned yet. Reply *5* to add a job.")
        return "\n".join(lines) + "\n(⚡ needs power)"

    @staticmethod
    def _duration(minutes: int) -> str:
        return f"{minutes // 60}h {minutes % 60}m".replace(" 0m", "") if minutes >= 60 else f"{minutes} min"
