import { render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Workflow } from './types';

const saved: Workflow = {
  horizon_start: '2026-11-30T08:00:00+05:30', horizon_hours: 10, outages: [], historical_hourly_risk: {},
  tasks: [{ id: 'mine', title: 'My saved task', duration_minutes: 30, dependencies: [], deadline: '2026-11-30T12:00:00+05:30', priority: 3, resources: [], requires_electricity: false, checkpoint_minutes: 15, completed_minutes: 0 }],
};

// A slow load (as on a real disk) must not let the startup save overwrite the stored workspace.
const store = vi.hoisted(() => ({ current: null as null | { workflow: Workflow; schedule: null } }));
vi.mock('./storage', () => ({
  loadWorkspace: vi.fn(() => new Promise(resolve => setTimeout(() => resolve(store.current), 30))),
  saveWorkspace: vi.fn(async (workflow: Workflow, schedule: null) => { store.current = { workflow, schedule }; }),
}));

import { MemoryRouter } from 'react-router';
import { AppRoutes } from './App';

describe('App startup', () => {
  beforeEach(() => { store.current = { workflow: saved, schedule: null }; vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('offline'); })); });
  afterEach(() => { vi.unstubAllGlobals(); });

  it('restores the saved workspace instead of overwriting it with the demo', async () => {
    render(<MemoryRouter initialEntries={['/app/workflow']}><AppRoutes /></MemoryRouter>);
    // The /app section is a lazily imported chunk; give its first compile in the test runner time to load.
    expect((await screen.findAllByText('My saved task', {}, { timeout: 5000 })).length).toBeGreaterThan(0);
    expect(store.current?.workflow.tasks.map(t => t.id)).toEqual(['mine']);
  });
});

describe('Architecture page', () => {
  it('shows the AWS diagram at /architecture', () => {
    render(<MemoryRouter initialEntries={['/architecture']}><AppRoutes /></MemoryRouter>);
    expect(screen.getByRole('img', { name: /How GridShift runs on AWS/ }).getAttribute('src')).toContain('architecture');
  });
});
