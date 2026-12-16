import { describe, expect, it } from 'vitest';
import { depths, layeredLayout, neighbours } from './graphModel';
import type { Task } from '../../types';

const t = (id: string, dependencies: string[] = []): Task => ({ id, title: id, duration_minutes: 30, dependencies, deadline: '2026-12-17T12:00:00+05:30', priority: 3, resources: [], requires_electricity: false, checkpoint_minutes: 15, completed_minutes: 0 });
const bakery = [t('prep'), t('charge'), t('bake', ['prep']), t('pack', ['bake']), t('deliver', ['pack']), t('label', ['prep', 'pack'])];

describe('dependency graph layout', () => {
  it('puts each task one column after its latest prerequisite', () => {
    expect(Object.fromEntries(depths(bakery))).toEqual({ prep: 0, charge: 0, bake: 1, pack: 2, deliver: 3, label: 3 });
  });
  it('draws one edge per dependency, left to right', () => {
    const layout = layeredLayout(bakery);
    expect(layout.edges.map(e => `${e.from}>${e.to}`).sort()).toEqual(['bake>pack', 'pack>deliver', 'pack>label', 'prep>bake', 'prep>label']);
    const prep = layout.nodes.find(n => n.task.id === 'prep')!, bake = layout.nodes.find(n => n.task.id === 'bake')!;
    expect(bake.x).toBeGreaterThan(prep.x);
  });
  it('ignores links to tasks that no longer exist', () => {
    expect(layeredLayout([t('pack', ['gone'])]).edges).toEqual([]);
  });
  it('highlights direct prerequisites and dependents', () => {
    expect([...neighbours(bakery, 'pack')].sort()).toEqual(['bake', 'deliver', 'label', 'pack']);
  });
});
