import type { Workflow, Schedule } from './types';

const DB_NAME = 'gridshift-local-v2';
const STORE = 'workspace';

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(STORE);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error ?? new Error('IndexedDB unavailable'));
  });
}

export async function saveWorkspace(workflow: Workflow, schedule: Schedule | null): Promise<void> {
  try {
    const db = await openDb();
    await new Promise<void>((resolve, reject) => {
      const transaction = db.transaction(STORE, 'readwrite');
      transaction.objectStore(STORE).put({ workflow, schedule, savedAt: new Date().toISOString() }, 'current');
      transaction.oncomplete = () => resolve();
      transaction.onerror = () => reject(transaction.error ?? new Error('Could not save local workspace'));
    });
    db.close();
  } catch {
    // Keep the interface usable in browsers that disable IndexedDB.
    localStorage.setItem('gridshift-workspace-v2', JSON.stringify({ workflow, schedule }));
  }
}

export async function loadWorkspace(): Promise<{ workflow: Workflow; schedule: Schedule | null } | null> {
  try {
    const db = await openDb();
    const stored = await new Promise<{ workflow: Workflow; schedule: Schedule | null } | undefined>((resolve, reject) => {
      const request = db.transaction(STORE).objectStore(STORE).get('current');
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
    db.close();
    if (stored) return { workflow: stored.workflow, schedule: stored.schedule };
  } catch { /* Use local storage fallback below. */ }
  try { return JSON.parse(localStorage.getItem('gridshift-workspace-v2') ?? 'null'); } catch { return null; }
}
