import { useState } from 'react';
import styles from './HourChart.module.css';

const hour12 = (h: number) => `${h % 12 || 12} ${h < 12 ? 'am' : 'pm'}`;

/** Relative count of past reports by the hour they started. Historical context, not a forecast. */
export function HourChart({ index, label = 'Past outage reports by start hour, relative to the busiest hour' }: { index: number[]; label?: string }) {
  const [hover, setHover] = useState<number | null>(null);
  const peak = index.indexOf(Math.max(...index));
  return <figure className={styles.figure}>
    <div className={styles.bars} aria-hidden>
      {index.map((value, hour) => <div key={hour} className={styles.col} data-hover={hover === hour}
        onMouseEnter={() => setHover(hour)} onMouseLeave={() => setHover(null)}>
        <span className={styles.bar} style={{ transform: `scaleY(${Math.max(0.03, value / 100)})` }} />
        {hover === hour && <span className={styles.tip}>{hour12(hour)} · {value} of 100</span>}
      </div>)}
    </div>
    <div className={styles.axis} aria-hidden>{index.map((_, hour) => <small key={hour}>{hour % 6 === 0 ? hour12(hour) : ''}</small>)}</div>
    {index.some(Boolean) && <figcaption className={styles.caption}>Most reports started around {hour12(peak)}. Bars are relative to that hour (100).</figcaption>}
    <details className={styles.tableView}>
      <summary>View as table</summary>
      <table aria-label={label}>
        <thead><tr><th scope="col">Start hour</th><th scope="col">Relative reports</th></tr></thead>
        <tbody>{index.map((value, hour) => <tr key={hour}><th scope="row">{hour12(hour)}</th><td>{value}</td></tr>)}</tbody>
      </table>
    </details>
  </figure>;
}
