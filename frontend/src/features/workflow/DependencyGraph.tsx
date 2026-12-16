import { useId, useMemo, useState } from 'react';
import { Zap } from 'lucide-react';
import type { Task } from '../../types';
import { durationLabel } from '../../lib/format';
import { PHONE, useMedia } from '../../lib/useMedia';
import { depths, layeredLayout, neighbours } from './graphModel';
import styles from './DependencyGraph.module.css';

const SIZE = { nodeW: 196, nodeH: 64, gapX: 56, gapY: 14 };
const titleOf = (tasks: Task[], id: string) => tasks.find(t => t.id === id)?.title ?? id;

/** What unlocks what: real nodes and edges. Select a task to see its prerequisites and what it unlocks. */
export function DependencyGraph({ tasks, label = 'Task dependencies' }: { tasks: Task[]; label?: string }) {
  const phone = useMedia(PHONE);
  const [selected, setSelected] = useState<string | null>(null);
  const lit = useMemo(() => selected ? neighbours(tasks, selected) : null, [tasks, selected]);
  const detailId = useId();
  const toggle = (id: string) => setSelected(current => current === id ? null : id);
  const selectedTask = tasks.find(t => t.id === selected);
  const detail = selectedTask && <p id={detailId} className={styles.detail} aria-live="polite">
    <b>{selectedTask.title}</b>{' '}
    {selectedTask.dependencies.length ? `starts after ${selectedTask.dependencies.map(d => titleOf(tasks, d)).join(' and ')}` : 'can start any time'}
    {(() => { const next = tasks.filter(t => t.dependencies.includes(selectedTask.id)); return next.length ? `, and unlocks ${next.map(t => t.title).join(' and ')}.` : '.'; })()}
  </p>;

  if (!tasks.length) return null;

  if (phone) {
    const depth = depths(tasks);
    const steps = [...new Set([...depth.values()])].sort((a, b) => a - b);
    return <div className={styles.steps}>
      <ol aria-label={label}>{steps.map(step => <li key={step} className={styles.step}>
        <span className={styles.stepName}>{step === 0 ? 'Can start any time' : `Step ${step + 1}`}</span>
        <ul>{tasks.filter(t => depth.get(t.id) === step).map(task => <li key={task.id}>
          <button type="button" className={styles.stepNode} aria-pressed={selected === task.id} data-dim={lit ? !lit.has(task.id) : false} onClick={() => toggle(task.id)}>
            <b>{task.title}</b>
            <span>{durationLabel(task.duration_minutes)}{task.requires_electricity && <> · <Zap size={12} aria-hidden /> needs power</>}{task.dependencies.length > 0 && ` · after ${task.dependencies.map(d => titleOf(tasks, d)).join(', ')}`}</span>
          </button>
        </li>)}</ul>
      </li>)}</ol>
      {detail}
    </div>;
  }

  const layout = layeredLayout(tasks, SIZE);
  return <div className={styles.wrap}>
    <div className={styles.scroller} tabIndex={-1}>
      <div className={styles.canvas} style={{ width: layout.width, height: layout.height }} role="group" aria-label={label}>
        <svg className={styles.edges} width={layout.width} height={layout.height} aria-hidden>
          <defs><marker id="gs-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0,0 L8,4 L0,8 z" fill="context-stroke" /></marker></defs>
          {layout.edges.map(e => { const on = lit ? lit.has(e.from) && lit.has(e.to) && (e.from === selected || e.to === selected) : false;
            return <path key={`${e.from}-${e.to}`} d={e.d} className={styles.edge} data-on={on} data-dim={lit ? !on : false} markerEnd="url(#gs-arrow)" />; })}
        </svg>
        {layout.nodes.map(n => <button key={n.task.id} type="button" className={styles.node} data-power={n.task.requires_electricity}
          aria-pressed={selected === n.task.id} aria-describedby={selected === n.task.id ? detailId : undefined}
          data-dim={lit ? !lit.has(n.task.id) : false}
          style={{ transform: `translate(${n.x}px, ${n.y}px)`, width: SIZE.nodeW, height: SIZE.nodeH }} onClick={() => toggle(n.task.id)}>
          <b>{n.task.title}</b>
          <span>{durationLabel(n.task.duration_minutes)} · priority {n.task.priority}{n.task.requires_electricity && <> · <Zap size={12} aria-hidden /><span className="visually-hidden">needs power</span></>}</span>
        </button>)}
      </div>
    </div>
    {detail ?? <p className={styles.hint}>Select a task to see what it waits for and what it unlocks.</p>}
  </div>;
}
