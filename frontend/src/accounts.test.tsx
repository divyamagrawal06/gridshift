import 'fake-indexeddb/auto';
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { readFileSync } from 'node:fs';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { AppRoutes } from './App';
import { ACCOUNTS, setAccount } from './app/account';
import { bakeryWorkflow } from './app/demo';
import { clearWorkspace, loadWorkspace, saveWorkspace } from './storage';
import type { Workflow } from './types';

const day = (id: string, title: string): Workflow => ({
  horizon_start: '2026-12-17T08:00:00+05:30', horizon_hours: 10, historical_hourly_risk: {}, outages: [],
  tasks: [{ id, title, duration_minutes: 30, dependencies: [], deadline: '2026-12-17T12:00:00+05:30', priority: 3, resources: [], requires_electricity: false, checkpoint_minutes: 15, completed_minutes: 0 }],
});
const open = (path: string) => render(<MemoryRouter initialEntries={[path]}><AppRoutes /></MemoryRouter>);
const ids = async (key?: string) => (await loadWorkspace(key))?.workflow.tasks.map(task => task.id);
const openMenu = (name: string) => fireEvent.click(screen.getAllByRole('button', { name: new RegExp(name) })[0]);
const slow = { timeout: 5000 };

describe('Accounts', () => {
  beforeEach(async () => {
    localStorage.clear(); setAccount('guest');
    await clearWorkspace('current'); await clearWorkspace('bakery');
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('offline')));
    vi.stubGlobal('scrollTo', vi.fn());
  });
  afterEach(() => { cleanup(); vi.unstubAllGlobals(); });

  it('opens a general workspace without the live call page when nobody is signed in', async () => {
    open('/app/workflow');
    expect((await screen.findAllByText('Machine work for orders', {}, slow)).length).toBeGreaterThan(0);
    expect(screen.queryByText('Bake morning batch')).toBeNull();
    expect(screen.queryByRole('link', { name: 'Live call' })).toBeNull();
    openMenu('My business');
    expect(screen.getByRole('menuitem', { name: 'Sign in' })).toBeInTheDocument();
  });

  it('signs in to a fresh bakery day and back out, leaving the visitor’s own work alone', async () => {
    await saveWorkspace(day('mine', 'Stitch school uniforms'), null);
    await saveWorkspace(day('old', 'Yesterday’s cake'), null, 'bakery');
    open('/login');
    fireEvent.click(screen.getByRole('button', { name: 'Sign in to the demo' }));
    expect(await screen.findByText('Demo account', {}, slow)).toBeInTheDocument();
    expect(screen.getAllByRole('link', { name: 'Live call' }).length).toBeGreaterThan(0);
    await waitFor(async () => expect(await ids('bakery')).toEqual(bakeryWorkflow().tasks.map(task => task.id)));
    expect(await ids()).toEqual(['mine']);

    openMenu(ACCOUNTS.bakery.name);
    fireEvent.click(screen.getByRole('menuitem', { name: 'Sign out' }));
    expect(await screen.findByRole('heading', { level: 1, name: /Which orders can I still deliver/ })).toBeInTheDocument();
    cleanup();
    open('/app/workflow');
    expect((await screen.findAllByText('Stitch school uniforms', {}, slow)).length).toBeGreaterThan(0);
    expect(await ids()).toEqual(['mine']);
  });

  it('keeps bakery changes after a refresh', async () => {
    setAccount('bakery');
    await saveWorkspace(day('cake', 'Ice the wedding cake'), null, 'bakery');
    open('/app/workflow');
    expect((await screen.findAllByText('Ice the wedding cake', {}, slow)).length).toBeGreaterThan(0);
  });

  it('opens the live call page from its address and signs in to the bakery', async () => {
    open('/app/live');
    expect(await screen.findByRole('heading', { level: 1, name: 'Live call' }, slow)).toBeInTheDocument();
    expect(screen.getAllByText(ACCOUNTS.bakery.name).length).toBeGreaterThan(0);
  });

  it('can sign out from the live call page', async () => {
    open('/app/live');
    await screen.findByRole('heading', { level: 1, name: 'Live call' }, slow);
    openMenu(ACCOUNTS.bakery.name);
    fireEvent.click(screen.getByRole('menuitem', { name: 'Sign out' }));
    expect(await screen.findByRole('heading', { level: 1, name: /Which orders can I still deliver/ })).toBeInTheDocument();
    expect(localStorage.getItem('gridshift-account')).toBeNull();
  });

  it('uses the same jobs as the phone agent’s bakery', () => {
    const source = readFileSync('../backend/app/live.py', 'utf8');
    for (const task of bakeryWorkflow().tasks) expect(source).toContain(`("${task.id}", "${task.title}"`);
  });
});
