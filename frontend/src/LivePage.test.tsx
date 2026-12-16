import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import LivePage, { opensLive } from './LivePage';
import type { LiveDay, LiveJob, LivePlan, LiveRun } from './live';

const at = (time: string) => `2026-12-17T${time}:00+05:30`;
const job = (id: string, title: string, status: LiveJob['status'], start: string, end: string, change: Partial<LiveJob> = {}): LiveJob =>
  ({ id, title, status, needs_power: false, start: at(start), end: at(end), due: at('13:45'), at_risk: false, ...change });
const before: LiveDay = {
  has_day: true, server_time: at('10:05'), planned_at: at('10:00'), revision: 1_000, last_action: 'demo_reset', power: 'on', cut: null, generator: null, answer: null,
  jobs: [job('charge', 'Charge POS & phone', 'now', '10:00', '10:30', { needs_power: true }), job('bake', 'Bake morning batch', 'now', '10:00', '11:00', { needs_power: true }), job('pack', 'Pack online orders', 'later', '11:00', '12:00')],
};
const off: LiveDay = {
  ...before, revision: 2_000, last_action: 'power_cut', power: 'off', cut: { start: at('10:05'), end: at('13:05'), guess: false },
  jobs: [job('mail', 'Reply to customer messages', 'now', '10:05', '10:35'), job('bake', 'Bake morning batch', 'later', '13:05', '14:05', { needs_power: true, at_risk: true, due: at('12:30') }),
    job('pack', 'Pack online orders', 'later', '14:05', '15:05', { at_risk: true })],
};
const run: LiveRun = {
  recommended: true, chosen: false, start: at('10:05'), end: at('11:05'), minutes: 60, cost_rupees: 200, cost_per_hour: 200, example_rate: true, max_minutes: 240, whole_cut_minutes: 180,
  whole_cut_cost_rupees: 600, limited: false, rest_of_cut: false, saved_job_ids: ['bake', 'pack'], at_risk_job_ids: [], shortest_proven: true, guess: false, asked_at: at('10:05'),
};
const chosen = { ...run, chosen: true };
const saved: LiveDay = { ...before, revision: 4_000, last_action: 'generator_saved', power: 'generator', cut: off.cut, generator: chosen, answer: chosen };

const reply = (plan: unknown, status = 200) => new Response(JSON.stringify(plan), { status });
let fetchMock: ReturnType<typeof vi.fn<(url: string, init: RequestInit) => Promise<Response>>>;
let hidden = false;
const wait = (ms: number) => act(async () => { await vi.advanceTimersByTimeAsync(ms); });
const setHidden = (value: boolean) => act(async () => { hidden = value; document.dispatchEvent(new Event('visibilitychange')); await vi.advanceTimersByTimeAsync(0); });
async function open(plan: LivePlan) {
  fetchMock.mockImplementation(async () => reply(plan));
  render(<LivePage />);
  await wait(0);
}
const region = (name: string) => screen.getByRole('region', { name });

describe('Live call page', () => {
  beforeEach(() => {
    vi.useFakeTimers(); vi.setSystemTime(new Date(at('10:03'))); hidden = false; sessionStorage.clear(); localStorage.clear(); window.history.replaceState(null, '', '/');
    vi.spyOn(document, 'hidden', 'get').mockImplementation(() => hidden);
    fetchMock = vi.fn(); vi.stubGlobal('fetch', fetchMock);
  });
  afterEach(() => { cleanup(); vi.useRealTimers(); vi.unstubAllGlobals(); vi.restoreAllMocks(); });

  it('shows the power, one main job, what is next and that nothing is late', async () => {
    await open(before);
    expect(region('Power')).toHaveTextContent('No power cut reported');
    expect(within(region('Do now')).getByRole('heading')).toHaveTextContent('Bake morning batch');
    expect(region('Do now')).toHaveTextContent('until 11:00 AM');
    expect(region('Do now')).toHaveTextContent('Also running: Charge POS & phone, until 10:30 AM');
    expect(region('Do now')).toHaveTextContent('NextPack online ordersat 11:00 AM');
    expect(region('Jobs at risk')).toHaveTextContent('Everything is on time');
  });

  it('follows the call: the cut, the generator answer, then the saved run', async () => {
    await open(before);
    fetchMock.mockImplementation(async () => reply(off));
    await wait(2_000);
    expect(region('Power')).toHaveTextContent('Power is offBack at about 1:05 PM');
    expect(within(region('Do now')).getByRole('heading')).toHaveTextContent('Reply to customer messages');
    expect(region('Jobs at risk')).toHaveTextContent('2 jobs at riskBake morning batchdue 12:30 PM');
    expect(region('Generator')).toHaveTextContent('Generator chalaun kya?');
    expect(region('Power')).toHaveClass('live-changed');

    fetchMock.mockImplementation(async () => reply({ ...off, revision: 3_000, last_action: 'generator_checked', answer: run }));
    await wait(2_000);
    expect(region('Generator')).toHaveTextContent('Suggested10:05 AM to 11:05 AM₹200for 60 minutes₹600for the whole cut');
    expect(region('Generator')).toHaveTextContent('Would save 2 jobs. Shortest run that saves this much work. Example rate: ₹200 an hour.');
    expect(region('Jobs at risk')).toHaveTextContent('2 jobs at risk');

    fetchMock.mockImplementation(async () => reply(saved));
    await wait(2_000);
    expect(region('Power')).toHaveTextContent('Generator is onuntil 11:05 AM');
    expect(region('Generator')).toHaveTextContent('In the plan');
    expect(region('Jobs at risk')).toHaveTextContent('2 jobs saved by the generator: Bake morning batch, Pack online orders');
  });

  it('does not claim more than the answer does', async () => {
    await open({ ...off, cut: { ...off.cut!, guess: true }, answer: { ...run, rest_of_cut: true, shortest_proven: false, guess: true, example_rate: false, cost_per_hour: 350, at_risk_job_ids: ['pack'] } });
    expect(region('Power')).toHaveTextContent('Guess: back at about 1:05 PM');
    expect(region('Generator')).toHaveTextContent('₹600for the rest of the cut');
    expect(region('Generator')).not.toHaveTextContent(/shortest|example/i);
    expect(region('Generator')).toHaveTextContent('Still at risk: Pack online orders. At ₹350 an hour. Depends on the guessed return time.');
  });

  it('says when the generator is not worth running, and asks when the cut should be over', async () => {
    await open({ ...off, power: 'check', answer: { ...run, recommended: false, start: null, end: null, minutes: 0, cost_rupees: 0, saved_job_ids: [] } });
    expect(region('Generator')).toHaveTextContent('Don’t run itAll work fits around the cut.');
    expect(region('Power')).toHaveTextContent('Is the power back?It was expected at about 1:05 PM');
  });

  it('shows caller text as text', async () => {
    await open({ ...before, jobs: [job('x', '<img src=x onerror=alert(1)>', 'now', '10:00', '11:00')] });
    expect(within(region('Do now')).getByRole('heading')).toHaveTextContent('<img src=x onerror=alert(1)>');
    expect(document.querySelector('img')).toBeNull();
  });

  it('has a clear empty state', async () => {
    await open({ has_day: false, server_time: at('10:00'), revision: 0 });
    expect(screen.getByRole('heading', { name: 'No jobs saved yet' })).toBeInTheDocument();
  });

  it('polls every two seconds only while visible', async () => {
    await open(before);
    await wait(4_000);
    expect(fetchMock).toHaveBeenCalledTimes(3);
    await setHidden(true);
    await wait(60_000);
    expect(fetchMock).toHaveBeenCalledTimes(3);
    await setHidden(false);
    expect(fetchMock).toHaveBeenCalledTimes(4);
    cleanup();
    await wait(10_000);
    expect(fetchMock).toHaveBeenCalledTimes(4);
  });

  it('says it is not connected, dims the old plan, retries more slowly and recovers', async () => {
    await open(before);
    fetchMock.mockRejectedValue(new TypeError('Failed to fetch'));
    await wait(2_000);
    expect(screen.getByRole('alert')).toHaveTextContent('Not connectedThis is the plan from 10:03 AM. It may be out of date.');
    expect(region('Do now').closest('.live-stale')).not.toBeNull();
    const calls = fetchMock.mock.calls.length;
    await wait(3_900); expect(fetchMock).toHaveBeenCalledTimes(calls);
    await wait(100); expect(fetchMock).toHaveBeenCalledTimes(calls + 1);
    await wait(60_000); expect(fetchMock.mock.calls.length).toBeLessThan(calls + 9);
    fetchMock.mockImplementation(async () => reply(off));
    await wait(10_000);
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(region('Power')).toHaveTextContent('Power is off');
  });

  it('treats a request that hangs, a server error and a wrong reply as not connected', async () => {
    await open(before);
    fetchMock.mockImplementation((_url, init) => new Promise((_resolve, reject) => init.signal!.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')))));
    await wait(2_000 + 8_000);
    expect(screen.getByRole('alert')).toHaveTextContent('Not connected');
    cleanup();
    for (const response of [() => reply({}, 503), () => new Response('<!doctype html>', { status: 200 })]) {
      fetchMock.mockImplementation(async () => response());
      render(<LivePage />);
      await wait(0);
      expect(screen.getByRole('alert')).toHaveTextContent('GridShift cannot be reached');
      cleanup();
    }
  });

  it('asks for the PIN once, sends it only in a header and keeps it only for the session', async () => {
    await open(saved);
    fetchMock.mockImplementation(async (url, init) => !url.includes('reset') ? reply(saved) : (init.headers as Record<string, string>)['X-Demo-Pin'] === 'right-pin' ? reply({ ...before, revision: 5_000 }) : reply({}, 401));
    fireEvent.click(screen.getByRole('button', { name: 'Reset demo' }));
    const submit = async (pin: string) => {
      fireEvent.change(screen.getByLabelText('Demo PIN'), { target: { value: pin } });
      fireEvent.submit(screen.getByLabelText('Demo PIN').closest('form')!);
      await wait(0);
    };
    await submit('wrong-pin');
    expect(screen.getByRole('alert')).toHaveTextContent('That PIN did not work');
    expect(sessionStorage.length).toBe(0);
    await submit('right-pin');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(region('Power')).toHaveTextContent('No power cut reported');

    fireEvent.click(screen.getByRole('button', { name: 'Reset demo' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    await wait(0);
    const resets = fetchMock.mock.calls.filter(([url]) => url.includes('reset'));
    expect(resets).toHaveLength(3);
    expect(resets.every(([url, init]) => url === '/api/demo/reset' && init.method === 'POST' && init.body === undefined)).toBe(true);
    expect(Object.values(sessionStorage)).toEqual(['right-pin']);
    expect(localStorage.length).toBe(0);
    expect(window.location.href).not.toContain('pin');
  });

  it('keeps its address while open so a refresh stays on this page', async () => {
    window.history.replaceState(null, '', '/#planner');
    await open(before);
    expect(window.location.search + window.location.hash).toBe('?view=live#planner');
    expect(opensLive()).toBe(true);
    cleanup();
    expect(window.location.search + window.location.hash).toBe('#planner');
  });
});
