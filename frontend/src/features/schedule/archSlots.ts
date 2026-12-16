import type { Schedule, Workflow } from '../../types';

export type SlotState = 'power' | 'cut' | 'free';
export const SLOT_MINUTES = 15;
const MS = 60_000;

/** One state per 15-minute slot of the horizon: a confirmed cut wins, then power-dependent work in the plan. */
export function slotStates(workflow: Workflow, schedule: Schedule | null): SlotState[] {
  const start = new Date(workflow.horizon_start).getTime();
  const count = Math.round((workflow.horizon_hours * 60) / SLOT_MINUTES);
  const cuts = workflow.outages.filter(o => o.status === 'confirmed').map(o => [new Date(o.start).getTime(), new Date(o.end).getTime()]);
  const power = new Set(workflow.tasks.filter(t => t.requires_electricity).map(t => t.id));
  const runs = (schedule?.placements ?? [])
    .filter(p => p.status === 'scheduled' && power.has(p.task_id) && p.end > p.start)
    .map(p => [new Date(p.start).getTime(), new Date(p.end).getTime()]);
  return Array.from({ length: count }, (_, i) => {
    const a = start + i * SLOT_MINUTES * MS, b = a + SLOT_MINUTES * MS;
    const overlaps = ([s, e]: number[]) => s < b && a < e;
    if (cuts.some(overlaps)) return 'cut';
    if (runs.some(overlaps)) return 'power';
    return 'free';
  });
}
