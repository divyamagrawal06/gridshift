"""Small, bounded PNG charts for chat bot replies.

The callers pass the already-saved workspace snapshot. Page numbers are zero based.
"""
from __future__ import annotations

from datetime import datetime
from io import BytesIO
import math
import re
from typing import Any

PAGE_SIZE = 8
MAX_OUTAGES = 12
WIDTH = 1200


def _safe(value: Any, limit: int = 44) -> str:
    # PIL may support control glyphs and bidi characters inconsistently. Keep labels
    # single-line and strip controls before drawing user supplied text.
    text = re.sub(r"[\x00-\x1f\x7f-\x9f]", " ", str(value or ""))
    text = " ".join(text.split())
    return text[:limit] + ("…" if len(text) > limit else "")


def _png(image: Any) -> bytes:
    output = BytesIO()
    image.save(output, format="PNG", optimize=True)
    return output.getvalue()


def _time(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(str(value).replace("Z", "+00:00"))


def render_schedule_chart(workspace: dict, page: int = 0) -> tuple[bytes, str]:
    """Return (PNG, text summary) for one page of the saved schedule."""
    from PIL import Image, ImageDraw, ImageFont

    page = max(0, int(page))
    workflow = workspace.get("workflow") or {}
    schedule = workspace.get("schedule") or {}
    tasks = {str(t.get("id")): t for t in workflow.get("tasks", [])}
    placements = schedule.get("placements", [])
    offset = page * PAGE_SIZE
    rows = placements[offset:offset + PAGE_SIZE]
    outages = workflow.get("outages", [])[:MAX_OUTAGES]
    start = _time(workflow.get("horizon_start") or min((p.get("start") for p in rows if p.get("start")), default=datetime.now().astimezone()))
    horizon_min = int(workflow.get("horizon_hours", 12)) * 60
    end = start.timestamp() + horizon_min * 60
    left, right = 330, WIDTH - 34
    chart_width = right - left
    height = 150 + max(1, len(rows)) * 76
    image = Image.new("RGB", (WIDTH, height), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default()
    draw.text((28, 22), f"GridShift · Schedule · page {page + 1}", fill="#172554", font=font)
    draw.text((28, 58), f"{start:%d %b %H:%M} → {datetime.fromtimestamp(end, tz=start.tzinfo):%d %b %H:%M}", fill="#475569", font=font)
    # Draw the horizon and hour ticks.
    draw.line((left, 116, right, 116), fill="#94a3b8", width=2)
    for hour in range(0, int(workflow.get("horizon_hours", 12)) + 1, max(1, math.ceil(workflow.get("horizon_hours", 12) / 8))):
        x = left + chart_width * hour / max(1, workflow.get("horizon_hours", 12))
        draw.line((x, 110, x, height - 24), fill="#e2e8f0", width=1)
        draw.text((x + 2, 96), f"+{hour}h", fill="#475569", font=font)
    # Outages are visibly distinct by evidence status.
    colors = {"confirmed": "#ef4444", "planned": "#f59e0b", "historical": "#8b5cf6"}
    for outage in outages:
        try:
            a, b = _time(outage["start"]).timestamp(), _time(outage["end"]).timestamp()
            x1 = left + chart_width * max(0, min(1, (a - start.timestamp()) / (horizon_min * 60)))
            x2 = left + chart_width * max(0, min(1, (b - start.timestamp()) / (horizon_min * 60)))
            if x2 > x1:
                draw.rectangle((x1, 119, x2, height - 25), fill=colors.get(outage.get("status"), "#94a3b8"))
        except (KeyError, TypeError, ValueError):
            continue
    for idx, placement in enumerate(rows):
        y = 144 + idx * 76
        task = tasks.get(str(placement.get("task_id")), {})
        label = _safe(task.get("title") or placement.get("task_id"), 38)
        draw.text((28, y + 4), label, fill="#0f172a", font=font)
        draw.line((left, y + 28, right, y + 28), fill="#cbd5e1", width=1)
        if placement.get("status") != "scheduled":
            reason = _safe(placement.get("reason") or "No feasible slot", 54)
            draw.text((left + 8, y + 10), f"Not placed · {reason}", fill="#b91c1c", font=font)
            continue
        try:
            a, b = _time(placement["start"]).timestamp(), _time(placement["end"]).timestamp()
            x1 = left + chart_width * max(0, min(1, (a - start.timestamp()) / (horizon_min * 60)))
            x2 = left + chart_width * max(0, min(1, (b - start.timestamp()) / (horizon_min * 60)))
            if x2 <= x1: x2 = x1 + 3
            draw.rounded_rectangle((x1, y + 8, min(right, x2), y + 26), radius=5, fill="#2563eb")
            step = int(placement.get("checkpoint_minutes") or task.get("checkpoint_minutes") or 0)
            if step:
                t, n = a + step * 60, 0
                while t < b and n < 40:
                    x = left + chart_width * (t - start.timestamp()) / (horizon_min * 60)
                    draw.ellipse((x - 3, y + 14, x + 3, y + 20), fill="white", outline="#1e3a8a")
                    t += step * 60; n += 1
        except (KeyError, TypeError, ValueError):
            draw.text((left + 8, y + 10), "Scheduled", fill="#2563eb", font=font)
    summary = [f"Schedule chart · {offset + 1}–{offset + len(rows)} of {len(placements)} placements"]
    for p in rows:
        t = tasks.get(str(p.get("task_id")), {})
        name = _safe(t.get("title") or p.get("task_id"), 60)
        summary.append(f"{name}: {p.get('start')}–{p.get('end')}" if p.get("status") == "scheduled" else f"{name}: not placed ({_safe(p.get('reason') or 'no slot', 100)})")
    summary.append(f"Outage markers show confirmed, planned and historical windows; {len(outages)} shown.")
    if offset + PAGE_SIZE < len(placements): summary.append(f"More chart pages: schedule chart {page + 1}")
    return _png(image), "\n".join(summary)


def render_dependency_chart(workspace: dict, page: int = 0) -> tuple[bytes, str]:
    """Return a paginated task dependency diagram (nodes and prerequisite arrows)."""
    from PIL import Image, ImageDraw, ImageFont

    page = max(0, int(page))
    tasks = workspace.get("workflow", {}).get("tasks", [])
    offset = page * PAGE_SIZE
    rows = tasks[offset:offset + PAGE_SIZE]
    schedule = {str(p.get("task_id")): p for p in workspace.get("schedule", {}).get("placements", [])}
    width, height = WIDTH, 180 + len(rows) * 78
    image = Image.new("RGB", (width, height), "white")
    draw, font = ImageDraw.Draw(image), ImageFont.load_default()
    draw.text((28, 24), f"GridShift · Task dependencies · page {page + 1}", fill="#172554", font=font)
    positions = {str(task.get("id")): (360, 112 + i * 78) for i, task in enumerate(rows)}
    id_to_title = {str(t.get("id")): _safe(t.get("title") or t.get("id"), 42) for t in tasks}
    # Edge arrows only for dependencies whose child is on this page; external parents are labeled.
    for task in rows:
        child = str(task.get("id")); cx, cy = positions[child]
        for parent in task.get("dependencies", []):
            parent = str(parent)
            if parent in positions:
                px, py = positions[parent]
                draw.line((px + 190, py + 24, cx, cy + 24), fill="#64748b", width=3)
                draw.polygon(((cx - 8, cy + 19), (cx, cy + 24), (cx - 8, cy + 29)), fill="#64748b")
    for task in rows:
        tid = str(task.get("id")); x, y = positions[tid]
        placement = schedule.get(tid, {})
        color = "#dcfce7" if placement.get("status") == "scheduled" else "#fee2e2" if placement else "#dbeafe"
        draw.rounded_rectangle((x, y, x + 190, y + 48), radius=8, fill=color, outline="#334155", width=2)
        draw.text((x + 8, y + 8), id_to_title[tid], fill="#0f172a", font=font)
        dependencies = task.get("dependencies", [])
        note = "Depends on: " + (", ".join(id_to_title.get(str(d), _safe(d, 20)) for d in dependencies) if dependencies else "none")
        draw.text((610, y + 16), _safe(note, 78), fill="#334155", font=font)
    summary = [f"Task dependency graph · {offset + 1}–{offset + len(rows)} of {len(tasks)} tasks"]
    summary.extend(f"{id_to_title[str(t.get('id'))]}: depends on {', '.join(id_to_title.get(str(d), _safe(d, 40)) for d in t.get('dependencies', [])) or 'none'}" for t in rows)
    if offset + PAGE_SIZE < len(tasks): summary.append(f"More graph pages: tasks graph {page + 1}")
    return _png(image), "\n".join(summary)


def outage_page(workspace: dict, page: int = 0) -> str:
    """Bounded text pagination for saved outage windows (all evidence statuses)."""
    outages = workspace.get("workflow", {}).get("outages", [])
    page = max(0, int(page))
    offset = page * PAGE_SIZE
    rows = outages[offset:offset + PAGE_SIZE]
    lines = [f"Outages · {offset + 1}–{offset + len(rows)} of {len(outages)}"]
    for item in rows:
        lines.append(f"{_safe(item.get('status'), 16)} · {_safe(item.get('start'), 32)} to {_safe(item.get('end'), 32)} · {_safe(item.get('reason') or item.get('source') or item.get('id'), 48)}")
    if offset + PAGE_SIZE < len(outages):
        lines.append(f"More outage pages: outage list {page + 1}")
    return "\n".join(lines)
