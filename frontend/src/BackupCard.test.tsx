import { useState } from 'react';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import BackupCard from './BackupCard';
import type { BackupPlan, Schedule, Workflow } from './types';

const schedule: Schedule = { solver_status: 'OPTIMAL', placements: [], objective_score: 0, explanation: '', generated_at: '2026-11-30T08:00:00+05:30' };
const workflow: Workflow = {
  horizon_start: '2026-11-30T08:00:00+05:30', horizon_hours: 10, historical_hourly_risk: {},
  outages: [{ id: 'cut', start: '2026-11-30T09:00:00+05:30', end: '2026-11-30T12:30:00+05:30', status: 'confirmed', scope: 'local', source: 'manual' }],
  tasks: ['Stitch blouses', 'Press uniforms'].map((title, i) => ({ id: `t${i}`, title, duration_minutes: 90, dependencies: [], deadline: '2026-11-30T13:00:00+05:30', priority: 3, resources: [], requires_electricity: true, checkpoint_minutes: 30, completed_minutes: 0 })),
};
const answer: BackupPlan = {
  outcome: 'backup_recommended', backup: { label: 'Generator', cost_per_hour_inr: 200, max_runtime_minutes: 240 },
  window: { start: '2026-11-30T11:30:00+05:30', end: '2026-11-30T12:30:00+05:30' }, runtime_minutes: 60, cost_inr: 200,
  full_cut: { cut_start: '2026-11-30T09:00:00+05:30', cut_end: '2026-11-30T12:30:00+05:30', runtime_minutes: 210, cost_inr: 700, limited_by_max_runtime: false },
  schedule_without_backup: schedule, schedule_with_backup: schedule,
  at_risk_without_backup: { late_task_ids: ['t0', 't1'], unscheduled_task_ids: [] }, at_risk_with_backup: { late_task_ids: ['t1'], unscheduled_task_ids: [] },
  saved_task_ids: ['t0'], newly_at_risk_task_ids: [], proven_optimal: true, summary: '',
};

function Harness({ value = workflow }: { value?: Workflow }) {
  const [plan, setPlan] = useState<BackupPlan | null>(null);
  return <BackupCard workflow={value} plan={plan} onPlan={setPlan} onAddOutage={() => undefined} />;
}
function ask() {
  fireEvent.change(screen.getByLabelText(/cost per hour/i), { target: { value: '200' } });
  fireEvent.change(screen.getByLabelText(/longest run/i), { target: { value: '240' } });
  fireEvent.click(screen.getByRole('button', { name: /find shortest run/i }));
}
const respond = (body: BackupPlan) => vi.fn(async () => new Response(JSON.stringify(body), { status: 200 }));

describe('Backup power card', () => {
  beforeEach(() => localStorage.clear());
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it('sends the source and shows the run, cost, saved deadline and remaining risk', async () => {
    const fetchMock = respond(answer);
    vi.stubGlobal('fetch', fetchMock);
    render(<Harness />);
    ask();
    expect(await screen.findByRole('heading', { name: /run the generator/i })).toBeInTheDocument();
    expect(screen.getByText('₹200')).toBeInTheDocument();
    expect(screen.getByText('1 deadline saved')).toBeInTheDocument();
    expect(screen.getByText('₹700')).toBeInTheDocument();
    expect(screen.getByText(/still late/i).parentElement).toHaveTextContent('Press uniforms');
    const [url, options] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe('/api/backup-plan');
    expect(JSON.parse(options.body as string).backup).toEqual({ label: 'Generator', cost_per_hour_inr: 200, max_runtime_minutes: 240 });
  });

  it('does not claim the shortest run when the search stopped early', async () => {
    vi.stubGlobal('fetch', respond({ ...answer, proven_optimal: false }));
    render(<Harness />);
    ask();
    expect(await screen.findByText(/hit its time limit/i)).toBeInTheDocument();
    expect(screen.queryByText(/shortest run that saves this much work/i)).not.toBeInTheDocument();
  });

  it('explains when backup is not worth running', async () => {
    vi.stubGlobal('fetch', respond({ ...answer, outcome: 'nothing_at_risk', window: null, saved_task_ids: [], runtime_minutes: 0, cost_inr: 0 }));
    render(<Harness />);
    ask();
    expect(await screen.findByRole('heading', { name: 'No backup needed' })).toBeInTheDocument();
  });

  it('asks for a power cut first and reports a lost connection', async () => {
    const { rerender } = render(<Harness value={{ ...workflow, outages: [] }} />);
    expect(screen.getByRole('button', { name: /add power cut/i })).toBeInTheDocument();
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch'); }));
    rerender(<Harness />);
    ask();
    expect(await screen.findByRole('alert')).toHaveTextContent(/could not reach gridshift/i);
  });
});
