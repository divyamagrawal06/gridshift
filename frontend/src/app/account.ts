import { useSyncExternalStore } from 'react';

export type AccountId = 'guest' | 'bakery';
export type Account = {
  id: AccountId; name: string; initials: string; note: string;
  /** Where this account's workspace is kept on this device. Guests keep the key used before accounts existed. */
  storeKey: string;
  /** The phone agent and the Live call page follow this business's day. */
  phoneAgent: boolean;
};

/** Not a security boundary: the bakery is a public sample, so it opens without a password. */
export const ACCOUNTS: Record<AccountId, Account> = {
  guest: { id: 'guest', name: 'My business', initials: 'MB', note: 'Saved on this device', storeKey: 'current', phoneAgent: false },
  bakery: { id: 'bakery', name: 'Asha’s Bakery', initials: 'AB', note: 'Demo account', storeKey: 'bakery', phoneAgent: true },
};

const KEY = 'gridshift-account';
const listeners = new Set<() => void>();
let chosen: AccountId | undefined;

function read(): AccountId {
  if (chosen) return chosen;
  try { return localStorage.getItem(KEY) === 'bakery' ? 'bakery' : 'guest'; } catch { return 'guest'; }
}

export function setAccount(id: AccountId) {
  chosen = undefined;
  try { if (id === 'guest') localStorage.removeItem(KEY); else localStorage.setItem(KEY, id); }
  catch { chosen = id; /* Storage is blocked: remember it until the tab closes. */ }
  listeners.forEach(listener => listener());
}

const subscribe = (listener: () => void) => { listeners.add(listener); return () => { listeners.delete(listener); }; };
export const useAccount = (): Account => ACCOUNTS[useSyncExternalStore(subscribe, read)];
