import type { Task } from '../../types';

export type GraphNode = { task: Task; depth: number; slot: number; x: number; y: number };
export type GraphEdge = { from: string; to: string; d: string };
export type GraphLayout = { nodes: GraphNode[]; edges: GraphEdge[]; width: number; height: number };

/** Longest-path depth for each task: a task sits one column after its latest prerequisite. Dangling ids are ignored. */
export function depths(tasks: Task[]): Map<string, number> {
  const byId = new Map(tasks.map(t => [t.id, t]));
  const memo = new Map<string, number>();
  const visit = (id: string, trail: Set<string>): number => {
    if (memo.has(id)) return memo.get(id)!;
    if (trail.has(id)) return 0; // cycles are rejected by the API; never loop here
    trail.add(id);
    const deps = (byId.get(id)?.dependencies ?? []).filter(d => byId.has(d));
    const depth = deps.length ? Math.max(...deps.map(d => visit(d, trail))) + 1 : 0;
    trail.delete(id); memo.set(id, depth);
    return depth;
  };
  tasks.forEach(t => visit(t.id, new Set()));
  return memo;
}

type Size = { nodeW: number; nodeH: number; gapX: number; gapY: number };

/** Layered left-to-right layout: columns by depth, rows in input order. Edges are curves from a prerequisite's right edge to the dependent's left edge. */
export function layeredLayout(tasks: Task[], size: Size = { nodeW: 200, nodeH: 64, gapX: 56, gapY: 16 }): GraphLayout {
  const depth = depths(tasks);
  const columns = new Map<number, Task[]>();
  for (const task of tasks) { const d = depth.get(task.id) ?? 0; columns.set(d, [...(columns.get(d) ?? []), task]); }
  const nodes: GraphNode[] = [];
  for (const [d, column] of columns) column.forEach((task, slot) => nodes.push({ task, depth: d, slot, x: d * (size.nodeW + size.gapX), y: slot * (size.nodeH + size.gapY) }));
  const at = new Map(nodes.map(n => [n.task.id, n]));
  const edges: GraphEdge[] = [];
  for (const node of nodes) for (const dep of node.task.dependencies) {
    const from = at.get(dep); if (!from) continue;
    const x1 = from.x + size.nodeW, y1 = from.y + size.nodeH / 2, x2 = node.x, y2 = node.y + size.nodeH / 2;
    const mid = (x2 - x1) / 2;
    edges.push({ from: dep, to: node.task.id, d: `M${x1},${y1} C${x1 + mid},${y1} ${x2 - mid},${y2} ${x2},${y2}` });
  }
  const cols = Math.max(1, columns.size), rows = Math.max(1, ...[...columns.values()].map(c => c.length));
  return { nodes, edges, width: cols * size.nodeW + (cols - 1) * size.gapX, height: rows * size.nodeH + (rows - 1) * size.gapY };
}

/** Prerequisites and dependents of a task (direct), used to highlight a selection. */
export function neighbours(tasks: Task[], id: string): Set<string> {
  const set = new Set<string>([id]);
  const task = tasks.find(t => t.id === id);
  task?.dependencies.forEach(d => set.add(d));
  tasks.filter(t => t.dependencies.includes(id)).forEach(t => set.add(t.id));
  return set;
}
