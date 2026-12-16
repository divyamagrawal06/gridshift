import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ReactFlow, Background, Controls, Handle, Position, MarkerType, BaseEdge, EdgeLabelRenderer, getBezierPath,
  applyNodeChanges, type Connection, type Edge, type EdgeProps, type Node, type NodeChange, type NodeProps,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { X, Zap } from 'lucide-react';
import type { Task } from '../../types';
import { durationLabel } from '../../lib/format';
import { layeredLayout } from './graphModel';
import styles from './DependencyGraph.module.css';

const SIZE = { nodeW: 200, nodeH: 64, gapX: 72, gapY: 18 };

type TaskNode = Node<{ task: Task }, 'task'>;
type LinkEdge = Edge<{ onRemove: (id: string) => void }, 'link'>;

function TaskCard({ data }: NodeProps<TaskNode>) {
  const { task } = data;
  return <div className={styles.node} data-power={task.requires_electricity}>
    <Handle type="target" position={Position.Left} className={styles.handle} />
    <b title={task.title}>{task.title}</b>
    <span>{durationLabel(task.duration_minutes)}{task.requires_electricity && <> · <Zap size={12} aria-hidden /> needs power</>}</span>
    <Handle type="source" position={Position.Right} className={styles.handle} />
  </div>;
}

function LinkEdgeView({ id, sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, markerEnd, data }: EdgeProps<LinkEdge>) {
  const [path, labelX, labelY] = getBezierPath({ sourceX, sourceY, sourcePosition, targetX, targetY, targetPosition });
  return <>
    <BaseEdge id={id} path={path} markerEnd={markerEnd} className={styles.edge} />
    <EdgeLabelRenderer>
      <button type="button" className={`${styles.unlink} nodrag nopan`} style={{ transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)` }}
        onClick={() => data?.onRemove(id)} aria-label="Remove this link" title="Remove this link"><X size={12} aria-hidden /></button>
    </EdgeLabelRenderer>
  </>;
}

const nodeTypes = { task: TaskCard };
const edgeTypes = { link: LinkEdgeView };

/** True if `from` already (directly or not) waits for `to`, so linking to → from would loop. */
function waitsFor(tasks: Task[], from: string, to: string): boolean {
  const byId = new Map(tasks.map(t => [t.id, t]));
  const seen = new Set<string>();
  const stack = [from];
  while (stack.length) {
    const id = stack.pop()!;
    if (id === to) return true;
    if (seen.has(id)) continue;
    seen.add(id);
    stack.push(...(byId.get(id)?.dependencies ?? []));
  }
  return false;
}

/**
 * The order of work, set by the user: drag from a task's right dot to another task to say the second waits for the first.
 * Each link has a remove button. Tasks can be dragged around; positions only matter on screen.
 */
export function DependencyGraph({ tasks, onChange }: { tasks: Task[]; onChange: (taskId: string, dependencies: string[]) => void }) {
  const [nodes, setNodes] = useState<TaskNode[]>([]);

  // Keep each node's place (and React Flow's measurements) across edits; new tasks get a spot from the layered layout.
  useEffect(() => {
    const layout = layeredLayout(tasks, SIZE);
    const spot = new Map(layout.nodes.map(n => [n.task.id, { x: n.x, y: n.y }]));
    setNodes(current => tasks.map(task => {
      const existing = current.find(n => n.id === task.id);
      return existing ? { ...existing, data: { task } } : { id: task.id, type: 'task', position: spot.get(task.id) ?? { x: 0, y: 0 }, data: { task } };
    }));
  }, [tasks]);

  const removeLink = useCallback((edgeId: string) => {
    const [from, to] = edgeId.split('->');
    const task = tasks.find(t => t.id === to);
    if (task) onChange(to, task.dependencies.filter(d => d !== from));
  }, [tasks, onChange]);

  const edges: LinkEdge[] = useMemo(() => tasks.flatMap(task => task.dependencies.filter(d => tasks.some(t => t.id === d)).map(dep => ({
    id: `${dep}->${task.id}`, source: dep, target: task.id, type: 'link',
    markerEnd: { type: MarkerType.ArrowClosed, width: 18, height: 18, color: 'var(--ink-2)' }, data: { onRemove: removeLink },
  }))), [tasks, removeLink]);

  const onNodesChange = useCallback((changes: NodeChange<TaskNode>[]) => setNodes(current => applyNodeChanges(changes, current)), []);

  const isValidConnection = useCallback((c: Connection | Edge) => {
    if (!c.source || !c.target || c.source === c.target) return false;
    const target = tasks.find(t => t.id === c.target);
    if (!target || target.dependencies.includes(c.source)) return false;
    return !waitsFor(tasks, c.source, c.target);
  }, [tasks]);

  const onConnect = useCallback((c: Connection) => {
    const target = tasks.find(t => t.id === c.target);
    if (target && isValidConnection(c)) onChange(target.id, [...target.dependencies, c.source]);
  }, [tasks, onChange, isValidConnection]);

  if (!tasks.length) return null;

  return <div className={styles.wrap}>
    <div className={styles.canvas}>
      <ReactFlow nodes={nodes} edges={edges} nodeTypes={nodeTypes} edgeTypes={edgeTypes}
        onNodesChange={onNodesChange} onConnect={onConnect} isValidConnection={isValidConnection}
        onEdgesDelete={deleted => deleted.forEach(e => removeLink(e.id))}
        fitView fitViewOptions={{ padding: 0.15, maxZoom: 1 }} minZoom={0.4} maxZoom={1.5}
        proOptions={{ hideAttribution: true }} panOnScroll={false} zoomOnScroll={false} preventScrolling={false}>
        <Background gap={20} size={1} color="var(--line)" />
        <Controls showInteractive={false} position="bottom-right" />
      </ReactFlow>
    </div>
    <p className={styles.hint}>Drag from the dot on the right of a task to the task that has to wait for it. Use the × on an arrow to remove it.</p>
  </div>;
}
