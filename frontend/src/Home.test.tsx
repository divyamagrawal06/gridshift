import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from './App';
import { saveWorkspace } from './storage';
import type { Workflow } from './types';

const saved: Workflow = {
  horizon_start: '2026-11-30T08:00:00+05:30', horizon_hours: 10, historical_hourly_risk: {}, outages: [],
  tasks: [{ id: 'mine', title: 'Ice the wedding cake', duration_minutes: 60, dependencies: [], deadline: '2026-11-30T12:00:00+05:30', priority: 5, resources: ['Asha'], requires_electricity: false, checkpoint_minutes: 15, completed_minutes: 0 }],
};

describe('Home page', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error('offline')));
    vi.stubGlobal('scrollTo', vi.fn());
    window.location.hash = '';
  });
  afterEach(() => { cleanup(); localStorage.clear(); vi.unstubAllEnvs(); vi.unstubAllGlobals(); });

  it('comes first, opens the planner with saved work, and can be reached again', async () => {
    await saveWorkspace(saved, null);
    render(<App />);
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Which orders can I still deliver?');

    fireEvent.click(screen.getAllByRole('link', { name: 'Open the planner' })[0]);
    expect(await screen.findByRole('heading', { name: 'Plan around the power you have.' })).toBeInTheDocument();
    expect((await screen.findAllByText('Ice the wedding cake')).length).toBeGreaterThan(0);

    fireEvent.click(screen.getAllByRole('link', { name: /go to the home page/i })[0]);
    await waitFor(() => expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Which orders can I still deliver?'));
  });

  it('switches the replan example between the original and replanned day', () => {
    render(<App />);
    expect(screen.getByText('Every order is packed and delivered by 2:15 pm.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Original plan' }));
    expect(screen.getByText('Machine work stops at 9:15 and everything after it waits.')).toBeInTheDocument();
  });
});
