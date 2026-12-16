import type { BackupPlan, BackupSource, Evaluation, Outage, Schedule, Workflow } from './types';

const base = import.meta.env.VITE_API_BASE_URL ?? '';

async function request<T>(path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  const response = await fetch(`${base}${path}`, {
    method: body ? 'POST' : 'GET', headers: body ? { 'Content-Type': 'application/json' } : undefined,
    body: body ? JSON.stringify(body) : undefined, signal,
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
// The API gateway itself gives up at 29 seconds.
export const backupPlan = (workflow: Workflow, backup: BackupSource) => request<BackupPlan>('/api/backup-plan', { workflow, backup }, AbortSignal.timeout(30_000));
export const health = () => request<{ status: string }>('/api/health');
export const dataSummary = () => request<unknown>('/api/data-summary');
