import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { PolicyCharts } from './PolicyCharts';
import { HourChart } from '../data/HourChart';
import type { Evaluation } from '../../types';

const row = (policy: string, idle: number, misses: number) => ({ policy, scenario_id: 's', completed_tasks: 7, completed_rate_pct: 100, lost_work_minutes: 0, idle_minutes: idle, deadline_violations: misses });
const evaluation: Evaluation = { label: 'x', scenario_id: 's', scenario_description: 'x', policies: [
  row('GridShift CP-SAT', 0, 0), row('FIFO', 120, 1), row('Earliest deadline first', 90, 0), row('Electricity-aware greedy', 90, 0),
] };

describe('policy small multiples', () => {
  it('states a measure as one number when every policy has the same value, instead of drawing empty bars', () => {
    render(<PolicyCharts evaluation={evaluation} />);
    expect(screen.getByText('Every policy: 0 min.')).toBeInTheDocument();
    expect(screen.queryByRole('list', { name: 'Work lost to cuts' })).toBeNull();
    expect(screen.getByRole('list', { name: 'Time waiting for power' })).toBeInTheDocument();
  });
});

describe('hour chart', () => {
  it('has a table view so no value is reachable only by hovering', () => {
    const index = Array.from({ length: 24 }, (_, h) => (h === 11 ? 100 : h));
    render(<HourChart index={index} />);
    expect(screen.getByRole('table', { name: /by start hour/i })).toBeInTheDocument();
    expect(screen.getByRole('row', { name: '11 am 100' })).toBeInTheDocument();
  });
});
