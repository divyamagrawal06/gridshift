import { describe, expect, it } from 'vitest';
import { hourTicks, nowPosition, outageBands, timelineRows } from './timelineModel';
import type { Schedule, Workflow } from '../../types';

const base: Workflow = {
  horizon_start: '2026-12-17T08:00:00+05:30', horizon_hours: 10, historical_hourly_risk: {}, outages: [
    { id: 'c', start: '2026-12-17T09:15:00+05:30', end: '2026-12-17T11:15:00+05:30', status: 'confirmed', scope: 'x', source: 'x' },
    { id: 'h', start: '2026-12-17T10:00:00+05:30', end: '2026-12-17T10:30:00+05:30', status: 'historical', scope: 'x', source: 'x' },
  ],
  tasks: ['a', 'b', 'c', 'd'].map(id => ({ id, title: id, duration_minutes: 60, dependencies: [], deadline: '2026-12-17T17:00:00+05:30', priority: 3, resources: [], requires_electricity: false, checkpoint_minutes: 15, completed_minutes: id === 'c' ? 60 : 0 })),
};
const schedule: Schedule = { solver_status: 'OPTIMAL', objective_score: 1, explanation: '', generated_at: '', placements: [
  { task_id: 'a', start: '2026-12-17T12:00:00+05:30', end: '2026-12-17T13:00:00+05:30', status: 'scheduled', checkpoint_minutes: 15 },
  { task_id: 'b', start: '2026-12-17T08:00:00+05:30', end: '2026-12-17T09:00:00+05:30', status: 'scheduled', checkpoint_minutes: 15 },
  { task_id: 'c', start: '2026-12-17T08:00:00+05:30', end: '2026-12-17T08:00:00+05:30', status: 'scheduled', reason: 'Completed', checkpoint_minutes: 15 },
  { task_id: 'd', start: '2026-12-17T08:00:00+05:30', end: '2026-12-17T08:00:00+05:30', status: 'unscheduled', reason: 'No feasible slot in planning horizon', checkpoint_minutes: 15 },
] };

describe('timeline model', () => {
  it('orders rows by when work happens, then done, then unplaced', () => {
    expect(timelineRows(base, schedule).map(r => [r.task.id, r.state])).toEqual([['b', 'scheduled'], ['a', 'scheduled'], ['c', 'done'], ['d', 'unscheduled']]);
  });
  it('positions a scheduled bar as a share of the horizon', () => {
    const a = timelineRows(base, schedule).find(r => r.task.id === 'a')!;
    expect(a.left).toBeCloseTo(40); expect(a.width).toBeCloseTo(10);
  });
  it('draws confirmed and planned windows but never historical reports', () => {
    const bands = outageBands(base);
    expect(bands.map(b => b.outage.id)).toEqual(['c']);
    expect(bands[0].left).toBeCloseTo(12.5); expect(bands[0].width).toBeCloseTo(20);
  });
  it('labels every hour of a 10-hour day including the end', () => {
    expect(hourTicks(base).length).toBe(11);
  });
  it('shows now only inside the horizon', () => {
    expect(nowPosition(base, new Date('2026-12-17T13:00:00+05:30').getTime())).toBeCloseTo(50);
    expect(nowPosition(base, new Date('2026-12-18T13:00:00+05:30').getTime())).toBeNull();
  });
});
