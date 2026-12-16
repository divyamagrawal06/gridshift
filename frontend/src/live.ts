import { useCallback, useEffect, useRef, useState } from 'react';

export type LiveJob = { id: string; title: string; needs_power: boolean; status: 'now' | 'later' | 'done' | 'unscheduled'; start: string | null; end: string | null; due: string; at_risk: boolean };
export type LiveRun = {
  recommended: boolean; chosen: boolean; start: string | null; end: string | null; minutes: number; cost_rupees: number; cost_per_hour: number; example_rate: boolean; max_minutes: number;
  whole_cut_minutes: number; whole_cut_cost_rupees: number; limited: boolean; rest_of_cut: boolean; saved_job_ids: string[]; at_risk_job_ids: string[]; shortest_proven: boolean; guess: boolean; asked_at: string;
};
export type LiveDay = {
  has_day: true; server_time: string; planned_at: string; revision: number; last_action: string; power: 'on' | 'off' | 'generator' | 'check';
  cut: { start: string; end: string; guess: boolean } | null; jobs: LiveJob[]; generator: LiveRun | null; answer: LiveRun | null;
};
export type LivePlan = LiveDay | { has_day: false; server_time: string; revision: number };
/** `checking` is the moment after the page opens or becomes visible again, before the first answer. */
export type LiveStatus = 'checking' | 'live' | 'lost';

const base = import.meta.env.VITE_API_BASE_URL ?? '';
export const POLL_MS = 2_000;
export const MAX_RETRY_MS = 10_000;
// A cold start takes about 4.5 seconds, so anything much longer means the connection is gone.
export const TIMEOUT_MS = 8_000;

export class LiveError extends Error { constructor(readonly status: number) { super(`GridShift API returned ${status}`); } }

async function read(path: string, init: RequestInit): Promise<LivePlan> {
  const response = await fetch(`${base}${path}`, { ...init, cache: 'no-store' });
  if (!response.ok) throw new LiveError(response.status);
  const plan = await response.json();
  if (typeof plan?.has_day !== 'boolean') throw new LiveError(response.status);
  return plan as LivePlan;
}

export const livePlan = (signal: AbortSignal) => read('/api/live-plan', { signal });
export const resetDemo = (pin: string) => read('/api/demo/reset', { method: 'POST', headers: { 'X-Demo-Pin': pin }, signal: AbortSignal.timeout(20_000) });

/** Reads the live plan every two seconds while the page is open and visible, and less often while it fails. */
export function useLivePlan(): { plan: LivePlan | null; status: LiveStatus; readAt: number; show: (plan: LivePlan) => void } {
  const [plan, setPlan] = useState<LivePlan | null>(null);
  const [status, setStatus] = useState<LiveStatus>('checking');
  const [readAt, setReadAt] = useState(0);
  const restart = useRef<(delay: number) => void>(() => undefined);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let current: AbortController | undefined;
    let failures = 0;
    const stop = () => { clearTimeout(timer); current?.abort(); current = undefined; };
    const poll = async () => {
      const mine = current = new AbortController();
      const timeout = setTimeout(() => mine.abort(), TIMEOUT_MS);
      try {
        const next = await livePlan(mine.signal);
        if (mine !== current) return;
        failures = 0;
        setPlan(next); setReadAt(Date.now()); setStatus('live');
      } catch {
        if (mine !== current) return;
        failures += 1;
        setStatus('lost');
      } finally {
        clearTimeout(timeout);
      }
      timer = setTimeout(poll, Math.min(POLL_MS * 2 ** failures, MAX_RETRY_MS));
    };
    restart.current = delay => { stop(); if (!document.hidden) timer = setTimeout(poll, delay); };
    const wake = () => {
      stop();
      if (document.hidden) return;
      setStatus(value => value === 'live' ? 'checking' : value);
      void poll();
    };
    wake();
    document.addEventListener('visibilitychange', wake);
    window.addEventListener('online', wake);
    return () => { stop(); document.removeEventListener('visibilitychange', wake); window.removeEventListener('online', wake); };
  }, []);

  const show = useCallback((next: LivePlan) => { setPlan(next); setReadAt(Date.now()); setStatus('live'); restart.current(POLL_MS); }, []);
  return { plan, status, readAt, show };
}
