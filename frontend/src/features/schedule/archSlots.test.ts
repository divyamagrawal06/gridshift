import { describe, expect, it } from 'vitest';
import { slotStates } from './archSlots';
import type { Schedule, Workflow } from '../../types';

const workflow: Workflow = {
  horizon_start: '2026-12-17T08:00:00+05:30', horizon_hours: 2, historical_hourly_risk: {},
  outages: [{ id: 'c', start: '2026-12-17T09:00:00+05:30', end: '2026-12-17T09:30:00+05:30', status: 'confirmed', scope: 'x', source: 'x' },
    { id: 'h', start: '2026-12-17T08:00:00+05:30', end: '2026-12-17T08:15:00+05:30', status: 'historical', scope: 'x', source: 'x' }],
  tasks: [
    { id: 'bake', title: 'Bake', duration_minutes: 30, dependencies: [], deadline: '2026-12-17T12:00:00+05:30', priority: 5, resources: [], requires_electricity: true, checkpoint_minutes: 15, completed_minutes: 0 },
    { id: 'pack', title: 'Pack', duration_minutes: 30, dependencies: [], deadline: '2026-12-17T12:00:00+05:30', priority: 3, resources: [], requires_electricity: false, checkpoint_minutes: 15, completed_minutes: 0 },
  ],
};
const schedule: Schedule = { solver_status: 'OPTIMAL', objective_score: 0, explanation: '', generated_at: '', placements: [
  { task_id: 'bake', start: '2026-12-17T08:15:00+05:30', end: '2026-12-17T08:45:00+05:30', status: 'scheduled', checkpoint_minutes: 15 },
  { task_id: 'pack', start: '2026-12-17T09:30:00+05:30', end: '2026-12-17T10:00:00+05:30', status: 'scheduled', checkpoint_minutes: 15 },
] };

describe('day arches', () => {
  it('marks each 15-minute slot: confirmed cut, power work in the plan, or neither', () => {
    expect(slotStates(workflow, schedule)).toEqual(['free', 'power', 'power', 'free', 'cut', 'cut', 'free', 'free']);
  });
  it('never treats historical reports as a cut, and shows no power use before a plan exists', () => {
    expect(slotStates(workflow, null)).toEqual(['free', 'free', 'free', 'free', 'cut', 'cut', 'free', 'free']);
  });
});
