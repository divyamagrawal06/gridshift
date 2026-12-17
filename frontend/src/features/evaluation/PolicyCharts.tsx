import { useEffect, useState } from 'react';
import { CalendarX, Hourglass, RotateCcw } from 'lucide-react';
import type { Evaluation } from '../../types';
import styles from './PolicyCharts.module.css';

type Row = Evaluation['policies'][number];
type Metric = { key: 'lost_work_minutes' | 'idle_minutes' | 'deadline_violations'; title: string; unit: string; note: string; icon: typeof RotateCcw };

export const METRICS: Metric[] = [
  { key: 'lost_work_minutes', title: 'Work lost to cuts', unit: 'min', note: 'Uncheckpointed minutes that had to be redone', icon: RotateCcw },
  { key: 'idle_minutes', title: 'Time waiting for power', unit: 'min', note: 'Minutes a power task sat waiting for supply', icon: Hourglass },
  { key: 'deadline_violations', title: 'Missed deadlines', unit: '', note: 'Tasks finished late or not at all', icon: CalendarX },
];
const GRIDSHIFT = 'GridShift CP-SAT';
const short = (policy: string) => policy === GRIDSHIFT ? 'GridShift' : policy;

/** Small multiples: one horizontal bar chart per measure, each on its own axis. Lower is better in all three. */
/** Results whose bars have already grown in, so revisiting Evaluation shows them in place. */
const grown = new WeakSet<Evaluation>();

export function PolicyCharts({ evaluation }: { evaluation: Evaluation }) {
  const [animate] = useState(() => !grown.has(evaluation));
  useEffect(() => { grown.add(evaluation); }, [evaluation]);
  return <div className={styles.multiples} data-animate={animate}>
    {METRICS.map(metric => <MetricChart key={metric.key} metric={metric} rows={evaluation.policies} />)}
  </div>;
}

function MetricChart({ metric, rows }: { metric: Metric; rows: Row[] }) {
  const [hover, setHover] = useState<string | null>(null);
  const max = Math.max(1, ...rows.map(r => r[metric.key]));
  const best = Math.min(...rows.map(r => r[metric.key]));
  const value = (r: Row) => `${r[metric.key]}${metric.unit ? ` ${metric.unit}` : ''}`;
  // When every policy scores the same, the number is the chart: four equal (or empty) bars say nothing more.
  const same = rows.every(r => r[metric.key] === rows[0][metric.key]);
  return <figure className={styles.chart}>
    <figcaption title={`${metric.note}. Lower is better.`}><span className={styles.icon} aria-hidden><metric.icon size={18} /></span><b>{metric.title}</b><span className={styles.lower}>lower is better</span></figcaption>
    {same ? <p className={styles.same}>Every policy: {value(rows[0])}.</p> : <ul className={styles.bars} aria-label={metric.title}>
      {rows.map(r => <li key={r.policy} className={styles.bar} data-us={r.policy === GRIDSHIFT} data-hover={hover === r.policy}
        onMouseEnter={() => setHover(r.policy)} onMouseLeave={() => setHover(null)}
        aria-label={`${short(r.policy)}: ${value(r)}${r[metric.key] === best ? ', lowest' : ''}`}>
        <span className={styles.name}>{short(r.policy)}</span>
        <span className={styles.track}>
          <span className={styles.fill} style={{ width: `${Math.max(r[metric.key] ? 2 : 0, r[metric.key] / max * 100)}%` }} />
          <span className={styles.value}>{value(r)}</span>
        </span>
        {hover === r.policy && <span className={styles.tip} role="presentation">{short(r.policy)} · {value(r)} · {r.completed_tasks} tasks completed</span>}
      </li>)}
    </ul>}
  </figure>;
}

/** The same numbers as a table, for screen readers and anyone who prefers figures. */
export function PolicyTable({ evaluation, total }: { evaluation: Evaluation; total: number }) {
  return <table className={styles.table}>
    <caption className="visually-hidden">Policy comparison on the simulated scenario</caption>
    <thead><tr><th scope="col">Policy</th><th scope="col">Completed</th><th scope="col">Work lost</th><th scope="col">Waiting for power</th><th scope="col">Missed deadlines</th></tr></thead>
    <tbody>{evaluation.policies.map(r => <tr key={r.policy} data-us={r.policy === GRIDSHIFT}>
      <th scope="row">{short(r.policy)}</th>
      <td>{r.completed_tasks} of {total}</td><td>{r.lost_work_minutes} min</td><td>{r.idle_minutes} min</td><td>{r.deadline_violations}</td>
    </tr>)}</tbody>
  </table>;
}
