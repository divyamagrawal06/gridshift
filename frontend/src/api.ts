import type { Evaluation, Outage, Schedule, Workflow } from './types';

const base = import.meta.env.VITE_API_BASE_URL ?? '';

async function request<T>(path: string, body?: unknown): Promise<T> {
  const response = await fetch(`${base}${path}`, {
    method: body ? 'POST' : 'GET', headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(detail || `GridShift API returned ${response.status}`);
  }
  return response.json() as Promise<T>;
}

export const optimize = (workflow: Workflow) => request<Schedule>('/api/optimize', workflow);
export const evaluate = (workflow: Workflow) => request<Evaluation>('/api/evaluate', workflow);
export const reschedule = (workflow: Workflow, current_schedule: Schedule, outage: Outage) => request<{ workflow: Workflow; schedule: Schedule }>('/api/reschedule', { workflow, current_schedule, outage });
export const health = () => request<{ status: string }>('/api/health');
export const dataSummary = () => request<unknown>('/api/data-summary');
