import type { Outage, Placement, Schedule, Task, Workflow } from '../../types';

export type RowState = 'scheduled' | 'done' | 'unscheduled' | 'preview';
export type TimelineRow = { task: Task; placement?: Placement; state: RowState; start: number; end: number; left: number; width: number };
export type Band = { outage: Outage; left: number; width: number };

const MS = 60_000;

export function horizon(workflow: Workflow) {
  const start = new Date(workflow.horizon_start).getTime();
  return { start, end: start + workflow.horizon_hours * 60 * MS, span: workflow.horizon_hours * 60 * MS };
}

/** Percent position of an instant on the horizon, clamped to 0–100. */
export function pct(workflow: Workflow, instant: number): number {
  const h = horizon(workflow);
  return Math.min(100, Math.max(0, ((instant - h.start) / h.span) * 100));
}

/** One row per task, in the order work happens: scheduled by start time, then done, then unplaced. */
export function timelineRows(workflow: Workflow, schedule: Schedule | null, view: Workflow = workflow): TimelineRow[] {
  const h = horizon(workflow);
  const placements = new Map((schedule?.placements ?? []).map(p => [p.task_id, p]));
  const rows = workflow.tasks.map((task): TimelineRow => {
    const placement = placements.get(task.id);
    const done = task.completed_minutes >= task.duration_minutes || placement?.reason === 'Completed';
    let state: RowState = !schedule ? 'preview' : done ? 'done' : placement?.status === 'scheduled' ? 'scheduled' : 'unscheduled';
    if (schedule && !placement) state = 'unscheduled';
    const start = state === 'scheduled' ? new Date(placement!.start).getTime() : h.start;
    const end = state === 'scheduled' ? new Date(placement!.end).getTime() : start + (task.duration_minutes - task.completed_minutes) * MS;
    const left = pct(view, start);
    return { task, placement, state, start, end, left, width: Math.max(0.4, pct(view, end) - left) };
  });
  const rank: Record<RowState, number> = { scheduled: 0, preview: 0, done: 1, unscheduled: 2 };
  return rows.sort((a, b) => rank[a.state] - rank[b.state] || (a.state === 'scheduled' ? a.start - b.start : 0));
}

/** Confirmed and planned windows that overlap the horizon. Historical reports are context, never drawn as outages. */
export function outageBands(workflow: Workflow): Band[] {
  const h = horizon(workflow);
  return workflow.outages
    .filter(o => o.status !== 'historical')
    .filter(o => new Date(o.end).getTime() > h.start && new Date(o.start).getTime() < h.end)
    .map(outage => { const left = pct(workflow, new Date(outage.start).getTime()); return { outage, left, width: pct(workflow, new Date(outage.end).getTime()) - left }; });
}

/** Hour ticks across the horizon; every hour when it fits, else every second hour. */
export function hourTicks(workflow: Workflow, maxTicks = 12): { at: number; left: number }[] {
  const h = horizon(workflow);
  // Ticks sit on India-time hours; IST is UTC+05:30, so UTC hours would land on the half hour.
  const offset = 330 * MS;
  const firstHour = Math.ceil((h.start + offset) / (60 * MS)) * 60 * MS - offset;
  const hours = Math.floor((h.end - firstHour) / (60 * MS)) + 1;
  const step = hours > maxTicks ? 2 : 1;
  return Array.from({ length: Math.ceil(hours / step) }, (_, i) => firstHour + i * step * 60 * MS)
    .filter(at => at <= h.end).map(at => ({ at, left: pct(workflow, at) }));
}

/** Position of "now" on the horizon, or null when now is outside it. */
export function nowPosition(workflow: Workflow, now = Date.now()): number | null {
  const h = horizon(workflow);
  return now >= h.start && now <= h.end ? pct(workflow, now) : null;
}

/** The whole calendar day (India time, midnight to midnight) that the working day falls in, for display. */
export function wholeDay(workflow: Workflow): Workflow {
  const day = 24 * 60 * MS, ist = 330 * MS;
  const start = Math.floor((new Date(workflow.horizon_start).getTime() + ist) / day) * day - ist;
  const end = Math.max(start + day, horizon(workflow).end);
  return { ...workflow, horizon_start: new Date(start).toISOString(), horizon_hours: Math.ceil((end - start) / (60 * MS)) };
}
