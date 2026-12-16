import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import UpcomingCuts from './UpcomingCuts';
import { band, heatmap, readable, timeRange } from './cuts';
import type { Cut, CutDay, Status, UpcomingCutsData } from './cuts';

const NOW = '2026-12-17T10:00:00+05:30';
const cut = (district: string, area: string, start: string, end: string, consumers: number, date = '2026-12-18'): Cut =>
  ({ district, zone: '1', area, reason: 'PLANED MAINTENANCE', start: `${date}T${start}:00+05:30`, end: `${date}T${end}:00+05:30`, minutes: 120, consumers });
const day = (status: Status = 'live', date = '2026-12-18', fetched_at = '2026-12-17T09:40:00+05:30'): CutDay => ({ date, status, fetched_at, cuts: [
  cut('MANGOLPURI', 'PART OF SEC-20 ROHINI', '12:00', '14:00', 1400, date),
  cut('MANGOLPURI', 'PART OF D-7 ,6 BLK S. PURI', '12:00', '14:00', 466, date),
  cut('SHALIMARBAGH', 'PART OF RAMGHAT', '09:45', '11:45', 212, date),
] });
const reply = (days: CutDay[], status: Status = 'live', fetched_at = '2026-12-17T09:40:00+05:30'): UpcomingCutsData =>
  ({ source: { name: 'Tata Power-DDL', url: 'https://example.com/notice', coverage: 'North and North-West Delhi' }, status, fetched_at, skipped_rows: 0, days });
const serve = (data: unknown, ok = true) => vi.stubGlobal('fetch', vi.fn(async () => ({ ok, status: ok ? 200 : 500, json: async () => data })));

beforeEach(() => { localStorage.clear(); vi.useFakeTimers({ toFake: ['Date'] }); vi.setSystemTime(new Date(NOW)); });
afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); });

describe('heatmap data', () => {
  it('covers every hour a cut touches, in India time, and adds consumers per district', () => {
    const { hours, rows } = heatmap(day());
    expect(hours).toEqual([9, 10, 11, 12, 13]);
    expect(rows.map(row => [row.district, row.cells.map(cell => cell.consumers)])).toEqual([['MANGOLPURI', [0, 0, 0, 1866, 1866]], ['SHALIMARBAGH', [212, 212, 212, 0, 0]]]);
    expect([0, 1, 499, 500, 1999, 2000].map(band)).toEqual([0, 1, 1, 2, 4, 5]);
  });

  it('keeps a cut that runs past midnight inside its own day', () => {
    const late = { ...cut('ROHINI', 'A', '22:30', '23:00', 10), end: '2026-12-19T01:00:00+05:30' };
    expect(heatmap({ ...day(), cuts: [late] }).hours).toEqual([22, 23]);
  });

  it('writes names and times plainly', () => {
    expect(readable('PART OF SEC-20 ROHINI')).toBe('Part of Sec-20 Rohini');
    expect(readable('PART OF RU BLOCK & SGTN')).toBe('Part of RU Block & SGTN');
    expect(readable('KESAHAVPURAM')).toBe('Keshavpuram');
    expect(timeRange(cut('A', 'A', '09:45', '11:45', 1))).toBe('9:45–11:45 AM');
    expect(timeRange(cut('A', 'A', '10:30', '14:30', 1))).toBe('10:30 AM–2:30 PM');
  });
});

describe('UpcomingCuts card', () => {
  it('shows a loading state, then the current notice with its source and time', async () => {
    serve(reply([day()]));
    render(<UpcomingCuts />);
    expect(screen.getByText('Loading announced cuts…')).toBeInTheDocument();
    expect(await screen.findByRole('heading', { name: 'Announced cuts, North and North-West Delhi, 18 Dec' })).toBeInTheDocument();
    expect(screen.getByText('Latest notice')).toBeInTheDocument();
    expect(screen.getByText('Last updated 17 Dec, 9:40 AM.')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Tata Power-DDL/ })).toHaveAttribute('href', 'https://example.com/notice');
    expect(screen.getByText(/Not a forecast, and not all of Delhi/)).toBeInTheDocument();
    expect(within(screen.getByRole('list', { name: 'Largest announced cuts' })).getAllByRole('listitem')[0]).toHaveTextContent('Part of Sec-20 Rohini12–2 PM · Mangolpuri1,400 consumers');
  });

  it('gives exact values by hover, tap and keyboard', async () => {
    serve(reply([day()]));
    render(<UpcomingCuts />);
    const busiest = await screen.findByRole('button', { name: /^Mangolpuri, 12–1 PM: Up to 1,866 consumers\. Part of Sec-20 Rohini, 12–2 PM, 1,400; / });
    const readout = screen.getByTestId('cuts-readout');
    expect(readout).toHaveTextContent('Up to 1,866 consumers');
    const small = screen.getByRole('button', { name: /^Shalimar Bagh, 9–10 AM: 212 consumers/ });
    fireEvent.pointerEnter(small);
    expect(readout).toHaveTextContent('212 consumersShalimar Bagh, 9–10 AM');
    fireEvent.click(busiest);
    expect(readout).toHaveTextContent('Mangolpuri, 12–1 PM');
    busiest.focus();
    fireEvent.keyDown(busiest, { key: 'ArrowRight' });
    expect(document.activeElement).toBe(screen.getByRole('button', { name: /^Mangolpuri, 1–2 PM/ }));
    expect(readout).toHaveTextContent('Mangolpuri, 1–2 PM');
    expect(screen.getAllByRole('button').filter(button => button.classList.contains('cuts-cell') && button.tabIndex === 0)).toHaveLength(1);
  });

  it('marks saved and bundled copies, and stops calling an old list the latest', async () => {
    for (const status of ['saved', 'bundled', 'live'] as const) {
      const fetched = '2026-12-16T22:46:00+05:30';
      serve(reply([day(status, '2026-12-18', fetched)], status, fetched));
      const { unmount } = render(<UpcomingCuts />);
      expect(await screen.findByText('Saved copy')).toBeInTheDocument();
      expect(screen.getByText('Saved copy from 16 Dec, 10:46 PM. Later changes may be missing.')).toBeInTheDocument();
      unmount();
    }
  });

  it('uses the copy on this device when offline, without ended cuts', async () => {
    serve(reply([day()]));
    const first = render(<UpcomingCuts />);
    await screen.findByText('Latest notice');
    first.unmount();
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('offline'); }));
    vi.setSystemTime(new Date('2026-12-18T12:30:00+05:30'));
    render(<UpcomingCuts />);
    expect(await screen.findByText(/GridShift could not be reached\. Saved copy from 17 Dec, 9:40 AM/)).toBeInTheDocument();
    expect(screen.queryByText(/Ramghat/)).not.toBeInTheDocument();
    expect(screen.getByText('Part of Sec-20 Rohini', { selector: 'b' })).toBeInTheDocument();
  });

  it('explains when nothing could be loaded', async () => {
    serve({}, false);
    render(<UpcomingCuts />);
    expect(await screen.findByText(/could not be loaded.*does not mean that no cuts are planned/)).toBeInTheDocument();
  });

  it('separates "none announced" from "this copy has run out"', async () => {
    serve(reply([]));
    const { unmount } = render(<UpcomingCuts />);
    expect(await screen.findByText(/No upcoming cuts are listed in the latest notice/)).toBeInTheDocument();
    unmount();
    serve(reply([], 'bundled', '2026-12-16T22:46:00+05:30'));
    render(<UpcomingCuts />);
    expect(await screen.findByText(/No upcoming cuts are in this saved copy/)).toBeInTheDocument();
  });

  it('switches between days, each with its own age', async () => {
    serve(reply([day('saved', '2026-12-18', '2026-12-16T22:46:00+05:30'), day('live', '2026-12-19')]));
    render(<UpcomingCuts />);
    expect(await screen.findByText('Saved copy')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: '19 Dec' }));
    expect(screen.getByRole('heading', { name: /19 Dec$/ })).toBeInTheDocument();
    expect(screen.getByText('Latest notice')).toBeInTheDocument();
  });
});
