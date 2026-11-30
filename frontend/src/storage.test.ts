import { afterEach, describe, expect, it } from 'vitest';
import 'fake-indexeddb/auto';
import { loadWorkspace, saveWorkspace } from './storage';
import { reportRowsToOutages } from './imports';
import { optimize } from './api';
import type { Workflow } from './types';

const workflow: Workflow = { horizon_start: '2026-11-30T08:00:00+05:30', horizon_hours: 6, tasks: [], outages: [], historical_hourly_risk: {} };

describe('offline workspace', () => {
  afterEach(() => { localStorage.clear(); indexedDB.deleteDatabase('gridshift-local'); });
  it('persists and restores a workflow using IndexedDB', async () => {
    await saveWorkspace(workflow, null);
    expect(await loadWorkspace()).toEqual({ workflow, schedule: null });
  });
  it('imports report rows as historical and skips incomplete rows', () => {
    const imported = reportRowsToOutages([
      { Date: '01-05-2024', Outage_Start_Time: '07:19', Outage_End_Time: '07:20', Grid_Name: 'ITPO' },
      { Date: 'bad-date', Start_Time: '', End_Time: '10:00' },
    ], 'outages_BRPL.csv', 123);
    expect(imported).toHaveLength(1);
    expect(imported[0].status).toBe('historical');
    expect(imported[0].scope).toBe('ITPO');
    expect(imported[0].start).toBe('2024-05-01T01:49:00.000Z');
  });
  it('keeps scheduler failure visible to the caller for offline handling', async () => {
    const originalFetch = globalThis.fetch;
    globalThis.fetch = async () => { throw new TypeError('offline'); };
    await expect(optimize(workflow)).rejects.toThrow('offline');
    globalThis.fetch = originalFetch;
  });
});
