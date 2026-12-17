import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import Papa from 'papaparse';
import { dataSummary, evaluate, health, optimize, reschedule } from '../api';
import { loadWorkspace, saveWorkspace } from '../storage';
import { reportRowsToOutages } from '../imports';
import { removeTask as unlinkTask } from '../workflow';
import { istHour } from '../lib/format';
import { bakeryWorkflow, demoWorkflow, morningIst } from './demo';
import type { Account } from './account';
import type { BackupPlan, EsmiHistoricalSummary, Evaluation, Outage, Schedule, Task, Workflow } from '../types';

export type Historical = {
  dataset: string; rows: number;
  discoms: Record<string, { rows: number; valid_rows: number; malformed_rows: number; zero_length_rows: number; reports_by_start_hour: Record<string, number> }>;
  esmi_sample?: EsmiHistoricalSummary;
};
export type ApiStatus = 'checking' | 'online' | 'offline';
export type Pending = 'optimize' | 'reschedule' | 'evaluate' | null;
export type ToastTone = 'info' | 'success' | 'error';
export type Toast = { id: number; tone: ToastTone; text: string };

type Workspace = {
  workflow: Workflow; schedule: Schedule | null; evaluation: Evaluation | null;
  historical: Historical | null; historicalStatus: 'loading' | 'ready' | 'missing';
  restored: boolean; apiStatus: ApiStatus; pending: Pending; importedCount: number;
  toasts: Toast[]; dismissToast: (id: number) => void; notify: (text: string, tone?: ToastTone) => void;
  runOptimize: () => Promise<Schedule | null>; runEvaluation: () => Promise<void>;
  addOutage: (outage: Outage) => Promise<void>; simulateOutage: () => Promise<void>;
  /** Turns an announced (planned) cut into a certain one and replans, so no power work is placed in it. */
  confirmOutage: (id: string) => Promise<void>;
  /** Sets when the working day starts and how long it runs, then replans. Deadlines move with the date. */
  setWorkingDay: (start: string, hours: number) => Promise<void>;
  /** Clears the progress that replanning around cuts recorded, so every task is planned again from scratch. */
  startOver: () => Promise<void>;
  importCsv: (file: File) => void; addTask: (task: Task) => void; removeTask: (id: string) => void;
  setDependencies: (id: string, dependencies: string[]) => void;
  /** Backup-power answer from BackupCard (PR #3). While it recommends a run, Schedule previews that plan. */
  backupPlan: BackupPlan | null; setBackupPlan: (plan: BackupPlan | null) => void; exportWorkspace: () => void;
};

const WorkspaceContext = createContext<Workspace | null>(null);

const PROGRESS_FIX = 'gridshift-progress-reset-v1';
let needsProgressFix: boolean | null = null;

export function useWorkspace(): Workspace {
  const value = useContext(WorkspaceContext);
  if (!value) throw new Error('useWorkspace must be used inside WorkspaceProvider');
  return value;
}

function hourlyIndex(summary: Historical): Record<number, number> {
  const counts = Array.from({ length: 24 }, (_, hour) => Object.values(summary.discoms).reduce((sum, d) => sum + Number(d.reports_by_start_hour[String(hour)] ?? 0), 0));
  const max = Math.max(...counts, 1);
  return Object.fromEntries(counts.map((c, hour) => [hour, Math.round(c * 100 / max)]));
}

const reason = (error: unknown) => error instanceof Error ? error.message : 'offline';

/** One account's workspace. Mount it with `key={account.id}`: a switch must start over, or one account's plan is saved over the other's. */
export function WorkspaceProvider({ account, children }: { account: Account; children: ReactNode }) {
  const { storeKey } = account;
  const importedKey = storeKey === 'current' ? 'gridshift-imported-count' : `gridshift-imported-count-${storeKey}`;
  const [workflow, setWorkflow] = useState<Workflow>(() => account.id === 'bakery' ? bakeryWorkflow() : demoWorkflow());
  const [schedule, setSchedule] = useState<Schedule | null>(null);
  const [evaluation, setEvaluation] = useState<Evaluation | null>(null);
  const [historical, setHistorical] = useState<Historical | null>(null);
  const [historicalStatus, setHistoricalStatus] = useState<'loading' | 'ready' | 'missing'>('loading');
  const [restored, setRestored] = useState(false);
  const [apiStatus, setApiStatus] = useState<ApiStatus>('checking');
  const [pending, setPending] = useState<Pending>(null);
  const [importedCount, setImportedCount] = useState(() => Number(localStorage.getItem(importedKey) ?? 0));
  const [toasts, setToasts] = useState<Toast[]>([]);
  const [backupPlan, setBackupPlan] = useState<BackupPlan | null>(null);
  const [replanOnRestore, setReplanOnRestore] = useState(false);
  const toastId = useRef(0);

  const notify = useCallback((text: string, tone: ToastTone = 'info') => {
    const id = ++toastId.current;
    // The same message again replaces the old one instead of stacking a copy.
    setToasts(current => [...current.filter(t => t.text !== text).slice(-2), { id, tone, text }]);
    window.setTimeout(() => setToasts(current => current.filter(t => t.id !== id)), tone === 'error' ? 9000 : 5000);
  }, []);
  const dismissToast = useCallback((id: number) => setToasts(current => current.filter(t => t.id !== id)), []);

  useEffect(() => {
    const applyHistorical = (summary: Historical) => {
      setHistorical(summary); setHistoricalStatus('ready');
      const historical_hourly_risk = hourlyIndex(summary);
      setWorkflow(current => ({ ...current, historical_hourly_risk }));
    };
    loadWorkspace(storeKey).then(saved => {
      if (saved) {
        // Older versions marked work before every added cut as done and moved the day's start to the cut.
        // Clear that once, so every task is planned again; the replan runs as soon as the workspace is restored.
        // Decided once per page load: React runs this effect twice in development, and the second run must agree with the first.
        // Accounts came later than those versions, so only the visitor's own workspace can need it.
        if (storeKey === 'current') needsProgressFix ??= !localStorage.getItem(PROGRESS_FIX);
        const stale = storeKey === 'current' && needsProgressFix && saved.workflow.tasks.some(t => t.completed_minutes > 0);
        if (storeKey === 'current') localStorage.setItem(PROGRESS_FIX, '1');
        const tasks = stale ? saved.workflow.tasks.map(t => ({ ...t, completed_minutes: 0 })) : saved.workflow.tasks;
        // The day's start had been moved to the last cut; put it back to 8 am that day (replans kept the day's length).
        const start = stale ? morningIst(new Date(saved.workflow.horizon_start)) : saved.workflow.horizon_start;
        const moved = (new Date(saved.workflow.horizon_start).getTime() - new Date(start).getTime()) / 3_600_000;
        const hours = saved.workflow.horizon_hours;
        setWorkflow(current => ({ ...saved.workflow, horizon_start: stale && moved > 0 ? start : saved.workflow.horizon_start, horizon_hours: hours, tasks, historical_hourly_risk: Object.keys(current.historical_hourly_risk).length ? current.historical_hourly_risk : saved.workflow.historical_hourly_risk }));
        setSchedule(stale ? null : saved.schedule);
        if (stale) setReplanOnRestore(true);
      } else if (storeKey === 'current') localStorage.setItem(PROGRESS_FIX, '1');
    }).finally(() => setRestored(true));
    health().then(() => setApiStatus('online')).catch(() => setApiStatus('offline'));
    dataSummary().then(data => applyHistorical(data as Historical)).catch(() => Promise.all([
      fetch('/data/trustbridge-summary.json').then(r => r.ok ? r.json() : null).catch(() => null),
      fetch('/data/esmi-summary.json').then(r => r.ok ? r.json() : null).catch(() => null),
    ]).then(([trustbridge, esmi]) => {
      if (trustbridge) applyHistorical({ ...trustbridge, ...(esmi ? { esmi_sample: esmi } : {}) } as Historical);
      else { setHistorical(null); setHistoricalStatus('missing'); }
    }));
  }, [storeKey]);

  // Saving before the stored workspace is restored would overwrite it with the demo.
  useEffect(() => { if (restored) saveWorkspace(workflow, schedule, storeKey); }, [restored, workflow, schedule, storeKey]);
  useEffect(() => { localStorage.setItem(importedKey, String(importedCount)); }, [importedCount, importedKey]);
  // A backup answer belongs to the workflow it was asked about (same rule as main's App.tsx).
  useEffect(() => { setBackupPlan(null); }, [workflow]);

  const latest = useRef({ workflow, schedule });
  latest.current = { workflow, schedule };

  const optimizeWith = useCallback(async (next: Workflow): Promise<Schedule | null> => {
    setPending('optimize');
    try { const result = await optimize(next); setSchedule(result); setApiStatus('online'); notify('Schedule updated.', 'success'); return result; }
    catch (error) { setApiStatus('offline'); notify(`Couldn't reach the scheduler (${reason(error)}). Your workflow is still saved on this device.`, 'error'); return null; }
    finally { setPending(null); }
  }, [notify]);

  const rescheduleWith = useCallback(async (next: Workflow, current: Schedule | null, outage: Outage) => {
    if (!current) { await optimizeWith(next); return; }
    setPending('reschedule');
    try {
      const result = await reschedule(next, current, outage);
      setWorkflow(result.workflow); setSchedule(result.schedule); setApiStatus('online');
      notify('Replanned around the outage. Checkpointed work was kept.', 'success');
    } catch (error) { setApiStatus('offline'); notify(`Couldn't reschedule (${reason(error)}). Your saved plan is unchanged.`, 'error'); }
    finally { setPending(null); }
  }, [notify, optimizeWith]);

  const runOptimize = useCallback(() => optimizeWith(latest.current.workflow), [optimizeWith]);
  useEffect(() => { if (restored && replanOnRestore) { setReplanOnRestore(false); optimizeWith(latest.current.workflow); } }, [restored, replanOnRestore, optimizeWith]);

  const runEvaluation = useCallback(async () => {
    setPending('evaluate');
    try { setEvaluation(await evaluate(latest.current.workflow)); setApiStatus('online'); }
    catch { setApiStatus('offline'); notify('The comparison needs the GridShift API. Your workflow is still available offline.', 'error'); }
    finally { setPending(null); }
  }, [notify]);

  const addOutage = useCallback(async (outage: Outage) => {
    const { workflow: current, schedule: currentSchedule } = latest.current;
    const next = { ...current, outages: [...current.outages.filter(item => item.id !== outage.id), outage] };
    setWorkflow(next);
    // Only a cut that has already begun is replanned from the moment power went; a cut later in the day replans the whole day,
    // so the day keeps its start time and no task is marked as done.
    if (outage.status === 'confirmed' && new Date(outage.start).getTime() <= Date.now() && new Date(outage.end).getTime() > Date.now()) await rescheduleWith(next, currentSchedule, outage);
    else if (outage.status === 'confirmed') await optimizeWith(next);
    else notify('Possible cut saved. Power work avoids it unless a deadline needs it.');
  }, [notify, rescheduleWith, optimizeWith]);

  const confirmOutage = useCallback(async (id: string) => {
    const { workflow: current } = latest.current;
    const next = { ...current, outages: current.outages.map(o => o.id === id ? { ...o, status: 'confirmed' as const } : o) };
    setWorkflow(next);
    await optimizeWith(next);
  }, [optimizeWith]);

  const simulateOutage = useCallback(async () => {
    const { workflow: current } = latest.current;
    const begin = new Date(current.horizon_start).getTime();
    const event: Outage = { id: `sim-${Date.now()}`, start: new Date(begin + 75 * 60_000).toISOString(), end: new Date(begin + 195 * 60_000).toISOString(), status: 'confirmed', scope: 'Demo workspace', source: 'Your outage simulation', reason: 'Unexpected supply interruption' };
    const next = { ...current, outages: [...current.outages, event] };
    // A what-if: replan the whole day around the cut, keeping the day's start time.
    setWorkflow(next); await optimizeWith(next);
  }, [optimizeWith]);

  const importCsv = useCallback((file: File) => {
    Papa.parse<Record<string, string>>(file, { header: true, skipEmptyLines: true, complete: ({ data }) => {
      const records: Outage[] = reportRowsToOutages(data, file.name);
      if (!records.length) { notify('No valid rows found. The file needs Date, start time and end time columns.', 'error'); return; }
      const hourlyCounts = Array.from({ length: 24 }, () => 0);
      for (const record of records) { const hour = istHour(record.start); if (Number.isInteger(hour) && hour >= 0 && hour < 24) hourlyCounts[hour] += 1; }
      const importedMax = Math.max(...hourlyCounts, 1);
      const importedRisk = hourlyCounts.map(c => Math.round(c * 100 / importedMax));
      setWorkflow(current => ({ ...current, historical_hourly_risk: Object.fromEntries(importedRisk.map((value, hour) => [hour, current.historical_hourly_risk[hour] === undefined ? value : Math.round((Number(current.historical_hourly_risk[hour]) + value) / 2)])) }));
      setImportedCount(c => c + records.length);
      notify(`Imported ${records.length.toLocaleString('en-IN')} past reports into the hour-of-day pattern. None were treated as upcoming outages.`, 'success');
    }, error: err => notify(`Couldn't read the CSV: ${err.message}`, 'error') });
  }, [notify]);

  const setWorkingDay = useCallback(async (start: string, hours: number) => {
    const { workflow: current } = latest.current;
    const dayMs = 86_400_000;
    const istDay = (iso: string) => Math.floor((new Date(iso).getTime() + 330 * 60_000) / dayMs);
    const shift = (istDay(start) - istDay(current.horizon_start)) * dayMs;
    const next = { ...current, horizon_start: start, horizon_hours: hours,
      // A new day starts fresh: no work is carried over as already done.
      tasks: current.tasks.map(t => ({ ...t, completed_minutes: 0, deadline: shift ? new Date(new Date(t.deadline).getTime() + shift).toISOString() : t.deadline })) };
    setWorkflow(next); setSchedule(null);
    await optimizeWith(next);
  }, [optimizeWith]);

  const startOver = useCallback(async () => {
    const { workflow: current } = latest.current;
    const next = { ...current, tasks: current.tasks.map(t => ({ ...t, completed_minutes: 0 })) };
    setWorkflow(next); setSchedule(null);
    await optimizeWith(next);
  }, [optimizeWith]);

  const addTask = useCallback((task: Task) => { setWorkflow(w => ({ ...w, tasks: [...w.tasks, task] })); notify('Task added. Optimize to place it.'); }, [notify]);
  const removeTask = useCallback((id: string) => setWorkflow(w => ({ ...w, tasks: unlinkTask(w.tasks, id) })), []);
  const setDependencies = useCallback((id: string, dependencies: string[]) => setWorkflow(w => ({ ...w, tasks: w.tasks.map(t => t.id === id ? { ...t, dependencies } : t) })), []);

  // Same export as main's App.tsx (PR #3): the workflow, schedule and import count as a JSON download.
  const exportWorkspace = useCallback(() => {
    const payload = { schema_version: 1, workflow: latest.current.workflow, schedule: latest.current.schedule, imported_report_count: importedCount };
    const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' }));
    const link = document.createElement('a');
    link.href = url; link.download = 'gridshift-workspace.json'; link.click();
    URL.revokeObjectURL(url);
    notify('Workspace export downloaded. Keep it private because it includes task details.');
  }, [importedCount, notify]);

  const value = useMemo<Workspace>(() => ({
    workflow, schedule, evaluation, historical, historicalStatus, restored, apiStatus, pending, importedCount, toasts,
    dismissToast, notify, runOptimize, runEvaluation, addOutage, confirmOutage, setWorkingDay, startOver, simulateOutage, importCsv, addTask, removeTask, setDependencies, backupPlan, setBackupPlan, exportWorkspace,
  }), [workflow, schedule, evaluation, historical, historicalStatus, restored, apiStatus, pending, importedCount, toasts, dismissToast, notify, runOptimize, runEvaluation, addOutage, confirmOutage, setWorkingDay, startOver, simulateOutage, importCsv, addTask, removeTask, setDependencies, backupPlan, exportWorkspace]);

  return <WorkspaceContext.Provider value={value}>{children}</WorkspaceContext.Provider>;
}
