import { describe, expect, it } from 'vitest';
import { checkpointFor, removeTask } from './workflow';
import type { Task } from './types';

const task = (id: string, dependencies: string[] = []): Task => ({
  id, title: id, duration_minutes: 30, dependencies, deadline: '2026-11-30T12:00:00+05:30', priority: 3,
  resources: [], requires_electricity: false, checkpoint_minutes: 15, completed_minutes: 0,
});

describe('removeTask', () => {
  it('keeps dependent tasks and drops only the link to the removed task', () => {
    const tasks = [task('prep'), task('bake', ['prep']), task('pack', ['bake'])];
    const result = removeTask(tasks, 'prep');
    expect(result.map(t => t.id)).toEqual(['bake', 'pack']);
    expect(result.find(t => t.id === 'bake')!.dependencies).toEqual([]);
    expect(result.find(t => t.id === 'pack')!.dependencies).toEqual(['bake']);
  });

  it('never leaves a dependency on a task that no longer exists', () => {
    const tasks = [task('a'), task('b', ['a']), task('c', ['a', 'b'])];
    const ids = new Set(removeTask(tasks, 'a').map(t => t.id));
    for (const t of removeTask(tasks, 'a')) for (const dep of t.dependencies) expect(ids.has(dep)).toBe(true);
  });
});

describe('checkpointFor', () => {
  it('stays inside the API range of 5 to 240 minutes', () => {
    expect(checkpointFor(3)).toBe(5);
    expect(checkpointFor(20)).toBe(20);
    expect(checkpointFor(600)).toBe(30);
  });
});
